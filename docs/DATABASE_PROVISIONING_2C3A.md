# PersonAI Phase 2C-3A — Database Provisioning Review

2026-11-05（Asia/Taipei）。**PASS（離線契約審查範圍）**。
所有 SQL **UNAPPLIED**；Better Auth 生成與封裝 SQL **NOT APPROVED for application**。
PostgreSQL 初始化／啟停／連線、Alembic upgrade／downgrade／stamp、應用啟動、
真實帳號、runtime secrets、Supabase、Cloudflare、部署、push／PR 均未執行。
Runtime startup／E2E 維持 **NOT VERIFIED**。本報告不是 Phase 2C-3B 執行授權。

## 1. 來源與原核准輸入

進場兩個工作目錄皆乾淨；分支皆為 `chore/demo-reliability-foundation`。
Web HEAD `c7212b1c8f352d6faf51cd954edc993aa178560a`；
API HEAD `3e88c665a045aafd37036e5cccdce7230bc056e6`。
只在指定 Web checkout 新增審查工具、SQL、測試與文件；API 沒有修改。
沒有 worktree、checkout 搬移或永久重複來源 checkout。

既有 Git 內 Phase 2C-2 文件保留較早的 API 缺件歷史；本次 API 完成狀態依據是
私有 `api/phase2c2a-20261105-a/assembly-manifest.json` 與 REPORT.md，沒有改寫歷史文件。
Runtime root 為 `/Users/yincheng/.local/share/personai-runtime/demo-local/`。

| 輸入 | 精確身分／本次重驗 |
| --- | --- |
| Web assembly manifest | `manifests/phase2c2-20261105-c.web.json`；SHA-256 `c18917645eb371d3fe93a3baf014a27bf7940931573643fa493abd0c029491e9` |
| Web assembly digest | `1814d06d46069cf14a6ca2af426a5231b0a895370a49a71b146606003b02d3c3`；原 verifier 重跑 PASS |
| API assembly manifest | `api/phase2c2a-20261105-a/assembly-manifest.json`；SHA-256 `69e6b7bb9c2cf851e38b8f36fee2d84107b8d614a4fc072b0322b9dac35de867` |
| API assembly digest | `3b2ce477d5e386a24afbe0b6230fdc34e75b916b769061f73ecf32a463583586`；canonical digest、5,179 個 regular files 的 hash／mode／集合與 evidence receipts 重新比對 |
| 原 API wheel | `personai_api-0.0.1-py3-none-any.whl`；SHA-256 `aa9bfc8d27bd9ac75e5954e77eae4529fa9a60cc38c79d2c15eeecd81beaad4f` |
| API dependency lock | `api/phase2c2-20261105-b/dependency-lock.json`；`b81317d20ee31eaa50a8c8b555028ef0493dd25cd38d769855ff8ebdf88e44ea`；56 wheels／94 dependency relationships，由原 verifier PASS |
| requirements.lock | `1a2f450ace7627fc3280dafdfb39ce01857603bfae1e68551f095d69a3b96225` |
| Migration manifest | `api/phase2c2-20261105-b/migration-manifest.json`；`b9c718b1834324825c1e543c8fc0ed3400303fdecad7431f5b56fd079007a17a` |
| Migration bundle | `dea9c5813d9980e71af9d0c3ca470034f337c4f340a47667bcf77319a0fb99f5`；12 files 對照精確 API Git blobs；四版 revision／parent 以 AST 檢查 |
| 原 v4 demo-local admission | 本次原 verifier exit 0，仍只代表 build admission |

每個 migration 的原始 SHA-256、最後修改 commit、binary SHA-256 與本次完整 argv／exit
見 `DATABASE_PROVISIONING_2C3A.evidence.json` 及外部證據目錄。原核准 artifacts 不變。
這些是本機一致性證據，沒有將 matching hashes 宣稱為獨立簽章 attestation。

## 2. 專屬 PostgreSQL instance 與身分閘門

固定 PostgreSQL **17.11**；TCP **127.0.0.1:55433**；DB **personai_demo_release**。
API schema `public`；Better Auth 1.6.9 schema `personai_auth`；應用遷移 head `0004`。

預定新增私有子樹（本期未建立）：

