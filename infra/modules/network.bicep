@description('Name of the virtual network')
param vnetName string

@description('Azure region')
param location string

@description('VNet address space, e.g. 10.31.0.0/16')
param addressPrefix string

@description('App Service integration subnet address prefix, e.g. 10.31.1.0/27')
param appSvcSubnetPrefix string

@description('Private endpoint subnet address prefix, e.g. 10.31.2.0/27')
param privateEndpointSubnetPrefix string

@description('Name of the App Service integration subnet')
param appSvcSubnetName string

@description('Name of the private endpoint subnet')
param privateEndpointSubnetName string

param tags object

resource vnet 'Microsoft.Network/virtualNetworks@2023-11-01' = {
  name: vnetName
  location: location
  tags: tags
  properties: {
    addressSpace: {
      addressPrefixes: [
        addressPrefix
      ]
    }
    subnets: [
      {
        name: appSvcSubnetName
        properties: {
          addressPrefix: appSvcSubnetPrefix
          delegations: [
            {
              name: 'appServiceDelegation'
              properties: {
                serviceName: 'Microsoft.Web/serverFarms'
              }
            }
          ]
          serviceEndpoints: [
            { service: 'Microsoft.Sql' }
            { service: 'Microsoft.Storage' }
          ]
        }
      }
      {
        name: privateEndpointSubnetName
        properties: {
          addressPrefix: privateEndpointSubnetPrefix
        }
      }
    ]
  }
}

output vnetId string = vnet.id
output appSvcSubnetId string = vnet.properties.subnets[0].id
output privateEndpointSubnetId string = vnet.properties.subnets[1].id
