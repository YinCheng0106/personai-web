# Demo-local provisioning SQL — review inputs, UNAPPLIED

See `docs/DATABASE_PROVISIONING_2C3A.md` for the reviewed contract, dependencies,
identity gates and the separate authorization required before any execution.
No file in this directory authorizes a database operation.

| Order | File | Connection / transaction | Review status |
| --- | --- | --- | --- |
| 1 | `00-roles.sql` | New cluster bootstrap / one transaction | Reviewed static input; unapplied |
| 2 | `01-database.sql` | Same bootstrap on postgres / autocommit | Reviewed static input; unapplied |
| 3 | `10-schemas.sql` | Bootstrap on personai_demo_release / included transaction | Reviewed static input; unapplied |
| 4a | Static API bundle 0001→0004 | Migrator, SET LOCAL ROLE owner / one external transaction | Separately reviewed Alembic candidate; unexecuted |
| 4b | `20-better-auth.generated.NOT_APPROVED.sql` | Raw exact generator output, unqualified names | NOT APPROVED for application; preserved generator evidence |
| 4b executable candidate | `21-better-auth-install.NOT_APPROVED.sql` | Migrator / included owner + search_path transaction wrapping exact 20 bytes | NOT APPROVED for application |
| 5 | `30-runtime-grants-rls.sql` | Migrator / included owner transaction, after both schema inventories verified | Reviewed static input; unapplied |

Never apply both 20 and 21. Never apply 20 outside its explicit schema envelope.
Never concatenate all SQL into one transaction: CREATE DATABASE requires
its own autocommit connection. Do not automatically resume a partial attempt.
The role SQL creates runtime/migration LOGIN roles with PASSWORD NULL, so SCRAM
cannot authenticate them until separately authorized fresh credentials are set.
`contract.json` is the REQUIRED final catalog model, not a live database receipt.
The review gate pins SQL/config bytes independently in `scripts/demo_database_review.py`.
`postgresql.conf` and `pg_hba.conf` are candidate files for the new cluster only.
