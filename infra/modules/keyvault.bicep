@description('Key Vault name')
param name string

@description('Azure region')
param location string

@description('AAD tenant ID')
param tenantId string

@description('Enable purge protection (cannot be disabled once set; recommended for anything holding real secrets)')
param enablePurgeProtection bool = true

param tags object

resource vault 'Microsoft.KeyVault/vaults@2023-07-01' = {
  name: name
  location: location
  tags: tags
  properties: {
    sku: {
      family: 'A'
      name: 'standard'
    }
    tenantId: tenantId
    enableRbacAuthorization: true
    enableSoftDelete: true
    softDeleteRetentionInDays: 90
    enablePurgeProtection: enablePurgeProtection ? true : null
    publicNetworkAccess: 'Enabled'
    accessPolicies: []
  }
}

output vaultId string = vault.id
output vaultUri string = vault.properties.vaultUri
