param location string
param lawName string
param appInsightsName string

resource law 'Microsoft.OperationalInsights/workspaces@2023-09-01' = {
  name: lawName
  location: location
  properties: {
    sku: { name: 'PerGB2018' }
    retentionInDays: 30
    features: { enableLogAccessUsingOnlyResourcePermissions: true }
  }
}

resource appInsights 'Microsoft.Insights/components@2020-02-02' = {
  name: appInsightsName
  location: location
  kind: 'web'
  properties: {
    Application_Type: 'web'
    WorkspaceResourceId: law.id
    RetentionInDays: 30
  }
}

output workspaceId string = law.id
output workspaceCustomerId string = law.properties.customerId

@secure()
output workspaceSharedKey string = law.listKeys().primarySharedKey

output appInsightsConnectionString string = appInsights.properties.ConnectionString
output appInsightsInstrumentationKey string = appInsights.properties.InstrumentationKey
output appInsightsId string = appInsights.id
output appInsightsName string = appInsights.name

// ── SLO Workbook ──────────────────────────────────────────────────────────────

var workbookTemplate = loadTextContent('../workbooks/slo.json')

resource sloWorkbook 'Microsoft.Insights/workbooks@2022-04-01' = {
  name: guid(appInsightsName, 'slo-workbook')
  location: location
  kind: 'shared'
  properties: {
    category: 'workbook'
    displayName: 'Konnexa API — SLO Dashboard'
    serializedData: workbookTemplate
    sourceId: appInsights.id
    version: '1.0'
  }
}
