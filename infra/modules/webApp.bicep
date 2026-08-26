@description('Name of the Web App')
param name string

@description('Azure region')
param location string

@description('Resource ID of the App Service Plan')
param appServicePlanId string

@description('Linux runtime stack, e.g. NODE|22-lts or PYTHON|3.13')
param linuxFxVersion string

@description('Startup command, empty string for default')
param appCommandLine string = ''

@description('Health check path, empty string to disable')
param healthCheckPath string = ''

param alwaysOn bool = false

@description('Enable a system-assigned managed identity')
param enableSystemIdentity bool = false

@description('Resource ID of the App Service VNet integration subnet')
param vnetIntegrationSubnetId string

@description('App settings as an array of {name, value} objects')
param appSettings array = []

@description('Allowed CORS origins; empty array disables the CORS block')
param corsAllowedOrigins array = []

param tags object

resource site 'Microsoft.Web/sites@2023-12-01' = {
  name: name
  location: location
  tags: tags
  kind: 'app,linux'
  identity: enableSystemIdentity ? {
    type: 'SystemAssigned'
  } : {
    type: 'None'
  }
  properties: {
    serverFarmId: appServicePlanId
    httpsOnly: true
    virtualNetworkSubnetId: vnetIntegrationSubnetId
    keyVaultReferenceIdentity: enableSystemIdentity ? 'SystemAssigned' : null
    siteConfig: {
      linuxFxVersion: linuxFxVersion
      appCommandLine: appCommandLine
      alwaysOn: alwaysOn
      healthCheckPath: empty(healthCheckPath) ? null : healthCheckPath
      minTlsVersion: '1.2'
      ftpsState: 'Disabled'
      http20Enabled: true
      vnetRouteAllEnabled: true
      appSettings: appSettings
      cors: empty(corsAllowedOrigins) ? null : {
        allowedOrigins: corsAllowedOrigins
      }
    }
  }
}

output principalId string = enableSystemIdentity ? site.identity.principalId : ''
output defaultHostName string = site.properties.defaultHostName
output siteId string = site.id