```text
/Users/yincheng/.local/share/personai-runtime/demo-local/
  postgres/data/       PGDATA, uid 501 / gid 20, 0700
  postgres/socket/     Unix socket directory, 0700; socket permissions 0700
  postgres/log/        private stderr log destination, directory 0700 / files 0600
  secrets/             exclusive-create files, 0600; directory 0700
  backups/             dedicated instance backups only, 0700 / files 0600
  state/               binary/cluster/process identity receipts, 0700 / files 0600
```

umask 077；以目前使用者執行，不能是 root；所有祖先 lstat／realpath 必須符合原核准
runtime root，拒絕 symlink、hardlink files、不同 owner、group/world 可寫目錄、越界、
既有 data／socket／lock／state 或未明來源檔案。不可遞迴 chmod/chown 修復既存資料。
同一 OS 使用者仍可讀取這些檔案；這不是對同 UID 攻擊者的隔離。

Binary prefix 固定 `/opt/homebrew/Cellar/postgresql@17/17.11/bin/`。
本次只執行 `postgres --version`、`pg_config --configure` 與中繼資料／SHA-256 讀取，
確認 17.11 Homebrew；postgres、initdb、pg_ctl、pg_controldata、psql、pg_dump、pg_restore、
pg_config 的 realpath／hash／owner／mode 均保存。3B 必須重新對照每個 binary，
檢查 arm64 與動態連結 identity；不可使用浮動 PATH、Homebrew service 或升級後的替代 binary。

唯讀 lsof 顯示 55433 沒有 listener（exit 1、stdout／stderr 皆空）。pgrep／ps／lsof txt
辨識到既有 PostgreSQL PID 16868 使用 emergency demo PGDATA、55432、不同 socket 路徑。
沒有讀取 emergency 檔案內容、連線、發 signal、啟停或修改。PID 只是本次時間點觀察，
不能當作未來許可。**port 空閒不代表既有 cluster 可重用。**

3B 每次操作前必須依序核對：

1. 對預定路徑／port／socket／lock 與全部 postgres processes 做唯讀 collision inventory。
   任一不符立即停止；不得清掉 stale pid／socket 或終止未知程序以讓測試通過。
2. 專屬互斥 lock 使用 exclusive create，記錄這次操作 ID；若已存在則停止。
   PGDATA 不存在才允許新建；不接管已存在、看似空白或「port 相同」的目錄。
3. 獨立核准後才可 initdb；預定 argv 是固定 binary、`-D <exact PGDATA>`、
   `--username=personai_demo_local_bootstrap --auth-local=scram-sha-256`
   `--auth-host=scram-sha-256 --encoding=UTF8 --locale=C --data-checksums --pwfile=<private-file>`。
   本期沒有執行此 argv；不得把 bootstrap password 放在 argv。
4. 初始化後、首次啟動前，固定 pg_controldata 唯讀取得新 **system identifier**、catalog／
   control version／cluster state；記入 state identity receipt。現在 system identifier
   為 **NOT CREATED / UNKNOWN**，不能預先捏造或以版本、port、PID 代替。
5. 只將已審 config／HBA 複製至新 PGDATA，0600；檢查 postgresql.auto.conf 不含額外
   設定／include；不繼承任何開發 config。啟動需固定 `-D`、config_file 與 stderr log。
6. 啟動後交叉比對 process UID、start time、executable realpath/hash、exact argv、
   postmaster.pid、PGDATA、socket lock、lsof listener。Bootstrap 經 SCRAM 連線後核對
   `data_directory`、`config_file`、`hba_file`、server_version_num=170011、server address/port、
   `pg_control_system().system_identifier` 與首次 receipt。首次連線與後續每次 mutation
   都必須在同一已識別 instance 上；任一 identity drift 停止。

loopback TCP only；明確私有 Unix socket；SCRAM，沒有 trust／peer／md5。
HBA first-match 只放行指定 DB／role；Unix socket 僅 bootstrap／migrator；Web/API 用 TCP。
不允許 replication、其他 DB／role、IPv6 或遠端來源。ssl=off 只適用同機 loopback；
不能把這份設定拿去遠端部署。不能用 pg_isready／SQL connection 作為本期 port probe。

## 3. 角色、ownership 與權限矩陣

