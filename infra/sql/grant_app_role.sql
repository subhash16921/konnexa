-- Grants the app runtime managed identity (id-konnexa-<env>) only the DML
-- privileges it needs, then downgrades it from Entra Admin to a regular
-- non-admin Entra principal so the API never holds admin-equivalent DB rights.
--
-- Prerequisites:
--   1. The pgadmin identity (id-konnexa-pgadmin-<env>) must be registered as
--      the Postgres Entra Admin (az postgres flexible-server microsoft-entra-admin
--      create ...) — see infra/modules/postgres.bicep for the full command.
--   2. Both identities must exist in Azure (Bicep deploy complete).
--
-- This script runs in two databases:
--   A. In 'konnexa'  (as konnexaadmin): grant DML to the app identity role.
--   B. In 'postgres' (as konnexaadmin): call pgaadauth_update_principal_with_oid
--      to downgrade the app identity from admin to non-admin.
--      NOTE: pgaadauth_* functions live in pg_catalog of the 'postgres' database
--      and require the caller to be mapped to an Entra principal — konnexaadmin
--      (password auth) CANNOT call them. Connect as the pgadmin identity instead:
--
--        TOKEN=$(az account get-access-token --resource https://ossrdbms-aad.database.windows.net \
--                  --query accessToken -o tsv)
--        PGPASSWORD="$TOKEN" psql \
--          "host=<pgHost> dbname=postgres user=id-konnexa-pgadmin-<env> sslmode=require" \
--          -c "SELECT pgaadauth_update_principal_with_oid('id-konnexa-<env>','<appOid>','service',false,false);"
--      (Run this from inside a Container App or VM that has the pgadmin identity attached.)
--
-- Step A — DML grants (run as konnexaadmin, connects to 'konnexa'):
--
--   PGPASS=$(az keyvault secret show --vault-name kv-konnexa-<env> \
--             --name postgres-admin-password --query value -o tsv)
--   PGPASSWORD="$PGPASS" psql \
--     "host=<pgHost> dbname=konnexa user=konnexaadmin sslmode=require" \
--     -v app_identity="id-konnexa-<env>" \
--     -f infra/sql/grant_app_role.sql

GRANT CONNECT ON DATABASE konnexa TO :"app_identity";
GRANT USAGE ON SCHEMA public TO :"app_identity";
GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA public TO :"app_identity";
GRANT EXECUTE ON ALL FUNCTIONS IN SCHEMA public TO :"app_identity";

ALTER DEFAULT PRIVILEGES IN SCHEMA public
  GRANT SELECT, INSERT, UPDATE, DELETE ON TABLES TO :"app_identity";
ALTER DEFAULT PRIVILEGES IN SCHEMA public
  GRANT EXECUTE ON FUNCTIONS TO :"app_identity";

-- Explicitly NOT granted: CREATE on schema, CREATEDB, CREATEROLE, or any DDL.

-- Post-bootstrap verification (as konnexaadmin in 'postgres' db):
--   SELECT rolname, rolcreaterole, rolcreatedb, rolcanlogin,
--          string_agg(m.rolname, ', ') as member_of
--   FROM pg_roles r
--   LEFT JOIN pg_auth_members am ON r.oid = am.member
--   LEFT JOIN pg_roles m ON am.roleid = m.oid
--   WHERE r.rolname IN ('id-konnexa-<env>', 'id-konnexa-pgadmin-<env>')
--   GROUP BY r.rolname, r.rolcreaterole, r.rolcreatedb, r.rolcanlogin;
--
-- Expected after full bootstrap:
--   id-konnexa-<env>:        rolcreaterole=f, rolcreatedb=f, NOT in azure_pg_admin
--   id-konnexa-pgadmin-<env>: rolcreaterole=t, rolcreatedb=t, IN azure_pg_admin
