using 'main.bicep'

param environmentName = 'prd'
param location = 'centralindia'
param postgresAdminLogin = 'kxadmin'
param apiImage = ''
param webImage = ''

// postgresAdminPassword is @secure() — never committed here.
// Passed at deploy time via GitHub Actions secret: POSTGRES_ADMIN_PASSWORD