| Role | LOGIN | SUPERUSER / BYPASSRLS | Ownership / migration | Runtime grants |
| --- | --- | --- | --- | --- |
| personai_demo_local_bootstrap | 是，獨立新密碼 | 是 / flag 否；superuser 本身仍可 bypass | 僅新 instance 管理；不可供 app 使用 | 不發給 app |
| personai_demo_local_owner | 否，PASSWORD NULL | 否 / 否 | DB、兩個 schema、所有應用/auth tables、alembic_version | 非 runtime |
| personai_demo_local_migrator | 是，獨立新密碼 | 否 / 否 | NOINHERIT；唯一 owner membership：SET TRUE、INHERIT FALSE、ADMIN FALSE；明確 SET LOCAL ROLE | 僅 migration path |
| personai_demo_local_web | 是，獨立新密碼 | 否 / 否 | 無 ownership／membership／DDL | CONNECT、personai_auth USAGE、下表 auth DML |
| personai_demo_local_api | 是，獨立新密碼 | 否 / 否 | 無 ownership／membership／DDL | CONNECT、public USAGE、下表 app DML |

非 bootstrap roles 均 NOCREATEDB／NOCREATEROLE／NOREPLICATION；runtime NOINHERIT。
Web connection limit 5 對應 pg Pool max=5；API limit 15 對應現有 SQLAlchemy pool 5＋overflow 10，instance max_connections=30。
角色 SQL 的 PASSWORD NULL 不是新密碼；尚未設定 SCRAM secret 時不能登入。
DB ownership 不交給 migrator login，避免 runtime 與 owner 身分混用。
Owner 只有 migrator 可 SET ROLE；owner 能變更 policies 是受信任 DDL 權限，
不能把此角色的權限宣稱成資料列隔離。初始化 bootstrap 超級使用者是明確信任邊界。

| Relation | Web S/I/U/D | API S/I/U/D | 理由 |
| --- | --- | --- | --- |
| public.inbody_profiles | — | S/I/U | InBody /me 讀取、upsert；沒有 DELETE endpoint |
| public.workout_records | — | S/I | /wk/me、summary、daily 依 user 篩選；record 新增；沒有 U/D |
| public.body_profiles | — | S/I/U/D | /body-profile/me patch 在 height/weight 皆清空時會 delete；InBody 同步 |
| public.body_measurements | — | S/I/U | list/get、建立歷史、修正；無 DELETE route |
| public.alembic_version | — | — | 只供 migration owner |
| personai_auth.user/session/account/verification | S/I/U/D | — | 既有 auth core 的建立、查詢、更新與清理／刪除流程 |
| personai_auth.jwks | S/I | — | 精確 1.6.9 JWT adapter 只 findMany／create；rotation 寫入新 key；不給 U/D |

全部撤銷 PUBLIC database CONNECT／TEMP／CREATE 與兩個 schema 權限；未批准角色也沒有
schema USAGE。Runtime 不得 CREATE、TRUNCATE、REFERENCES、TRIGGER、MAINTAIN、grant option、
讀寫 alembic_version 或 SET ROLE owner。保留 pg_catalog 的平台內建功能，不把系統 schema
混為應用 schema。新 instance 的 postgres/template1 PUBLIC 權限也撤銷。

Owner 的 default privileges 全域撤銷 PUBLIC table／sequence／function EXECUTE／type USAGE／
schema grants；**未來物件不自動授權 runtime**。每次新表／欄位／function 需新審查。
本契約沒有自訂 functions/types；未來新增型別需要另給明確 USAGE，不能靠 PUBLIC。
Catalog fixture 的 role 集合指五個自訂角色，排除 PostgreSQL 內建 pg_* roles；後續 collector 必須拒絕任何額外自訂角色或通往內建高權限角色的 membership。ACL 清單記錄顯式授權，不把 owner/superuser 的內含權限誤當成 runtime grants。

兩套 schema 都用 UUID／字串 key，**沒有 sequence，也不授予任何 sequence 權限**；
若日後新增 serial/identity 必須另審最小 USAGE，不預先給 ALL SEQUENCES。

## 4. RLS 與應用授權界線

四張應用表在原 migrations 已 ENABLE RLS，沒有政策；獨立非 owner API role 會 default deny。
新增 SQL 對四表 FORCE RLS，依上表每個允許命令建立 **TO personai_demo_local_api** policy：
SELECT/DELETE 用 USING(true)，INSERT 用 WITH CHECK(true)，UPDATE 同時具兩者。
不建立 PUBLIC／Web／migrator 政策；不允許的命令也沒有 grant。

