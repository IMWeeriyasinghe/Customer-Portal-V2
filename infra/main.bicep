targetScope = 'subscription'

@description('Environment name: dev, uat, or prod. Only uat is currently intended to be deployed by this template.')
@allowed([
  'dev'
  'uat'
  'prod'
])
param environmentName string

@description('Azure region for all resources')
param location string = 'southeastasia'

@description('Resource group name for this environment')
param resourceGroupName string

param projectToken string = 'dt-next-customer-portal'
param vnetAddressPrefix string
param appSvcSubnetPrefix string
param privateEndpointSubnetPrefix string
param appServicePlanSkuName string = 'B1'
param appServicePlanSkuTier string = 'Basic'
param appServicePlanCapacity int = 1
param sqlAdminLogin string
@secure()
param sqlAdminPassword string
param sqlAadAdminLogin string
param sqlAadAdminObjectId string
param sqlSkuName string = 'GP_S_Gen5'
param sqlSkuTier string = 'GeneralPurpose'
param sqlSkuCapacity int = 1
param sqlMinCapacity string = '0.5'
param sqlAutoPauseDelayMinutes int = 60
param storageSkuName string = 'Standard_LRS'
param blobContainerName string = 'portal-announcements'
param enableAppInsights bool = false
param appInsightsRetentionDays int = 30
param entraTenantId string
param entraFrontendClientId string = 'PENDING-ENTRA-REGISTRATION'
param entraApiAudience string = 'PENDING-ENTRA-REGISTRATION'
param entraAcceptedAudiences string = 'PENDING-ENTRA-REGISTRATION'
param entraAllowedIssuers string = 'PENDING-ENTRA-REGISTRATION'
param entraRequiredScope string = 'access_as_user'
param apiBaseUrl string
param allowedOrigins string
param bambooCompanyDomain string = ''
param bambooSyncSchedulerEnabled bool = true
param enableBambooSyncWrites bool = false

// Derived Business Partner / Client Manager access kill switches (see
// docs/DERIVED_ACCESS_ROLLOUT.md). Default OFF; approved target is `true`
// for all three per environment, flipped as each environment's staged
// activation completes and is verified.
param derivedAccessReadEnabled bool = false
param derivedAccessLoginReconcileEnabled bool = false
param derivedAccessSyncReconcileEnabled bool = false

var tags = {
  Environment: toUpper(environmentName)
  Application: 'DijiCustomerPortalNext'
  ManagedBy: 'Bicep'
}

resource rg 'Microsoft.Resources/resourceGroups@2023-07-01' = {
  name: resourceGroupName
  location: location
  tags: tags
}

module resources 'resources.bicep' = {
  name: 'resources-${environmentName}'
  scope: rg
  params: {
    environmentName: environmentName
    location: location
    projectToken: projectToken
    vnetAddressPrefix: vnetAddressPrefix
    appSvcSubnetPrefix: appSvcSubnetPrefix
    privateEndpointSubnetPrefix: privateEndpointSubnetPrefix
    appServicePlanSkuName: appServicePlanSkuName
    appServicePlanSkuTier: appServicePlanSkuTier
    appServicePlanCapacity: appServicePlanCapacity
    sqlAdminLogin: sqlAdminLogin
    sqlAdminPassword: sqlAdminPassword
    sqlAadAdminLogin: sqlAadAdminLogin
    sqlAadAdminObjectId: sqlAadAdminObjectId
    sqlSkuName: sqlSkuName
    sqlSkuTier: sqlSkuTier
    sqlSkuCapacity: sqlSkuCapacity
    sqlMinCapacity: sqlMinCapacity
    sqlAutoPauseDelayMinutes: sqlAutoPauseDelayMinutes
    storageSkuName: storageSkuName
    blobContainerName: blobContainerName
    enableAppInsights: enableAppInsights
    appInsightsRetentionDays: appInsightsRetentionDays
    entraTenantId: entraTenantId
    entraFrontendClientId: entraFrontendClientId
    entraApiAudience: entraApiAudience
    entraAcceptedAudiences: entraAcceptedAudiences
    entraAllowedIssuers: entraAllowedIssuers
    entraRequiredScope: entraRequiredScope
    apiBaseUrl: apiBaseUrl
    allowedOrigins: allowedOrigins
    bambooCompanyDomain: bambooCompanyDomain
    bambooSyncSchedulerEnabled: bambooSyncSchedulerEnabled
    enableBambooSyncWrites: enableBambooSyncWrites
    derivedAccessReadEnabled: derivedAccessReadEnabled
    derivedAccessLoginReconcileEnabled: derivedAccessLoginReconcileEnabled
    derivedAccessSyncReconcileEnabled: derivedAccessSyncReconcileEnabled
  }
}

// NOTE: Owner access for the human administrator is NOT granted here — the
// deploying identity (sa-paymentslip@dijitalteam.com) does not hold
// Microsoft.Authorization/roleAssignments/write. See
// infra/POST_DEPLOY_RBAC.md for the exact command to run afterward.

output resourceGroupName string = rg.name
output apiDefaultHostName string = resources.outputs.apiDefaultHostName
output webDefaultHostName string = resources.outputs.webDefaultHostName
output sqlServerFqdn string = resources.outputs.sqlServerFqdn
output keyVaultUri string = resources.outputs.keyVaultUri
