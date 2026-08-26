@description('SQL logical server name')
param serverName string

@description('SQL database name')
param databaseName string

@description('Azure region')
param location string

@description('SQL admin login (SQL authentication)')
param sqlAdminLogin string

@secure()
@description('SQL admin password (SQL authentication)')
param sqlAdminPassword string

@description('AAD admin display name (e.g. an Entra group or user for break-glass access)')
param aadAdminLogin string

@description('AAD admin object ID')
param aadAdminObjectId string

@description('AAD tenant ID')
param aadTenantId string

@description('Database SKU name, e.g. GP_S_Gen5')
param skuName string = 'GP_S_Gen5'

@description('Database SKU tier, e.g. GeneralPurpose')
param skuTier string = 'GeneralPurpose'

@description('Database SKU family, e.g. Gen5')
param skuFamily string = 'Gen5'

@description('vCore capacity')
param skuCapacity int = 1

@description('Serverless min vCores')
param minCapacity string = '0.5'

@description('Serverless auto-pause delay in minutes, -1 to disable')
param autoPauseDelayMinutes int = 60

@description('Max database size in bytes, default 32GB')
param maxSizeBytes int = 34359738368

param tags object

resource server 'Microsoft.Sql/servers@2023-08-01' = {
  name: serverName
  location: location
  tags: tags
  identity: {
    type: 'SystemAssigned'
  }
  properties: {
    administratorLogin: sqlAdminLogin
    administratorLoginPassword: sqlAdminPassword
    minimalTlsVersion: '1.2'
    publicNetworkAccess: 'Enabled'
    administrators: {
      administratorType: 'ActiveDirectory'
      login: aadAdminLogin
      sid: aadAdminObjectId
      tenantId: aadTenantId
      azureADOnlyAuthentication: false
    }
  }
}

resource database 'Microsoft.Sql/servers/databases@2023-08-01' = {
  parent: server
  name: databaseName
  location: location
  tags: tags
  sku: {
    name: skuName
    tier: skuTier
    family: skuFamily
    capacity: skuCapacity
  }
  properties: {
    minCapacity: json(minCapacity)
    autoPauseDelay: autoPauseDelayMinutes
    maxSizeBytes: maxSizeBytes
    requestedBackupStorageRedundancy: 'Local'
  }
}

resource allowAzureServices 'Microsoft.Sql/servers/firewallRules@2023-08-01' = {
  parent: server
  name: 'AllowAllWindowsAzureIps'
  properties: {
    startIpAddress: '0.0.0.0'
    endIpAddress: '0.0.0.0'
  }
}

output serverId string = server.id
output serverFqdn string = server.properties.fullyQualifiedDomainName
output databaseId string = database.id