**這些 true policies 只限制資料庫角色，不提供每位使用者的資料列隔離。**
API DB credential 可存取所有使用者的允許資料列，SQL injection 或漏掉授權條件仍可能跨人。
沒有把 JWT sub 注入 DB session，所以不能憑空使用 current_user 或自訂 GUC 假裝已有
end-user RLS。將其改為 per-user DB policy 需修改 runtime transaction/context 行為，
超出本期不能變更應用行為的範圍。

精確 API auth.py 驗證簽章、iss/aud/exp/sub，CurrentUser.id 來自已驗證 sub；
workout 查詢 `user_id == current_user.id`、寫入由 server 設 user_id；InBody/profile
以 current_user.id 取 key；measurement `_owned_measurement` 同時比對 id 與 user_id。
沒有使用 client user_id 決定 ownership。這是靜態審查；尚未執行跨使用者 runtime 驗證。
Auth schema 以獨立 schema/ACL 隔離，無額外 RLS；Web 是受信任 auth server role，
同樣能讀取 auth 全使用者資料，包括 account password hash、session token 與 jwks privateKey。
API 只能透過本機 HTTP JWKS 取得公開 key，不能直接讀 auth DB。

## 5. 精確 Alembic chain 與 wheel 相容性

| Revision | 行為與審閱 |
| --- | --- |
| 0001 / parent None | 建 inbody_profiles、workout_records；各 PK；workout user_id、exercise_type、timestamp 三索引；schema 取 search_path |
| 0002 / 0001 | PostgreSQL 方言啟用兩表 RLS；DO block 僅在 anon/authenticated 存在時 revoke，不要求建立這些角色；未建立 policy |
| 0003 / 0002 | 建 body_profiles、body_measurements；PK、composition 至少一值 CHECK、(user_id,measured_at) 索引；從 legacy 表 backfill；啟 RLS，沒有 policy |
| 0004 / 0003 | batch_alter_table 在 PostgreSQL ALTER calories_burned 可 NULL；不需 SQLite 重建；downgrade 有 NULL precondition，不執行 |

沒有 extension、cross-schema FK、sequence 或 custom type 需求；API user_id varchar64
承載 JWT UUID 字串，auth uuid key 不藉 cross-schema FK 使 API 取得 auth 權限。
新 DB 必須先確認無應用表／alembic_version／資料；0003 backfill 在空 demo DB 應為零筆。
FORCE RLS 在 chain 完成後套用，避免 owner backfill 被無政策 RLS 阻擋；未來 data migration
若需要 owner policy，必須另審，不自動關閉 RLS。

原 `alembic.ini` prepend src，原 env.py 匯入 models/database，後者 load_dotenv 並建立 engine；
原 config.py 也有 dotenv 風險。**不能直接用原 ini/env.py 啟動 wheel migration**。
歷史檔案保持原樣。新 `scripts/database_migration_review/alembic.ini` 只指定原 static bundle
versions；新 env.py 不匯入 PersonAI／dotenv，不建立 engine、不讀 DATABASE_URL、不 prepend src。
不做 autogenerate，target_metadata=None；SQLAlchemy Connection 由另審 launcher 注入。

執行計畫（只供下一階段審閱，本期未執行任何 Alembic invocation）：

1. 重新對照 v4、manifest、API source、12 bundle hashes、venv inventory、binary/cluster identity。
2. 使用既有專屬 venv CPython 3.12.13；`-I -B`、私有 cwd/HOME/TMPDIR，清除 PYTHONPATH、
   PYTHONHOME、DATABASE_URL、PG*、dotenv 路徑。sys.prefix 固定 venv；僅 wheel site-packages。
3. Launcher 必須先執行本期 validate_database_url：精確 scheme、migrator role、127.0.0.1、
   55433、DB 名；拒絕 query options/fragment/socket／其他 driver／fallback。秘密只在記憶體。
4. 固定 psycopg driver，以 NullPool 與顯式 connect_args/options 建立**單一已驗證連線**；
   禁止繼承 service/passfile/options 或其他 libpq env。建立前的身份核對＋建立後 server
   與 session_user 核對不可省略。SQLAlchemy URL 不輸出到 log/exception。
