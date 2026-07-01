-- Registers the app runtime managed identity as a regular, non-admin Entra
-- principal and grants it only the DML privileges it needs. Run once per
-- environment, connected as the Postgres Entra Admin (the pgadmin identity,
-- NOT the app identity — see infra/modules/postgres.bicep for bootstrap steps).
--
-- Usage:
--   psql "host=<pgHost> dbname=konnexa user=<pgAdminName> sslmode=require" \
--     -v app_identity_name=id-konnexa-<env> \
--     -f infra/sql/grant_app_role.sql
--
-- pgaadauth_create_principal(name, is_admin, is_mfa) registers the Entra
-- principal as a PG role with LOGIN but no inherited privileges — it starts
-- with zero rights until explicitly granted below.
SELECT * FROM pgaadauth_create_principal(:'app_identity_name', false, false);

GRANT CONNECT ON DATABASE konnexa TO :"app_identity_name";
GRANT USAGE ON SCHEMA public TO :"app_identity_name";
GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA public TO :"app_identity_name";
GRANT EXECUTE ON ALL FUNCTIONS IN SCHEMA public TO :"app_identity_name";

-- Migrations run as the admin role and create new tables; this makes sure the
-- app role automatically gets DML rights on anything created after this point
-- without re-running the grant.
ALTER DEFAULT PRIVILEGES IN SCHEMA public
  GRANT SELECT, INSERT, UPDATE, DELETE ON TABLES TO :"app_identity_name";
ALTER DEFAULT PRIVILEGES IN SCHEMA public
  GRANT EXECUTE ON FUNCTIONS TO :"app_identity_name";

-- Explicitly NOT granted: CREATE on schema, CREATEDB, CREATEROLE, or any DDL —
-- the app identity should never be able to alter the schema. Only the pgadmin
-- (Entra Admin) identity runs alembic migrations.
