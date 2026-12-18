"""PostgreSQL 17, pinned initial migrations, no adoption, downgrade or automatic repair."""

import json
import re
import secrets
import time

import jobs
from runtime import (
    API,
    HERE,
    HOST,
    PG,
    ROOT,
    WEB,
    Problem,
    event,
    private,
    read,
    require,
    run,
    save,
    sha,
    venv,
)

DATA = ROOT / "pgdata"
STATE = ROOT / "cluster.json"
KEYS = ROOT / "keys.json"
PORT = 55434
DB = "personai"
ADMIN = "pa_admin"
SQL = WEB / "config/database/demo-local"
AUTH = SQL / "20-better-auth.generated.NOT_APPROVED.sql"
GRANTS = SQL / "30-runtime-grants-rls.sql"
ROLES = ("admin", "owner", "api", "web", "auth")


def check_sources():
    pins = json.loads((HERE / "schema.json").read_text())
    require(
        {(WEB / f).resolve() for f in pins if "/versions/" in f}
        == set((API / "alembic/versions").glob("*.py"))
        and all(sha(WEB / f) == h for f, h in pins.items()),
        "遷移或相依設定變更，請先備份、審查 schema.json 和新版本，拒絕自動升級",
    )
    require(
        json.loads((WEB / "package.json").read_text())["dependencies"]["better-auth"] == "1.6.9",
        "Better Auth 版本變更，請先審查遷移",
    )


def keys():
    values = read(KEYS)
    require(
        values and all(re.fullmatch("[0-9a-f]{64}", values.get(k, "")) for k in ROLES),
        "缺少原始 keys.json 或內容無效，請從安全備份復原",
    )
    return values


def url(role):
    return f"postgresql://pa_{role}:{keys()[role]}@{HOST}:{PORT}/{DB}"


def cluster_id():
    private(DATA)
    output = run(PG / "pg_controldata", DATA).stdout
    match = re.search(r"Database system identifier:\s+(\d+)", output)
    require(match, "無法識別 PostgreSQL 叢集")
    return match[1]


def identity():
    state = read(STATE)
    require(state and state["id"] == cluster_id(), "PGDATA 身分不符，禁止接管或覆寫")
    keys()
    return state


def initialize():
    if STATE.exists():
        return identity()
    require(
        not any(p.exists() or p.is_symlink() for p in (DATA, KEYS, ROOT / "admin.pw")),
        "已有未識別資料，請保留目錄並檢查 cluster.json",
    )
    event("建立獨立 PostgreSQL 17 叢集")
    save(KEYS, {key: secrets.token_hex(32) for key in ROLES})
    with (ROOT / "admin.pw").open("x") as pw:
        pw.write(keys()["admin"] + "\n")
    run(
        PG / "initdb",
        "-D",
        DATA,
        "-U",
        ADMIN,
        "--encoding=UTF8",
        "--locale=C",
        "--auth=scram-sha-256",
        "--data-checksums",
        "--pwfile",
        ROOT / "admin.pw",
        timeout=90,
        error="initdb 失敗，請保留現場並檢查磁碟與 PostgreSQL 17",
    )
    state = {"id": cluster_id(), "ready": False}
    save(STATE, state)
    return state


def postgres():
    identity()
    return [
        PG / "postgres",
        "-D",
        DATA,
        "-h",
        HOST,
        "-p",
        str(PORT),
        "-k",
        ROOT,
        "-c",
        "unix_socket_permissions=0700",
        "-c",
        "log_statement=none",
        "-c",
        "log_min_error_statement=panic",
        "-c",
        "logging_collector=off",
    ]


def pg_env():
    return {
        "PGHOST": HOST,
        "PGPORT": str(PORT),
        "PGUSER": ADMIN,
        "PGPASSWORD": keys()["admin"],
        "PGCONNECT_TIMEOUT": "3",
        "PGDATABASE": DB,
        "PGOPTIONS": "-c statement_timeout=10000",
    }


def query(sql, db=DB, error="PostgreSQL 連線或查詢失敗，請執行 doctor"):
    return run(
        PG / "psql", "-XqAt", "-v", "ON_ERROR_STOP=1", "-d", db, env=pg_env(), data=sql, error=error
    ).stdout.strip()


def verify():
    state = identity()
    require(jobs.listener("db", PORT), "資料庫程序與監聽位址不符")
    actual = query(
        "SELECT system_identifier, current_setting('data_directory'), "
        "inet_server_addr(), inet_server_port() FROM pg_control_system()",
        "postgres",
    )
    require(actual == f"{state['id']}|{DATA}|{HOST}|{PORT}", "資料庫連線身分不符")
    return state


