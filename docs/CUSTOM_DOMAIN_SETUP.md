# Custom domain configuration — Customer Portal V2

Records how each environment's public hostname on `dijitalteam.com` is wired to its
Azure frontend Web App: DNS, hostname binding, TLS certificate, Entra redirect URIs,
and API CORS. Completed 2026-09-01. Update this file whenever any of these change.

## Hostnames

| Environment | Custom hostname | Frontend Web App | Resource group |
|---|---|---|---|
| Dev | `customerportal-dev.dijitalteam.com` | `app-dt-next-customer-portal-web-dev` | `rg-dt-next-customer-portal-dev` |
| UAT | `customerportal-uat.dijitalteam.com` | `app-dt-next-customer-portal-web-uat` | `rg-dt-next-customer-portal-uat` |
| Production | `customerportal.dijitalteam.com` | `app-dt-next-customer-portal-web-prod` | `rg-dt-next-customer-portal-prod` |

API App Services (`app-dt-next-customer-portal-api-{dev,uat,prod}`) are **not** bound to
any custom hostname — the frontend is the only public-facing app; browsers only ever
navigate to the custom domain, and it calls the API's own `.azurewebsites.net` origin
(see `NEXT_PUBLIC_API_BASE_URL` per environment, unchanged by this work).

## DNS (Cloudflare, `dijitalteam.com` zone — DNS Only, not proxied)

Per hostname: one `CNAME` → the frontend Web App's default `.azurewebsites.net` hostname,
and one `asuid.<hostname>` `TXT` record carrying the subscription's domain-verification ID
(same value for all three — `customDomainVerificationId` is per-subscription, not
per-app). Both were already present before this change (added by the Cloudflare
administrator) and were verified via public DNS-over-HTTPS to point at the correct
environment and match Azure's expected verification ID before any Azure change was made.
Proxy status: DNS Only throughout (never switched to Cloudflare-proxied — Azure's hostname
binding and managed-certificate issuance both require the CNAME to resolve directly to
the App Service).

## Per-environment status (as of 2026-09-01)

| | Dev | UAT | Production |
|---|---|---|---|
| Hostname binding | ✅ Bound (`Verified`), default `.azurewebsites.net` host preserved | ✅ Bound (`Verified`), default host preserved | ✅ Bound (`Verified`), default host preserved |
| Certificate | ✅ App Service Managed Certificate (free), exact-match SAN, issuer GeoTrust TLS RSA CA G1, expires 2027-03-01, **Azure auto-renews — no manual action** | ✅ same | ✅ same |
| SSL binding | ✅ SNI SSL, thumbprint bound to the custom hostname only | ✅ same | ✅ same |
| HTTPS Only | ✅ Already enabled before this change; unaffected | ✅ | ✅ |
| Entra frontend app | `Diji Customer Portal Web - Dev` (`b199ccac-…`) — SPA redirect URIs now: custom domain + existing `.azurewebsites.net` + `localhost:3000` (dev), all preserved | `Diji Customer Portal Web - UAT` (`94eb0896-…`) — SPA redirect URIs: custom domain + existing `.azurewebsites.net`, preserved | `Diji Customer Portal Web - Prod` (`5dfca248-…`) — SPA redirect URIs: custom domain + existing `.azurewebsites.net`, preserved |
| API CORS / origins | `ALLOWED_ORIGINS` app setting on `app-dt-next-customer-portal-api-dev` now lists the existing default origin **and** `https://customerportal-dev.dijitalteam.com`, comma-separated | same pattern on `-api-uat` | same pattern on `-api-prod` |
| Verification | HTTP→HTTPS 301; HTTPS 200; cert CN exact match; no cross-environment redirect; default host still 200; `/health/ready` 200 db ok; CORS preflight from the custom origin → `200` with matching `Access-Control-Allow-Origin`; unauthenticated protected endpoint → `401` (not 500); served bundle contains only its own API host + Entra client ID, zero cross-env leakage. All performed 2026-09-01. | same, 2026-09-01 | same, 2026-09-01 |

Only the SPA platform's `redirectUris` were changed on each frontend app registration —
no Web-platform redirect URI or separate logout URI exists in any registration (the
frontend's MSAL config, `apps/web/lib/msal.ts`, sets `redirectUri: window.location.origin`
and calls `logoutRedirect()` with no explicit `postLogoutRedirectUri`, so sign-out reuses
the same SPA redirect URI list — nothing extra to register). Tenant ID, client IDs, API
scopes/audiences and credentials were not touched on any registration. API-side Azure
"CORS" blade was confirmed empty/unused on all three environments — origin control is
entirely the FastAPI app's own `ALLOWED_ORIGINS` setting
(`apps/api/app/core/config.py` → `CORSMiddleware`), so that setting, not the Azure CORS
blade, is what was changed.

## Outstanding — browser-only verification

Not done as part of this change (needs a real signed-in browser session; no bearer
token was requested or pasted into chat, per instruction):

- Complete an interactive Entra sign-in at each custom hostname and confirm it lands
  back on the same custom hostname with no `AADSTS50011` redirect-URI-mismatch error.
- General smoke pass (Dashboard, News carousel, Assigned Team, Leave, Admin/View-As,
  Business Partner role label, brand-to-Dashboard link) at each custom hostname —
  same checklist already outstanding from prior sessions, now also to be run against
  the custom domain in addition to the `.azurewebsites.net` host.

## Not in scope / not touched by this change

Application code deployment, database/schema/data, BambooHR sync execution or its
scheduler/write flags, Derived Access flags, any existing Azure default hostname or
redirect URI/CORS origin (all preserved, none removed), Cloudflare proxy status, any
paid/external certificate (App Service Managed Certificates are free — no purchase was
needed or made), and no secret, credential, TXT value, or certificate material was
printed or committed.
