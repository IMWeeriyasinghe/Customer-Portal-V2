Post-deploy RBAC for UAT

The deploying identity (`sa-paymentslip@dijitalteam.com`) holds only
**Contributor** on the subscription, not **Owner** / **User Access
Administrator**, so it cannot create role assignments. `infra/main.bicep`
therefore deploys everything except the two grants below. Run these with an
account that does hold Owner or User Access Administrator (e.g.
Madushanka.Weeriyasinghe@dijitalteam.com, once granted Owner by the first
command below run from an account that already has it) after the Phase 4
deployment completes.

## 1. Owner on the UAT resource group, for Madushanka.Weeriyasinghe@dijitalteam.com

```
az role assignment create \
  --assignee-object-id c917def8-ce81-4a38-a541-6f3fd1f21347 \
  --assignee-principal-type User \
  --role "Owner" \
  --scope "/subscriptions/7d97cf51-ba0a-4dca-ace4-9d0be5792ace/resourceGroups/rg-dt-next-customer-portal-uat"
```

## 2. Key Vault Secrets User for the API app's managed identity

Get the API app's principal ID from the deployment output (`apiAppPrincipalId`
in `resources.bicep`, or `az webapp identity show -n app-dt-next-customer-portal-api-uat -g rg-dt-next-customer-portal-uat --query principalId -o tsv`), then:

```
az role assignment create \
  --assignee-object-id <API_APP_PRINCIPAL_ID> \
  --assignee-principal-type ServicePrincipal \
  --role "Key Vault Secrets User" \
  --scope "/subscriptions/7d97cf51-ba0a-4dca-ace4-9d0be5792ace/resourceGroups/rg-dt-next-customer-portal-uat/providers/Microsoft.KeyVault/vaults/kv-dt-next-portal-uat"
```

Without step 2, the API app's `@Microsoft.KeyVault(...)` app-setting
references for `DATABASE_URL` and `BAMBOO_API_KEY` will not resolve and the
app will fail to start correctly — verify resolution (Phase 6) only after
this grant is made.

## 3. Key Vault Secrets Officer for sa-paymentslip@dijitalteam.com (so the agent can write the UAT secrets)

Confirmed by direct test: the deploying identity also has no Key Vault
data-plane role (RBAC-only vault, `ForbiddenByRbac` on
`secrets/readMetadata`). To let the agent populate `database-url` and
`bamboo-api-key` in Phase 6/7, grant it Secrets Officer (write) — narrower
than Owner/Contributor, still least-privilege for the task at hand:

```
az role assignment create \
  --assignee-object-id c2d2155f-5573-4b50-ba98-0da8e2032dca \
  --assignee-principal-type ServicePrincipal \
  --role "Key Vault Secrets Officer" \
  --scope "/subscriptions/7d97cf51-ba0a-4dca-ace4-9d0be5792ace/resourceGroups/rg-dt-next-customer-portal-uat/providers/Microsoft.KeyVault/vaults/kv-dt-next-portal-uat"
```

Alternatively, you can set the two secrets yourself once you have Owner (via
step 1) and skip granting this to the service account.