5. 外層單一 transaction；SET LOCAL ROLE owner、SET LOCAL search_path=public,pg_catalog。
   新 env.py 還要求 phase2c3b_authorized=True、operation=upgrade-to-0004、revision=0004、
   verified identity，並要求外層 transaction，且比對 DB／session_user／current_user／server addr/port/version/path。
   server address 使用 host(inet_server_addr())，避免 inet::text 的 /32 netmask 被誤當位址差異。
6. 只呼叫新 Config 的 upgrade-to-0004；不允許 head／stamp／downgrade。版本表在 public，
   owner 為 owner；安裝後驗證 revision=0004、全部列/索引/constraints/owner/RLS。
7. 確認鏈成功後才處理 separately approved auth SQL 與 runtime grants；任一步失敗停止。

精確 venv 的 Alembic **1.19.1**、SQLAlchemy **2.0.51**、psycopg **3.3.4** 已由前期組裝
核准；本次靜態核對其 EnvironmentContext API 與 migration calls。沒有為了相容改寫原 migrations。
新 config 與 env 是已審的候選設定；**尚無已授權的連線 launcher／live catalog collector**，
不得直接用 alembic CLI 繞過這些先決條件。本期單元測試證明缺授權時在 SQL 前拒絕。
這不等於已在 PostgreSQL 17.11 執行或證明 migration live acceptance。

## 6. Better Auth 1.6.9 生成與 schema 審閱

檢視現有 auth.ts：pg Pool options 固定 search_path=personai_auth、max=5，UUID generateId，
email/password enabled，JWT 插件的 issuer/audience/payload、30 日 rotation/grace。
Runtime origin 值由核准 demo-local env 注入，不沿用 localhost:3000 的 development fallback。
Auth schema 形狀不依賴 issuer/origin/secret；沒有初始化 betterAuth 或生成 JWT/key。

精確 `auth@1.6.9` 的 generateKyselySchema 呼叫 better-auth/db/migration 的 getMigrations。
該版本會 SHOW search_path、查 information_schema.schemata/tables 並 introspect tables；
直接執行現有 config 會嘗試連線，所以沒有這樣做，也沒有執行 auth migrate 或 auth@latest。

安全替代已實作：呼叫**未修改的 auth@1.6.9 generator API**，配合 exact better-auth 1.6.9、
Kysely 0.28.17 的 PostgreSQL compiler。自訂 in-memory dialect 只接受上述三種 metadata
查詢，回傳 personai_auth 存在、無表的 synthetic fixture；沒有 pg driver／DSN／socket。
任何其他 query、transaction 或 stream 會 throw。只 compile，不 runMigrations。
JWT 插件以相同 schema 相關設定建立，不呼叫會初始化 auth runtime 的 betterAuth()。
此結果是**全新空 schema 的候選 SQL**，不是從真實 DB 得到的 schema diff。

生成腳本在 `scripts/demo_database_auth_generate.mjs`；需複製到 disposable tool environment
根目錄執行，該環境的 node_modules 不屬於應用 runtime。此腳本的 import.meta 版本檢查
假設同目錄 node_modules。使用 clean env -i、私有 HOME/TMPDIR、OS deny network、
既有使用者內容不可讀，只允許精確本機套件來源，沒有 deployable secret。
同一腳本連續兩次生成相同 bytes；receipt 保存 synthetic metadata requests 與輸出 hash。

離線 Bun CLI dependency install 的兩次失敗保留：第一次唯讀 cache 無法寫入，第二次
disposable cache 缺 manifest；沒有開網路、修改原 cache 或放寬到 development config。
最後使用原核准 Web assembly dependencies 的唯讀參照，加上本機 cache 的精確 CLI API／
純工具依賴副本完成生成。沒有宣稱是完整 CLI frozen install；未執行 CLI command front end、
telemetry、config discovery 或 dotenv。完整 source hashes／dependency environment inventory
在 evidence；SQL 生成不依賴 registry 的最新版本。

