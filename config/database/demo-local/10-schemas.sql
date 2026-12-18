-- Bootstrap connection to personai_demo_release. One transaction.
BEGIN;
ALTER SCHEMA public OWNER TO personai_demo_local_owner;
REVOKE ALL ON SCHEMA public FROM PUBLIC;
CREATE SCHEMA personai_auth AUTHORIZATION personai_demo_local_owner;
REVOKE ALL ON SCHEMA personai_auth FROM PUBLIC;
GRANT USAGE ON SCHEMA public TO personai_demo_local_api;
GRANT USAGE ON SCHEMA personai_auth TO personai_demo_local_web;
SET LOCAL ROLE personai_demo_local_owner;
-- Fail closed for future objects: new objects get NO runtime grants automatically.
ALTER DEFAULT PRIVILEGES FOR ROLE personai_demo_local_owner REVOKE ALL ON TABLES FROM PUBLIC;
ALTER DEFAULT PRIVILEGES FOR ROLE personai_demo_local_owner REVOKE ALL ON SEQUENCES FROM PUBLIC;
ALTER DEFAULT PRIVILEGES FOR ROLE personai_demo_local_owner REVOKE EXECUTE ON FUNCTIONS FROM PUBLIC;
ALTER DEFAULT PRIVILEGES FOR ROLE personai_demo_local_owner REVOKE USAGE ON TYPES FROM PUBLIC;
ALTER DEFAULT PRIVILEGES FOR ROLE personai_demo_local_owner REVOKE ALL ON SCHEMAS FROM PUBLIC;
COMMIT;
