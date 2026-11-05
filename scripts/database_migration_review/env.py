"""Reviewed candidate, UNEXECUTED. No application imports or connection creation.

Phase 2C-3B must separately authorize a launcher, verify binary/cluster identity,
revalidate all static input hashes, and provide an already verified Connection.
Do not invoke upgrade/downgrade/stamp during Phase 2C-3A.
"""
from alembic import context
from sqlalchemy import text


def run_reviewed_migrations():
    config = context.config
    if config.attributes.get("phase2c3b_authorized") is not True:
        raise RuntimeError("E_MIGRATION_NOT_AUTHORIZED")
    if context.is_offline_mode():
        raise RuntimeError("E_OFFLINE_EXECUTION_NOT_APPROVED")
    if config.attributes.get("operation") != "upgrade-to-0004":
        raise RuntimeError("E_MIGRATION_OPERATION")
    if context.get_revision_argument() != "0004":
        raise RuntimeError("E_MIGRATION_REVISION")
    connection = config.attributes.get("reviewed_connection")
    identity = config.attributes.get("verified_cluster_identity")
    if connection is None or not identity or identity.get("system_identifier") is None:
        raise RuntimeError("E_MIGRATION_IDENTITY")
    if connection.dialect.name != "postgresql":
        raise RuntimeError("E_MIGRATION_DIALECT")
    if not connection.in_transaction():
        raise RuntimeError("E_MIGRATION_TRANSACTION")
    # Caller begins the transaction, SET LOCAL ROLE owner and search_path first.
    # Result values are checked, never logged (connection URL can contain secrets).
    actual = connection.execute(text("""
        SELECT current_database() AS db, session_user AS login,
               current_user AS effective, host(inet_server_addr()) AS host,
               inet_server_port() AS port,
               current_setting('server_version_num') AS version,
               current_setting('search_path') AS path
    """)).mappings().one()
    expected = {
        "db": "personai_demo_release", "login": "personai_demo_local_migrator",
        "effective": "personai_demo_local_owner", "host": "127.0.0.1",
        "port": 55433, "version": "170011", "path": "public, pg_catalog",
    }
    if dict(actual) != expected:
        raise RuntimeError("E_MIGRATION_TARGET")
    context.configure(connection=connection, target_metadata=None,
                      version_table_schema="public", transactional_ddl=True)
    with context.begin_transaction():
        context.run_migrations()


run_reviewed_migrations()
