// getkonnexa.com public DNS zone — the single global zone serving every
// environment (PRD apex, dev./svt. subdomains, Zoho mail auth records).
//
// Generated from the live zone (az network dns zone export) so the first
// deploy adopts the existing records in place. NS and SOA are managed by
// Azure DNS automatically and are intentionally not declared here.
//
// Per-env CNAME targets and asuid verification hashes are stable once an
// environment's Container Apps environment exists; they only change if an
// environment is torn down and recreated — update them here when that happens.

param zoneName string = 'getkonnexa.com'

@description('Resource id of the PRD marketing-site Static Web App — apex alias target.')
param websiteSwaResourceId string = '/subscriptions/88dfa5ae-acc2-4a89-be06-5040ea3d0cb5/resourceGroups/rg-konnexa-prd/providers/Microsoft.Web/staticSites/swa-konnexa-website-prd'

@description('Default hostname of the PRD marketing-site SWA — www CNAME target.')
param websiteSwaHostname string = 'thankful-rock-0958e4200.7.azurestaticapps.net'

resource zone 'Microsoft.Network/dnsZones@2018-05-01' = {
  name: zoneName
  location: 'global'
}

// ── Apex + www website (Azure Static Web App, PRD) ─────────────────────────────
// Apex uses an Azure DNS alias A record targeting the SWA resource (SWAs have
// no stable IP); www is a plain CNAME. The old GitHub-Pages A/AAAA records
// were removed 2026-07-08 — that site never launched (private repo, Free plan).

resource apexA 'Microsoft.Network/dnsZones/A@2018-05-01' = {
  parent: zone
  name: '@'
  properties: {
    TTL: 3600
    targetResource: {
      id: websiteSwaResourceId
    }
  }
}

resource wwwCname 'Microsoft.Network/dnsZones/CNAME@2018-05-01' = {
  parent: zone
  name: 'www'
  properties: {
    TTL: 3600
    CNAMERecord: { cname: websiteSwaHostname }
  }
}

// ── Zoho mail: MX + domain verification + SPF + DKIM ───────────────────────────

resource apexMX 'Microsoft.Network/dnsZones/MX@2018-05-01' = {
  parent: zone
  name: '@'
  properties: {
    TTL: 3600
    MXRecords: [
      { preference: 10, exchange: 'mx.zoho.in' }
      { preference: 20, exchange: 'mx2.zoho.in' }
      { preference: 50, exchange: 'mx3.zoho.in' }
    ]
  }
}

resource apexTXT 'Microsoft.Network/dnsZones/TXT@2018-05-01' = {
  parent: zone
  name: '@'
  properties: {
    TTL: 3600
    TXTRecords: [
      { value: ['zoho-verification=zb25071341.zmverify.zoho.in'] }
      // SPF must include zohomail.in (the India DC include that actually
      // publishes Zoho's sending IPs) — include:zoho.in resolves to nothing.
      { value: ['v=spf1 include:zohomail.in ~all'] }
      // Static Web App apex custom-domain validation (getkonnexa.com →
      // swa-konnexa-website-prd). Token minted 2026-07-08; safe to keep.
      { value: ['_oemn9bu0gqk72n10e0vaphzwx7gtzer'] }
    ]
  }
}

// Twilio domain ownership verification (Console → domain verification).
// Token minted 2026-07-10 during the three-account (DEV/SVT/PRD) setup;
// created live via az the same day — this declaration keeps it as-code.
resource twilioVerification 'Microsoft.Network/dnsZones/TXT@2018-05-01' = {
  parent: zone
  name: '_twilio'
  properties: {
    TTL: 3600
    TXTRecords: [
      { value: ['twilio-domain-verification=718afcfb3ce420db7904a9638b241b1b'] }
    ]
  }
}

resource dkim 'Microsoft.Network/dnsZones/TXT@2018-05-01' = {
  parent: zone
  name: 'zmail._domainkey'
  properties: {
    TTL: 3600
    TXTRecords: [
      {
        value: [
          'v=DKIM1; k=rsa; p=MIGfMA0GCSqGSIb3DQEBAQUAA4GNADCBiQKBgQCcsKfU9otHp9Fzi9PDtGSJCjqZr6N/enkj2s8eSgmpxES0gUPGxY8yDVfrB5zrWUL0Ifuxqu7jzHtO12hBA7fa3+3eADO2ekQR7J/qQkt773cVoj7r4DeH8+m7e3zsNnNm5jkzi5SWuYne3pbUbj4btYlEYCw/LrN3bTWefHSQuQIDAQAB'
        ]
      }
    ]
  }
}

// ── Per-environment app hostnames (Container Apps custom domains) ──────────────
// Each env needs a CNAME to its Container Apps default domain plus an
// asuid.* TXT holding the environment's custom-domain verification id.

var appHostnames = [
  // PRD
  {
    name: 'api'
    target: 'konnexa-api.victorioussea-7a5964f2.centralindia.azurecontainerapps.io'
    verificationId: '258B06ED0754DE29D929F262448E916E76ECBA71BFE96799229756D55A7671F1'
  }
  {
    name: 'app'
    target: 'konnexa-web.victorioussea-7a5964f2.centralindia.azurecontainerapps.io'
    verificationId: '258B06ED0754DE29D929F262448E916E76ECBA71BFE96799229756D55A7671F1'
  }
  // DEV
  {
    name: 'dev.api'
    target: 'konnexa-api.delightfulglacier-ed58c67d.centralindia.azurecontainerapps.io'
    verificationId: 'B4F7D18A071D530FC2BBFEB87030077241C36301E93DC9AFE6B1199A8199BE64'
  }
  {
    name: 'dev.app'
    target: 'konnexa-web.delightfulglacier-ed58c67d.centralindia.azurecontainerapps.io'
    verificationId: 'B4F7D18A071D530FC2BBFEB87030077241C36301E93DC9AFE6B1199A8199BE64'
  }
  // SVT
  {
    name: 'svt.api'
    target: 'konnexa-api.livelyisland-ab0dc73a.centralindia.azurecontainerapps.io'
    verificationId: '433286ACEBF6F8473248B602266F51495FFDBB5C7D581B92DB4BF574185A1DA4'
  }
  {
    name: 'svt.app'
    target: 'konnexa-web.livelyisland-ab0dc73a.centralindia.azurecontainerapps.io'
    verificationId: '433286ACEBF6F8473248B602266F51495FFDBB5C7D581B92DB4BF574185A1DA4'
  }
]

resource appCnames 'Microsoft.Network/dnsZones/CNAME@2018-05-01' = [
  for host in appHostnames: {
    parent: zone
    name: host.name
    properties: {
      TTL: 3600
      CNAMERecord: { cname: host.target }
    }
  }
]

resource appAsuids 'Microsoft.Network/dnsZones/TXT@2018-05-01' = [
  for host in appHostnames: {
    parent: zone
    name: 'asuid.${host.name}'
    properties: {
      TTL: 3600
      TXTRecords: [
        { value: [host.verificationId] }
      ]
    }
  }
]

output nameServers array = zone.properties.nameServers
