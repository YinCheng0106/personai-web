-- Bootstrap only, autocommit; CREATE DATABASE cannot run in a transaction.
-- A collision is an error. No IF NOT EXISTS, reuse, DROP or overwrite.
CREATE DATABASE personai_demo_release OWNER personai_demo_local_owner TEMPLATE template0 ENCODING 'UTF8' LC_COLLATE 'C' LC_CTYPE 'C';
REVOKE ALL ON DATABASE personai_demo_release FROM PUBLIC;
GRANT CONNECT ON DATABASE personai_demo_release TO personai_demo_local_owner, personai_demo_local_migrator, personai_demo_local_web, personai_demo_local_api;
REVOKE ALL ON DATABASE postgres FROM PUBLIC;
REVOKE ALL ON DATABASE template1 FROM PUBLIC;
ALTER ROLE personai_demo_local_web IN DATABASE personai_demo_release SET search_path = personai_auth, pg_catalog;
ALTER ROLE personai_demo_local_api IN DATABASE personai_demo_release SET search_path = public, pg_catalog;
ALTER ROLE personai_demo_local_migrator IN DATABASE personai_demo_release SET search_path = public, pg_catalog;
