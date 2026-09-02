targetScope = 'resourceGroup'

@description('Environment name: dev, uat, or prod. Only uat is currently intended to be deployed by this template — dev already exists and was provisioned manually.')
@allowed([
  'dev'
  'uat'
  'prod'
])
param environmentName string

@description('Azure region for all resources')
param location string = resourceGroup().location

@description('Project token used in resource names, e.g. dt-next-customer-portal')
param projectToken string = 'dt-next-customer-portal'

// ---------- Networking ----------
@description('VNet address space for this environment, e.g. 10.31.0.0/16 for uat')
param vnetAddressPrefix string

@description('App Service integration subnet prefix, e.g. 10.31.1.0/27')
param appSvcSubnetPrefix string

@description('Private endpoint subnet prefix, e.g. 10.31.2.0/27')
param privateEndpointSubnetPrefix string

// ---------- App Service Plan (cost-bearing) ----------
@description('App Service Plan SKU name. Must be explicitly approved before changing.')
param appServicePlanSkuName string = 'B1'

@description('App Service Plan SKU tier. Must be explicitly approved before changing.')
param appServicePlanSkuTier string = 'Basic'

@description('App Service Plan instance count. Must be explicitly approved before changing.')
param appServicePlanCapacity int = 1

// ---------- SQL (cost-bearing) ----------
@description('SQL admin login for SQL authentication')
param sqlAdminLogin string

@secure()
@description('SQL admin password for SQL authentication')
param sqlAdminPassword string

@description('AAD admin display name/UPN for the SQL server break-glass admin')
param sqlAadAdminLogin string

@description('AAD admin object ID for the SQL server break-glass admin')
param sqlAadAdminObjectId string

@description('SQL database SKU name. Must be explicitly approved before changing.')
param sqlSkuName string = 'GP_S_Gen5'

@description('SQL database SKU tier. Must be explicitly approved before changing.')
param sqlSkuTier string = 'GeneralPurpose'

@description('SQL database vCore capacity. Must be explicitly approved before changing.')
param sqlSkuCapacity int = 1

@description('SQL serverless min vCores. Must be explicitly approved before changing.')
param sqlMinCapacity string = '0.5'

@description('SQL serverless autopause delay in minutes. Must be explicitly approved before changing.')
param sqlAutoPauseDelayMinutes int = 60

// ---------- Storage (cost-bearing) ----------
@description('Storage account SKU. Must be explicitly approved before changing.')
param storageSkuName string = 'Standard_LRS'

@description('Blob container name for portal announcements')
param blobContainerName string = 'portal-announcements'

// ---------- Monitoring (cost-bearing, opt-in) ----------
@description('Whether to deploy Application Insights + Log Analytics for the web app. Opt-in; leave false to avoid any ingestion cost.')
param enableAppInsights bool = false

@description('Application Insights / Log Analytics retention in days')
param appInsightsRetentionDays int = 30

// ---------- App identity / config placeholders (filled in during Phase 5/8/9, not cost-bearing) ----------
@description('AAD tenant ID')
param entraTenantId string

@description('Entra frontend (web) app registration client ID. Placeholder until Phase 5 registrations exist.')
param entraFrontendClientId string = 'PENDING-ENTRA-REGISTRATION'

@description('Entra API audience (app ID URI). Placeholder until Phase 5 registrations exist.')
param entraApiAudience string = 'PENDING-ENTRA-REGISTRATION'

@description('Entra accepted audiences, comma-separated. Placeholder until Phase 5 registrations exist.')
param entraAcceptedAudiences string = 'PENDING-ENTRA-REGISTRATION'

@description('Entra allowed issuers, comma-separated. Placeholder until Phase 5 registrations exist.')
param entraAllowedIssuers string = 'PENDING-ENTRA-REGISTRATION'

@description('Entra required delegated scope name')
param entraRequiredScope string = 'access_as_user'

