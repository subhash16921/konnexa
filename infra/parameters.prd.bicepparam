using 'main.bicep'

param environmentSuffix = 'prd'
param location = 'centralindia'
param webCustomDomain     = 'app.getkonnexa.com'
param apiCustomDomain     = 'api.getkonnexa.com'
param websiteCustomDomain = 'www.getkonnexa.com'
param pgAdminPassword     = getSecret('88dfa5ae-acc2-4a89-be06-5040ea3d0cb5', 'rg-konnexa-prd', 'kv-konnexa-prd', 'postgres-admin-password')
