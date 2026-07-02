param location string
param serverName string
param keyVaultName string
param logAnalyticsWorkspaceId string
param databaseName string = 'konnexa'

@description('PostgreSQL administrator login name')
param adminLogin string

@secure()
@description('PostgreSQL administrator password')
param adminPassword string

@description('Compute tier: Burstable, GeneralPurpose, or MemoryOptimized')
param tier string = 'Burstable'

@description('Compute SKU — B1ms is the smallest burstable option')
param skuName string = 'Standard_B1ms'

@description('Environment suffix (dev|svt|prd). PRD gets geo-redundant backups + 30d retention.')
param environmentSuffix string = 'dev'

var backupRetentionDays = environmentSuffix == 'prd' ? 30 : (environmentSuffix == 'svt' ? 14 : 7)
var geoRedundantBackup = environmentSuffix == 'prd' ? 'Enabled' : 'Disabled'

resource server 'Microsoft.DBforPostgreSQL/flexibleServers@2023-12-01-preview' = {
  name: serverName
  location: location
  sku: { name: skuName, tier: tier }
  properties: {
    administratorLogin: adminLogin
    administratorLoginPassword: adminPassword
    version: '16'
    storage: { storageSizeGB: 32, autoGrow: 'Enabled' }
    backup: { backupRetentionDays: backupRetentionDays, geoRedundantBackup: geoRedundantBackup }
    highAvailability: { mode: 'Disabled' }
    authConfig: {
      // Passwordless: enable Microsoft Entra auth. Password auth stays enabled as
      // a transition fallback (the database-url secret still works).
      activeDirectoryAuth: 'Enabled'
      passwordAuth: 'Enabled'
      tenantId: tenant().tenantId
    }
  }
}

// NOTE: the Entra admin is bootstrapped OUT-OF-BAND via CLI, not here. Declaring
// the administrators child resource in the same template that PUTs the server
// fails every deploy with "AadAuthOperationCannotBePerformedWhenServerIsNotAccessible"
// — the server is briefly inaccessible while ARM re-applies authConfig, exactly
// when the admin PUT runs. Bootstrap once per environment (idempotent), then it
// persists:
//   az postgres flexible-server microsoft-entra-admin create \
//     -s <serverName> -g <rg> --type ServicePrincipal \
//     --object-id <pgAdminMiPrincipalId> --display-name <pgAdminMiName>
//
// Register the PGADMIN identity (id-konnexa-pgadmin-<env>) as the Entra Admin —
// NOT the app runtime identity. The app identity is then registered as a regular,
// non-admin Entra role with least-privilege grants (see infra/sql/grant_app_role.sql)
// so the running API never holds admin-equivalent DB rights.

// Azure PostgreSQL blocks CREATE EXTENSION unless the extension is allow-listed
// at the server level. The initial migration creates "pgcrypto", so it must be
// listed here (uppercase, comma-separated for multiple). azure.extensions is a
// dynamic parameter — no server restart required.
resource extensionsAllowList 'Microsoft.DBforPostgreSQL/flexibleServers/configurations@2023-12-01-preview' = {
  parent: server
  name: 'azure.extensions'
  properties: {
    value: 'PGCRYPTO'
    source: 'user-override'
  }
}

resource database 'Microsoft.DBforPostgreSQL/flexibleServers/databases@2023-12-01-preview' = {
  parent: server
  name: databaseName
  properties: {
    charset: 'UTF8'
    collation: 'en_US.utf8'
  }
}

// Allow all Azure-internal traffic (0.0.0.0 / 0.0.0.0 is the Azure services sentinel)
resource allowAzureServices 'Microsoft.DBforPostgreSQL/flexibleServers/firewallRules@2023-12-01-preview' = {
  parent: server
  name: 'allow-azure-services'
  properties: {
    startIpAddress: '0.0.0.0'
    endIpAddress: '0.0.0.0'
  }
}

// Store the full psycopg connection string in Key Vault
resource kv 'Microsoft.KeyVault/vaults@2023-07-01' existing = {
  name: keyVaultName
}

resource dbUrlSecret 'Microsoft.KeyVault/vaults/secrets@2023-07-01' = {
  parent: kv
  name: 'database-url'
  properties: {
    value: 'postgresql+psycopg://${adminLogin}:${adminPassword}@${server.properties.fullyQualifiedDomainName}:5432/${databaseName}?sslmode=require'
  }
}

resource pgDiagnostics 'Microsoft.Insights/diagnosticSettings@2021-05-01-preview' = {
  scope: server
  name: 'pg-diagnostics'
  properties: {
    workspaceId: logAnalyticsWorkspaceId
    logs: [
      { category: 'PostgreSQLLogs', enabled: true, retentionPolicy: { enabled: false, days: 0 } }
      { category: 'PostgreSQLFlexSessions', enabled: true, retentionPolicy: { enabled: false, days: 0 } }
    ]
    metrics: [
      { category: 'AllMetrics', enabled: true, retentionPolicy: { enabled: false, days: 0 } }
    ]
  }
}

output serverFqdn string = server.properties.fullyQualifiedDomainName
output databaseName string = databaseName
output dbUrlSecretName string = dbUrlSecret.name
