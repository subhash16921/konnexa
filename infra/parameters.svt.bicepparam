using 'main.bicep'

param environmentSuffix = 'svt'
param location = 'centralindia'
param webCustomDomain     = 'svt.app.getkonnexa.com'
param apiCustomDomain     = 'svt.api.getkonnexa.com'
param websiteCustomDomain = ''
param pgAdminPassword     = getSecret('f12dd743-3f61-4bdd-89ba-b8fc163af107', 'rg-konnexa-svt', 'kv-konnexa-svt', 'postgres-admin-password')