@description('Frontend public API base URL, e.g. https://app-dt-next-customer-portal-api-uat.azurewebsites.net')
param apiBaseUrl string

@description('Allowed CORS origins for the API, e.g. the frontend UAT origin')
param allowedOrigins string

@description('BambooHR company domain (non-secret)')
param bambooCompanyDomain string = ''

@description('Whether the BambooHR scheduler is enabled on this environment')
param bambooSyncSchedulerEnabled bool = true

@description('Whether BambooHR sync writes are enabled. Must stay false until the Phase 11 write-approval gate is satisfied.')
param enableBambooSyncWrites bool = false

// ---------- Derived access (Business Partner / Client Manager) feature flags ----------
// Three independent, default-OFF kill switches (see
// apps/api/app/core/config.py and docs/DERIVED_ACCESS_ROLLOUT.md).
// Deploying the code changes nothing until an environment explicitly
// opts in. Approved rollout target is `true` for all three in every
// environment; each flag is flipped per environment as its staged
// activation (dry-run -> sync-reconcile -> read -> login-reconcile)
// completes and is verified. Dev already runs all three `true` (set
// manually; Dev is not deployed from this template). Source-of-truth
// per-environment values live in main.<env>.bicepparam.
@description('compute_scope() honours derived Business Partner / Client Manager grants. Default false.')
param derivedAccessReadEnabled bool = false

@description('Reconcile a user\'s derived access on login (and gate the admin non-dry-run per-user reconcile). Default false.')
param derivedAccessLoginReconcileEnabled bool = false

@description('Run the derived-access reconcile stage inside a BambooHR sync (scheduled + manual). Default false.')
param derivedAccessSyncReconcileEnabled bool = false

var tags = {
  Environment: toUpper(environmentName)
  Application: 'DijiCustomerPortalNext'
  ManagedBy: 'Bicep'
}

var suffix = environmentName
var vnetName = 'vnet-${projectToken}-${suffix}'
var appSvcSubnetName = 'snet-appsvc-integration-${suffix}'
var privateEndpointSubnetName = 'snet-private-endpoints-${suffix}'
var planName = 'asp-${projectToken}-${suffix}'
var webAppName = 'app-${projectToken}-web-${suffix}'
var apiAppName = 'app-${projectToken}-api-${suffix}'
var sqlServerName = 'sql-${projectToken}-${suffix}'
var sqlDbName = 'sqldb-${projectToken}-${suffix}'
var keyVaultName = 'kv-dt-next-portal-${suffix}'
var storageAccountName = 'stdtnextportal${suffix}'

module network 'modules/network.bicep' = {
  name: 'network-${suffix}'
  params: {
    vnetName: vnetName
    location: location
    addressPrefix: vnetAddressPrefix
    appSvcSubnetPrefix: appSvcSubnetPrefix
    privateEndpointSubnetPrefix: privateEndpointSubnetPrefix
    appSvcSubnetName: appSvcSubnetName
    privateEndpointSubnetName: privateEndpointSubnetName
    tags: tags
  }
}

module plan 'modules/appServicePlan.bicep' = {
  name: 'plan-${suffix}'
  params: {
    name: planName
    location: location
    skuName: appServicePlanSkuName
    skuTier: appServicePlanSkuTier
    capacity: appServicePlanCapacity
    tags: tags
  }
}

module keyVault 'modules/keyvault.bicep' = {
  name: 'kv-${suffix}'
  params: {
    name: keyVaultName
    location: location
    tenantId: entraTenantId
    enablePurgeProtection: true
    tags: tags
  }
}

module storage 'modules/storage.bicep' = {
  name: 'storage-${suffix}'
  params: {
    name: storageAccountName
    location: location
    skuName: storageSkuName
    containerName: blobContainerName
    allowedSubnetId: network.outputs.appSvcSubnetId
    tags: tags
  }
}