def alembic(*args):
    run(
        venv(),
        "-B",
        "-m",
        "alembic",
        *args,
        cwd=API,
        env={"PYTHONPATH": str(API / "src"), "DATABASE_URL": url("owner")},
        timeout=60,
        error="Alembic 遷移失敗，保留原資料，請核對版本及權限",
    )


def migrate():
    check_sources()
    require(not verify()["ready"], "已完成遷移，禁止覆寫")
    require(
        query("SELECT count(*) FROM pg_database WHERE datname='personai'", "postgres") == "0",
        "發現未完成遷移的資料庫，請保留資料並人工核對，拒絕重建",
    )
    values = keys()
    roles = "".join(
        f"CREATE ROLE pa_{r} LOGIN PASSWORD '{values[r]}';" for r in ("owner", "api", "web")
    )
    query(
        f"""BEGIN; {roles} COMMIT;
        CREATE DATABASE personai OWNER pa_owner;
        REVOKE ALL ON DATABASE personai FROM PUBLIC;
        GRANT CONNECT ON DATABASE personai TO pa_web, pa_api;""",
        "postgres",
    )
    query(
        f"""BEGIN;
        ALTER SCHEMA public OWNER TO pa_owner;
        REVOKE ALL ON SCHEMA public FROM PUBLIC;
        CREATE SCHEMA personai_auth AUTHORIZATION pa_owner;
        REVOKE ALL ON SCHEMA personai_auth FROM PUBLIC;
        GRANT USAGE ON SCHEMA public TO pa_api;
        GRANT USAGE ON SCHEMA personai_auth TO pa_web;
        SET LOCAL ROLE pa_owner;
        SET LOCAL search_path TO personai_auth, pg_catalog;
        {AUTH.read_text()}
        COMMIT;""",
        error="Better Auth 1.6.9 初始化失敗，停止遷移",
    )
    alembic("upgrade", "0004")
    query(
        GRANTS.read_text().replace("personai_demo_local_", "pa_"),
        error="執行期權限設定失敗，請檢查 schema 與 RLS",
    )
    check_schema()
    save(STATE, {"id": cluster_id(), "ready": True})
    event("Better Auth 1.6.9、Alembic 0004、RLS 已就緒")


def check_schema():
    result = query("""
      SELECT version_num FROM public.alembic_version;
      SELECT string_agg(tablename, ',' ORDER BY tablename)
        FROM pg_tables WHERE schemaname='personai_auth';
      SELECT string_agg(relname, ',' ORDER BY relname) FROM pg_class
        WHERE relnamespace='public'::regnamespace AND relrowsecurity AND relforcerowsecurity;
      SELECT has_table_privilege('pa_web','personai_auth.jwks','INSERT')
         AND has_table_privilege('pa_api','public.workout_records','INSERT')
         AND NOT has_schema_privilege('pa_api','personai_auth','USAGE')
         AND NOT has_schema_privilege('pa_web','public','USAGE')
         AND NOT has_table_privilege('pa_api','public.alembic_version','UPDATE');
    """)
    require(
        result.splitlines()
        == [
            "0004",
            "account,jwks,session,user,verification",
            "body_measurements,body_profiles,inbody_profiles,workout_records",
            "t",
        ],
        "遷移或執行期權限不符，請備份後人工檢查",
    )


def ensure():
    if jobs.job("db") is None:
        jobs.free(PORT)
        initialize()
        jobs.start("db")
        for _ in range(60):
            if jobs.listener("db", PORT):
                try:
                    verify()
                    break
                except Problem:
                    pass
            time.sleep(0.2)
    if not verify()["ready"]:
        migrate()
    check_schema()


def backup():
    verify()
    path = ROOT / (time.strftime("backup-%Y%m%d-%H%M%S-") + secrets.token_hex(4) + ".dump")
    partial = path.with_suffix(".partial")
    run(
        PG / "pg_dump",
        "-Fc",
        "-f",
        partial,
        DB,
        env=pg_env(),
        timeout=180,
        error="備份中斷，請檢查磁碟與資料庫，勿使用 partial 檔",
    )
    run(PG / "pg_restore", "--list", partial, timeout=30)
    partial.rename(path)
    event(f"pg_dump 完成，已檢查目錄 {path}")