審閱輸出：五表 user、session、account、verification、jwks；全部 UUID PK，default
pg_catalog.gen_random_uuid()（17 內建，不需 pgcrypto）；session/account userId UUID FK
指向 user，ON DELETE CASCADE；email、session token 各 UNIQUE；三個明確索引為
session_userId_idx、account_userId_idx、verification_identifier_idx。PK/UNIQUE 各自有
PostgreSQL 自動索引；account/providerId+accountId 沒有生成 UNIQUE，不自行補上。
所有欄位/nullable/default 都保存原 generator bytes；emailVerified 無 DB default，
session/account updatedAt 與 jwks createdAt 由 library 寫入，不能自行加 default 掩蓋問題。

原始生成檔 unqualified；21 封裝在**同一 transaction**以 SET LOCAL ROLE owner 與
search_path=personai_auth,pg_catalog 執行 exact 20 bytes，FK 同 schema，無 schema CREATE
或 runtime ownership。兩檔都 **NOT APPROVED**：需 3B 前明確核准其 exact hashes、空 schema
前置條件與 synthetic catalog 限制，3B 實際套用後再驗證 catalog。不可同時套用 20 與 21。
Web 四核心表 S/I/U/D，jwks S/I；無 sequence grants；API 無 auth schema USAGE/table access。

## 7. 3B fresh credentials 與私有注入計畫

本期沒有產生任何實際 credentials。3B 才以 OS CSPRNG 分別建立全新 local-only：
BETTER_AUTH_SECRET（至少 32 random bytes）、Web role password、API role password、
migrator password、bootstrap password；每一項獨立，不能共用。Owner NOLOGIN，沒有 password。
不從 development、emergency、既有 `.env`、shell history、service config 或 package credentials
讀取或 fallback。資料庫角色 SQL 的 NULL 不得被誤當成已設密碼。

以 exclusive create、O_NOFOLLOW、0600 寫入私有 secrets；祖先 0700 owner 驗證、拒絕 links；
不在 Git/worktree/.env.local 或 logs。Bootstrap initdb pwfile 只傳**路徑**；連線使用精確
private passfile（0600），不用 PGPASSWORD/argv 密碼。後續 password DDL 透過 reviewed
in-memory Identifier/Literal composition 或隱藏輸入的 psql password path，不把 utility SQL
的 PASSWORD 值假裝可用一般 SQL bind parameter；statement/parameter logging 必須關閉。
禁止將完整 SQL、URL、env、stderr exception 或 password verifier 原文存到 evidence。

Web runtime env 只含 Web DSN＋BETTER_AUTH_SECRET；API 只含 API DSN，另用本機 JWKS URL，
不發 auth secret；migrator/bootstrap credentials 只給一次性 provisioning launcher。
父程序明確白名單組合 child env、用記憶體/私有 FD 讀 secret；secret 不出現在 process argv。
Web/API startup 尚未授權，因此本期也沒有寫 runtime env 或注入實際值。

Rotation：先授權受影響的新 instance/runtime 停機窗口；產生新獨立值，以同 schema ACL
更新指定 role credential，原子更新 private file，下一次只重建該 runtime pool；不操作
既有 emergency process。既有 DB sessions 不會因 ALTER PASSWORD 自動失效，若需終止只能
在已批准且 identity 匹配的 dedicated instance 做。Auth secret rotation 可能讓既有 sessions／
加密 key material 失效，需另審 1.6.9 的 key/session 遷移；不能只換字串並宣稱無中斷。
保留舊 secret 的窗口與刪除需另審，不寫入報告或一般 backup。證據只記錄 key 名稱、
建立時間、owner/mode 與 redacted result；不記錄低熵 secret hash 作替代洩漏。

## 8. Phase 2C-4 負向驗證計畫（未執行）

每個 DB 測試先驗證新 cluster identity，再用**實際個別 login connection**，不以 bootstrap
SET ROLE 代替登入測試。所有寫入以獨立 transaction rollback；DDL probe 使用唯一 synthetic
名稱，遇意外成功先 rollback 並報 FAIL。不要執行破壞性 ALTER/DROP/TRUNCATE 探測。

