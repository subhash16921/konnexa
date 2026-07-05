// Konnexa shared infrastructure — resources that are global across all
// environments, deployed once into rg-konnexa-shared (PRD subscription).
//
// Deployed by CD only on merge to main (see _deploy-shared.yml). Merges to
// DEV/SVT compile-validate this stack but never deploy it: shared resources
// have no per-env variants, so a change here goes live globally the moment
// it deploys — main's review gate is the right (and only) gate for that.
//
// One-time bootstrap (Owner account):
//   1. az group create -n rg-konnexa-shared -l centralindia          # in PRD sub
//   2. az role assignment create --assignee <prd-sp-object-id> \
//        --role Contributor --scope <rg-konnexa-shared resource id>
//   3. Move the live getkonnexa.com zone from rg-konnexa-dev (DEV sub) —
//      nameservers and records survive the move, zero downtime:
//        az resource move \
//          --destination-group rg-konnexa-shared \
//          --destination-subscription-id <prd-sub-id> \
//          --ids <dns zone resource id in rg-konnexa-dev>
//   4. az lock create -n protect-shared -g rg-konnexa-shared --lock-type CanNotDelete
//      (applied manually on purpose: Contributor cannot manage locks, so
//      removing shared resources always requires a human Owner — note the
//      lock also blocks record deletions via the pipeline; drop + re-apply
//      the lock for intentional record removals.)

targetScope = 'resourceGroup'

module dnsZone 'modules/dnsZone.bicep' = {
  name: 'dns-zone-getkonnexa'
}

module keyVault 'modules/keyVault.bicep' = {
  name: 'shared-key-vault'
}

output nameServers array = dnsZone.outputs.nameServers
output sharedVaultUri string = keyVault.outputs.vaultUri
