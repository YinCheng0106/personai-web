-- REVIEWED INPUT ONLY; UNAPPLIED. After both schema inventories pass.
BEGIN;
SET LOCAL ROLE personai_demo_local_owner;
REVOKE ALL ON ALL TABLES IN SCHEMA public, personai_auth FROM PUBLIC, personai_demo_local_web, personai_demo_local_api;
REVOKE ALL ON ALL SEQUENCES IN SCHEMA public, personai_auth FROM PUBLIC, personai_demo_local_web, personai_demo_local_api;
REVOKE ALL ON ALL FUNCTIONS IN SCHEMA public, personai_auth FROM PUBLIC, personai_demo_local_web, personai_demo_local_api;
GRANT SELECT, INSERT, UPDATE ON TABLE public.inbody_profiles TO personai_demo_local_api;
ALTER TABLE public.inbody_profiles ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.inbody_profiles FORCE ROW LEVEL SECURITY;
CREATE POLICY demo_api_select ON public.inbody_profiles FOR SELECT TO personai_demo_local_api USING (true);
CREATE POLICY demo_api_insert ON public.inbody_profiles FOR INSERT TO personai_demo_local_api WITH CHECK (true);
CREATE POLICY demo_api_update ON public.inbody_profiles FOR UPDATE TO personai_demo_local_api USING (true) WITH CHECK (true);
GRANT SELECT, INSERT ON TABLE public.workout_records TO personai_demo_local_api;
ALTER TABLE public.workout_records ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.workout_records FORCE ROW LEVEL SECURITY;
CREATE POLICY demo_api_select ON public.workout_records FOR SELECT TO personai_demo_local_api USING (true);
CREATE POLICY demo_api_insert ON public.workout_records FOR INSERT TO personai_demo_local_api WITH CHECK (true);
GRANT SELECT, INSERT, UPDATE, DELETE ON TABLE public.body_profiles TO personai_demo_local_api;
ALTER TABLE public.body_profiles ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.body_profiles FORCE ROW LEVEL SECURITY;
CREATE POLICY demo_api_select ON public.body_profiles FOR SELECT TO personai_demo_local_api USING (true);
CREATE POLICY demo_api_insert ON public.body_profiles FOR INSERT TO personai_demo_local_api WITH CHECK (true);
CREATE POLICY demo_api_update ON public.body_profiles FOR UPDATE TO personai_demo_local_api USING (true) WITH CHECK (true);
CREATE POLICY demo_api_delete ON public.body_profiles FOR DELETE TO personai_demo_local_api USING (true);
GRANT SELECT, INSERT, UPDATE ON TABLE public.body_measurements TO personai_demo_local_api;
ALTER TABLE public.body_measurements ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.body_measurements FORCE ROW LEVEL SECURITY;
CREATE POLICY demo_api_select ON public.body_measurements FOR SELECT TO personai_demo_local_api USING (true);
CREATE POLICY demo_api_insert ON public.body_measurements FOR INSERT TO personai_demo_local_api WITH CHECK (true);
CREATE POLICY demo_api_update ON public.body_measurements FOR UPDATE TO personai_demo_local_api USING (true) WITH CHECK (true);
GRANT SELECT, INSERT, UPDATE, DELETE ON TABLE personai_auth."user" TO personai_demo_local_web;
GRANT SELECT, INSERT, UPDATE, DELETE ON TABLE personai_auth."session" TO personai_demo_local_web;
GRANT SELECT, INSERT, UPDATE, DELETE ON TABLE personai_auth."account" TO personai_demo_local_web;
GRANT SELECT, INSERT, UPDATE, DELETE ON TABLE personai_auth."verification" TO personai_demo_local_web;
GRANT SELECT, INSERT ON TABLE personai_auth."jwks" TO personai_demo_local_web;
-- No sequences: both reviewed schemas use UUID/string IDs, never SERIAL.
-- No runtime access to public.alembic_version. No future-object runtime defaults.
COMMIT;