| 測試 | 必須觀察的拒絕／允許 |
| --- | --- |
| Web→public 四表/alembic_version | SELECT/I/U/D 全部 permission denied；schema USAGE 亦 false |
| API→personai_auth 五表 | SELECT/I/U/D 全部 permission denied；不能取得 jwks privateKey |
| 未批准角色 | HBA/CONNECT 拒絕；另用 transaction-scoped synthetic NOLOGIN role 由管理測試 fixture 檢查兩 schema USAGE 與 tables ACL 皆 false，測試後完整 rollback |
| Runtime DDL | CREATE SCHEMA、CREATE TABLE（兩 schema）、CREATE TEMP TABLE、SET ROLE owner、GRANT 權限全部拒絕；has_*_privilege 與 membership catalog 另核對 |
| Runtime 額外 DML | API workout U/D、inbody D、measurement D、Web jwks U/D 拒絕；允許命令用 synthetic rows 在 rollback transaction 正向驗證 |
| RLS 完整性 | 四表 ENABLE/FORCE=true；命令/角色/USING/WITH CHECK 符合 contract；沒有 PUBLIC/額外 policy；實測指定 API policy 可操作，不以 owner bypass 掩蓋缺政策 |
| Future defaults | 在 owner rollback transaction 建 temporary-named **普通** table/sequence/function/type，驗證 PUBLIC/runtime 沒有自動 grants；rollback |
| 身分／錯誤 target | 錯 port/db/role/schema/version/system-id 或額外 libpq service/options，在任何 mutation 前停止；CLI exit 非零，無 secrets |
| Fresh auth schema | 精確 columns/types/null/default/UUID/FK/PK/unique/index、owner、無 sequence；與 NOT APPROVED 生成檔對照 |

End-user 授權必須在 Phase 2C-4 另開核准的 local runtime，用 synthetic User A/B 與真實
Better Auth JWT 登入流程（本期不建立帳號）。B 先建立 workouts、profile、InBody、measurement；
A 的 list/summary/daily 不能含 B，A 取得或 patch B measurement ID 應 404，B 原值不變。
A 的 body-profile/InBody /me 操作不能改 B；提供 client user_id=B 的 payload 必須被拒絕或
忽略且 server 永遠寫 A；A/B measurement 建立/修正各驗證所有權。不存在的 DELETE route
應 405/404，不能把它當 DB DELETE 許可。缺 JWT／錯 issuer/audience/過期/錯簽章應 401。
結束後驗證 B 全部 rows 未被 A 改動；DB/API role 的廣域 true policy 不可拿來代替這組測試。

## 9. 回復與備份界線

本期沒有 DB，所以無可回復的 live state。3B 遇 collision/identity mismatch 只停止，不清除
既有 PGDATA、pid、socket、lock，不終止別的服務。建立失敗留下的自有檔案只做私有 quarantine
紀錄；刪除或重建另取明確授權，不能自動 retry initdb。

00 roles 以外層 transaction 執行；01 的 CREATE DATABASE 是 autocommit，失敗不保證前面 role
操作消失。10/21/30 各自 transaction，Alembic 全鏈一個外層 transaction；任一失敗 rollback
該步後停止，讀取 catalog 與 receipt 再決定。禁止自動 downgrade/stamp、DROP DATABASE、
DROP ROLE 或 rm -rf。0004 downgrade 遇 NULL 也有前置限制，不能當通用 rollback。

真正寫入後的恢復：只備份 identity 匹配的 dedicated instance；pg_dump -Fc 目標 DB、
schema/ACL/owner inventory、cluster/config identity 與版本/pin receipts 分開保存。
Roles/passwords 不依賴 pg_dump，roles 由這份非秘密 SQL 重建；不保存 dumpall 的 password
verifiers。Auth dump 含 password hashes/session tokens/JWK private keys，必須當秘密，0600、
0700、加密與存取受限；不送 Git、雲端、emergency tree 或一般測試 fixture。
Restore 要另審：驗證備份與 binary、建立新的獨立空 cluster/path/port，不覆寫現役/既有 cluster；
實際 recovery test 也需另授權。此計畫未宣稱 PITR、WAL archive 或已演練恢復。

## 10. 離線測試、限制與下一階段授權

Focused synthetic suite 見 evidence 的最終 count/exit；OS deny network 下執行，沒有 PostgreSQL
或外部服務。涵蓋錯 target/URL、role flags/membership、PUBLIC 權限、schema/table ownership、
missing revision、RLS policy/command/check omissions、auth columns/FK/index、額外 SQL、
錯 runtime grants、emergency references、synthetic secret exposure、redacted nonzero CLI、
缺 migration 授權時 SQL 前拒絕。沒有 application imports 或 integration assertions。

