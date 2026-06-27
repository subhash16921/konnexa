// Action group + core metric/availability alerts (enterprise-review #8).
param location string
param env string
param appInsightsId string

@description('Where alert notifications are sent. Override per env (use a distribution list / pager in prod).')
param alertEmail string

param pgServerName string
param sbNamespaceName string

@description('Public health URL for the availability test, e.g. https://konnexa-api.<domain>/healthz')
param apiHealthUrl string

var pgId = resourceId('Microsoft.DBforPostgreSQL/flexibleServers', pgServerName)
var sbId = resourceId('Microsoft.ServiceBus/namespaces', sbNamespaceName)

resource actionGroup 'Microsoft.Insights/actionGroups@2023-01-01' = {
  name: 'ag-konnexa-${env}'
  location: 'global'
  properties: {
    groupShortName: 'konnexa'
    enabled: true
    emailReceivers: [
      {
        name: 'oncall'
        emailAddress: alertEmail
        useCommonAlertSchema: true
      }
    ]
  }
}

// ── PostgreSQL ────────────────────────────────────────────────────────────────
resource pgStorage 'Microsoft.Insights/metricAlerts@2018-03-01' = {
  name: 'konnexa-pg-storage-${env}'
  location: 'global'
  properties: {
    description: 'Postgres storage > 85% — risk of read-only'
    severity: 1
    enabled: true
    scopes: [pgId]
    evaluationFrequency: 'PT5M'
    windowSize: 'PT15M'
    criteria: {
      'odata.type': 'Microsoft.Azure.Monitor.SingleResourceMultipleMetricCriteria'
      allOf: [
        {
          name: 'storage'
          metricNamespace: 'Microsoft.DBforPostgreSQL/flexibleServers'
          metricName: 'storage_percent'
          operator: 'GreaterThan'
          threshold: 85
          timeAggregation: 'Average'
          criterionType: 'StaticThresholdCriterion'
        }
      ]
    }
    actions: [{ actionGroupId: actionGroup.id }]
  }
}

resource pgCpu 'Microsoft.Insights/metricAlerts@2018-03-01' = {
  name: 'konnexa-pg-cpu-${env}'
  location: 'global'
  properties: {
    description: 'Postgres CPU > 85%'
    severity: 2
    enabled: true
    scopes: [pgId]
    evaluationFrequency: 'PT5M'
    windowSize: 'PT15M'
    criteria: {
      'odata.type': 'Microsoft.Azure.Monitor.SingleResourceMultipleMetricCriteria'
      allOf: [
        {
          name: 'cpu'
          metricNamespace: 'Microsoft.DBforPostgreSQL/flexibleServers'
          metricName: 'cpu_percent'
          operator: 'GreaterThan'
          threshold: 85
          timeAggregation: 'Average'
          criterionType: 'StaticThresholdCriterion'
        }
      ]
    }
    actions: [{ actionGroupId: actionGroup.id }]
  }
}

resource pgConnections 'Microsoft.Insights/metricAlerts@2018-03-01' = {
  name: 'konnexa-pg-connections-${env}'
  location: 'global'
  properties: {
    description: 'Postgres active connections high — risk of exhaustion'
    severity: 2
    enabled: true
    scopes: [pgId]
    evaluationFrequency: 'PT5M'
    windowSize: 'PT15M'
    criteria: {
      'odata.type': 'Microsoft.Azure.Monitor.SingleResourceMultipleMetricCriteria'
      allOf: [
        {
          name: 'connections'
          metricNamespace: 'Microsoft.DBforPostgreSQL/flexibleServers'
          metricName: 'active_connections'
          operator: 'GreaterThan'
          threshold: 40
          timeAggregation: 'Average'
          criterionType: 'StaticThresholdCriterion'
        }
      ]
    }
    actions: [{ actionGroupId: actionGroup.id }]
  }
}

// ── Service Bus DLQ ───────────────────────────────────────────────────────────
resource sbDlq 'Microsoft.Insights/metricAlerts@2018-03-01' = {
  name: 'konnexa-sb-dlq-${env}'
  location: 'global'
  properties: {
    description: 'Service Bus dead-lettered messages present'
    severity: 2
    enabled: true
    scopes: [sbId]
    evaluationFrequency: 'PT5M'
    windowSize: 'PT15M'
    criteria: {
      'odata.type': 'Microsoft.Azure.Monitor.SingleResourceMultipleMetricCriteria'
      allOf: [
        {
          name: 'dlq'
          metricNamespace: 'Microsoft.ServiceBus/namespaces'
          metricName: 'DeadletteredMessages'
          operator: 'GreaterThan'
          threshold: 0
          timeAggregation: 'Maximum'
          criterionType: 'StaticThresholdCriterion'
        }
      ]
    }
    actions: [{ actionGroupId: actionGroup.id }]
  }
}

// ── App availability (HTTP 5xx) ───────────────────────────────────────────────
resource api5xx 'Microsoft.Insights/metricAlerts@2018-03-01' = {
  name: 'konnexa-api-5xx-${env}'
  location: 'global'
  properties: {
    description: 'API failed requests (5xx) elevated'
    severity: 1
    enabled: true
    scopes: [appInsightsId]
    evaluationFrequency: 'PT5M'
    windowSize: 'PT15M'
    criteria: {
      'odata.type': 'Microsoft.Azure.Monitor.SingleResourceMultipleMetricCriteria'
      allOf: [
        {
          name: 'failed'
          metricNamespace: 'microsoft.insights/components'
          metricName: 'requests/failed'
          operator: 'GreaterThan'
          threshold: 5
          timeAggregation: 'Total'
          criterionType: 'StaticThresholdCriterion'
        }
      ]
    }
    actions: [{ actionGroupId: actionGroup.id }]
  }
}

// ── Availability test on /healthz ─────────────────────────────────────────────
resource healthTest 'Microsoft.Insights/webtests@2022-06-15' = {
  name: 'konnexa-healthz-${env}'
  location: location
  tags: {
    'hidden-link:${appInsightsId}': 'Resource'
  }
  kind: 'standard'
  properties: {
    SyntheticMonitorId: 'konnexa-healthz-${env}'
    Name: 'konnexa-healthz-${env}'
    Enabled: true
    Frequency: 300
    Timeout: 30
    Kind: 'standard'
    RetryEnabled: true
    Locations: [
      { Id: 'emea-nl-ams-azr' }
      { Id: 'apac-sg-sin-azr' }
      { Id: 'us-tx-sn1-azr' }
    ]
    Request: {
      RequestUrl: apiHealthUrl
      HttpVerb: 'GET'
    }
    ValidationRules: {
      ExpectedHttpStatusCode: 200
      SSLCheck: true
      SSLCertRemainingLifetimeCheck: 7
    }
  }
}

resource healthAlert 'Microsoft.Insights/metricAlerts@2018-03-01' = {
  name: 'konnexa-healthz-alert-${env}'
  location: 'global'
  properties: {
    description: '/healthz availability test failing'
    severity: 1
    enabled: true
    scopes: [healthTest.id, appInsightsId]
    evaluationFrequency: 'PT5M'
    windowSize: 'PT15M'
    criteria: {
      'odata.type': 'Microsoft.Azure.Monitor.WebtestLocationAvailabilityCriteria'
      webTestId: healthTest.id
      componentId: appInsightsId
      failedLocationCount: 2
    }
    actions: [{ actionGroupId: actionGroup.id }]
  }
}

output actionGroupId string = actionGroup.id
