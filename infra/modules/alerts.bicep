// Action group + core metric/availability alerts (enterprise-review #8).
param location string
param env string
param appInsightsId string

@description('Where alert notifications are sent. Override per env (use a distribution list / pager in prod).')
param alertEmail string

// App-level Sev1 alerts (5xx, health, error rate) are suppressed in DEV and SVT
// because continuous deployments restart containers and naturally cause brief spikes.
// Only PRD has these alerts enabled.
var isPrdEnv = env == 'prd'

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
    enabled: isPrdEnv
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
    enabled: isPrdEnv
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
    enabled: isPrdEnv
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
    enabled: isPrdEnv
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
// Disabled in DEV (deployments naturally cause brief spikes).
// Threshold 25 in SVT/PRD so a single deployment restart doesn't fire.
resource api5xx 'Microsoft.Insights/metricAlerts@2018-03-01' = {
  name: 'konnexa-api-5xx-${env}'
  location: 'global'
  properties: {
    description: 'API failed requests (5xx) elevated'
    severity: 1
    enabled: isPrdEnv
    autoMitigate: true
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
          threshold: 25
          timeAggregation: 'Count'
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
    Enabled: isPrdEnv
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

// Disabled in DEV — container restarts during deploys cause transient health failures.
resource healthAlert 'Microsoft.Insights/metricAlerts@2018-03-01' = {
  name: 'konnexa-healthz-alert-${env}'
  location: 'global'
  properties: {
    description: '/healthz availability test failing'
    severity: 1
    enabled: isPrdEnv
    autoMitigate: true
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

// ── SLO: p99 latency > 2 s ───────────────────────────────────────────────────
// Fires when any 15-min evaluation window has a p99 response time above the target.
// PRD-only — cold starts and deploy restarts in DEV/SVT regularly breach 2 s.
resource latencyP99Alert 'Microsoft.Insights/scheduledQueryRules@2022-06-15' = {
  name: 'konnexa-api-latency-p99-${env}'
  location: location
  properties: {
    description: 'API p99 response time > 2 000 ms over a 15-min window — latency SLO breach'
    severity: 2
    enabled: isPrdEnv
    evaluationFrequency: 'PT15M'
    windowSize: 'PT15M'
    scopes: [appInsightsId]
    criteria: {
      allOf: [
        {
          query: 'requests\n| where timestamp > ago(15m)\n| summarize p99 = percentile(duration, 99)\n| where p99 > 2000'
          timeAggregation: 'Count'
          threshold: 0
          operator: 'GreaterThan'
          failingPeriods: {
            numberOfEvaluationPeriods: 1
            minFailingPeriodsToAlert: 1
          }
        }
      ]
    }
    actions: {
      actionGroups: [actionGroup.id]
    }
  }
}

// ── SLO: error rate > 2% ─────────────────────────────────────────────────────
// Fires when 5xx/failed rate exceeds 2% over a 15-min window (min 10 requests).
// Disabled in DEV — deployment 500s during rolling restarts routinely breach this.
resource errorRateAlert 'Microsoft.Insights/scheduledQueryRules@2022-06-15' = {
  name: 'konnexa-api-error-rate-${env}'
  location: location
  properties: {
    description: 'API error rate > 2% over a 15-min window — error-rate SLO breach'
    severity: 1
    enabled: isPrdEnv
    evaluationFrequency: 'PT15M'
    windowSize: 'PT15M'
    scopes: [appInsightsId]
    criteria: {
      allOf: [
        {
          query: 'let total = toscalar(requests | where timestamp > ago(15m) | count);\nrequests\n| where timestamp > ago(15m) and success == false\n| summarize failedCount = count()\n| where total >= 10 and todouble(failedCount) / todouble(total) * 100.0 > 2.0'
          timeAggregation: 'Count'
          threshold: 0
          operator: 'GreaterThan'
          failingPeriods: {
            numberOfEvaluationPeriods: 1
            minFailingPeriodsToAlert: 1
          }
        }
      ]
    }
    actions: {
      actionGroups: [actionGroup.id]
    }
  }
}

// ── AI spend alert (Epic 2 / Story 2.4 deploy note) ──────────────────────────
// The API emits a stable WARNING trace `konnexa.ai.spend_alert org=... mtd_inr=...`
// exactly once per org per month when MTD estimated AI spend crosses the
// configured threshold (ai_spend_alert_inr). This rule surfaces that trace as a
// portal + email alert. Suppressed in DEV — test runs cross the threshold
// routinely.
resource aiSpendAlert 'Microsoft.Insights/scheduledQueryRules@2022-06-15' = {
  name: 'konnexa-ai-spend-${env}'
  location: location
  properties: {
    description: 'An org\'s month-to-date estimated AI spend crossed the alert threshold (konnexa.ai.spend_alert)'
    severity: 2
    enabled: env != 'dev'
    evaluationFrequency: 'PT15M'
    windowSize: 'PT15M'
    scopes: [appInsightsId]
    criteria: {
      allOf: [
        {
          query: 'traces\n| where timestamp > ago(15m)\n| where message startswith "konnexa.ai.spend_alert"'
          timeAggregation: 'Count'
          threshold: 0
          operator: 'GreaterThan'
          failingPeriods: {
            numberOfEvaluationPeriods: 1
            minFailingPeriodsToAlert: 1
          }
        }
      ]
    }
    actions: {
      actionGroups: [actionGroup.id]
    }
  }
}

output actionGroupId string = actionGroup.id
