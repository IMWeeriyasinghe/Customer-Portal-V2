using 'main.bicep'

param environmentName = 'uat'
param location = 'southeastasia'
param resourceGroupName = 'rg-dt-next-customer-portal-uat'

// NOTE: Owner access for Madushanka.Weeriyasinghe@dijitalteam.com
// (objectId c917def8-ce81-4a38-a541-6f3fd1f21347) is granted post-deploy —
// see infra/POST_DEPLOY_RBAC.md — since the deploying identity lacks
// Microsoft.Authorization/roleAssignments/write.

param projectToken = 'dt-next-customer-portal'

// Networking — separate range from Dev's 10.30.0.0/16 to avoid any future overlap
param vnetAddressPrefix = '10.31.0.0/16'
param appSvcSubnetPrefix = '10.31.1.0/27'
param privateEndpointSubnetPrefix = '10.31.2.0/27'

// App Service Plan — approved: dedicated B1 (Phase 2, Option B)
param appServicePlanSkuName = 'B1'
param appServicePlanSkuTier = 'Basic'
param appServicePlanCapacity = 1

// SQL — approved: GP Serverless Gen5, 1 vCore cap, 0.5 min, 60min autopause
// sqlAdminLogin is a non-secret username; sqlAdminPassword is read from an
// environment variable at deploy time so no credential is ever committed to git.
param sqlAdminLogin = 'uatportaladmin'
param sqlAdminPassword = readEnvironmentVariable('UAT_SQL_ADMIN_PASSWORD')
// AAD admin matches Dev's pattern (the deploying service account is its own
// SQL AAD admin) so bootstrap/migration steps never require a second human
// account's involvement. Apply the same pattern for prod.
param sqlAadAdminLogin = 'sa-paymentslip'
param sqlAadAdminObjectId = 'c2d2155f-5573-4b50-ba98-0da8e2032dca'
param sqlSkuName = 'GP_S_Gen5'
param sqlSkuTier = 'GeneralPurpose'
param sqlSkuCapacity = 1
param sqlMinCapacity = '0.5'
param sqlAutoPauseDelayMinutes = 60

// Storage — approved: Standard_LRS
param storageSkuName = 'Standard_LRS'
param blobContainerName = 'portal-announcements'

// Monitoring — approved: minimal App Insights on the web app, 30-day retention
param enableAppInsights = true
param appInsightsRetentionDays = 30

// Entra — UAT-dedicated app registrations created in Phase 5:
//   "Diji Customer Portal API - UAT"  appId 211c01af-96d3-4e1a-ba34-b4818d1b03af
//   "Diji Customer Portal Web - UAT"  appId 94eb0896-8e1c-4ff3-b380-e407e58dfcc5
// No client secrets created (SPA + delegated API, public client flow).
// Admin consent granted for access_as_user and Graph User.Read.
param entraTenantId = '2abce006-6ea2-4675-b39d-33e0a54c46c7'
param entraFrontendClientId = '94eb0896-8e1c-4ff3-b380-e407e58dfcc5'
param entraApiAudience = '211c01af-96d3-4e1a-ba34-b4818d1b03af'
param entraAcceptedAudiences = 'api://211c01af-96d3-4e1a-ba34-b4818d1b03af'
param entraAllowedIssuers = 'https://sts.windows.net/2abce006-6ea2-4675-b39d-33e0a54c46c7/,https://login.microsoftonline.com/2abce006-6ea2-4675-b39d-33e0a54c46c7/v2.0'
// entraRequiredScope stays bare ('access_as_user') - that's the format the
// backend finds in the token's "scp" claim (app/core/security.py). The
// frontend's NEXT_PUBLIC_ENTRA_API_SCOPE, by contrast, is the literal MSAL
// scope request string and MUST be the full "api://<appId>/access_as_user"
// form - a bare name silently breaks MSAL token acquisition (confirmed
// live: caused an infinite "Sign in required" loop with no visible error).
param entraRequiredScope = 'access_as_user'

// App wiring — UAT-only endpoints, never Dev or localhost
param apiBaseUrl = 'https://app-dt-next-customer-portal-api-uat.azurewebsites.net'
param allowedOrigins = 'https://app-dt-next-customer-portal-web-uat.azurewebsites.net'

// BambooHR — writes stay disabled until the Phase 11 approval gate
// NOTE (2026-09-02): live UAT app setting ENABLE_BAMBOO_SYNC_WRITES is
// currently `true` (scheduled LIVE syncs are running every 6h) — this
// param has drifted from the running config and should be reconciled by
// the owner separately; not changed here to keep this PR scoped to the
// derived-access rollout.
param bambooCompanyDomain = 'dijitalteam'
param bambooSyncSchedulerEnabled = true
param enableBambooSyncWrites = false

// Derived Business Partner / Client Manager access — see
// docs/DERIVED_ACCESS_ROLLOUT.md.
// Approved business rule (owner, 2026-09-02): BambooHR "Reports To" /
// Reporting Manager / Supervisor == Portal Business Partner; BP access
// is derived from that relationship (employee-level only). Client
// Manager stays a separate BambooHR Client Details relationship, team-
// scoped.
// Approved rollout target for every environment: `true` for all three.
// Current UAT runtime values are `false` (verified 2026-09-02); each
// flips as UAT's staged activation completes and is verified:
//   1) DERIVED_ACCESS_SYNC_RECONCILE_ENABLED  -> after a reviewed dry-run + one LIVE sync
//   2) DERIVED_ACCESS_READ_ENABLED            -> after materialised-scope verification
//   3) DERIVED_ACCESS_LOGIN_RECONCILE_ENABLED -> after login-reconcile verification
param derivedAccessReadEnabled = false
param derivedAccessLoginReconcileEnabled = false
param derivedAccessSyncReconcileEnabled = false
