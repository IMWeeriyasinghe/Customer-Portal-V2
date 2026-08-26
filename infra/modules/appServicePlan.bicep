@description('Name of the App Service Plan')
param name string

@description('Azure region')
param location string

@description('SKU name, e.g. B1')
param skuName string = 'B1'

@description('SKU tier, e.g. Basic')
param skuTier string = 'Basic'

@description('Number of worker instances')
param capacity int = 1

param tags object

resource plan 'Microsoft.Web/serverfarms@2023-12-01' = {
  name: name
  location: location
  tags: tags
  sku: {
    name: skuName
    tier: skuTier
    capacity: capacity
  }
  kind: 'linux'
  properties: {
    reserved: true
  }
}

output planId string = plan.id
