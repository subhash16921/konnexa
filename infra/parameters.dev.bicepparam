using 'main.bicep'

param environmentSuffix = 'dev'
param location = 'centralindia'
param webCustomDomain     = 'dev.app.getkonnexa.com'
param apiCustomDomain     = 'dev.api.getkonnexa.com'
param websiteBranch       = 'DEV'
param websiteCustomDomain = ''
param pgAdminPassword     = getSecret('74e375ce-88a0-48ce-aac2-d804d22eb3f4', 'rg-konnexa-dev', 'kv-konnexa-dev', 'postgres-admin-password')
param githubToken         = getSecret('74e375ce-88a0-48ce-aac2-d804d22eb3f4', 'rg-konnexa-dev', 'kv-konnexa-dev', 'github-pat')
