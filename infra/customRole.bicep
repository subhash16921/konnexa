// Konnexa Infra Deployer — subscription-scoped custom role definition.
//
// DEPLOYMENT: this file is NOT deployed by the regular CI/CD pipeline because
// subscription-scoped ARM deployments require permissions (Microsoft.Resources/
// deployments/write at subscription scope) beyond what the RG-scoped Contributor
// role grants. This is intentional separation-of-duties: role administration is
// a privileged operation distinct from application deployment.
//
// Deploy manually (once per subscription, as a privileged user / Owner):
//   az deployment sub create \
//     --name "konnexa-custom-role-$(date -u +%Y%m%d-%H%M%S)" \
//     --location centralindia \
//     --template-file infra/customRole.bicep
//
// The file is compiled in _build-infra.yml (Bicep syntax validation) but the
// resulting customRole.compiled.json artifact is only used for manual bootstrap.

targetScope = 'subscription'

// Fixed GUID matches the existing role so Bicep updates it in place (idempotent).
var roleDefinitionId = '586dca92-b9d2-42b4-bb80-78e968e2fbc4'

resource konnexaInfraDeployer 'Microsoft.Authorization/roleDefinitions@2022-04-01' = {
  name: roleDefinitionId
  properties: {
    roleName: 'Konnexa Infra Deployer'
    description: 'Grants role-assignment management and resource-provider registration for CI/CD pipelines. Contributor is scoped to the resource group; this role covers the narrow subscription-level operations.'
    // All three Konnexa subscriptions (DEV / SVT / PRD). Must be explicit here
    // because subscription().id only captures the deployment subscription, which
    // would silently drop the other two scopes on re-deploy and orphan their assignments.
    assignableScopes: [
      '/subscriptions/74e375ce-88a0-48ce-aac2-d804d22eb3f4'
      '/subscriptions/88dfa5ae-acc2-4a89-be06-5040ea3d0cb5'
      '/subscriptions/f12dd743-3f61-4bdd-89ba-b8fc163af107'
    ]
    permissions: [
      {
        actions: [
          // Required to create/update RBAC assignments during Bicep deploy
          // (e.g. AcrPull on the managed identity, Secrets Officer on KV).
          'Microsoft.Authorization/roleAssignments/read'
          'Microsoft.Authorization/roleAssignments/write'
          'Microsoft.Authorization/roleAssignments/delete'
          // Provider registration — needed on first deploy to a new subscription.
          'Microsoft.App/register/action'
          'Microsoft.OperationalInsights/register/action'
          'Microsoft.Storage/register/action'
          'Microsoft.Web/register/action'
        ]
        notActions: []
        dataActions: []
        notDataActions: []
      }
    ]
  }
}

output roleDefinitionId string = konnexaInfraDeployer.id
output roleName string = konnexaInfraDeployer.properties.roleName
