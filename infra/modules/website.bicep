// Konnexa marketing website — Azure Static Web App
// One instance per environment (dev / svt / prd).
// NOT repo-linked: deploys come from the single `website-deploy.yml` workflow
// using the per-env deployment token (secret AZURE_SWA_DEPLOY_TOKEN_{DEV,SVT,MAIN}).
// Passing repositoryUrl/branch here would make Azure auto-commit a per-branch
// workflow to the repo — the exact drift the unified workflow was created to remove.

param location string
param swaName string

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
