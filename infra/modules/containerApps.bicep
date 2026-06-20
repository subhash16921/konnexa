param location string
param caeName string
param apiAppName string
param webAppName string
param migrateJobName string

@description('Full image reference, e.g. kxacr123.azurecr.io/konnexa-api:latest')
param apiImage string

@description('Full image reference, e.g. kxacr123.azurecr.io/konnexa-web:latest')
param webImage string

param identityId string
param identityClientId string
param acrLoginServer string

// Log Analytics — required by the managed environment
param logAnalyticsCustomerId string

@secure()
param logAnalyticsSharedKey string

// App Insights
param appInsightsConnectionString string

// Key Vault — used to resolve secret refs at runtime
param keyVaultUri string

// Secret names stored in Key Vault (just the name portion, not the full URI)
param dbUrlSecretName string
param redisUrlSecretName string
param sbConnectionStringSecretName string
param workflowQueueName string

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
      activeRevisionsMode: 'Single'
      ingress: {
        external: true
        targetPort: 8000
        transport: 'auto'
        allowInsecure: false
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
          name: 'servicebus-connection-string'
          keyVaultUrl: '${keyVaultUri}secrets/${sbConnectionStringSecretName}'
          identity: identityId
        }
        {
          // App Insights connection string is not sensitive enough to require Key Vault
          name: 'appinsights-connection-string'
          value: appInsightsConnectionString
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
            { name: 'REDIS_URL', secretRef: 'redis-url' }
            { name: 'AZURE_SERVICE_BUS_CONNECTION_STRING', secretRef: 'servicebus-connection-string' }
            { name: 'AZURE_SERVICE_BUS_WORKFLOW_QUEUE', value: workflowQueueName }
            { name: 'APPLICATIONINSIGHTS_CONNECTION_STRING', secretRef: 'appinsights-connection-string' }
            { name: 'ENVIRONMENT', value: 'production' }
            { name: 'API_CORS_ORIGINS', value: 'https://${webAppName}.${cae.properties.defaultDomain}' }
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
        minReplicas: 1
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
    userAssignedIdentities: { '${identityId}': {} }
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
      }
      registries: [
        {
          server: acrLoginServer
          identity: identityId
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
            { name: 'NEXT_PUBLIC_API_URL', value: 'https://${apiApp.properties.configuration.ingress.fqdn}' }
          ]
        }
      ]
      scale: {
        minReplicas: 1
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
    userAssignedIdentities: { '${identityId}': {} }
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
          ]
        }
      ]
    }
  }
}

output apiUrl string = 'https://${apiApp.properties.configuration.ingress.fqdn}'
output webUrl string = 'https://${webApp.properties.configuration.ingress.fqdn}'
output caeName string = cae.name
output migrateJobName string = migrateJob.name
