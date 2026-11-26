# Branded Merchandise catalogue (v2.20.0)

Management maintains the products customers can request under **Client Services → Merchandise Requests → Branded
Merchandise**. It is deliberately not an e-commerce engine: there are no prices, stock, carts, payments or fulfilment.

## Decisions

| Topic | Decision | Why |
|---|---|---|
| Category transition | `t_shirt` is retired for **new** requests and replaced by `branded_merchandise`. Historic `t_shirt` rows keep their key, label ("T-Shirt") and size/colour/design details. | Historic records must not change meaning; nothing is re-mapped to a product. |
| Schema | `merchandise_products` holds the option lists (sizes, colours) and measurements as validated JSON. `merchandise_variants` holds each requestable size/colour combination. `merchandise_product_images` and `merchandise_request_artworks` hold file metadata. Requests gain `product_id`, `variant_id` and an immutable `product_snapshot`. | This is the lightest normalised design that allows explicit allowed combinations and frozen history. |
| No option | `size`/`colour` are `""`, never NULL. The uniqueness constraint is on (product, size, colour). | SQLite and Azure SQL treat NULL uniqueness differently, so `""` keeps duplicate rejection identical on both. |
| Measurements | Measurements are always centimetres. Field names are product-specific (e.g. "Open diameter"). Values are stored per size, or per product when it has no sizes, plus optional overrides per variant. | Only values Management entered are shown; nothing is invented or filled in. |
| Lifecycle | `DRAFT → PUBLISHED ⇄ UNPUBLISHED → ARCHIVED` (restore → `UNPUBLISHED`). | Products are never deleted: variants and products referenced by requests stay. |
| Publish rule | A product must have at least one available variant, unless the whole product is explicitly marked unavailable. A published product must stay requestable while edited. | Customers never see a product that cannot be requested unless it is clearly marked unavailable. |
| Variant removal | A requested variant cannot be removed or have its size/colour changed; it can only be marked unavailable. | History keeps pointing at real rows. |
| Request validation | Product published and available, variant belongs to it and is available. This is checked **at submission** and returns 409 with a customer-readable message. A replay of the same idempotency key settles as originally recorded. | Availability changes between page load and submit are handled safely, never silently converted. |
| Storage | Two new private containers in the existing account: `portal-merchandise-images` and `portal-merchandise-artwork`. They are separate from announcements and client documents, and each has its own access policy. Validation at startup refuses shared names. | Product images are shown to every merchandise-eligible customer, while artwork is confidential to the client and staff, so the stores must not share an access path. |
| Image delivery | Images are served only through `GET /api/v1/merchandise/catalogue/images/{id}?v=<sha>`, available to catalogue managers (any image) and to View-As-aware merchandise-eligible identities (published products only); everyone else gets 404. Responses use `Cache-Control: private, max-age=86400`, and the URL changes when an image is replaced. | No blob or SAS URL ever reaches a browser. |
| Image validation | JPEG, PNG or WebP only. The extension, the declared type and the magic bytes must all agree. Images are limited to 5 MB and 6000 px per side; dimensions are read from the header without decoding. | This adds no image library dependency. |
| Write order | The blob is written first, then the row is committed; the new blob is removed if the commit fails. A replaced or removed object is deleted after commit, and a failed delete is logged. | Metadata never points at a missing file. |
| Artwork | Artwork is optional for Branded Merchandise only: PNG, JPEG or PDF, up to 10 MB. It is bound to the uploader and one of their eligible clients, and attached on submit. At most 10 unattached files per user; unattached files older than 24 h are swept on the next upload (no scheduler needed). Staff download it from the request log (`merchandise_requests.view`). | The HubSpot ticket names the file and points to the portal, never a storage URL. |
| Permissions | `merchandise_catalogue.view` (list and preview, including drafts) and `merchandise_catalogue.manage` (every write). Both are Management keys granted to Portal Administrator. | These keys grant no customer relationship or submission right. |
| View-As | Browse, select and inspect are allowed. Submission and artwork upload are refused by the API (403). | The existing `require_no_active_view_as` guard is unchanged. |

## Not included

- Prices, stock levels, reservations, carts, payment or fulfilment.
- Customer access to uploaded artwork after submission.
