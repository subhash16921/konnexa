using 'main.bicep'

// Edit these values before your first deployment.
// Do NOT commit postgresAdminPassword — pass it via --parameters or a CI secret.

param environmentName = 'prod'
param location = 'eastus'  // change to your preferred region

param postgresAdminLogin = 'kxadmin'
// param postgresAdminPassword = ''  // supply via CLI: --parameters postgresAdminPassword=$SECRET

// Leave empty to default to <acrLoginServer>/konnexa-api:latest and konnexa-web:latest.
// Set these after the first deployment once images have been pushed to ACR.
param apiImage = ''
param webImage = ''