module sql 'modules/sql.bicep' = {
  name: 'sql-${suffix}'
  params: {
    serverName: sqlServerName
    databaseName: sqlDbName
    location: location
    sqlAdminLogin: sqlAdminLogin
    sqlAdminPassword: sqlAdminPassword
    aadAdminLogin: sqlAadAdminLogin
    aadAdminObjectId: sqlAadAdminObjectId
    aadTenantId: entraTenantId
    skuName: sqlSkuName
    skuTier: sqlSkuTier
    skuCapacity: sqlSkuCapacity
    minCapacity: sqlMinCapacity
    autoPauseDelayMinutes: sqlAutoPauseDelayMinutes
    tags: tags
  }
}

module appInsights 'modules/appInsights.bicep' = if (enableAppInsights) {
  name: 'appinsights-${suffix}'
  params: {
    name: webAppName
    location: location
    retentionInDays: appInsightsRetentionDays
    tags: tags
  }
}

module apiApp 'modules/webApp.bicep' = {
  name: 'api-${suffix}'
  params: {
    name: apiAppName
    location: location
    appServicePlanId: plan.outputs.planId
    linuxFxVersion: 'PYTHON|3.13'
    // "antenv/bin/" prefix required: Oryx's compressed-output build path
    // does not auto-activate the built virtualenv for a custom startup
    // command, so an unprefixed "gunicorn ..." runs against the system
    // Python and fails with "ModuleNotFoundError: No module named 'uvicorn'"
    // (confirmed live on UAT's first deploy). "--chdir /home/site/wwwroot"
    // is also required (UAT's live app setting carries it; this template
    // previously omitted it, which is a real template/live drift caught
    // during the prod rollout - fixed here so the template matches what
    // actually works).
    appCommandLine: 'antenv/bin/gunicorn --chdir /home/site/wwwroot app.main:app --worker-class uvicorn.workers.UvicornWorker --workers 2 --bind 0.0.0.0:8000 --timeout 120'
    healthCheckPath: '/health/live'
    alwaysOn: true
    enableSystemIdentity: true
    vnetIntegrationSubnetId: network.outputs.appSvcSubnetId
    tags: tags
    appSettings: [
      // Must be one of the app's accepted Environment literals ('dev',
      // 'test', 'uat', 'prod', 'azure-dev') - NOT "azure-${env}" for
      // anything but dev (confirmed live: "azure-uat" fails Settings
      // validation at startup). Apply the same fix for prod.
      { name: 'ENVIRONMENT', value: environmentName }
      { name: 'DATABASE_URL', value: '@Microsoft.KeyVault(VaultName=${keyVaultName};SecretName=database-url)' }
      { name: 'ENTRA_TENANT_ID', value: entraTenantId }
      { name: 'ENTRA_API_AUDIENCE', value: entraApiAudience }
      { name: 'ENTRA_ACCEPTED_AUDIENCES', value: entraAcceptedAudiences }
      { name: 'ENTRA_ALLOWED_ISSUERS', value: entraAllowedIssuers }
      { name: 'ENTRA_FRONTEND_CLIENT_ID', value: entraFrontendClientId }
      { name: 'ENTRA_REQUIRED_SCOPE', value: entraRequiredScope }
      { name: 'ALLOWED_ORIGINS', value: allowedOrigins }
      { name: 'BAMBOO_COMPANY_DOMAIN', value: bambooCompanyDomain }
      { name: 'BAMBOO_API_KEY', value: '@Microsoft.KeyVault(VaultName=${keyVaultName};SecretName=bamboo-api-key)' }
      { name: 'ENABLE_BAMBOO_SYNC_WRITES', value: string(enableBambooSyncWrites) }
      { name: 'BAMBOO_SYNC_SCHEDULER_ENABLED', value: string(bambooSyncSchedulerEnabled) }
      { name: 'DERIVED_ACCESS_READ_ENABLED', value: string(derivedAccessReadEnabled) }
      { name: 'DERIVED_ACCESS_LOGIN_RECONCILE_ENABLED', value: string(derivedAccessLoginReconcileEnabled) }
      { name: 'DERIVED_ACCESS_SYNC_RECONCILE_ENABLED', value: string(derivedAccessSyncReconcileEnabled) }
      { name: 'CONTENT_STORAGE_BACKEND', value: 'azure' }
      { name: 'AZURE_STORAGE_ACCOUNT_NAME', value: storageAccountName }
      { name: 'AZURE_STORAGE_CONTAINER_NAME', value: blobContainerName }
      { name: 'SCM_DO_BUILD_DURING_DEPLOYMENT', value: 'true' }
      { name: 'WEBSITE_HEALTHCHECK_MAXPINGFAILURES', value: '2' }
      { name: 'WEBSITE_HTTPLOGGING_RETENTION_DAYS', value: '7' }
    ]
  }
}

