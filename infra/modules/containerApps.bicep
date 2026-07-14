param location string
param caeName string
param apiAppName string
param webAppName string
param migrateJobName string

@description('Full image reference, e.g. kxacr123.azurecr.io/konnexa-api:latest')
param apiImage string

@description('Full image reference, e.g. kxacr123.azurecr.io/konnexa-web:latest')
param webImage string

@description('API runtime identity — used by the API container app and migrate job for ACR pull and KV secrets.')
param identityId string
param identityClientId string

@description('Web runtime identity — used only by the web container app for ACR pull. Web has no KV access (no secrets at runtime).')
param webIdentityId string
param webIdentityClientId string

@description('Identity used only by the migration job — registered as the Postgres Entra Admin so it can run DDL. Kept separate from the app runtime identity (least-privilege).')
param pgAdminIdentityId string
param pgAdminIdentityClientId string
param pgAdminName string

param acrLoginServer string

// Log Analytics — required by the managed environment
param logAnalyticsCustomerId string

@secure()
param logAnalyticsSharedKey string

// App Insights
@secure()
param appInsightsConnectionString string

// Key Vault — used to resolve secret refs at runtime
param keyVaultUri string

// Secret names stored in Key Vault (just the name portion, not the full URI)
param dbUrlSecretName string
param pgHost string
param pgUser string
param pgDatabase string
param redisUrlSecretName string
param redisHost string
param redisPort int
param redisObjectId string
param sbNamespaceFqdn string
param workflowQueueName string

@description('Environment suffix (dev|svt|prd). Used for per-env scaling policy: PRD runs min 2 replicas for HA.')
param environmentSuffix string = 'dev'

@description('Custom domain for the web app, e.g. app.getkonnexa.com. Leave empty to skip custom domain binding.')
param webCustomDomain string = ''

@description('Custom domain for the API app, e.g. api.getkonnexa.com. Leave empty to skip custom domain binding.')
param apiCustomDomain string = ''

var minReplicas = environmentSuffix == 'prd' ? 2 : 1

// ── Managed Environment ──────────────────────────────────────────────────────

resource cae 'Microsoft.App/managedEnvironments@2024-03-01' = {
  name: caeName
  location: location
  properties: {
    appLogsConfiguration: {
      destination: 'log-analytics'
      logAnalyticsConfiguration: {
        customerId: logAnalyticsCustomerId
        sharedKey: logAnalyticsSharedKey
      }
    }
  }
}

// NOTE: Managed certificates are provisioned OUT-OF-BAND via CLI in _deploy-infra.yml
// after Bicep runs (using `az containerapp hostname bind --validation-method CNAME`).
// Azure requires the hostname to already be bound to a Container App before a managed
// cert can be created, which creates a circular dependency when done inside a single
// Bicep deployment. The Container Apps below bind the hostname with bindingType:'Disabled';
// the post-deploy CLI step creates the cert and upgrades the binding to SniEnabled.

// ── API Container App ────────────────────────────────────────────────────────
// Secrets are resolved from Key Vault at runtime using the managed identity.
// We use versionless URIs so the app always picks up the current secret value.

