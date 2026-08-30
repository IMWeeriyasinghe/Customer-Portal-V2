Post-deploy RBAC for Prod

The deploying identity (`sa-paymentslip@dijitalteam.com`) holds only
**Contributor** on the subscription, not **Owner** / **User Access
Administrator**, so it cannot create role assignments. `infra/main.bicep`
therefore deploys everything except the two grants below. Run these with an
account that does hold Owner or User Access Administrator (e.g.
Madushanka.Weeriyasinghe@dijitalteam.com, once granted Owner by the first
command below run from an account that already has it) after the Phase 4
deployment completes.

Deployment ID for reference:
`/subscriptions/7d97cf51-ba0a-4dca-ace4-9d0be5792ace/providers/Microsoft.Resources/deployments/prod-deploy-20260826163720`

## 1. Owner on the prod resource group, for Madushanka.Weeriyasinghe@dijitalteam.com

Optional — mirrors UAT where this was deferred at the owner's request. Run
only if broader portal access to the prod RG is wanted:

```
az role assignment create \
  --assignee-object-id c917def8-ce81-4a38-a541-6f3fd1f21347 \
  --assignee-principal-type User \
  --role "Owner" \
  --scope "/subscriptions/7d97cf51-ba0a-4dca-ace4-9d0be5792ace/resourceGroups/rg-dt-next-customer-portal-prod"
```

## 2. Key Vault Secrets User for the API app's managed identity

API app's principal ID (already retrieved):
`b6b9b46d-d537-4dd8-8fe1-c4c10e245907`
(also obtainable via `az webapp identity show -n app-dt-next-customer-portal-api-prod -g rg-dt-next-customer-portal-prod --query principalId -o tsv`)

```
az role assignment create \
  --assignee-object-id b6b9b46d-d537-4dd8-8fe1-c4c10e245907 \
  --assignee-principal-type ServicePrincipal \
  --role "Key Vault Secrets User" \
  --scope "/subscriptions/7d97cf51-ba0a-4dca-ace4-9d0be5792ace/resourceGroups/rg-dt-next-customer-portal-prod/providers/Microsoft.KeyVault/vaults/kv-dt-next-portal-prod"
```

Without this grant, the API app's `@Microsoft.KeyVault(...)` app-setting
references for `DATABASE_URL` and `BAMBOO_API_KEY` will not resolve and the
app will fail to start correctly — verify resolution (Phase 7) only after
this grant is made.

## 3. Key Vault Secrets Officer for sa-paymentslip@dijitalteam.com (so the agent can write the prod secrets)

Same restriction as UAT: the deploying identity has no Key Vault data-plane
role (RBAC-only vault, `ForbiddenByRbac` on `secrets/readMetadata`). To let
the agent populate `database-url` and `bamboo-api-key` in Phase 7, grant it
Secrets Officer (write) — narrower than Owner/Contributor, still
least-privilege for the task at hand:

```
az role assignment create \
  --assignee-object-id c2d2155f-5573-4b50-ba98-0da8e2032dca \
  --assignee-principal-type ServicePrincipal \
  --role "Key Vault Secrets Officer" \
  --scope "/subscriptions/7d97cf51-ba0a-4dca-ace4-9d0be5792ace/resourceGroups/rg-dt-next-customer-portal-prod/providers/Microsoft.KeyVault/vaults/kv-dt-next-portal-prod"
```

Alternatively, set the two secrets yourself once you have Owner (via step 1)
and skip granting this to the service account.