module webApp 'modules/webApp.bicep' = {
  name: 'web-${suffix}'
  params: {
    name: webAppName
    location: location
    appServicePlanId: plan.outputs.planId
    linuxFxVersion: 'NODE|22-lts'
    appCommandLine: 'node server.js'
    healthCheckPath: ''
    alwaysOn: false
    enableSystemIdentity: false
    vnetIntegrationSubnetId: network.outputs.appSvcSubnetId
    tags: tags
    appSettings: concat([
      { name: 'NEXT_PUBLIC_API_BASE_URL', value: apiBaseUrl }
      { name: 'NEXT_PUBLIC_ENTRA_TENANT_ID', value: entraTenantId }
      { name: 'NEXT_PUBLIC_ENTRA_CLIENT_ID', value: entraFrontendClientId }
      // MUST be the full "api://<appId>/<scope>" URI - MSAL's scope
      // request silently fails (infinite "Sign in required" loop, no
      // visible error) if given just the bare scope name. Do not
      // "simplify" this back to entraRequiredScope.
      { name: 'NEXT_PUBLIC_ENTRA_API_SCOPE', value: '${entraAcceptedAudiences}/${entraRequiredScope}' }
      { name: 'PORT', value: '8080' }
      // 'false': the frontend is deployed as a pre-built Next.js standalone
      // bundle (node_modules already vendored) - Oryx re-running npm
      // install/build against that package hangs/is wrong. UAT's live app
      // setting already carries 'false' (patched there after hitting this
      // exact hang); this template previously said 'true', a template/live
      // drift caught during the prod rollout - fixed here to match.
      { name: 'SCM_DO_BUILD_DURING_DEPLOYMENT', value: 'false' }
      { name: 'WEBSITE_HTTPLOGGING_RETENTION_DAYS', value: '7' }
    ], enableAppInsights ? [
      { name: 'APPLICATIONINSIGHTS_CONNECTION_STRING', value: appInsights.?outputs.connectionString ?? '' }
      { name: 'ApplicationInsightsAgent_EXTENSION_VERSION', value: '~3' }
      { name: 'XDT_MicrosoftApplicationInsights_Mode', value: 'recommended' }
    ] : [])
  }
}

// NOTE: the API app's managed identity needs "Key Vault Secrets User" on
// keyVault to resolve @Microsoft.KeyVault() references. The deploying
// identity (sa-paymentslip@dijitalteam.com) does not hold
// Microsoft.Authorization/roleAssignments/write, so this grant is NOT made
// here — see infra/POST_DEPLOY_RBAC.md for the exact command to run
// afterward with an identity that has User Access Administrator/Owner.

output vnetId string = network.outputs.vnetId
output planId string = plan.outputs.planId
output keyVaultUri string = keyVault.outputs.vaultUri
output storageAccountName string = storage.outputs.storageAccountName
output sqlServerFqdn string = sql.outputs.serverFqdn
output apiAppPrincipalId string = apiApp.outputs.principalId
output apiDefaultHostName string = apiApp.outputs.defaultHostName
output webDefaultHostName string = webApp.outputs.defaultHostName
