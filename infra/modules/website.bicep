// Konnexa marketing website — Azure Static Web App
// One instance per environment (dev / svt / prd).
// Azure automatically creates a GitHub Actions workflow in the repo that
// deploys apps/website/ whenever that env branch is updated.

param location string
param swaName string
param repositoryUrl string
param branch string

@secure()
param githubToken string

@description('Custom domain to bind (e.g. getkonnexa.com). Leave empty for dev/svt.')
param customDomain string = ''

param tags object = {}

// ── Static Web App ─────────────────────────────────────────────────────────────

resource swa 'Microsoft.Web/staticSites@2022-03-01' = {
  name: swaName
  location: location
  tags: tags
  sku: {
    name: 'Free'
    tier: 'Free'
  }
  properties: {
    repositoryUrl: repositoryUrl
    branch: branch
    repositoryToken: githubToken
    buildProperties: {
      appLocation: 'apps/website'
      apiLocation: ''
      outputLocation: ''
    }
  }
}

// ── Custom domain (PRD only — leave customDomain empty for dev/svt) ────────────
// DNS prerequisites before enabling:
//   CNAME  www.getkonnexa.com  →  <swaDefaultHostname>
//   TXT    asuid.getkonnexa.com → <contentDistributionEndpoint>
resource domain 'Microsoft.Web/staticSites/customDomains@2022-03-01' = if (!empty(customDomain)) {
  parent: swa
  name: customDomain
  properties: {}
}

// ── Outputs ────────────────────────────────────────────────────────────────────

output defaultHostname string = swa.properties.defaultHostname
output contentDistributionEndpoint string = swa.properties.contentDistributionEndpoint