resource apiApp 'Microsoft.App/containerApps@2024-03-01' = {
  name: apiAppName
  location: location
  identity: {
    type: 'UserAssigned'
    userAssignedIdentities: { '${identityId}': {} }
  }
  properties: {
    managedEnvironmentId: cae.id
    configuration: {
      // Multiple mode: new revisions get 0% traffic until CD explicitly shifts it.
      // This enables blue/green: deploy → health-check → shift → deactivate old.
      activeRevisionsMode: 'Multiple'
      ingress: {
        external: true
        targetPort: 8000
        transport: 'auto'
        allowInsecure: false
        customDomains: !empty(apiCustomDomain) ? [
          {
            name: apiCustomDomain
            bindingType: 'Disabled'
          }
        ] : []
      }
      registries: [
        {
          server: acrLoginServer
          identity: identityId
        }
      ]
      secrets: [
        {
          name: 'database-url'
          keyVaultUrl: '${keyVaultUri}secrets/${dbUrlSecretName}'
          identity: identityId
        }
        {
          name: 'redis-url'
          keyVaultUrl: '${keyVaultUri}secrets/${redisUrlSecretName}'
          identity: identityId
        }
        {
          // App Insights connection string is not sensitive enough to require Key Vault
          name: 'appinsights-connection-string'
          value: appInsightsConnectionString
        }
        // Twilio (master account + browser Voice SDK). Secret names are created
        // out-of-band in Key Vault per environment (one Twilio Project per env).
        {
          name: 'twilio-account-sid'
          keyVaultUrl: '${keyVaultUri}secrets/twilio-account-sid'
          identity: identityId
        }
        {
          name: 'twilio-auth-token'
          keyVaultUrl: '${keyVaultUri}secrets/twilio-auth-token'
          identity: identityId
        }
        {
          name: 'twilio-api-key-sid'
          keyVaultUrl: '${keyVaultUri}secrets/twilio-api-key-sid'
          identity: identityId
        }
        {
          name: 'twilio-api-key-secret'
          keyVaultUrl: '${keyVaultUri}secrets/twilio-api-key-secret'
          identity: identityId
        }
        {
          name: 'twilio-twiml-app-sid'
          keyVaultUrl: '${keyVaultUri}secrets/twilio-twiml-app-sid'
          identity: identityId
        }
        {
          name: 'twilio-from-number'
          keyVaultUrl: '${keyVaultUri}secrets/twilio-from-number'
          identity: identityId
        }
        {
          name: 'jwt-secret-key'
          keyVaultUrl: '${keyVaultUri}secrets/jwt-secret-key'
          identity: identityId
        }
        {
          name: 'internal-admin-key'
          keyVaultUrl: '${keyVaultUri}secrets/internal-admin-key'
          identity: identityId
        }
        {
          name: 'smtp-password'
          keyVaultUrl: '${keyVaultUri}secrets/zoho-smtp-password'
          identity: identityId
        }
        // AI call-notes providers (Epic 2). Like the Twilio secrets, the Key
        // Vault entries are created out-of-band per environment and MUST exist
        // before this template deploys — KV-referenced secrets resolve at
        // revision creation and a missing secret fails provisioning.
        {
          name: 'sarvam-api-key'
          keyVaultUrl: '${keyVaultUri}secrets/sarvam-api-key'
          identity: identityId
        }
        {
          name: 'deepgram-api-key'
          keyVaultUrl: '${keyVaultUri}secrets/deepgram-api-key'
          identity: identityId
        }
        {
          name: 'anthropic-api-key'
          keyVaultUrl: '${keyVaultUri}secrets/anthropic-api-key'
          identity: identityId
        }
      ]
    }
    template: {
      containers: [
        {
          name: 'api'
          image: apiImage
          resources: { cpu: json('0.5'), memory: '1Gi' }
          env: [
            { name: 'DATABASE_URL', secretRef: 'database-url' }
            // Passwordless Postgres (Entra/MI): host + identity username + db.
            // App prefers this token auth over DATABASE_URL when AZURE_POSTGRES_HOST is set.
            { name: 'AZURE_POSTGRES_HOST', value: pgHost }
            { name: 'AZURE_POSTGRES_USER', value: pgUser }
            { name: 'AZURE_POSTGRES_DB', value: pgDatabase }
            { name: 'REDIS_URL', secretRef: 'redis-url' }
            // Passwordless Redis (Entra/MI): host + object id of the user-assigned
            // identity (used as the Entra username). App prefers this over REDIS_URL.
            { name: 'AZURE_REDIS_HOST', value: redisHost }
            { name: 'AZURE_REDIS_PORT', value: string(redisPort) }
            { name: 'AZURE_REDIS_OBJECT_ID', value: redisObjectId }
            { name: 'AZURE_SERVICE_BUS_NAMESPACE', value: sbNamespaceFqdn }
            { name: 'AZURE_SERVICE_BUS_WORKFLOW_QUEUE', value: workflowQueueName }
            { name: 'APPLICATIONINSIGHTS_CONNECTION_STRING', secretRef: 'appinsights-connection-string' }
            // cloud_RoleName in App Insights — without it the API reports as
            // "unknown_service" and can't be told apart from other emitters.
            { name: 'OTEL_SERVICE_NAME', value: 'konnexa-api' }
            { name: 'ENVIRONMENT', value: 'production' }
            // Marketing-site origins appended so the public pricing-page pilot
            // form can POST to /v1/leads/inbound from the browser (Story 5.1);
            // the endpoint itself stays bearer-token gated.
            { name: 'API_CORS_ORIGINS', value: !empty(webCustomDomain) ? 'https://${webCustomDomain},https://getkonnexa.com,https://www.getkonnexa.com' : 'https://${webAppName}.${cae.properties.defaultDomain}' }
            { name: 'TWILIO_ACCOUNT_SID', secretRef: 'twilio-account-sid' }
            { name: 'TWILIO_AUTH_TOKEN', secretRef: 'twilio-auth-token' }
            { name: 'TWILIO_API_KEY_SID', secretRef: 'twilio-api-key-sid' }
            { name: 'TWILIO_API_KEY_SECRET', secretRef: 'twilio-api-key-secret' }
            { name: 'TWILIO_TWIML_APP_SID', secretRef: 'twilio-twiml-app-sid' }
            { name: 'TWILIO_FROM_NUMBER', secretRef: 'twilio-from-number' }
            // azure-identity (DefaultAzureCredential) needs the user-assigned
            // identity's client id to authenticate KV writes (subaccount tokens).
            { name: 'AZURE_CLIENT_ID', value: identityClientId }
            { name: 'AZURE_KEY_VAULT_URL', value: keyVaultUri }
            // Public base URL used to build Twilio webhook URLs for inbound
            // routing (number assignment points numbers' SMS/Voice webhooks here).
            { name: 'API_BASE_URL', value: !empty(apiCustomDomain) ? 'https://${apiCustomDomain}' : 'https://${apiAppName}.${cae.properties.defaultDomain}' }
            // Validate Twilio webhook signatures using the HMAC-SHA1 scheme.
            // The URL for validation is reconstructed from API_BASE_URL (not request.url)
            // to account for TLS termination at the Container Apps ingress.
            { name: 'TWILIO_VALIDATE_WEBHOOKS', value: 'true' }
            { name: 'JWT_SECRET_KEY', secretRef: 'jwt-secret-key' }
            { name: 'INTERNAL_ADMIN_KEY', secretRef: 'internal-admin-key' }
            { name: 'SMTP_PASSWORD', secretRef: 'smtp-password' }
            // AI call-notes (Epic 2): STT (sarvam/deepgram per STT_PROVIDER,
            // default sarvam) + Anthropic for note generation.
            { name: 'SARVAM_API_KEY', secretRef: 'sarvam-api-key' }
            { name: 'DEEPGRAM_API_KEY', secretRef: 'deepgram-api-key' }
            { name: 'ANTHROPIC_API_KEY', secretRef: 'anthropic-api-key' }
            // Customer web app base URL — used to build links in emails (owner invites).
            { name: 'WEB_BASE_URL', value: !empty(webCustomDomain) ? 'https://${webCustomDomain}' : 'https://${webAppName}.${cae.properties.defaultDomain}' }
            // Platform-admin console base — staff notification emails (org approvals,
            // staff resets) must link to THIS env's console, not a hardcoded prod URL.
            { name: 'PLATFORM_ADMIN_URL', value: '${!empty(webCustomDomain) ? 'https://${webCustomDomain}' : 'https://${webAppName}.${cae.properties.defaultDomain}'}/platform-admin' }
          ]
          probes: [
            {
              type: 'Liveness'
              httpGet: { path: '/healthz', port: 8000 }
              initialDelaySeconds: 10
              periodSeconds: 30
            }
            {
              type: 'Readiness'
              httpGet: { path: '/healthz', port: 8000 }
              initialDelaySeconds: 5
              periodSeconds: 10
            }
          ]
        }
      ]
      scale: {
        minReplicas: minReplicas
        maxReplicas: 3
        rules: [
          {
            name: 'http-concurrency'
            http: { metadata: { concurrentRequests: '50' } }
          }
        ]
      }
    }
  }
}

// ── Web Container App ────────────────────────────────────────────────────────

resource webApp 'Microsoft.App/containerApps@2024-03-01' = {
  name: webAppName
  location: location
  identity: {
    type: 'UserAssigned'
    userAssignedIdentities: { '${webIdentityId}': {} }
  }
  properties: {
    managedEnvironmentId: cae.id
    configuration: {
      activeRevisionsMode: 'Single'
      ingress: {
        external: true
        targetPort: 3000
        transport: 'auto'
        allowInsecure: false
        customDomains: !empty(webCustomDomain) ? [
          {
            name: webCustomDomain
            bindingType: 'Disabled'
          }
        ] : []
      }
      registries: [
        {
          server: acrLoginServer
          identity: webIdentityId
        }
      ]
      secrets: [
        {
          name: 'appinsights-connection-string'
          value: appInsightsConnectionString
        }
      ]
    }
    template: {
      containers: [
        {
          name: 'web'
          image: webImage
          resources: { cpu: json('0.5'), memory: '1Gi' }
          env: [
            // NEXT_PUBLIC_* vars must also be baked in at image build time.
            // This env var covers SSR/middleware paths and documents the intended API URL.
            { name: 'NEXT_PUBLIC_API_URL', value: !empty(apiCustomDomain) ? 'https://${apiCustomDomain}' : 'https://${apiApp.properties.configuration.ingress.fqdn}' }
            // Server-side equivalent used by Next.js API route handlers (e.g. platform-admin
            // login proxy). Must be set explicitly — route handlers read API_BASE_URL, not
            // NEXT_PUBLIC_API_URL, and default to localhost:8000 when it is absent.
            { name: 'API_BASE_URL', value: !empty(apiCustomDomain) ? 'https://${apiCustomDomain}' : 'https://${apiApp.properties.configuration.ingress.fqdn}' }
            // App Insights — read at runtime by the server layout component and injected
            // into the client Analytics component (not NEXT_PUBLIC_ so it stays server-side).
            { name: 'APPINSIGHTS_CONNECTION_STRING', secretRef: 'appinsights-connection-string' }
            { name: 'AZURE_CLIENT_ID', value: webIdentityClientId }
          ]
          probes: [
            {
              type: 'Liveness'
              httpGet: { path: '/api/health', port: 3000 }
              initialDelaySeconds: 15
              periodSeconds: 30
            }
            {
              type: 'Readiness'
              httpGet: { path: '/api/health', port: 3000 }
              initialDelaySeconds: 10
              periodSeconds: 10
            }
          ]
        }
      ]
      scale: {
        minReplicas: minReplicas
        maxReplicas: 3
        rules: [
          {
            name: 'http-concurrency'
            http: { metadata: { concurrentRequests: '50' } }
          }
        ]
      }
    }
  }
}

// ── Migration Job ────────────────────────────────────────────────────────────
// Runs `alembic upgrade head` once per trigger, using the API image. Decoupled
// from the app replicas so migrations never race across replicas. Manual trigger
// — CD points it at the freshly built image and starts it before deploying api.

resource migrateJob 'Microsoft.App/jobs@2024-03-01' = {
  name: migrateJobName
  location: location
  identity: {
    type: 'UserAssigned'
    // identityId: ACR pull + Key Vault secret access. pgAdminIdentityId: Postgres
    // Entra Admin, the only identity allowed to run DDL (alembic upgrade).
    userAssignedIdentities: { '${identityId}': {}, '${pgAdminIdentityId}': {} }
  }
  properties: {
    environmentId: cae.id
    configuration: {
      triggerType: 'Manual'
      replicaTimeout: 600
      replicaRetryLimit: 1
      manualTriggerConfig: {
        parallelism: 1
        replicaCompletionCount: 1
      }
      registries: [
        {
          server: acrLoginServer
          identity: identityId
        }
      ]
      secrets: [
        {
          name: 'database-url'
          keyVaultUrl: '${keyVaultUri}secrets/${dbUrlSecretName}'
          identity: identityId
        }
      ]
    }
    template: {
      containers: [
        {
          name: 'migrate'
          image: apiImage
          command: ['alembic']
          args: ['upgrade', 'head']
          resources: { cpu: json('0.5'), memory: '1Gi' }
          env: [
            { name: 'DATABASE_URL', secretRef: 'database-url' }
            // Same passwordless Postgres path as the API (alembic builds the engine
            // via the shared make_engine helper). AZURE_CLIENT_ID selects the UAMI —
            // the migrate job authenticates as the Postgres Entra Admin (DDL rights),
            // not the least-privilege app identity the API/web containers use.
            { name: 'AZURE_POSTGRES_HOST', value: pgHost }
            { name: 'AZURE_POSTGRES_USER', value: pgAdminName }
            { name: 'AZURE_POSTGRES_DB', value: pgDatabase }
            { name: 'AZURE_CLIENT_ID', value: pgAdminIdentityClientId }
            // Passed so the provision_app_db_role migration can register the API
            // runtime identity (id-konnexa-<env>) as a non-admin Entra Postgres user.
            { name: 'AZURE_APP_IDENTITY_NAME', value: pgUser }
          ]
        }
      ]
    }
  }
}

output apiUrl string = !empty(apiCustomDomain) ? 'https://${apiCustomDomain}' : 'https://${apiApp.properties.configuration.ingress.fqdn}'
output webUrl string = !empty(webCustomDomain) ? 'https://${webCustomDomain}' : 'https://${webApp.properties.configuration.ingress.fqdn}'
output caeName string = cae.name
output migrateJobName string = migrateJob.name
