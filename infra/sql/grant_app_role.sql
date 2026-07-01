-- Grants the app runtime managed identity (id-konnexa-<env>) only the DML
-- privileges it needs. Run once per environment BEFORE changing the Postgres
-- Entra Admin, connected as konnexaadmin (password auth from Key Vault).
--
-- Usage:
--   PGPASS=$(az keyvault secret show --vault-name kv-konnexa-<env> \
--             --name postgres-admin-password --query value -o tsv)
--   PGPASSWORD="$PGPASS" psql \
--     "host=<pgHost> dbname=konnexa user=konnexaadmin sslmode=require" \
--     -v app_identity="id-konnexa-<env>" \
--     -f infra/sql/grant_app_role.sql
--
-- Note: pgaadauth_create_principal() (Azure preview feature) is NOT available
-- on PG 16.x Azure Flexible Server. The app identity role is already created
-- by Azure when it is set as the Entra Admin. Changing the admin (az CLI) will
-- demote the old admin role from azure_pg_admin to a regular login role — the
-- explicit DML grants below are what the API uses after demotion.

GRANT CONNECT ON DATABASE konnexa TO :"app_identity";
GRANT USAGE ON SCHEMA public TO :"app_identity";
GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA public TO :"app_identity";
GRANT EXECUTE ON ALL FUNCTIONS IN SCHEMA public TO :"app_identity";

-- Migrations run as the admin role and create new tables; this makes sure the
-- app role automatically gets DML rights on anything created after this point
-- without re-running the grant.
ALTER DEFAULT PRIVILEGES IN SCHEMA public
  GRANT SELECT, INSERT, UPDATE, DELETE ON TABLES TO :"app_identity";
ALTER DEFAULT PRIVILEGES IN SCHEMA public
  GRANT EXECUTE ON FUNCTIONS TO :"app_identity";

-- Explicitly NOT granted: CREATE on schema, CREATEDB, CREATEROLE, or any DDL.
-- The app identity should never be able to alter the schema.

-- Post-admin-change verification:
--   SELECT rolname, rolcreaterole, rolcreatedb, rolcanlogin FROM pg_roles
--   WHERE rolname = '<app_identity>';
-- Expect: rolcreaterole=f, rolcreatedb=f, azure_pg_admin NOT in member_of.