第一次失敗測試 log 保留：fixture 與 oracle 共用 list、auth 外鍵型別檢查不足；已修正為獨立
list 副本、明確 UUID FK 檢查，另加 oracle mutation 回歸測試。沒有把失敗 log 改成 PASS。
SQL/config byte pins 接受的只是已審確切 bytes，拒絕額外／改變 statements；不是通用 SQL parser。
本期沒有使用 PostgreSQL SQL parser 或 live server，語法/權限與 migration 相容性仍須 3B 驗證。

**最小安全的 2C-3B 授權建議**：只建立上述全新私有 cluster 與 credentials，固定 PostgreSQL
17.11、127.0.0.1:55433，核對新 system identifier，套用 exact 00/01/10 建立 DB/roles/schema
基礎與非秘密 receipts；允許必要的新 instance 啟動與僅針對該 instance 的 metadata/ACL checks。
不啟動 Web/API、不建帳號、不碰 emergency 或既有服務、不部署。

這個最小 slice **不包括 migrations 或 NOT APPROVED auth SQL**。要在同一 3B 完成 schemas，
需另明確核准：已審新 launcher/identity/catalog collector、原 bundle 0001→0004、新 env/config、
exact 21 auth SQL hash（承認 synthetic generator 限制）、30 grants/RLS、私有 backups 邊界。
依序 apply/check，runtime/E2E 留給 Phase 2C-4。不能從本期 PASS 或提供的 SQL 推論已取得授權。

官方核對依據：PostgreSQL 17 [RLS](https://www.postgresql.org/docs/17/ddl-rowsecurity.html)、
[GRANT](https://www.postgresql.org/docs/17/sql-grant.html)、
[default privileges](https://www.postgresql.org/docs/17/sql-alterdefaultprivileges.html)、
[HBA](https://www.postgresql.org/docs/17/auth-pg-hba-conf.html)、
[initdb](https://www.postgresql.org/docs/17/app-initdb.html)、
[inet text/host 表示法](https://www.postgresql.org/docs/17/functions-net.html)，以及
[17.11 grammar](https://raw.githubusercontent.com/postgres/postgres/REL_17_11/src/backend/parser/gram.y)
核對 membership 的多個 WITH options。Better Auth 的
[目前 CLI 說明](https://better-auth.com/docs/concepts/cli)僅作概念交叉檢查，版本行為以本機
精確 1.6.9 source/receipt 為準，不使用文件中的 latest 安裝範例。

## 11. 精確新增檔案與本機提交

全部 18 個新增檔案如下；沒有修改既有 tracked files。Reviewed inputs、tests 與文件
以本機 Conventional Commit 保存；精確 commit ID 由最終回覆提供，沒有 push／PR。

```text
config/database/demo-local/00-roles.sql
config/database/demo-local/01-database.sql
config/database/demo-local/10-schemas.sql
config/database/demo-local/20-better-auth.generated.NOT_APPROVED.sql
config/database/demo-local/21-better-auth-install.NOT_APPROVED.sql
config/database/demo-local/30-runtime-grants-rls.sql
config/database/demo-local/README.md
config/database/demo-local/better-auth-generation.evidence.json
config/database/demo-local/contract.json
config/database/demo-local/pg_hba.conf
config/database/demo-local/postgresql.conf
scripts/database_migration_review/alembic.ini
scripts/database_migration_review/env.py
scripts/demo_database_auth_generate.mjs
scripts/demo_database_review.py
scripts/tests/test_demo_database_review.py
docs/DATABASE_PROVISIONING_2C3A.md
docs/DATABASE_PROVISIONING_2C3A.evidence.json
```

Evidence JSON 對其他 17 個檔案保存 SHA-256，不對自身形成循環雜湊。
完整外部證據在 `/Users/yincheng/qa/personai-db-2c3a-20261105/`，包含最初失敗與修正後的
測試 logs、最後 47 tests 的 OS-denied receipt、生成器來源／工具環境 inventory、
原 v4/API/Web verifier receipts、binary/linkage 與輸入重驗結果。

觀察：none logged（本期發現由 focused tests 修正並保存，沒有新增技能層級的可重用缺口）。
