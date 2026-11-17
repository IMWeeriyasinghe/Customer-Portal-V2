@description('Storage account name (must be globally unique, lowercase, no dashes)')
param name string

@description('Azure region')
param location string

@description('Storage SKU, e.g. Standard_LRS')
param skuName string = 'Standard_LRS'

@description('Blob container name')
param containerName string

@description('Private container for Client Services documents (v2.16.0). Kept separate from the announcement container so the any-authenticated-user media proxy can never serve a client document.')
param clientDocumentsContainerName string = 'portal-client-documents'

@description('Resource ID of the App Service integration subnet allowed via service endpoint')
param allowedSubnetId string

param tags object

resource sa 'Microsoft.Storage/storageAccounts@2023-05-01' = {
  name: name
  location: location
  tags: tags
  kind: 'StorageV2'
  sku: {
    name: skuName
  }
  properties: {
    minimumTlsVersion: 'TLS1_2'
    supportsHttpsTrafficOnly: true
    allowBlobPublicAccess: false
    allowSharedKeyAccess: true
    networkAcls: {
      defaultAction: 'Deny'
      bypass: 'AzureServices'
      virtualNetworkRules: [
        {
          id: allowedSubnetId
          action: 'Allow'
        }
      ]
    }
  }
}

resource blobService 'Microsoft.Storage/storageAccounts/blobServices@2023-05-01' = {
  parent: sa
  name: 'default'
}

resource container 'Microsoft.Storage/storageAccounts/blobServices/containers@2023-05-01' = {
  parent: blobService
  name: containerName
  properties: {
    publicAccess: 'None'
  }
}

resource clientDocumentsContainer 'Microsoft.Storage/storageAccounts/blobServices/containers@2023-05-01' = {
  parent: blobService
  name: clientDocumentsContainerName
  properties: {
    publicAccess: 'None'
  }
}

output storageAccountId string = sa.id
output storageAccountName string = sa.name
