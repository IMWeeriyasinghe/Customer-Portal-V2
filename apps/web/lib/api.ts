import { config } from "./config";

/**
 * errorCode distinguishes WHY a request failed - callers must not treat
 * every 401 as "your session expired" (a genuinely different situation
 * from a config error, an invalid audience, a missing scope, or an
 * unknown/deactivated user). "not_signed_in" is synthesized client-side
 * (no auth headers available yet); every other code comes from the
 * backend's structured {error_code, message} 401 body, or is
 * "network_unavailable" when the API couldn't be reached at all.
 */
export type ApiErrorCode =
  | "not_signed_in"
  | "network_unavailable"
  | "not_configured"
  | "invalid_audience"
  | "invalid_issuer"
  | "invalid_token"
  | "expired_token"
  | "missing_scope"
  | "missing_object_id"
  | "malformed_token"
  | "no_matching_key"
  | "jwks_unavailable"
  | "unknown_dev_user"
  | "account_deactivated"
  | "missing_bearer_token"
  // The database is coming back from an idle auto-pause (Azure SQL
  // serverless) - genuinely transient, safe to retry after a few seconds.
  | "database_resuming"
  // POST /admin/view-as 409s (mgmt-ux-viewas item 1): the calling admin
  // already has an active session (view_as_session_active - the caller
  // should offer Continue/Exit/Replace, see ImpersonationSection.tsx), or
  // a concurrent request for the same admin just won a start/replace race
  // (view_as_session_conflict - plain "please retry").
  | "view_as_session_active"
  | "view_as_session_conflict"
  | "unknown";

export class ApiError extends Error {
  status: number;
  errorCode: ApiErrorCode;
  constructor(status: number, message: string, errorCode: ApiErrorCode = "unknown") {
    super(message);
    this.status = status;
    this.errorCode = errorCode;
  }
}

/**
 * Auth headers for a request — either a real Entra bearer token or (dev
 * environments only) the X-Dev-User-Email header. null means "not
 * authenticated yet"; every api.* call fails closed with a 401 in that
 * case rather than silently calling the API unauthenticated.
 */
export type AuthHeaders = Record<string, string> | null;

async function apiFetch<T>(
  path: string,
  auth: AuthHeaders,
  init?: { method?: string; body?: unknown; signal?: AbortSignal }
): Promise<T> {
  if (!auth) {
    throw new ApiError(401, "Not signed in", "not_signed_in");
  }

  let response: Response;
  try {
    response = await fetch(`${config.apiBaseUrl}${path}`, {
      method: init?.method ?? "GET",
      headers: {
        ...auth,
        ...(init?.body ? { "Content-Type": "application/json" } : {}),
      },
      body: init?.body ? JSON.stringify(init.body) : undefined,
      signal: init?.signal,
    });
  } catch (e) {
    // Surface a caller-initiated abort as-is so it can be distinguished from a
    // real network failure.
    if (e instanceof DOMException && e.name === "AbortError") throw e;
    throw new ApiError(0, "Could not reach the API", "network_unavailable");
  }

  if (!response.ok) {
    let message = response.statusText;
    let errorCode: ApiErrorCode = "unknown";
    try {
      const body = await response.json();
      if (body && typeof body.detail === "object" && body.detail) {
        message = body.detail.message ?? message;
        errorCode = (body.detail.error_code as ApiErrorCode) ?? "unknown";
      } else if (typeof body.detail === "string") {
        message = body.detail;
      }
    } catch {
      // response body wasn't JSON — keep statusText
    }
    throw new ApiError(response.status, message, errorCode);
  }

  if (response.status === 204) {
    return undefined as T;
  }

  return response.json() as Promise<T>;
}

/**
 * Like apiFetch, but also surfaces the server-side pagination headers the
 * Management list endpoints emit (X-Total-Count / X-Total-Pages for offset
 * pages, X-Next-Cursor for keyset pages). The body shape is unchanged
 * (still a plain list[X]), so callers that don't need paging keep using
 * apiFetch.
 */
export interface PagedResult<T> {
  items: T[];
  totalCount: number | null;
  totalPages: number | null;
  page: number | null;
  nextCursor: string | null;
}

async function apiFetchPaged<T>(
  path: string,
  auth: AuthHeaders,
  init?: { method?: string; body?: unknown }
): Promise<PagedResult<T>> {
  if (!auth) {
    throw new ApiError(401, "Not signed in", "not_signed_in");
  }
  let response: Response;
  try {
    response = await fetch(`${config.apiBaseUrl}${path}`, {
      method: init?.method ?? "GET",
      headers: { ...auth, ...(init?.body ? { "Content-Type": "application/json" } : {}) },
      body: init?.body ? JSON.stringify(init.body) : undefined,
    });
  } catch {
    throw new ApiError(0, "Could not reach the API", "network_unavailable");
  }
  if (!response.ok) {
    let message = response.statusText;
    let errorCode: ApiErrorCode = "unknown";
    try {
      const body = await response.json();
      if (body && typeof body.detail === "object" && body.detail) {
        message = body.detail.message ?? message;
        errorCode = (body.detail.error_code as ApiErrorCode) ?? "unknown";
      } else if (typeof body.detail === "string") {
        message = body.detail;
      }
    } catch {
      // not JSON
    }
    throw new ApiError(response.status, message, errorCode);
  }
  const num = (h: string): number | null => {
    const v = response.headers.get(h);
    return v == null || v === "" ? null : Number(v);
  };
  const items = (response.status === 204 ? [] : await response.json()) as T[];
  return {
    items,
    totalCount: num("X-Total-Count"),
    totalPages: num("X-Total-Pages"),
    page: num("X-Page"),
    nextCursor: response.headers.get("X-Next-Cursor") || null,
  };
}

/** Multipart request with arbitrary fields + an optional file (POST or PUT). */
async function apiMultipart<T>(
  path: string,
  auth: AuthHeaders,
  method: "POST" | "PUT",
  fields: Record<string, string | null | undefined>,
  file?: File,
): Promise<T> {
  if (!auth) {
    throw new ApiError(401, "Not signed in", "not_signed_in");
  }
  const form = new FormData();
  for (const [k, v] of Object.entries(fields)) {
    if (v != null) form.append(k, v);
  }
  if (file) form.append("file", file);
  let response: Response;
  try {
    response = await fetch(`${config.apiBaseUrl}${path}`, { method, headers: { ...auth }, body: form });
  } catch {
    throw new ApiError(0, "Could not reach the API", "network_unavailable");
  }
  if (!response.ok) {
    let message = response.statusText;
    try {
      const body = await response.json();
      if (typeof body.detail === "string") message = body.detail;
    } catch {
      // ignore
    }
    throw new ApiError(response.status, message);
  }
  return response.json() as Promise<T>;
}

/** Authenticated binary GET (a plain <a href> cannot carry the bearer token). */
export interface HelpFeature {
  id: string;
  name: string;
  description: string;
  module: string;
  href: string;
}

export interface HelpLink {
  id: string;
  title: string;
  summary: string;
}

export interface HelpHome {
  access: string;
  categories: {
    id: string;
    label: string;
    articles: (HelpLink & { popular: boolean; workflow: boolean; introduced_in: string })[];
  }[];
  features: HelpFeature[];
}

export interface HelpControl {
  name: string;
  what: string;
  when: string;
  who: string;
  required: string;
  optional: string;
  confirmation: string;
  changes_data: string;
  integration: string;
  notifies: string;
  reversible: string;
  restrictions: string;
  success: string;
  failure: string;
}

export interface HelpFigure {
  id: string;
  alt: string;
  caption: string;
  width: number;
  height: number;
  /** Positions are percentages of the image. */
  callouts: { number: number; label: string; x: number; y: number; width: number; height: number }[];
}

export interface HelpBlock {
  id: string;
  kind: string;
  heading: string;
  paragraphs: string[];
  steps: string[];
  controls: HelpControl[];
  entries: { term: string; detail: string }[];
  figure: HelpFigure | null;
  stages: string[];
}

export interface HelpArticle extends HelpLink {
  access: string;
  category: string;
  category_label: string;
  blocks: HelpBlock[];
  destinations: HelpFeature[];
  related: HelpLink[];
  previous: HelpLink | null;
  next: HelpLink | null;
  introduced_in: string;
  tour_ids: string[];
}

export interface HelpSearchResults {
  access: string;
  results: {
    article_id: string;
    title: string;
    category_label: string;
    block_id: string;
    snippet: string;
    destinations: HelpFeature[];
  }[];
}

export interface HelpTours {
  access: string;
  tours: {
    tour_id: string;
    title: string;
    type: "onboarding" | "release";
    category: "getting-started" | "whats-new" | "team-access" | "leave" | "management";
    listed: boolean;
    steps: {
      id: string;
      target: string;
      heading: string;
      body: string;
      route: string;
      placement: "top" | "bottom" | "left" | "right" | "auto";
      article_id: string;
    }[];
  }[];
}

export interface AssistantSuggestions {
  /** Opaque access fingerprint: a change detector only, never an authorization input. */
  access: string;
  welcome: string;
  suggestions: string[];
}

export interface AssistantReply {
  access: string;
  kind: "answer" | "choices" | "features" | "navigate" | "fallback" | "conversation";
  text: string;
  article_id: string;
  article_title: string;
  block_id: string;
  steps: string[];
  notes: string[];
  figure: HelpFigure | null;
  destinations: HelpFeature[];
  choices: { article_id: string; title: string; summary: string }[];
  features: HelpFeature[];
  follow_ups: string[];
  tour_ids: string[];
  navigate_to: string;
}

export interface HelpDestination {
  access: string;
  id: string;
  href: string;
}

export async function apiFetchBlob(path: string, auth: AuthHeaders): Promise<Blob> {
  if (!auth) {
    throw new ApiError(401, "Not signed in", "not_signed_in");
  }
  let response: Response;
  try {
    response = await fetch(`${config.apiBaseUrl}${path}`, { headers: { ...auth } });
  } catch {
    throw new ApiError(0, "Could not reach the API", "network_unavailable");
  }
  if (!response.ok) {
    let message = response.statusText;
    try {
      const body = await response.json();
      if (typeof body.detail === "string") message = body.detail;
    } catch {
      // ignore
    }
    throw new ApiError(response.status, message);
  }
  return response.blob();
}

export interface ClientDocument {
  id: string;
  title: string;
  description: string | null;
  audience: "client_specific" | "all_clients";
  resource_type: "uploaded_file" | "external_link";
  /** Only present for external_link resources */
  external_url: string | null;
  uploaded_at: string;
  updated_at: string;
  /** Only present for uploaded_file resources */
  size_bytes: number | null;
}

export interface ClientDocumentGroup {
  /** null for the "All Clients" group */
  client_id: string | null;
  client_name: string;
  documents: ClientDocument[];
}

export interface ClientDocumentFilters {
  global_view: boolean;
  clients: { id: string; name: string }[];
}

export interface AdminClientDocument {
  id: string;
  client_id: string | null;
  client_name: string | null;
  title: string;
  description: string | null;
  audience: "client_specific" | "all_clients";
  resource_type: "uploaded_file" | "external_link";
  external_url: string | null;
  /** Only present for uploaded_file resources */
  original_filename: string | null;
  size_bytes: number | null;
  sha256: string | null;
  uploaded_at: string;
  updated_at: string;
  uploaded_by_label: string | null;
  updated_by_label: string | null;
  file_replaced_at: string | null;
}

export type MerchandiseDetailField = "size" | "colour" | "design" | "value" | "message" | "delivery_date";

export interface MerchandiseItem {
  key: string;
  label: string;
  description: string;
  /** Optional category-specific fields this item accepts (v2.19.0). */
  detail_fields?: MerchandiseDetailField[];
}

export interface MerchandiseCatalogue {
  items: MerchandiseItem[];
  eligible_clients: { id: string; name: string }[];
  ticket_mode: "null" | "hubspot";
  /** True during View-As: the form may be inspected but never submitted. */
  read_only?: boolean;
  /** v2.29.0: Portal Super Administrator - the client must be chosen
   *  explicitly for every request; never pre-selected. */
  client_selection_required?: boolean;
  /** v2.20.0: published Branded Merchandise products. */
  products?: CatalogueProduct[];
  artwork_max_bytes?: number;
  artwork_types?: string[];
}

// ---- Branded Merchandise catalogue (v2.20.0) ----
export type ProductStatus = "DRAFT" | "PUBLISHED" | "UNPUBLISHED" | "ARCHIVED";

export interface ProductColour {
  name: string;
  hex?: string | null;
}

export interface ProductImage {
  id: string;
  kind: "photo" | "size_guide";
  /** Authorization-checked app URL (fetch with auth headers). */
  url: string;
  alt_text: string | null;
  width: number;
  height: number;
  size_bytes: number;
  display_order: number;
}

export interface ProductVariant {
  id: string;
  size: string;
  colour: string;
  is_available: boolean;
  sku?: string | null;
  measurements?: Record<string, number> | null;
  in_use?: boolean;
}

export interface CatalogueProduct {
  id: string;
  name: string;
  product_type: string;
  description: string | null;
  status: ProductStatus;
  is_available: boolean;
  sizes: string[];
  colours: ProductColour[];
  measurement_fields: string[];
  /** {size or "" for an unsized product: {field: centimetres}} */
  measurements: Record<string, Record<string, number>>;
  size_note: string | null;
  images: ProductImage[];
  size_guide: ProductImage | null;
  variants: ProductVariant[];
}

export interface AdminProduct extends CatalogueProduct {
  sku: string | null;
  display_order: number;
  created_at: string;
  updated_at: string;
  published_at: string | null;
  archived_at: string | null;
  request_count: number;
  publish_blockers: string[];
}

export interface AdminProductSummary {
  id: string;
  name: string;
  product_type: string;
  status: ProductStatus;
  is_available: boolean;
  primary_image: ProductImage | null;
  variant_count: number;
  available_variant_count: number;
  display_order: number;
  updated_at: string;
}

export interface AdminProductPage {
  items: AdminProductSummary[];
  total: number;
  page: number;
  page_size: number;
}

export interface ProductFieldsInput {
  name?: string;
  product_type?: string;
  description?: string | null;
  sku?: string | null;
  is_available?: boolean;
  display_order?: number;
  sizes?: string[];
  colours?: ProductColour[];
  measurement_fields?: string[];
  measurements?: Record<string, Record<string, number>>;
  size_note?: string | null;
}

export interface VariantInput {
  id?: string;
  size: string;
  colour: string;
  is_available: boolean;
  sku?: string | null;
  measurements?: Record<string, number> | null;
}

export interface MerchandiseArtwork {
  id: string;
  original_filename: string;
  content_type: string;
  size_bytes: number;
}

export interface ProductSnapshot {
  product_name: string;
  product_type: string;
  product_sku?: string | null;
  variant_label: string;
  size: string | null;
  colour: string | null;
  variant_sku?: string | null;
  measurements_cm: Record<string, number>;
}

export type MerchandiseStatus = "PENDING" | "SUBMITTED" | "RECORDED_ONLY" | "FAILED" | "UNCERTAIN";

export interface MerchandiseRequestResult {
  id: string;
  reference: string;
  status: MerchandiseStatus;
  client_id: string;
  item_key: string;
  item_label: string;
  quantity?: number;
  custom_item_name?: string | null;
  details?: Record<string, string>;
  product_snapshot?: ProductSnapshot | null;
  artwork?: MerchandiseArtwork | null;
  submitted_at: string | null;
  created_at: string;
  hubspot_ticket_id: string | null;
  message: string;
}

export interface AdminMerchandiseRequest {
  id: string;
  reference: string;
  status: MerchandiseStatus;
  client_id: string;
  client_name: string;
  item_key: string;
  item_label: string;
  requester_name: string;
  requester_email: string;
  comment: string | null;
  quantity?: number;
  custom_item_name?: string | null;
  details?: Record<string, string>;
  product_id?: string | null;
  variant_id?: string | null;
  product_snapshot?: ProductSnapshot | null;
  artwork?: MerchandiseArtwork | null;
  hubspot_ticket_id: string | null;
  attempt_count: number;
  last_error_code: string | null;
  last_error: string | null;
  environment: string;
  created_at: string;
  submitted_at: string | null;
  last_attempt_at: string | null;
  reconciled_at: string | null;
}

/** v2.21.0 read-only HubSpot configuration check (never includes the credential). */
export interface HubSpotCheckItem {
  check: string;
  status: "PASS" | "WARN" | "FAIL" | "NOT_CONFIGURED";
  detail: string;
}

export interface HubSpotCheck {
  environment: string;
  transport: string;
  test_tickets: boolean;
  link_records: boolean;
  /** Named requesters allowed to create live tickets outside prod (0 = no restriction). */
  live_requesters: number;
  /** True only when every required check passes. */
  ready: boolean;
  checked_at: string;
  checks: HubSpotCheckItem[];
}

export interface AdminMerchandiseRequestPage {
  items: AdminMerchandiseRequest[];
  total: number;
  page: number;
  page_size: number;
}

/** v2.25.1 enriched list item — includes thumbnail, fulfilment stage, HubSpot URL. */
export interface AdminMerchandiseRequestListItem extends AdminMerchandiseRequest {
  thumbnail_url: string | null;
  fulfilment_stage: string | null;
  fulfilment_stage_name: string | null;
  fulfilment_last_sync_at: string | null;
  hubspot_ticket_url: string | null;
  last_attempt_at: string | null;
  reconciled_at: string | null;
}

export interface AdminMerchandiseRequestListPage {
  items: AdminMerchandiseRequestListItem[];
  total: number;
  page: number;
  page_size: number;
}

/** v2.25.5 enriched detail — includes fulfilment timeline and notification events. */
export interface AdminMerchandiseRequestDetailOut extends AdminMerchandiseRequestListItem {
  stage_transitions: StageTransitionOut[];
  notification_events: NotificationEventSummaryOut[];
}

/** v2.25.0 customer-facing request (no internal fields). */
export interface MerchandiseMyRequestOut {
  id: string;
  reference: string;
  status: string;
  client_id: string;
  client_name: string;
  item_key: string;
  item_label: string;
  item_display_name: string;
  quantity: number;
  custom_item_name: string | null;
  comment: string | null;
  product_snapshot: Record<string, string> | null;
  product_name: string | null;
  variant_description: string | null;
  product_thumbnail_url: string | null;
  has_artwork: boolean;
  fulfilment_stage: string | null;
  fulfilment_stage_name: string | null;
  fulfilment_synced_label: string | null;
  created_at: string;
  message: string;
}

export interface MerchandiseMyRequestsPage {
  items: MerchandiseMyRequestOut[];
  next_cursor: string | null;
  total_count: number;
}

export interface StageTransitionOut {
  id: string;
  from_stage: string | null;
  to_stage: string;
  to_stage_name: string | null;
  observed_at: string;
  hubspot_updated_at: string | null;
}

export interface NotificationEventSummaryOut {
  id: string;
  event_type: string;
  status: string;
  sent_at: string | null;
  attempts: number;
  recipient_count: number | null;
}

export interface HubSpotOwner {
  id: string;
  email: string;
  first_name: string;
  last_name: string;
  is_active: boolean;
}

export interface HubSpotOwnerConfig {
  owner_id: string | null;
  owner_name: string | null;
  source: "db" | "env" | "none";
}

export interface HubSpotOwnersOut {
  owners: HubSpotOwner[];
  current_owner_id: string | null;
  current_owner_name: string | null;
  source: "db" | "env" | "none";
}

export interface NotificationConfig {
  recipients: string[];
  initialized: boolean;
}

export interface DirectoryPerson {
  object_id: string;
  display_name: string;
  email: string | null;
  upn: string | null;
  job_title: string | null;
  department: string | null;
  has_photo: boolean;
}

export interface DirectorySearchResult {
  results: DirectoryPerson[];
  query: string;
}

export interface DirectoryOwnerMatch extends DirectoryPerson {
  hubspot_owner_id: string | null;
  hubspot_owner_active: boolean;
  hubspot_match_status: "matched" | "inactive" | "no_match";
}

export interface DirectoryRecipient {
  object_id: string;
  display_name: string;
  email: string | null;
  upn: string | null;
  recipient_type: "person" | "group";
  job_title: string | null;
  department: string | null;
  has_photo: boolean;
  is_unified: boolean;
}

export interface DirectoryRecipientSearchResult {
  results: DirectoryRecipient[];
  query: string;
  group_search_available: boolean;
}

export interface AdminClientDocumentPage {
  items: AdminClientDocument[];
  total: number;
  page: number;
  page_size: number;
}

/** Multipart upload, separate from apiFetch since that always JSON-encodes its body. */
async function apiUpload<T>(path: string, auth: AuthHeaders, file: File): Promise<T> {
  if (!auth) {
    throw new ApiError(401, "Not signed in", "not_signed_in");
  }
  const form = new FormData();
  form.append("file", file);

  let response: Response;
  try {
    response = await fetch(`${config.apiBaseUrl}${path}`, { method: "POST", headers: { ...auth }, body: form });
  } catch {
    throw new ApiError(0, "Could not reach the API", "network_unavailable");
  }

  if (!response.ok) {
    let message = response.statusText;
    try {
      const body = await response.json();
      if (typeof body.detail === "string") message = body.detail;
    } catch {
      // ignore
    }
    throw new ApiError(response.status, message);
  }
  return response.json() as Promise<T>;
}

export interface ClientRelationship {
  client_id: string;
  assignment_type: string;
  manager_scope: string | null;
  // "PORTAL" for an admin/pre-assignment grant, "DERIVED_BAMBOOHR" for an
  // automatically derived Client Manager relationship.
  source?: "PORTAL" | "DERIVED_BAMBOOHR";
}

export interface ViewingAs {
  session_id: string;
  actor_email: string;
  actor_display_name: string;
  target_email: string;
  target_display_name: string;
  expires_at: string;
  // True for a Task 5 pre-login preview (the target has never signed in -
  // there is no real `users` row behind this session). The banner must
  // render a visually distinct "Preview - not yet signed in" state,
  // never identical to an ordinary View-As session.
  is_prospective: boolean;
}

export interface Me {
  // Null only while viewing_as.is_prospective is true - a preview target
  // has never signed in, so no real user id exists for it yet.
  user_id: string | null;
  email: string;
  display_name: string;
  is_portal_admin: boolean;
  client_relationships: ClientRelationship[];
  visible_client_count: number;
  visible_employee_count: number;
  // Distinct CURRENT clients represented by the caller's visible
  // employees - contextual only, never a client-level authorization
  // grant. Equals visible_client_count in practice for a Client User/
  // Manager/Diji CS; it's the only non-zero "Total Clients" signal a pure
  // Business Partner (visible_client_count=0 by design) has. Never use
  // this to enable a client_id filter - it is not scope the caller can
  // act on.
  represented_client_count: number;
  // Role/assignment-type derived label bucket, never cardinality-derived
  // - "all" (Portal Admin), "org_wide" (Organisation-wide Viewer: every
  // EXTERNAL client, internal bench excluded - counts are an external-only
  // span, not raw active totals), "assigned" (Diji CS), "client" (Client
  // User/Client Manager, any relationship count), "employee" (Business Partner).
  client_scope_kind: "all" | "org_wide" | "assigned" | "client" | "employee";
  // True when the caller holds at least one active derived Business
  // Partner grant (employee-level visibility from BambooHR Reports-To).
  is_business_partner: boolean;
  // Non-null only when THIS request's X-View-As-Session header resolved
  // to an active session - drives the persistent "Viewing as" banner.
  viewing_as: ViewingAs | null;
  // Granular RBAC (architecture plan). `roles`: the assignable function-role
  // keys the caller holds (e.g. "org_wide_viewer", "portal_content_editor")
  // - never includes the implicit "portal_user" baseline persona; includes
  // "portal_administrator" whenever the legacy is_portal_admin flag applies.
  // `permissions`: every permission key held, baseline included. Optional in
  // the type so a stale cached response / older server still parses; the UI
  // treats a missing value as an empty list (deny by default).
  roles?: string[];
  permissions?: string[];
  // This request's application-session id (user_sessions.id), when session
  // auditing resolved one. The SPA stores it and sends it back as
  // X-App-Session so signOut() ends exactly this session.
  app_session_id?: string | null;
  // Client Services the (View-As-aware) identity may use: service key ->
  // eligible client ids. Computed by the API with the exact rule its
  // endpoints enforce; absent/empty = not available (hide it). Optional so
  // an older API build still parses.
  client_services?: Partial<Record<ClientServiceKey, string[]>>;
  /** True during View-As: services are shown for inspection only (writes are refused server-side). */
  client_services_read_only?: boolean;
  /**
   * Team Member Leave Approval (v2.28.0): the signed-in user may approve or
   * reject Front of House team members' leave. Always false during View-As.
   * Optional so an older API build still parses (absent = hidden).
   */
  can_approve_leave?: boolean;
}

export type ClientServiceKey = "brochures" | "merchandise";

// Permission keys the UI gates on. Mirrors app/models/rbac.py's catalogue.
export const PERMISSIONS = {
  dashboardContentView: "dashboard_content.view",
  dashboardContentManage: "dashboard_content.manage",
  syncView: "sync.view",
  syncRun: "sync.run",
  operationalAuditView: "operational_audit.view",
  securityAuditView: "security_audit.view",
  impersonationUse: "impersonation.use",
  accessManage: "access.manage",
  // Granular successors to access.manage (v2.5.0) - access.manage itself
  // stays valid on every endpoint during the transition; these are additive.
  accessUsersView: "access_users.view",
  accessUsersManage: "access_users.manage",
  accessRelationshipsView: "access_relationships.view",
  accessRelationshipsManage: "access_relationships.manage",
  accessEffectiveView: "access_effective.view",
  // Not independently grantable (see the backend's NON_GRANTABLE_PERMISSIONS)
  // - included here only so portal_administrator's own permission set and
  // any route-gate checks resolve correctly. Never offered as a checkbox.
  accessEffectiveManage: "access_effective.manage",
  preassignmentsView: "preassignments.view",
  preassignmentsManage: "preassignments.manage",
  teamAssignmentsManage: "team_assignments.manage",
  // Granular Team Visibility successors (v2.10.0) - team_assignments.manage
  // stays valid on every endpoint during the transition; these are additive.
  accessLookupView: "access_lookup.view",
  teamAssignmentsView: "team_assignments.view",
  teamAssignmentsManageAssignments: "team_assignments.manage_assignments",
  teamAssignmentsManageExclusions: "team_assignments.manage_exclusions",
  derivedAccessView: "derived_access.view",
  derivedAccessManage: "derived_access.manage",
  dataExplorerView: "data_explorer.view",
  portalInvitationsManage: "portal_invitations.manage",
  portalInvitationsTestDelivery: "portal_invitations.test_delivery",
  clientDocumentsView: "client_documents.view",
  clientDocumentsManage: "client_documents.manage",
  merchandiseRequestsSubmit: "merchandise_requests.submit",
  merchandiseRequestsView: "merchandise_requests.view",
  merchandiseCatalogueView: "merchandise_catalogue.view",
  merchandiseCatalogueManage: "merchandise_catalogue.manage",
  // v2.28.0 - Portal Super Administrator only (never the ordinary Administrator).
  employeesBackOfHouseView: "employees.back_of_house.view",
  leaveApprove: "leave.approve",
  leaveApproveAll: "leave.approve.all",
} as const;

// Every permission that, if held, means the "Management" area is relevant to
// this user. (The four baseline *.view permissions - dashboard/staff/leave/
// calendar - are deliberately excluded: every authenticated user holds them.)
export const MANAGEMENT_PERMISSIONS: readonly string[] = [
  PERMISSIONS.dashboardContentView,
  PERMISSIONS.dashboardContentManage,
  PERMISSIONS.syncView,
  PERMISSIONS.syncRun,
  PERMISSIONS.operationalAuditView,
  PERMISSIONS.securityAuditView,
  PERMISSIONS.impersonationUse,
  PERMISSIONS.accessManage,
  PERMISSIONS.accessUsersView,
  PERMISSIONS.accessUsersManage,
  PERMISSIONS.accessRelationshipsView,
  PERMISSIONS.accessRelationshipsManage,
  PERMISSIONS.accessEffectiveView,
  PERMISSIONS.accessEffectiveManage,
  PERMISSIONS.preassignmentsView,
  PERMISSIONS.preassignmentsManage,
  PERMISSIONS.teamAssignmentsManage,
  PERMISSIONS.accessLookupView,
  PERMISSIONS.teamAssignmentsView,
  PERMISSIONS.teamAssignmentsManageAssignments,
  PERMISSIONS.teamAssignmentsManageExclusions,
  PERMISSIONS.derivedAccessView,
  PERMISSIONS.derivedAccessManage,
  PERMISSIONS.dataExplorerView,
  PERMISSIONS.portalInvitationsManage,
  PERMISSIONS.portalInvitationsTestDelivery,
  // client_documents.view is a baseline key (every user) - never Management.
  PERMISSIONS.clientDocumentsManage,
  // merchandise_requests.submit is baseline (every user) - never Management.
  PERMISSIONS.merchandiseRequestsView,
  PERMISSIONS.merchandiseCatalogueView,
  PERMISSIONS.merchandiseCatalogueManage,
  // v2.28.0: leave.approve / leave.approve.all are deliberately NOT here -
  // leave.approve is derived for every Client User / Client Manager and
  // must never surface the Management entry point. Neither is
  // employees.back_of_house.view (a data-visibility key, not a screen).
];

/** Client ids for a Client Service, or [] when the service isn't available to this identity. */
export function clientServiceClientIds(me: Me | null | undefined, key: ClientServiceKey): string[] {
  return me?.client_services?.[key] ?? [];
}


export interface TourState {
  tour_id: string;
  status: "offered" | "started" | "completed" | "skipped" | "maybe_later";
  last_step_index: number;
  completed_at: string | null;
  updated_at: string;
}

// What's New (2.22.0). Already filtered server-side to the effective
// viewer's access - never carries applicability rules or client ids.
export interface WhatsNewFeature {
  id: string;
  title: string;
  description: string;
  category: string;
  icon: string;
  route: string | null;
  tour_id: string | null;
  doc_section_id: string | null;
  is_read: boolean;
  is_new: boolean;
  /** Client-only: acknowledged during this visit, kept in "New for You" until the next load. */
  just_read?: boolean;
}

export interface WhatsNewRelease {
  id: string;
  version: string;
  title: string;
  summary: string;
  // ISO date this release reached the current environment, or null when not recorded.
  released_on: string | null;
  features: WhatsNewFeature[];
}

export interface WhatsNewResponse {
  releases: WhatsNewRelease[];
  unread_count: number;
  read_only: boolean;
}

export interface WhatsNewAckResponse {
  acknowledged: string[];
  unread_count: number;
}

export function hasPermission(me: Me | null | undefined, key: string): boolean {
  return !!me?.permissions?.includes(key);
}

export function hasAnyPermission(me: Me | null | undefined, keys: readonly string[]): boolean {
  const held = me?.permissions;
  if (!held) return false;
  return keys.some((k) => held.includes(k));
}

export function hasAnyManagementPermission(me: Me | null | undefined): boolean {
  return hasAnyPermission(me, MANAGEMENT_PERMISSIONS);
}

// The four fixed, assignable function roles (app/models/rbac.py's
// FIXED_GRANTABLE_ROLES), in the order they should be offered in the UI -
// broadest read first, full administration last. The implicit "portal_user"
// baseline persona is deliberately absent: it is never granted or revoked.
export const ASSIGNABLE_ROLES: readonly { key: string; label: string }[] = [
  { key: "org_wide_viewer", label: "Organisation-wide Viewer" },
  { key: "portal_content_editor", label: "Portal Content Editor" },
  { key: "portal_operations_manager", label: "Portal Operations Manager" },
  { key: "portal_administrator", label: "Portal Administrator" },
  // v2.28.0: Administrator + Back of House visibility + global leave approval.
  { key: "portal_super_administrator", label: "Portal Super Administrator" },
];

const ROLE_LABELS: Record<string, string> = Object.fromEntries(
  ASSIGNABLE_ROLES.map((r) => [r.key, r.label]),
);

/**
 * Human-readable name for a stored role key. Never shows a raw key in normal
 * UI; an unknown/retired key fails safe to a readable Title Case of the key
 * itself (e.g. "some_future_role" -> "Some Future Role") rather than throwing
 * or rendering blank.
 */
export function roleLabel(key: string): string {
  if (ROLE_LABELS[key]) return ROLE_LABELS[key];
  return key
    .split(/[_\s]+/)
    .filter(Boolean)
    .map((w) => w.charAt(0).toUpperCase() + w.slice(1))
    .join(" ");
}

/**
 * The role key carried by a `role.granted` / `role.revoked` audit entry, or
 * null for any other event. Reads `details.role` (the field the backend
 * already writes on those events) - never inferred from the action label.
 */
export function auditRoleKey(
  entry: { details?: Record<string, unknown> | null } | null | undefined,
): string | null {
  const role = entry?.details?.role;
  return typeof role === "string" && role.length > 0 ? role : null;
}

export interface Announcement {
  id: string;
  title: string;
  subtitle: string;
  cta_label: string;
  cta_url: string;
  image_url: string;
  alt_text: string;
  display_area: string;
  published_at: string;
}

export interface Dashboard {
  hero: Announcement[];
  news: Announcement[];
}

export interface Holiday {
  date: string;
  name: string;
  category: string;
}

export interface CalendarHolidays {
  year: number;
  configured: boolean;
  holidays: Holiday[];
  error: string | null;
  fetched_at: string | null;
}

export interface StaffListItem {
  // Platform UUID - route id / internal identifier ONLY. Never display
  // this as "Employee ID" - use employee_number below for that.
  employee_id: string;
  // Company Employee Number (BambooHR "employeeNumber") - the
  // business-facing "Employee ID" shown to users. May be "" when
  // BambooHR has none configured.
  employee_number: string;
  // Resolved, preferred-aware presentation name. first_name / last_name /
  // preferred_name are the raw underlying values, provided so on-page
  // filters can match a person by their legal name even when they are
  // shown by their Preferred Name (and vice versa). "" when BambooHR has none.
  display_name: string;
  first_name: string;
  last_name: string;
  preferred_name: string;
  job_title: string;
  status: string;
  client_id: string | null;
  client_name: string | null;
  // Explicit flag from Client.is_internal_bench - always label Bench from
  // this field, never by matching the client name string client-side.
  is_internal_bench: boolean;
  // Single source of truth for Dijital Team / Internal Bench / external /
  // needs_review - render the label/badge from this, never from
  // client_name or is_internal_bench alone.
  classification: "dijital_team" | "internal_bench" | "external" | "needs_review";
  mobile_phone: string;
  date_of_birth: string | null;
  // Never a raw photo URL - true means GET /staff/{id}/photo (authenticated,
  // scope-checked) will return an image; false means show initials.
  has_photo: boolean;
  // A genuinely separate concept from `classification` above (which is
  // about WHICH CLIENT, never about whether someone has started work
  // yet). Only "ACTIVE" or "FUTURE_STARTER" is ever returned - render a
  // "Future Starter" indicator from THIS field, never infer one from a
  // missing job_title/mobile_phone/work_email.
  employment_lifecycle_state: "ACTIVE" | "FUTURE_STARTER";
  hire_date: string | null;
  // The specific CURRENT employee-client assignment this row represents
  // (Task 5 - one visible table row per employee-client assignment, not
  // one row per employee). null only for an employee with no visible
  // CURRENT assignment at all (a future starter, or a caller whose scope
  // hides every one of the employee's real relationships). Use this
  // (falling back to employee_id) as the row's React key, and pass it
  // straight through as client_id on the detail request (Task 6) -
  // never employee_id alone, which is ambiguous for a multi-client
  // employee.
  assignment_id: string | null;
}

export interface StaffClientRelationship {
  client_id: string;
  client_name: string;
  is_internal_bench: boolean;
  classification: "dijital_team" | "internal_bench" | "external" | "needs_review";
  assignment_id: string | null;
}

export interface StaffDetail extends StaffListItem {
  // first_name / last_name / preferred_name are inherited from StaffListItem.
  work_email: string;
  work_pattern: string;
  public_holiday_calendar: string;
  // Reporting manager / supervisor (BambooHR Reports To). UI wording may
  // say "Reporting Manager" or "Supervisor".
  manager_name: string;
  manager_email: string;
  // The reporting manager's own ordinary Company Employee Number - show
  // this (never manager_bamboo_id) if a manager "Employee ID" is shown.
  manager_employee_number: string;
  // Technical/diagnostic only - BambooHR's own internal record ids.
  // Never label these "Employee ID"/"Manager ID" - explicitly label
  // "BambooHR ID" wherever shown (Admin/diagnostic surfaces only).
  bamboo_employee_id: string;
  manager_bamboo_id: string;
  // The SELECTED relationship only (Task 6) when the request carried
  // client_id - exactly one entry, matching client_id/client_name above
  // - never the employee's other client relationships, even for a
  // Portal Admin. Only a request that omits client_id entirely (not
  // done by the Assigned Team table, which always passes it) falls back
  // to every visible relationship for backward compatibility.
  client_relationships: StaffClientRelationship[];
  // Every genuine, admin-approved Client Manager relationship that covers
  // this employee - zero, one, or several. Never fabricated/inferred from
  // manager_name/manager_email above.
  client_managers: StaffClientManager[];
}

export interface StaffClientManager {
  id: string;
  name: string;
  email: string;
  phone: string;
}

export interface LeaveBalance {
  leave_type_name: string;
  as_of_date: string;
  balance: number;
  used_year_to_date: number;
  units: string;
  // BambooHR's own accrual metrics, same unit as balance. null = not
  // supplied by BambooHR / not yet synced - render "—", never 0.
  time_accrued?: number | null;
  available_balance?: number | null;
  time_scheduled?: number | null;
  balance_effective_date?: string | null;
}

export interface LeaveRequestItem {
  leave_type_name: string;
  bamboo_request_id: string;
  status: string;
  start_date: string;
  end_date: string;
  amount: number;
  units: string;
}

export interface TeamLeaveTypeBalance {
  leave_type_name: string;
  balance: number;
  used_year_to_date: number;
  units: string;
  // See LeaveBalance for the accrual-field contract.
  as_of_date?: string | null;
  time_accrued?: number | null;
  available_balance?: number | null;
  time_scheduled?: number | null;
  balance_effective_date?: string | null;
}

// One of an employee's CURRENT client relationships, resolved the same
// authoritative way Assigned Team is - never the denormalized,
// independently-resolved client_id a leave balance/request snapshot can
// carry, which can go stale/null after a transient BambooHR sync failure.
export interface ClientRef {
  id: string;
  name: string;
}

export interface TeamBalanceRow {
  employee_id: string;
  employee_number: string;
  // Resolved, preferred-aware presentation name; first_name / last_name /
  // preferred_name are the raw values for on-page legal-name filtering.
  employee_name: string;
  first_name: string;
  last_name: string;
  preferred_name: string;
  has_photo: boolean;
  // Every one of this employee's CURRENT client assignments. Empty when
  // the employee has none (e.g. a future starter) - never a guessed value.
  clients: ClientRef[];
  // --- Compatibility fields, derived from `clients` above - never a
  // silent "first client wins". client_name is every current client's
  // name, comma-joined; client_id is populated only when there is
  // EXACTLY one current client (null for zero or more than one).
  client_id: string | null;
  client_name: string | null;
  is_internal_bench: boolean;
  classification: "dijital_team" | "internal_bench" | "external" | "needs_review";
  balances: TeamLeaveTypeBalance[];
}

export interface RecentRequestRow {
  employee_id: string;
  employee_number: string;
  employee_name: string;
  first_name: string;
  last_name: string;
  preferred_name: string;
  has_photo: boolean;
  // See TeamBalanceRow above for the exact same clients/compat-field contract.
  clients: ClientRef[];
  client_id: string | null;
  client_name: string | null;
  is_internal_bench: boolean;
  classification: "dijital_team" | "internal_bench" | "external" | "needs_review";
  leave_type_name: string;
  bamboo_request_id: string;
  status: string;
  start_date: string;
  end_date: string;
  amount: number;
  units: string;
  duration_days: number;
  /** v2.29.0: local leave request id (approval history drawer). */
  request_id?: string | null;
  /** v2.29.0: approval origin + approver, only for approved / rejected requests. */
  approval?: ApprovalProvenance | null;
  /** v2.30.0: synthetic DEV test request - listed (labelled) but never counted. */
  synthetic?: boolean;
}

/** v2.29.0 approval origin. Never inferred: "unverified" when there is no positive evidence. */
export type ApprovalOrigin = "customer_portal" | "bamboohr" | "unverified";

export interface ApprovalProvenance {
  origin: ApprovalOrigin;
  origin_label: string;
  decision: "approve" | "reject" | null;
  /** Null when not recorded or not visible to this viewer. */
  approver_name: string | null;
  /** Internal (administrator) viewers only. */
  approver_email: string | null;
  approver_role: string | null;
  approver_note: string;
  decided_at: string | null;
  confirmation: string;
  synthetic: boolean;
  synthetic_label: string;
  /** v2.30.0: "portal_decision" (ledger row) | "sync_observation" (seen by the BambooHR sync only). */
  evidence?: string;
  /** False: the approver name is not a verified decision-time snapshot (backfilled). */
  approver_verified?: boolean;
  approver_snapshot_note?: string;
  /** Internal viewers only. */
  approver_user_id?: string | null;
  correlation_id?: string | null;
  /** BambooHR's last status modifier (internal viewers only) - NEVER the approver. */
  last_modified_by_name?: string | null;
  last_modified_by_email?: string | null;
}

export interface ApprovalHistoryEvent {
  at: string | null;
  kind: string;
  label: string;
  /** False when the information was never recorded (shown as unavailable). */
  available: boolean;
  actor_name?: string | null;
  actor_email?: string | null;
  actor_role?: string | null;
  actor_unavailable_reason?: string | null;
  note?: string | null;
  state?: string | null;
  synthetic?: boolean;
  /** v2.30.0: "customer_portal" | "bamboohr_sync" | "bamboohr". */
  source?: string | null;
  /** "human" decision vs "system" observation. */
  actor_type?: "human" | "system" | null;
  actor_verified?: boolean;
  actor_snapshot_note?: string | null;
  last_modified_by_name?: string | null;
  last_modified_by_email?: string | null;
}

export interface AdminUser {
  id: string;
  email: string;
  display_name: string;
  is_portal_admin: boolean;
  is_active: boolean;
  /** Permanently protected system owner - cannot be demoted, deactivated
   *  or deleted, and this flag cannot be cleared by another admin. */
  is_protected: boolean;
  /** Active assignable function-role keys this user holds. Always includes
   *  "portal_administrator" while is_portal_admin is set (mirrors
   *  Me.roles / PermissionSet.roles). Sorted. Optional in the type so an
   *  older cached response still parses; treated as [] when absent. */
  roles?: string[];
  /** Active direct per-user permission grants (keys). [] for most users. */
  direct_permission_keys?: string[];
  /** "Access basis" chips explaining WHY this user has portal access
   *  (plan 10.1): always "baseline", plus "role:<key>",
   *  "portal_admin_flag", "direct_grant", "portal_relationship",
   *  "client_manager", "derived_cm", "derived_bp", "org_wide",
   *  "derived_suppressed", "quarantined". Sorted; [] when absent. */
  access_basis?: string[];
  /**
   * Optional profile-photo URL for this user. The API does not populate
   * this today - the Users table renders a deterministic initials avatar
   * whenever it is absent, and falls back to those same initials if a URL
   * is present but fails to load.
   *
   * It exists as the single seam a real photo source can be dropped into
   * later without touching the table. Serving other users' Microsoft 365
   * photos is a backend concern (Graph app-only credentials rather than
   * the signed-in user's delegated token, plus caching and its own
   * security review) and is deliberately out of scope here; the existing
   * lib/useMsalProfilePhoto.ts covers only the signed-in user's OWN photo
   * via delegated User.Read and cannot serve this table.
   */
  avatarUrl?: string;
}

export interface AdminUserRelationship {
  id: string;
  client_id: string;
  client_name: string;
  assignment_type: string;
  manager_scope: string | null;
  status: string;
  revoked_at: string | null;
  // Role/relationship/source separation - "PORTAL" for every relationship
  // today (BambooHR sync never writes to this table).
  source: "BAMBOO_HR" | "PORTAL" | "SYSTEM" | "LEGACY_MIGRATION";
}

export interface DerivedAccessGrant {
  id: string;
  user_id: string;
  kind: "BUSINESS_PARTNER" | "CLIENT_MANAGER";
  client_id: string | null;
  client_name: string | null;
  employee_id: string | null;
  employee_display_name: string | null;
  manager_scope: string | null;
  status: "ACTIVE" | "REVOKED";
  source: "BAMBOOHR_REPORTS_TO" | "BAMBOOHR_CLIENT_DETAILS";
  source_key: string;
  first_derived_at: string;
  last_verified_at: string;
  revoked_at: string | null;
  suppressed: boolean;
  // True only when this grant is currently contributing to effective
  // scope. When false, not_applied_reason is one of: read_disabled |
  // revoked | suppressed | identity_quarantined.
  applied: boolean;
  not_applied_reason: string | null;
}

export interface DerivedAccessSuppression {
  id: string;
  suppression_key: string;
  kind: string;
  user_id: string | null;
  client_id: string | null;
  employee_id: string | null;
  is_active: boolean;
  reason: string;
  suppressed_by_label: string;
  suppressed_at: string;
  expires_at: string | null;
  lifted_at: string | null;
}

export interface ReconcileUserResult {
  user_id: string;
  email_normalized: string;
  status: "ok" | "skipped_blank_email" | "skipped_ambiguous_identity";
  created: string[];
  reactivated: string[];
  verified: string[];
  revoked: string[];
  suppressed_skipped: string[];
}

export interface AdminUserDetail extends AdminUser {
  entra_object_id: string;
  relationships: AdminUserRelationship[];
  derived_grants: DerivedAccessGrant[];
  suppressions: DerivedAccessSuppression[];
}

// --- Derived Access Control Centre ---
// (docs/architecture/DERIVED_ACCESS_CONTROL_CENTRE.md)

export type DerivedAccessDisplayState =
  | "Active"
  | "Paused"
  | "Reconciliation required"
  | "Error";

export interface DerivedAccessStatus {
  display_state: DerivedAccessDisplayState;
  phase: "NEW" | "RECONCILED" | "ACTIVE" | "PAUSED";
  auto_maintenance_enabled: boolean;
  read_enabled: boolean;
  sync_reconcile_enabled: boolean;
  login_reconcile_enabled: boolean;
  config_source: "emergency_override" | "database" | "deployment_default";
  emergency_disable_active: boolean;
  environment: string;
  view_as_active: boolean;
  // The phrase POST /activate needs in Production; "" elsewhere. Drive
  // the confirmation prompt from this so FE and BE can never drift.
  activation_confirmation_phrase: string;
  last_reconcile_at: string | null;
  last_reconcile_actor_id: string | null;
  last_reconcile_summary: Record<string, unknown>;
  can_preview: boolean;
  can_reconcile: boolean;
  can_activate: boolean;
  can_pause: boolean;
  can_enable_auto_maintenance: boolean;
  can_emergency_rollback: boolean;
}

export interface DerivedAccessActionResult {
  ok: boolean;
  status: DerivedAccessStatus;
  reconcile_result: Record<string, unknown> | null;
  message: string;
}

export interface AdminClient {
  id: string;
  name: string;
  is_active: boolean;
  is_internal_bench: boolean;
  classification: "dijital_team" | "internal_bench" | "external" | "needs_review";
}

/** Minimal active-client projection from /admin/clients/lookup - reachable
 * by team_assignments.manage alone (see PreassignmentsSection's Client
 * field), unlike the full AdminClient/GET /admin/clients surface. */
export interface ClientLookupOption {
  id: string;
  name: string;
  is_active: boolean;
}

/** Minimal active-user projection from /admin/users/lookup - reachable by
 * access_relationships.view/.manage alone (the Relationships grant form's
 * User field), unlike the full AdminUser/GET /admin/users surface. */
export interface UserLookupOption {
  id: string;
  email: string;
  display_name: string;
}

export interface AdminEmployee {
  id: string;
  // Resolved, preferred-aware presentation name.
  display_name: string;
  // Raw underlying values (for on-page legal-name matching in the picker);
  // preferred_name is BambooHR's nickname / first-name substitute. "" when
  // BambooHR has none.
  first_name: string;
  last_name: string;
  preferred_name: string;
  // Business identifier - display as "Employee ID" in Admin UI.
  employee_number: string;
  // Technical BambooHR record id - must be labelled "BambooHR ID"
  // wherever shown, never "Employee ID".
  bamboo_employee_id: string;
  job_title: string;
  status: string;
  client_id: string | null;
  client_name: string | null;
  is_internal_bench: boolean;
  classification: "dijital_team" | "internal_bench" | "external" | "needs_review";
  employment_lifecycle_state: "ACTIVE" | "FUTURE_STARTER";
  hire_date: string | null;
}

export interface Relationship {
  id: string;
  user_id: string;
  user_email: string;
  client_id: string;
  client_name: string;
  assignment_type: string;
  manager_scope: string | null;
  status: string;
  revoked_at: string | null;
  source: "BAMBOO_HR" | "PORTAL" | "SYSTEM" | "LEGACY_MIGRATION";
}

/**
 * One row of a Team-scoped Client Manager's effective portal team
 * (GET /admin/manager-employee-assignments/{id}/effective-team) - BambooHR
 * Team Defaults with Portal Add/Hide Overrides (v2.7.0). Includes currently
 * hidden members so the UI can offer a Restore action.
 */
export interface EffectiveTeamMember {
  employee_id: string;
  employee_display_name: string;
  in_bamboo: boolean;
  portal_added: boolean;
  portal_added_assignment_id: string | null;
  hidden: boolean;
  exclusion_id: string | null;
  effective_visible: boolean;
  source_label: string;
  // v2.9.0 - mirrors AdminEmployee/StaffMember's own has_photo, so
  // Effective Team can reuse the existing EmployeeAvatar (Assigned Team /
  // Microsoft Graph photo-proxy) mechanism instead of a new avatar system.
  has_photo: boolean;
}

export interface TeamMemberExclusionRow {
  id: string;
  user_client_assignment_id: string;
  employee_id: string;
  employee_display_name: string | null;
  status: string;
  reason: string | null;
  created_at: string;
  restored_at: string | null;
}

/** One row of the Team Assignments roster (GET /admin/manager-employee-assignments). */
export interface ManagerEmployeeAssignmentRow {
  id: string;
  user_client_assignment_id: string;
  employee_id: string;
  status: string;
  source: string;
  manager_email: string | null;
  client_name: string | null;
  employee_display_name: string | null;
  revoked_at: string | null;
  created_at: string | null;
}

// --- Portal Invitations (2.3.0) ---
export interface InvitationCandidate {
  email: string;
  display_name: string | null;
  has_logged_in: boolean;
  roles: string[];
  target_user_id: string | null;
  entra_object_id: string | null;
  entra_tenant_id: string | null;
  entra_match: "oid" | "email" | "not_synced" | "none";
  entra_external_state: string | null;
  invitation_state: string;
  welcome_state: string;
  first_login_state: "completed" | "pending";
  client_labels: string[];
}
export interface Invitation {
  id: string;
  email: string;
  email_normalized: string;
  status: string;
  welcome_state: string;
  match_confidence: string;
  entra_object_id: string;
  cohort: string;
  correlation_id: string;
  send_attempts: number;
  sent_at: string | null;
  last_attempt_at: string | null;
  first_login_at: string | null;
  last_error: string;
  graph_message_id: string;
  b2b_redeem_url: string;
  // Authoritative delivery-lifecycle fields - separate from `status` (the
  // invitation record). Never infer "was this emailed?" from `status` or
  // `sent_at` alone; `delivery_status` is the field that cannot lie.
  delivery_status: "not_attempted" | "blocked" | "disabled" | "sent" | "failed";
  delivery_reason: string;
  created_at: string;
  updated_at: string;
}
export interface InvitationPreview {
  subject: string;
  html_body: string;
  text_body: string;
  recipient_email: string;
  recipient_roles: string[];
  environment?: string;
  is_non_production?: boolean;
}
export interface MailAllowlistEntry {
  id: string | null;
  normalized_email: string;
  enabled: boolean;
  note: string;
  source: "environment" | "portal_managed";
  updated_at?: string | null;
  updated_by?: string | null;
}
export interface DeliveryControls {
  environment: string;
  environment_label: string;
  policy: string;
  is_production: boolean;
  is_non_production: boolean;
  corporate_domain_required: boolean;
  internal_domain: string;
  entries: MailAllowlistEntry[];
  // True only when the transport actually sends (graph) - never derived from
  // policy alone. See app/api/v1/invitations.py::delivery_state_label.
  delivery_enabled: boolean;
  delivery_label: string;
}
export interface MailHealth {
  transport: string;
  sends_email: boolean;
  allowlist_enforced?: boolean;
  allowlist?: string[];
  shared_mailbox?: string | null;
  dev_outbox?: string;
  configured?: boolean;
  note?: string;
  environment?: string;
  invitation_policy?: string;
  portal_url?: string | null;
  delivery_enabled?: boolean;
  delivery_label?: string;
}

export interface DeliveryTestConfig {
  enabled: boolean;
  environment: string;
  policy: string;
  transport: string;
  sender_address: string;
  sender_name: string;
  requires_confirmation: boolean;
}

export interface DeliveryTestResult {
  id: string;
  correlation_id: string;
  recipient_normalized: string;
  recipient_scope: string;
  environment: string;
  policy: string;
  transport: string;
  result: "submitted" | "failed" | "blocked";
  failure_reason: string;
  http_status: number | null;
  requested_at: string;
  requested_by_user_id: string;
}

export interface AuditEvent {
  id: string;
  actor_user_id: string;
  actor_label: string;
  action: string;
  // Human-readable form of `action`, e.g. "Portal Admin Revoked".
  action_label: string;
  correlation_id: string;
  target_type: string;
  target_id: string;
  // Human-readable form of (target_type, target_id), e.g. "Aslam
  // Marikkar (aslam.marikkar@dijitalteam.com)" instead of a raw id.
  // null only when the event has no target at all.
  target_label: string | null;
  details: Record<string, unknown>;
  created_at: string;
}

/**
 * Unified, chronologically-sorted admin timeline merging real
 * `audit_events` rows (manual admin actions) with derived (never
 * persisted) entries for scheduled BambooHR sync runs from `sync_runs` -
 * this is what makes automatic scheduled syncs visible in the Audit Log
 * tab at all (they never write an audit_events row). Fixed backend
 * contract - do not add/rename/reshape fields without updating the API.
 */
export interface AuditTimelineEntry {
  id: string;
  timestamp: string;
  actor_type: "user" | "system";
  actor_label: string;
  action_label: string;
  // Raw action key (e.g. "role.granted") - null only for a synthesized
  // scheduled-sync entry, which has no backing audit_events row.
  action: string | null;
  // UI display category - a presentational grouping, independent of (and
  // never a substitute for) the operational_audit.view/security_audit.view
  // permission split already enforced server-side.
  category: "users_access" | "sync_operations" | "dashboard_content" | "sessions";
  source: "scheduled" | "manual" | null;
  mode: "DRY_RUN" | "LIVE" | null;
  status: "RUNNING" | "SUCCESS" | "FAILED" | null;
  run_id: string | null;
  correlation_id: string | null;
  target_type: string;
  target_id: string;
  // Human-readable form of (target_type, target_id) - see AuditEvent's
  // own target_label. null only when the entry has no target at all.
  target_label: string | null;
  duration_seconds: number | null;
  details: Record<string, unknown>;
}

export type AuditCategory = AuditTimelineEntry["category"];

export interface AuditTimelinePage {
  entries: AuditTimelineEntry[];
  total: number;
  page: number;
  page_size: number;
  category_counts: Record<AuditCategory, number>;
  /** Present on the default timestamp/desc sort when more pages remain. */
  next_cursor?: string | null;
}

export interface AuditTimelineFilters {
  category?: AuditCategory;
  action?: string[];
  actor_user_id?: string;
  since?: string;
  until?: string;
  q?: string;
  /** timestamp (default) | action | actor | category */
  sort?: "timestamp" | "action" | "actor" | "category";
  dir?: "asc" | "desc";
  /** Keyset cursor - only honoured for the default timestamp/desc sort. */
  cursor?: string | null;
  page?: number;
  page_size?: number;
}

export interface DataExplorerTable {
  key: string;
  label: string;
}

export interface DataExplorerColumn {
  key: string;
  label: string;
  // Internal UUID primary/foreign key - shown for diagnostic purposes
  // only, never a business identifier.
  diagnostic: boolean;
  /** The server will ORDER BY this column (allowlisted). Absent = true. */
  sortable?: boolean;
}

export interface DataExplorerRows {
  table: string;
  columns: DataExplorerColumn[];
  rows: Record<string, unknown>[];
  total: number;
  page: number;
  page_size: number;
}

export interface SyncRun {
  id: string;
  correlation_id: string;
  status: string;
  mode: string;
  // "scheduled" (automatic BambooHR sync, e.g. the 6-hourly job) vs
  // "manual" (an admin clicked "Run sync now"). Optional because older
  // rows predating this field, or a not-yet-updated backend, may omit it -
  // callers must treat a missing value the same as an unrecognized one.
  source?: "scheduled" | "manual";
  started_at: string;
  completed_at: string | null;
  step_results: Record<string, unknown>;
  /** v2.30.0: a display-safe summary (never the raw stored exception). */
  sanitized_error: string;
  error_summary?: string | null;
  /** Redacted raw detail - only returned to sync.run holders. */
  error_detail?: string | null;
}

/** One run as summarised by GET /admin/sync-status (all times UTC ISO "...Z"). */
export interface SyncRunSummary {
  id: string;
  status: string;
  mode: string;
  source: string;
  started_at: string | null;
  completed_at: string | null;
  duration_seconds: number | null;
  error_preview?: string | null;
}

/** GET /admin/sync-status (v2.29.0) - Data Synchronisation overview. */
export interface SyncStatus {
  now: string;
  timezone: string;
  scheduler_enabled: boolean;
  scheduler_status: "active" | "paused" | "not_configured" | string;
  bamboo_configured: boolean;
  scheduled_mode: "LIVE" | "DRY_RUN" | string;
  cron_hour: string;
  cron_minute: string;
  config_fallback: boolean;
  schedule_description: string;
  effective_schedule_description: string;
  /** v2.30.0: cadence only, e.g. "Every 30 minutes" (effective config, even when paused). */
  refresh_frequency?: string;
  next_run_at: string | null;
  previous_scheduled_at: string | null;
  delayed: boolean;
  delayed_grace_minutes: number;
  running: boolean;
  lock_held: boolean;
  lock_acquired_at: string | null;
  lock_holder: string | null;
  current_run: SyncRunSummary | null;
  last_successful_refresh: SyncRunSummary | null;
  last_attempt: SyncRunSummary | null;
  last_dry_run: SyncRunSummary | null;
  last_failure: SyncRunSummary | null;
  last_completed: SyncRunSummary | null;
  last_duration_seconds: number | null;
  last_outcome: string | null;
  state: "running" | "failed" | "delayed" | "paused" | "not_configured" | "ok" | string;
}

export interface ViewAsSession {
  id: string;
  actor_user_id: string;
  // Null only for a PROSPECTIVE session (target_kind below) - a never-
  // logged-in preview target has no `users` row yet.
  target_user_id: string | null;
  target_kind: "PROVISIONED" | "PROSPECTIVE";
  target_email: string;
  target_display_name: string;
  // True for a Task 5 pre-login preview - mirrors target_kind but kept as
  // its own boolean so callers don't need to string-compare target_kind.
  is_prospective: boolean;
  reason: string;
  started_at: string;
  expires_at: string;
  ended_at: string | null;
  // Present only in the response to startViewAs - never persisted, never
  // included in any other response (GET /admin/view-as/active omits it).
  session_key?: string;
}

export interface ViewAsCandidate {
  email_normalized: string;
  display_name: string | null;
  // Set only when this email already resolves to a real `users` row -
  // starting a session on this candidate then passes targetUserId; one
  // without it passes targetEmail (a PROSPECTIVE preview).
  target_user_id: string | null;
  has_logged_in: boolean;
  roles: string[];
  eligible: boolean;
  ineligible_reason: string | null;
  represented_employee_count: number;
  represented_client_count: number;
}

// Access Lookup (v2.9.0) - consolidated, read-only pre-login identity
// inspection tool (Management -> Access & Relationships -> Access Lookup).
export interface AccessLookupSummary {
  email_normalized: string;
  display_name: string | null;
  provisioning_state: "not_signed_in" | "provisioned" | "inactive";
  client_names: string[];
  access_types: string[];
  invitation_state: string | null;
  preassignment_state: string | null;
  effective_employee_count: number;
  last_relevant_update_at: string | null;
}

export interface AccessLookupBambooRelationship {
  client_id: string;
  client_name: string;
  relationship_type: "BUSINESS_PARTNER" | "CLIENT_MANAGER";
  employee_count: number;
  employee_names: string[];
  source_label: string;
  is_active: boolean;
}

export interface AccessLookupPreassignment {
  // Safe identifiers for contextual navigation into Team Assignments'
  // prospective mode (v2.10.0) - re-resolved server-side on arrival there;
  // never trusted as authorization on their own.
  id: string;
  client_id: string | null;
  intended_role: string;
  client_hint_name: string | null;
  manager_scope: string | null;
  selected_team_member_names: string[];
  status: string;
  created_at: string;
  conversion_state: string;
}

export interface AccessLookupClientRelationship {
  client_id: string;
  client_name: string;
  assignment_type: string;
  manager_scope: string | null;
}

export interface AccessLookupProvisionedAccess {
  user_id: string;
  user_status: "active" | "inactive";
  is_portal_admin: boolean;
  client_relationships: AccessLookupClientRelationship[];
  direct_manager_employee_assignment_count: number;
}

export interface AccessLookupOverrides {
  portal_added_employee_names: string[];
  hidden_employee_names: string[];
}

export interface AccessLookupInvitation {
  eligible: boolean;
  status: string | null;
  delivery_status: string | null;
  sent_at: string | null;
  first_login_at: string | null;
}

export interface AccessLookupEffectiveAccess {
  employee_total: number;
  employee_names: string[];
  breakdown_by_source: Record<string, number>;
}

export interface AccessLookupDetail {
  email_normalized: string;
  display_name: string | null;
  provisioning_state: "not_signed_in" | "provisioned" | "inactive";
  bamboo_relationships: AccessLookupBambooRelationship[];
  preassignment: AccessLookupPreassignment | null;
  provisioned_access: AccessLookupProvisionedAccess | null;
  overrides: AccessLookupOverrides;
  invitation: AccessLookupInvitation | null;
  effective_access: AccessLookupEffectiveAccess;
}

export interface PreassignmentTeamMember {
  id: string;
  employee_id: string;
  display_name: string;
  status: string;
}

export interface Preassignment {
  id: string;
  email: string;
  intended_role: string;
  client_id_hint: string | null;
  client_name: string | null;
  status: string;
  // Only "ADD" is honoured this release.
  mode: string;
  // CLIENT_WIDE | TEAM_SCOPED | null - only meaningful for CLIENT_MANAGER.
  manager_scope: string | null;
  converted_at: string | null;
  // Pending team members selected for a Team-scoped Client Manager
  // pre-assignment, before first login. Empty for every other
  // role/scope.
  team_members: PreassignmentTeamMember[];
}

export interface PortalAnnouncementAdmin {
  id: string;
  title: string;
  subtitle: string;
  cta_label: string;
  cta_url: string;
  image_url: string;
  alt_text: string;
  attachment_url: string;
  attachment_name: string;
  attachment_mime: string;
  display_area: string;
  sort_order: number;
  is_active: boolean;
  start_date: string | null;
  end_date: string | null;
  /** Last modification time - drives the Dashboard Content "updated" sort. */
  updated_at?: string | null;
}

export interface AnnouncementFormFields {
  title: string;
  subtitle?: string;
  cta_label?: string;
  cta_url?: string;
  image_url?: string;
  alt_text?: string;
  attachment_url?: string;
  attachment_name?: string;
  attachment_mime?: string;
  display_area: string;
  sort_order?: number;
  is_active?: boolean;
  start_date?: string | null;
  end_date?: string | null;
}

export interface PublicConfig {
  environment: string;
  dev_auth_enabled: boolean;
  // Derived-access kill switches (all default false). Optional so older
  // callers/mocks stay valid; present on every real response.
  derived_access_read_enabled?: boolean;
  derived_access_login_reconcile_enabled?: boolean;
  derived_access_sync_reconcile_enabled?: boolean;
  /** Team Member Leave Approval UI flag (v2.28.0). */
  leave_approval_ui_enabled?: boolean;
}

// ---------------- Team Member Leave Approval (v2.28.0) ----------------
export type LeaveApprovalDisplayStatus =
  | "pending_approval"
  | "processing"
  | "approved"
  | "rejected"
  | "cancelled"
  | "confirmation_pending"
  | "submission_failed";

export type LeaveApprovalStatusFilter = "pending" | "approved" | "rejected" | "cancelled" | "all";

export interface LeaveApprovalClient {
  id: string;
  name: string;
}

export interface LeaveApprovalDecisionInfo {
  decision: "approve" | "reject" | null;
  state: string | null;
  actor_name: string | null;
  decided_at: string | null;
  /** "bamboohr_sync": observed via the BambooHR sync - approval source unverified (v2.30.0). */
  source: "portal" | "bamboohr_sync" | null;
  error_code: string | null;
  /** BambooHR shows the decision's final status. */
  outcome_confirmed?: boolean;
  /** The ledger proves the portal user caused it (never inferred from BambooHR's last actor). */
  actor_confirmed?: boolean;
  /** A portal submission was made but its effect could not be attributed. */
  portal_attempted?: boolean;
  /** False: the actor name is not a verified decision-time snapshot. */
  actor_verified?: boolean;
}

export interface LeaveApprovalRow {
  id: string;
  bamboo_request_id: string;
  employee_id: string;
  employee_name: string;
  /** v2.30.0: true -> the authorised /staff/{id}/photo endpoint; never a raw URL. */
  has_photo?: boolean;
  client: LeaveApprovalClient | null;
  /** Every CURRENT client the caller may see this request under (sorted by name). */
  clients?: LeaveApprovalClient[];
  leave_type: string;
  start_date: string;
  end_date: string;
  amount: number;
  units: string;
  submitted_at: string | null;
  status: string;
  display_status: LeaveApprovalDisplayStatus;
  request_version: string;
  can_act: boolean;
  decision: LeaveApprovalDecisionInfo | null;
  provenance?: ApprovalProvenance | null;
  /** Only on the single-request endpoints. */
  history?: ApprovalHistoryEvent[] | null;
  /** DEV synthetic test request - decided by a simulator, BambooHR not changed. */
  synthetic?: boolean;
}

export interface LeaveApprovalList {
  rows: LeaveApprovalRow[];
  total: number;
  page: number;
  page_size: number;
  /** Genuine counts; synthetic_* are reported separately and never included (v2.30.0). */
  summary: {
    pending: number;
    approved: number;
    rejected: number;
    history_window_days: number;
    synthetic_pending?: number;
    synthetic_approved?: number;
    synthetic_rejected?: number;
  };
  read_only: boolean;
  is_global: boolean;
  clients: LeaveApprovalClient[];
  leave_types: string[];
  /** False: write-back is disabled here - show the banner, disable Approve/Reject. */
  writeback_enabled?: boolean;
  synthetic_enabled?: boolean;
}

export interface LeaveApprovalListQuery {
  status?: LeaveApprovalStatusFilter;
  q?: string;
  leave_type?: string;
  client_id?: string;
  date_from?: string;
  date_to?: string;
  page?: number;
}

export interface LeaveDecisionResult {
  state: string;
  code: string | null;
  message: string;
  request: LeaveApprovalRow;
}

function leaveApprovalQuery(q: LeaveApprovalListQuery): string {
  const params = new URLSearchParams();
  for (const [k, v] of Object.entries(q)) {
    if (v !== undefined && v !== null && v !== "") params.set(k, String(v));
  }
  const qs = params.toString();
  return qs ? `?${qs}` : "";
}

export interface DevIdentity {
  email: string;
  display_name: string;
  is_portal_admin: boolean;
  relationship_summary: string;
}

/** GET /api/v1/version - safe deployed-build metadata (no secrets). */
export interface VersionInfo {
  application: string;
  version: string;
  git_sha: string;
  build_id: string;
  build_time: string;
  environment: string;
  migration: string | null;
}

// --- Management Overview summary (GET /admin/overview-summary) ---
// Every optional block is present ONLY when the caller holds the permission
// it requires (the endpoint is the authorization boundary, not the widget).
export interface OverviewStatus {
  environment: string;
  version: string;
  git_sha: string;
  build_id: string;
  migration: string | null;
}
export interface OverviewAlert {
  level: "info" | "warn" | "danger";
  code: string;
  message: string;
  cta_category: string | null;
}
export interface OverviewRelationshipsByRole {
  client_user: number;
  client_manager_wide: number;
  client_manager_team: number;
  diji_cs: number;
  business_partner: number;
}
export interface OverviewAccess {
  active_users: number;
  active_clients: number;
  active_employees: number;
  pending_preassignments: number;
  relationships_by_role: OverviewRelationshipsByRole;
}
export interface OverviewSync {
  last_status: string | null;
  last_mode: string | null;
  last_started_at: string | null;
  last_completed_at: string | null;
  scheduler_enabled: boolean;
  consecutive_failures: number;
  last_run_counts: Record<string, number>;
}
export interface OverviewDerivedAccess {
  phase: string;
  display_state: string;
  active_grants: number;
  quarantined_users: number;
  last_reconcile_at: string | null;
}
export interface OverviewAuditEntry {
  id: string;
  action: string | null;
  action_label: string;
  actor_label: string;
  target_label: string | null;
  subject_label: string | null;
  created_at: string;
  category: string;
}
export interface OverviewContent {
  hero_count: number;
  news_count: number;
  expired_still_active: number;
  active: number;
  scheduled: number;
  expiring_soon: number;
  expired: number;
  inactive: number;
  needs_attention: number;
}
export interface OverviewImpersonation {
  active_target_email: string | null;
  active_expires_at: string | null;
}
export interface OverviewInvitations {
  total: number;
  ready_to_send: number;
  submitted: number;
  send_failed: number;
  entra_unmatched: number;
  logged_in: number;
  revoked: number;
  needs_attention: number;
}
export interface OverviewSummary {
  status: OverviewStatus;
  alerts: OverviewAlert[];
  access: OverviewAccess | null;
  sync: OverviewSync | null;
  derived_access: OverviewDerivedAccess | null;
  audit_recent: OverviewAuditEntry[] | null;
  content: OverviewContent | null;
  impersonation: OverviewImpersonation | null;
  invitations: OverviewInvitations | null;
  direct_grant_user_count: number | null;
}

// --- Per-user additive entitlements (Phase 5) ---
export interface PermissionCatalogueEntry {
  key: string;
  description: string;
  granted_by_roles: string[];
  directly_grantable: boolean;
  // Optional for compatibility with an older API build.
  is_baseline?: boolean;
  not_grantable_reason?: "baseline" | "legacy" | "portal_administrator_only" | null;
  replaced_by?: string[];
}
export interface PermissionCatalogue {
  permissions: PermissionCatalogueEntry[];
  roles: Record<string, string>;
}
export interface DirectGrant {
  permission_key: string;
  granted_by_label: string | null;
  granted_at: string;
  reason: string;
  revoked_at: string | null;
  revoked_by_label: string | null;
}
export interface EffectiveAccess {
  user_id: string;
  email: string;
  display_name: string;
  is_portal_admin: boolean;
  roles: string[];
  role_permissions: string[];
  direct_permissions: string[];
  direct_grants: DirectGrant[];
  effective_permissions: string[];
}

// --- Audit retention (Phase 7) ---
export interface AuditRetentionConfig {
  auth_hot_days: number;
  admin_hot_days: number;
  operational_hot_days: number;
  cold_enabled: boolean;
  archive_destination: string;
  updated_by_label: string | null;
  updated_at: string | null;
  last_reviewed_at: string | null;
}
export interface AuditRetentionProjection {
  now: string;
  total_rows: number;
  by_class: Record<
    string,
    { hot_days: number; cutoff: string; rows_past_hot_window: number }
  >;
  note: string;
}
export interface AuditHold {
  id: string;
  scope_kind: "all" | "action" | "actor" | "target";
  scope_value: string;
  reason: string;
  placed_by_label: string | null;
  placed_at: string;
  released_by_label: string | null;
  released_at: string | null;
  active: boolean;
}

export const api = {
  getPublicConfig: () => apiFetch<PublicConfig>("/api/v1/config", {}),
  getVersion: () => apiFetch<VersionInfo>("/api/v1/version", {}),
  listDevIdentities: () => apiFetch<DevIdentity[]>("/api/v1/dev/identities", {}),

  getMe: (auth: AuthHeaders) => apiFetch<Me>("/api/v1/me", auth),
  listMyTourStates: (auth: AuthHeaders) => apiFetch<TourState[]>("/api/v1/me/tours", auth),
  getHelpHome: (auth: AuthHeaders, signal?: AbortSignal) => apiFetch<HelpHome>("/api/v1/help", auth, { signal }),
  getHelpArticle: (auth: AuthHeaders, id: string, signal?: AbortSignal) =>
    apiFetch<HelpArticle>(`/api/v1/help/articles/${encodeURIComponent(id)}`, auth, { signal }),
  getHelpTours: (auth: AuthHeaders, signal?: AbortSignal) =>
    apiFetch<HelpTours>("/api/v1/help/tours", auth, { signal }),
  searchHelp: (auth: AuthHeaders, query: string, signal?: AbortSignal) =>
    apiFetch<HelpSearchResults>("/api/v1/help/search", auth, { method: "POST", body: { query }, signal }),
  suggestAssistantQuestions: (auth: AuthHeaders, contextFeatureIds: string[], signal?: AbortSignal) =>
    apiFetch<AssistantSuggestions>("/api/v1/help/assistant/suggestions", auth, {
      method: "POST",
      body: { context_feature_ids: contextFeatureIds },
      signal,
    }),
  askAssistant: (
    auth: AuthHeaders,
    body: { query: string; context_feature_ids: string[]; previous_article_id: string },
    signal?: AbortSignal,
  ) => apiFetch<AssistantReply>("/api/v1/help/assistant", auth, { method: "POST", body, signal }),
  resolveHelpDestination: (auth: AuthHeaders, featureId: string, signal?: AbortSignal) =>
    apiFetch<HelpDestination>(`/api/v1/help/destinations/${encodeURIComponent(featureId)}`, auth, { signal }),
  getWhatsNew: (auth: AuthHeaders) => apiFetch<WhatsNewResponse>("/api/v1/me/whats-new", auth),
  ackWhatsNew: (auth: AuthHeaders, body: { announcement_ids?: string[]; all?: boolean }) =>
    apiFetch<WhatsNewAckResponse>("/api/v1/me/whats-new/ack", auth, { method: "POST", body }),
  updateMyTourState: (
    auth: AuthHeaders,
    tourId: string,
    body: { status: TourState["status"]; last_step_index?: number },
  ) => apiFetch<TourState>(`/api/v1/me/tours/${encodeURIComponent(tourId)}`, auth, { method: "POST", body }),
  getDashboard: (auth: AuthHeaders) => apiFetch<Dashboard>("/api/v1/dashboard", auth),
  getCalendarHolidays: (auth: AuthHeaders, year: number) =>
    apiFetch<CalendarHolidays>(`/api/v1/calendar/holidays?year=${year}`, auth),
  listStaff: (auth: AuthHeaders, params?: { clientId?: string; q?: string; limit?: number; offset?: number }) => {
    const query = new URLSearchParams();
    if (params?.clientId) query.set("client_id", params.clientId);
    if (params?.q) query.set("q", params.q);
    if (params?.limit !== undefined) query.set("limit", String(params.limit));
    if (params?.offset !== undefined) query.set("offset", String(params.offset));
    const qs = query.toString();
    return apiFetch<StaffListItem[]>(`/api/v1/staff${qs ? `?${qs}` : ""}`, auth);
  },
  // clientId scopes the response to exactly one selected employee-client
  // assignment (Task 6) - the Assigned Team table always passes the
  // selected row's own client_id (a row now represents one specific
  // assignment, not "the employee" ambiguously) so the panel never
  // receives another client relationship the caller didn't ask for.
  getStaffDetail: (auth: AuthHeaders, employeeId: string, clientId?: string | null) =>
    apiFetch<StaffDetail>(
      `/api/v1/staff/${employeeId}${clientId ? `?client_id=${clientId}` : ""}`,
      auth
    ),
  getLeaveBalances: (auth: AuthHeaders, employeeId: string) =>
    apiFetch<LeaveBalance[]>(`/api/v1/staff/${employeeId}/leave-balances`, auth),
  getLeaveRequests: (auth: AuthHeaders, employeeId: string) =>
    apiFetch<LeaveRequestItem[]>(`/api/v1/staff/${employeeId}/leave-requests`, auth),
  getTeamBalances: (auth: AuthHeaders) => apiFetch<TeamBalanceRow[]>("/api/v1/leave/team-balances", auth),
  // Team Member Leave Approval (v2.28.0). Decision POSTs are never retried.
  listLeaveApprovals: (auth: AuthHeaders, query: LeaveApprovalListQuery = {}) =>
    apiFetch<LeaveApprovalList>(`/api/v1/leave/approvals${leaveApprovalQuery(query)}`, auth),
  getLeaveApproval: (auth: AuthHeaders, id: string) =>
    apiFetch<LeaveApprovalRow>(`/api/v1/leave/approvals/${encodeURIComponent(id)}`, auth),
  getLeaveApprovalCount: (auth: AuthHeaders) =>
    apiFetch<{ enabled: boolean; pending: number; synthetic_pending?: number }>("/api/v1/leave/approvals/count", auth),
  // v2.31.0 in-app leave approval notifications. GET is safe to poll (answers
  // enabled=false while the feature is off); POST is refused during View-As.
  listLeaveNotifications: (auth: AuthHeaders) =>
    apiFetch<LeaveNotificationList>("/api/v1/leave/notifications", auth),
  markLeaveNotificationsRead: (auth: AuthHeaders, body: { ids?: string[]; request_id?: string; all?: boolean }) =>
    apiFetch<{ changed: number; unread: number }>("/api/v1/leave/notifications/read", auth, {
      method: "POST",
      body,
    }),
  decideLeaveRequest: (
    auth: AuthHeaders,
    id: string,
    body: { decision: "approve" | "reject"; request_version: string; note?: string },
  ) =>
    apiFetch<LeaveDecisionResult>(`/api/v1/leave/approvals/${encodeURIComponent(id)}/decision`, auth, {
      method: "POST",
      body,
    }),
  /** Non-production only: create (idempotent) or remove the labelled synthetic
   *  Team Member Leave Approval test data. The API refuses outside dev/test. */
  seedSyntheticLeaveApprovals: (auth: AuthHeaders) =>
    apiFetch<{ client_id: string; client_name: string; employees: number; requests: number; created: boolean }>(
      "/api/v1/leave/approvals/synthetic/seed",
      auth,
      { method: "POST" },
    ),
  removeSyntheticLeaveApprovals: (auth: AuthHeaders) =>
    apiFetch<{ removed: Record<string, number> }>("/api/v1/leave/approvals/synthetic", auth, { method: "DELETE" }),
  checkLeaveDecisionStatus: (auth: AuthHeaders, id: string) =>
    apiFetch<LeaveApprovalRow>(`/api/v1/leave/approvals/${encodeURIComponent(id)}/check-status`, auth, {
      method: "POST",
    }),
  // days omitted uses the backend's default recent window; pass 0 for
  // full, unbounded history (see LeaveView's "Load full history" action).
  getRequestApprovalHistory: (auth: AuthHeaders, requestId: string) =>
    apiFetch<ApprovalHistoryEvent[]>(
      `/api/v1/leave/requests/${encodeURIComponent(requestId)}/approval-history`,
      auth,
    ),
  getRecentRequests: (auth: AuthHeaders, days?: number) =>
    apiFetch<RecentRequestRow[]>(
      `/api/v1/leave/recent-requests${days !== undefined ? `?days=${days}` : ""}`,
      auth
    ),

  listAdminUsers: (auth: AuthHeaders, q?: string) =>
    apiFetch<AdminUser[]>(`/api/v1/admin/users${q ? `?q=${encodeURIComponent(q)}` : ""}`, auth),
  getAdminUserDetail: (auth: AuthHeaders, userId: string, opts?: { signal?: AbortSignal }) =>
    apiFetch<AdminUserDetail>(`/api/v1/admin/users/${userId}`, auth, { signal: opts?.signal }),
  patchUserActive: (auth: AuthHeaders, userId: string, isActive: boolean) =>
    apiFetch<AdminUser>(`/api/v1/admin/users/${userId}/active`, auth, {
      method: "PATCH",
      body: { is_active: isActive },
    }),
  setUserPortalAdmin: (auth: AuthHeaders, userId: string, isPortalAdmin: boolean) =>
    apiFetch<AdminUser>(`/api/v1/admin/users/${userId}/portal-admin`, auth, {
      method: "PATCH",
      body: { is_portal_admin: isPortalAdmin },
    }),
  // RBAC function-role grants (architecture plan §9). Both return the
  // target user's full active role-key list after the change.
  grantUserRole: (auth: AuthHeaders, userId: string, roleKey: string) =>
    apiFetch<{ user_id: string; roles: string[] }>(`/api/v1/admin/users/${userId}/roles`, auth, {
      method: "POST",
      body: { role_key: roleKey },
    }),
  revokeUserRole: (auth: AuthHeaders, userId: string, roleKey: string) =>
    apiFetch<{ user_id: string; roles: string[] }>(
      `/api/v1/admin/users/${userId}/roles/${encodeURIComponent(roleKey)}`,
      auth,
      { method: "DELETE" },
    ),
  // Bulk "set this user's assignable roles to exactly this set" - one txn,
  // one audit event per delta. The role editor calls this instead of N
  // sequential grant/revoke round-trips. Returns the full authoritative
  // AdminUser (same shape the list/detail endpoints emit - effective roles,
  // access_basis, flags) so the client can apply it without a follow-up read.
  setUserRoles: (auth: AuthHeaders, userId: string, roleKeys: string[]) =>
    apiFetch<AdminUser>(`/api/v1/admin/users/${userId}/roles`, auth, {
      method: "PUT",
      body: { role_keys: roleKeys },
    }),
  listAdminClients: (auth: AuthHeaders) => apiFetch<AdminClient[]>("/api/v1/admin/clients", auth),
  listClientLookup: (auth: AuthHeaders) =>
    apiFetch<ClientLookupOption[]>("/api/v1/admin/clients/lookup", auth),
  listUserLookup: (auth: AuthHeaders) =>
    apiFetch<UserLookupOption[]>("/api/v1/admin/users/lookup", auth),
  listAdminEmployees: (auth: AuthHeaders) => apiFetch<AdminEmployee[]>("/api/v1/admin/employees", auth),
  listRelationships: (auth: AuthHeaders) => apiFetch<Relationship[]>("/api/v1/admin/relationships", auth),
  grantRelationship: (
    auth: AuthHeaders,
    body: { user_id: string; client_id: string; assignment_type: string; manager_scope?: string | null }
  ) => apiFetch<Relationship>("/api/v1/admin/user-client-assignments", auth, { method: "POST", body }),
  revokeRelationship: (auth: AuthHeaders, id: string) =>
    apiFetch<Relationship>(`/api/v1/admin/user-client-assignments/${id}`, auth, {
      method: "PATCH",
      body: { status: "REVOKED" },
    }),

  addTeamMember: (auth: AuthHeaders, userClientAssignmentId: string, employeeId: string) =>
    apiFetch<{ id: string }>("/api/v1/admin/manager-employee-assignments", auth, {
      method: "POST",
      body: { user_client_assignment_id: userClientAssignmentId, employee_id: employeeId },
    }),
  listManagerEmployeeAssignmentsPaged: (
    auth: AuthHeaders,
    opts: {
      q?: string;
      page: number;
      pageSize: number;
      sort?: string | null;
      dir?: "asc" | "desc";
      status?: string;
      userClientAssignmentId?: string;
    },
  ) => {
    const p = new URLSearchParams({ page: String(opts.page), page_size: String(opts.pageSize) });
    if (opts.q) p.set("q", opts.q);
    if (opts.sort) {
      p.set("sort", opts.sort);
      p.set("dir", opts.dir ?? "asc");
    }
    if (opts.status) p.set("status", opts.status);
    if (opts.userClientAssignmentId) p.set("user_client_assignment_id", opts.userClientAssignmentId);
    return apiFetchPaged<ManagerEmployeeAssignmentRow>(
      `/api/v1/admin/manager-employee-assignments?${p.toString()}`,
      auth,
    );
  },
  revokeTeamMember: (auth: AuthHeaders, id: string) =>
    apiFetch<{ id: string }>(`/api/v1/admin/manager-employee-assignments/${id}`, auth, {
      method: "PATCH",
      body: { status: "REVOKED" },
    }),
  // BambooHR Team Defaults with Portal Add/Hide Overrides (v2.7.0): the
  // effective team view and the hide/restore overrides, both scoped to
  // one Team-scoped Client Manager's user_client_assignment_id. Never
  // touches BambooHR - every mutation here is portal-only.
  getEffectiveTeam: (auth: AuthHeaders, userClientAssignmentId: string) =>
    apiFetch<EffectiveTeamMember[]>(
      `/api/v1/admin/manager-employee-assignments/${userClientAssignmentId}/effective-team`,
      auth,
    ),
  hideTeamMember: (auth: AuthHeaders, userClientAssignmentId: string, employeeId: string, reason?: string) =>
    apiFetch<TeamMemberExclusionRow>(
      `/api/v1/admin/manager-employee-assignments/${userClientAssignmentId}/hide`,
      auth,
      { method: "POST", body: { employee_id: employeeId, reason: reason || undefined } },
    ),
  restoreTeamMember: (auth: AuthHeaders, userClientAssignmentId: string, employeeId: string) =>
    apiFetch<TeamMemberExclusionRow>(
      `/api/v1/admin/manager-employee-assignments/${userClientAssignmentId}/restore`,
      auth,
      { method: "POST", body: { employee_id: employeeId } },
    ),
  // Pre-login ("prospective") Team Visibility (v2.10.0) - the pre-login
  // mirror of the three calls above, keyed to a portal_preassignment_id
  // instead of a user_client_assignment_id. Never requires sign-in, never
  // writes to BambooHR.
  getPreassignmentEffectiveTeam: (auth: AuthHeaders, preassignmentId: string) =>
    apiFetch<EffectiveTeamMember[]>(
      `/api/v1/admin/preassignments/${preassignmentId}/effective-team`,
      auth,
    ),
  hidePreassignmentTeamMember: (auth: AuthHeaders, preassignmentId: string, employeeId: string, reason?: string) =>
    apiFetch<TeamMemberExclusionRow>(
      `/api/v1/admin/preassignments/${preassignmentId}/hide`,
      auth,
      { method: "POST", body: { employee_id: employeeId, reason: reason || undefined } },
    ),
  restorePreassignmentTeamMember: (auth: AuthHeaders, preassignmentId: string, employeeId: string) =>
    apiFetch<TeamMemberExclusionRow>(
      `/api/v1/admin/preassignments/${preassignmentId}/restore`,
      auth,
      { method: "POST", body: { employee_id: employeeId } },
    ),

  listPreassignments: (auth: AuthHeaders) => apiFetch<Preassignment[]>("/api/v1/admin/preassignments", auth),
  createPreassignment: (
    auth: AuthHeaders,
    body: {
      email: string;
      intended_role: string;
      client_id_hint?: string | null;
      mode?: string;
      reopen?: boolean;
      // Required (and only meaningful) when intended_role is
      // CLIENT_MANAGER - CLIENT_WIDE | TEAM_SCOPED. Never defaulted.
      manager_scope?: string | null;
      employee_ids?: string[];
    }
  ) => apiFetch<Preassignment>("/api/v1/admin/preassignments", auth, { method: "POST", body }),
  // "PENDING" reopens a CONVERTED intent so it can be reissued.
  patchPreassignment: (auth: AuthHeaders, id: string, statusValue: "APPROVED" | "REJECTED" | "PENDING") =>
    apiFetch<Preassignment>(`/api/v1/admin/preassignments/${id}`, auth, {
      method: "PATCH",
      body: { status: statusValue },
    }),
  // Edits a pending Team-scoped (or Client-wide) Client Manager
  // pre-assignment's scope and/or selected team before first login.
  // manage-only; refused server-side once CONVERTED/REJECTED.
  patchPreassignmentTeam: (
    auth: AuthHeaders,
    id: string,
    body: { manager_scope?: string | null; employee_ids: string[] }
  ) => apiFetch<Preassignment>(`/api/v1/admin/preassignments/${id}/team`, auth, { method: "PATCH", body }),
  // Active-employee-of-this-client-only projection backing the
  // Team-scoped multi-select - never another client's roster.
  listPreassignmentEligibleEmployees: (auth: AuthHeaders, clientId: string, q?: string) =>
    apiFetch<AdminEmployee[]>(
      `/api/v1/admin/preassignments/eligible-employees?client_id=${encodeURIComponent(clientId)}${q ? `&q=${encodeURIComponent(q)}` : ""}`,
      auth,
    ),

  // --- Derived access (auto Business Partner / Client Manager) ---
  listDerivedAccessGrants: (auth: AuthHeaders, userId?: string) =>
    apiFetch<DerivedAccessGrant[]>(
      `/api/v1/admin/derived-access-grants${userId ? `?user_id=${userId}` : ""}`,
      auth
    ),
  suppressDerivedAccess: (auth: AuthHeaders, body: { source_key: string; reason: string }) =>
    apiFetch<DerivedAccessSuppression>("/api/v1/admin/derived-access-suppressions", auth, {
      method: "POST",
      body,
    }),
  liftDerivedAccessSuppression: (auth: AuthHeaders, id: string) =>
    apiFetch<DerivedAccessSuppression>(`/api/v1/admin/derived-access-suppressions/${id}`, auth, {
      method: "PATCH",
      body: { is_active: false },
    }),
  reconcileUserDerivedAccess: (auth: AuthHeaders, userId: string) =>
    apiFetch<ReconcileUserResult>(`/api/v1/admin/users/${userId}/reconcile-derived-access`, auth, {
      method: "POST",
    }),

  // --- Derived Access Control Centre (guided workflow) ---
  getDerivedAccessStatus: (auth: AuthHeaders) =>
    apiFetch<DerivedAccessStatus>("/api/v1/admin/derived-access/status", auth),
  previewDerivedAccess: (auth: AuthHeaders) =>
    apiFetch<DerivedAccessActionResult>("/api/v1/admin/derived-access/preview", auth, { method: "POST" }),
  reconcileDerivedAccess: (auth: AuthHeaders) =>
    apiFetch<DerivedAccessActionResult>("/api/v1/admin/derived-access/reconcile", auth, { method: "POST" }),
  activateDerivedAccess: (auth: AuthHeaders, confirmation?: string) =>
    apiFetch<DerivedAccessActionResult>("/api/v1/admin/derived-access/activate", auth, {
      method: "POST",
      body: { confirmation: confirmation ?? "" },
    }),
  pauseDerivedAccess: (auth: AuthHeaders) =>
    apiFetch<DerivedAccessActionResult>("/api/v1/admin/derived-access/pause", auth, { method: "POST" }),
  setDerivedAccessAutoMaintenance: (auth: AuthHeaders, enabled: boolean) =>
    apiFetch<DerivedAccessActionResult>("/api/v1/admin/derived-access/auto-maintenance", auth, {
      method: "POST",
      body: { enabled },
    }),
  emergencyRollbackDerivedAccess: (auth: AuthHeaders) =>
    apiFetch<DerivedAccessActionResult>("/api/v1/admin/derived-access/emergency-rollback", auth, {
      method: "POST",
    }),

  listAnnouncementsAdmin: (auth: AuthHeaders) =>
    apiFetch<PortalAnnouncementAdmin[]>("/api/v1/admin/announcements", auth),
  createAnnouncement: (auth: AuthHeaders, body: AnnouncementFormFields) =>
    apiFetch<PortalAnnouncementAdmin>("/api/v1/admin/announcements", auth, { method: "POST", body }),
  updateAnnouncement: (auth: AuthHeaders, id: string, body: Partial<AnnouncementFormFields>) =>
    apiFetch<PortalAnnouncementAdmin>(`/api/v1/admin/announcements/${id}`, auth, { method: "PATCH", body }),
  deleteAnnouncement: (auth: AuthHeaders, id: string) =>
    apiFetch<void>(`/api/v1/admin/announcements/${id}`, auth, { method: "DELETE" }),
  // ---- Client Services: merchandise requests (v2.17.0) ----
  getMerchandiseCatalogue: (auth: AuthHeaders) =>
    apiFetch<MerchandiseCatalogue>("/api/v1/merchandise/catalogue", auth),
  /** Management read-only preview of the customer form (catalogue only, no clients). */
  previewMerchandiseForm: (auth: AuthHeaders) =>
    apiFetch<MerchandiseCatalogue>("/api/v1/admin/merchandise-requests/form-preview", auth),
  submitMerchandiseRequest: (
    auth: AuthHeaders,
    input: {
      client_id: string;
      item_key: string;
      comment?: string;
      quantity: number;
      custom_item_name?: string;
      details?: Partial<Record<MerchandiseDetailField, string>>;
      product_id?: string;
      variant_id?: string;
      artwork_id?: string;
      idempotency_key: string;
    },
  ) => apiFetch<MerchandiseRequestResult>("/api/v1/merchandise/requests", auth, { method: "POST", body: input }),
  uploadMerchandiseArtwork: (auth: AuthHeaders, clientId: string, file: File) =>
    apiMultipart<MerchandiseArtwork>("/api/v1/merchandise/artwork", auth, "POST", { client_id: clientId }, file),
  deleteMerchandiseArtwork: (auth: AuthHeaders, id: string) =>
    apiFetch<void>(`/api/v1/merchandise/artwork/${id}`, auth, { method: "DELETE" }),
  downloadMerchandiseArtwork: (auth: AuthHeaders, requestId: string) =>
    apiFetchBlob(`/api/v1/admin/merchandise-requests/${requestId}/artwork`, auth),
  // ---- Management -> Merchandise Catalogue (v2.20.0) ----
  listCatalogueProducts: (
    auth: AuthHeaders,
    opts: { q?: string; status?: string; includeArchived?: boolean; page?: number; pageSize?: number } = {},
  ) => {
    const p = new URLSearchParams();
    if (opts.q) p.set("q", opts.q);
    if (opts.status) p.set("status", opts.status);
    if (opts.includeArchived) p.set("include_archived", "true");
    if (opts.page) p.set("page", String(opts.page));
    if (opts.pageSize) p.set("page_size", String(opts.pageSize));
    const qs = p.toString();
    return apiFetch<AdminProductPage>(`/api/v1/admin/merchandise-catalogue/products${qs ? `?${qs}` : ""}`, auth);
  },
  getCatalogueProduct: (auth: AuthHeaders, id: string) =>
    apiFetch<AdminProduct>(`/api/v1/admin/merchandise-catalogue/products/${id}`, auth),
  previewCatalogueProduct: (auth: AuthHeaders, id: string) =>
    apiFetch<CatalogueProduct[]>(`/api/v1/admin/merchandise-catalogue/preview?product_id=${encodeURIComponent(id)}`, auth),
  createCatalogueProduct: (auth: AuthHeaders, input: ProductFieldsInput & { name: string; product_type: string }) =>
    apiFetch<AdminProduct>("/api/v1/admin/merchandise-catalogue/products", auth, { method: "POST", body: input }),
  updateCatalogueProduct: (auth: AuthHeaders, id: string, input: ProductFieldsInput) =>
    apiFetch<AdminProduct>(`/api/v1/admin/merchandise-catalogue/products/${id}`, auth, { method: "PATCH", body: input }),
  saveCatalogueVariants: (auth: AuthHeaders, id: string, variants: VariantInput[]) =>
    apiFetch<AdminProduct>(`/api/v1/admin/merchandise-catalogue/products/${id}/variants`, auth, {
      method: "PUT",
      body: { variants },
    }),
  changeCatalogueProductStatus: (
    auth: AuthHeaders,
    id: string,
    action: "publish" | "unpublish" | "archive" | "restore",
  ) =>
    apiFetch<AdminProduct>(`/api/v1/admin/merchandise-catalogue/products/${id}/status`, auth, {
      method: "POST",
      body: { action },
    }),
  uploadCatalogueImage: (auth: AuthHeaders, id: string, file: File, kind: "photo" | "size_guide", altText?: string) =>
    apiMultipart<AdminProduct>(
      `/api/v1/admin/merchandise-catalogue/products/${id}/images`,
      auth,
      "POST",
      { kind, alt_text: altText ?? "" },
      file,
    ),
  replaceCatalogueImage: (auth: AuthHeaders, id: string, imageId: string, file: File) =>
    apiMultipart<AdminProduct>(`/api/v1/admin/merchandise-catalogue/products/${id}/images/${imageId}/file`, auth, "PUT", {}, file),
  updateCatalogueImage: (auth: AuthHeaders, id: string, imageId: string, altText: string) =>
    apiFetch<AdminProduct>(`/api/v1/admin/merchandise-catalogue/products/${id}/images/${imageId}`, auth, {
      method: "PATCH",
      body: { alt_text: altText },
    }),
  reorderCatalogueImages: (auth: AuthHeaders, id: string, imageIds: string[]) =>
    apiFetch<AdminProduct>(`/api/v1/admin/merchandise-catalogue/products/${id}/images-order`, auth, {
      method: "PUT",
      body: { image_ids: imageIds },
    }),
  removeCatalogueImage: (auth: AuthHeaders, id: string, imageId: string) =>
    apiFetch<AdminProduct>(`/api/v1/admin/merchandise-catalogue/products/${id}/images/${imageId}`, auth, {
      method: "DELETE",
    }),
  listAdminMerchandiseRequests: (
    auth: AuthHeaders,
    opts: { status?: string; page?: number; pageSize?: number } = {},
  ) => {
    const p = new URLSearchParams();
    if (opts.status) p.set("status", opts.status);
    if (opts.page) p.set("page", String(opts.page));
    if (opts.pageSize) p.set("page_size", String(opts.pageSize));
    const qs = p.toString();
    return apiFetch<AdminMerchandiseRequestPage>(`/api/v1/admin/merchandise-requests${qs ? `?${qs}` : ""}`, auth);
  },
  listAdminMerchandiseRequestsEnriched: (
    auth: AuthHeaders,
    opts: { status?: string; page?: number; pageSize?: number; clientId?: string } = {},
  ) => {
    const p = new URLSearchParams();
    if (opts.status) p.set("status", opts.status);
    if (opts.page) p.set("page", String(opts.page));
    if (opts.pageSize) p.set("page_size", String(opts.pageSize));
    if (opts.clientId) p.set("client_id", opts.clientId);
    const qs = p.toString();
    return apiFetch<AdminMerchandiseRequestListPage>(`/api/v1/admin/merchandise-requests/enriched${qs ? `?${qs}` : ""}`, auth);
  },
  getAdminMerchandiseRequestDetail: (auth: AuthHeaders, id: string) =>
    apiFetch<AdminMerchandiseRequestDetailOut>(`/api/v1/admin/merchandise-requests/${id}/detail`, auth),
  checkHubSpotSetup: (auth: AuthHeaders) =>
    apiFetch<HubSpotCheck>("/api/v1/admin/merchandise-requests/hubspot-check", auth),
  reconcileMerchandiseRequest: (auth: AuthHeaders, id: string) =>
    apiFetch<AdminMerchandiseRequest>(`/api/v1/admin/merchandise-requests/${id}/reconcile`, auth, { method: "POST" }),
  releaseMerchandiseRequest: (auth: AuthHeaders, id: string, note: string) =>
    apiFetch<AdminMerchandiseRequest>(`/api/v1/admin/merchandise-requests/${id}/release`, auth, {
      method: "POST",
      body: { note },
    }),
  linkMerchandiseTicket: (auth: AuthHeaders, id: string, hubspotTicketId: string, note: string) =>
    apiFetch<AdminMerchandiseRequest>(`/api/v1/admin/merchandise-requests/${id}/link-ticket`, auth, {
      method: "POST",
      body: { hubspot_ticket_id: hubspotTicketId, note },
    }),
  // ---- Client Services: brochures & documents (v2.16.0) ----
  listClientDocuments: (
    auth: AuthHeaders,
    opts: { clientId?: string; audience?: "client_specific" | "all_clients" } = {},
  ) => {
    const p = new URLSearchParams();
    if (opts.clientId) p.set("client_id", opts.clientId);
    if (opts.audience) p.set("audience", opts.audience);
    const qs = p.toString();
    return apiFetch<ClientDocumentGroup[]>(`/api/v1/client-documents${qs ? `?${qs}` : ""}`, auth);
  },
  // v2.30.0: client options for the customer-side filter; global_view is true
  // only for a Portal Super Administrator (effective, View-As-aware identity).
  listClientDocumentFilters: (auth: AuthHeaders) =>
    apiFetch<ClientDocumentFilters>("/api/v1/client-documents/filters", auth),
  getClientDocumentBlob: (auth: AuthHeaders, id: string, disposition: "inline" | "attachment") =>
    apiFetchBlob(`/api/v1/client-documents/${id}/content?disposition=${disposition}`, auth),
  listAdminClientDocuments: (
    auth: AuthHeaders,
    opts: { clientId?: string; audience?: "client_specific" | "all_clients"; q?: string; page?: number; pageSize?: number } = {},
  ) => {
    const p = new URLSearchParams();
    if (opts.clientId) p.set("client_id", opts.clientId);
    if (opts.audience) p.set("audience", opts.audience);
    if (opts.q) p.set("q", opts.q);
    if (opts.page) p.set("page", String(opts.page));
    if (opts.pageSize) p.set("page_size", String(opts.pageSize));
    const qs = p.toString();
    return apiFetch<AdminClientDocumentPage>(`/api/v1/admin/client-documents${qs ? `?${qs}` : ""}`, auth);
  },
  listDocumentClients: (auth: AuthHeaders) =>
    apiFetch<{ id: string; name: string }[]>("/api/v1/admin/client-documents/clients", auth),
  getAdminClientDocumentBlob: (auth: AuthHeaders, id: string, disposition: "inline" | "attachment") =>
    apiFetchBlob(`/api/v1/admin/client-documents/${id}/content?disposition=${disposition}`, auth),
  uploadClientDocument: (
    auth: AuthHeaders,
    input: {
      clientId?: string;
      title: string;
      description?: string;
      audience: "client_specific" | "all_clients";
      resourceType: "uploaded_file" | "external_link";
      externalUrl?: string;
      file?: File;
    },
  ) => {
    const fields: Record<string, string> = {
      title: input.title,
      description: input.description ?? "",
      audience: input.audience,
      resource_type: input.resourceType,
    };
    if (input.clientId) fields.client_id = input.clientId;
    if (input.externalUrl) fields.external_url = input.externalUrl;
    return apiMultipart<AdminClientDocument>(
      "/api/v1/admin/client-documents",
      auth,
      "POST",
      fields,
      input.file,
    );
  },
  updateClientDocument: (
    auth: AuthHeaders,
    id: string,
    input: { title?: string; description?: string | null; audience?: string; client_id?: string | null; external_url?: string },
  ) =>
    apiFetch<AdminClientDocument>(`/api/v1/admin/client-documents/${id}`, auth, { method: "PATCH", body: input }),
  replaceClientDocumentFile: (auth: AuthHeaders, id: string, file: File) =>
    apiMultipart<AdminClientDocument>(`/api/v1/admin/client-documents/${id}/file`, auth, "PUT", {}, file),
  deleteClientDocument: (auth: AuthHeaders, id: string) =>
    apiFetch<void>(`/api/v1/admin/client-documents/${id}`, auth, { method: "DELETE" }),
  uploadAnnouncementMedia: (auth: AuthHeaders, file: File) =>
    apiUpload<{ url: string }>("/api/v1/admin/announcements/media", auth, file),
  uploadAnnouncementAttachment: (auth: AuthHeaders, file: File) =>
    apiUpload<{ url: string; name: string; mime: string }>("/api/v1/admin/announcements/attachment", auth, file),
  deleteStagedAnnouncementMedia: (auth: AuthHeaders, url: string) =>
    apiFetch<void>(`/api/v1/admin/announcements/media?url=${encodeURIComponent(url)}`, auth, { method: "DELETE" }),

  listAuditEvents: (auth: AuthHeaders) => apiFetch<AuditEvent[]>("/api/v1/admin/audit-events", auth),
  listAuditTimeline: (auth: AuthHeaders, filters: AuditTimelineFilters = {}) => {
    const search = new URLSearchParams();
    if (filters.category) search.set("category", filters.category);
    for (const a of filters.action ?? []) search.append("action", a);
    if (filters.actor_user_id) search.set("actor_user_id", filters.actor_user_id);
    if (filters.since) search.set("since", filters.since);
    if (filters.until) search.set("until", filters.until);
    if (filters.q) search.set("q", filters.q);
    if (filters.sort && filters.sort !== "timestamp") {
      search.set("sort", filters.sort);
      search.set("dir", filters.dir ?? "desc");
    } else if (filters.dir === "asc") {
      search.set("dir", "asc");
    }
    if (filters.cursor) search.set("cursor", filters.cursor);
    if (filters.page) search.set("page", String(filters.page));
    if (filters.page_size) search.set("page_size", String(filters.page_size));
    const qs = search.toString();
    return apiFetch<AuditTimelinePage>(`/api/v1/admin/audit-timeline${qs ? `?${qs}` : ""}`, auth);
  },

  // Data Explorer - read-only, Portal-Admin-only (enforced server-side).
  // tableKey must be one of the keys returned by listDataExplorerTables -
  // any other value 404s server-side, never a dynamic table lookup.
  listDataExplorerTables: (auth: AuthHeaders) =>
    apiFetch<{ tables: DataExplorerTable[] }>("/api/v1/admin/data-explorer/tables", auth),
  getDataExplorerRows: (
    auth: AuthHeaders,
    tableKey: string,
    params: { page?: number; page_size?: number; q?: string; sort?: string | null; dir?: "asc" | "desc" } = {}
  ) => {
    const search = new URLSearchParams();
    if (params.page) search.set("page", String(params.page));
    if (params.page_size) search.set("page_size", String(params.page_size));
    if (params.q) search.set("q", params.q);
    if (params.sort) {
      search.set("sort", params.sort);
      search.set("dir", params.dir ?? "asc");
    }
    const qs = search.toString();
    return apiFetch<DataExplorerRows>(
      `/api/v1/admin/data-explorer/${encodeURIComponent(tableKey)}${qs ? `?${qs}` : ""}`,
      auth
    );
  },
  getSyncStatus: (auth: AuthHeaders) => apiFetch<SyncStatus>("/api/v1/admin/sync-status", auth),
  listSyncRuns: (auth: AuthHeaders) => apiFetch<SyncRun[]>("/api/v1/admin/sync-runs", auth),
  triggerSync: (auth: AuthHeaders, dryRun: boolean) =>
    apiFetch<SyncRun>("/api/v1/admin/sync-runs", auth, { method: "POST", body: { dry_run: dryRun } }),
  // Exactly one of target.userId / target.email must be set - a userId
  // always starts an ordinary PROVISIONED session; an email starts a
  // PROVISIONED session too if it already resolves to a real user, or a
  // PROSPECTIVE preview (Task 5) otherwise. Mirrors POST /admin/view-as's
  // own "exactly one" validation.
  // `overrideActiveSession` (mgmt-ux-viewas item 1): set true only on a
  // user-confirmed retry of a request that just 409'd on the admin's own
  // already-active session - the backend then ends that session
  // (ended_reason="superseded") and starts this one in its place, within
  // the same request (two sequential commits, not one DB transaction - see
  // app/api/v1/admin.py::start_view_as's own comment for the precise
  // consistency guarantee: no window where two sessions are both usable,
  // though briefly neither is). Omitted/false on an ordinary first
  // attempt, so a normal start still 409s exactly as before when a
  // session is already active.
  startViewAs: (
    auth: AuthHeaders,
    target: { userId?: string; email?: string },
    reason: string,
    overrideActiveSession?: boolean
  ) =>
    apiFetch<ViewAsSession>("/api/v1/admin/view-as", auth, {
      method: "POST",
      body: {
        target_user_id: target.userId ?? null,
        target_email: target.email ?? null,
        reason,
        override_active_session: overrideActiveSession ?? false,
      },
    }),
  endViewAs: (auth: AuthHeaders, sessionId: string) =>
    apiFetch<void>(`/api/v1/admin/view-as/${sessionId}`, auth, { method: "DELETE" }),
  getActiveViewAs: (auth: AuthHeaders) => apiFetch<ViewAsSession | null>("/api/v1/admin/view-as/active", auth),
  // Task 5 - the searchable union of already-provisioned users and
  // never-logged-in BP/CM/pre-assigned identities eligible for preview.
  // `q` is optional client-side-equivalent server-side filtering (matches
  // email or display name); omit to fetch the full list once, the same
  // pattern already used for `users`/`relationships`/`derivedGrants`.
  listViewAsCandidates: (auth: AuthHeaders, q?: string) =>
    apiFetch<ViewAsCandidate[]>(`/api/v1/admin/view-as/candidates${q ? `?q=${encodeURIComponent(q)}` : ""}`, auth),

  // Access Lookup (v2.9.0) - consolidated, read-only pre-login identity
  // inspection tool. searchAccessLookup is bounded server-side (default 20,
  // max 50); getAccessLookupDetail fetches the full evidence dossier for
  // exactly one identity once the admin picks a search result. Read-only -
  // never creates/sends/mutates anything.
  searchAccessLookup: (auth: AuthHeaders, q: string, limit?: number) =>
    apiFetch<AccessLookupSummary[]>(
      `/api/v1/admin/access-lookup?q=${encodeURIComponent(q)}${limit ? `&limit=${limit}` : ""}`,
      auth,
    ),
  // Bounded (max 20), provisioned-users-only starting point for the combobox
  // before the admin types anything (v2.11.0) - deliberately NOT a smaller
  // version of searchAccessLookup's full BambooHR/preassignment/invitation
  // union; same permission gate and containment as the full search.
  getAccessLookupInitialOptions: (auth: AuthHeaders) =>
    apiFetch<AccessLookupSummary[]>(`/api/v1/admin/access-lookup/initial-options`, auth),
  getAccessLookupDetail: (auth: AuthHeaders, emailNormalized: string) =>
    apiFetch<AccessLookupDetail>(`/api/v1/admin/access-lookup/${encodeURIComponent(emailNormalized)}`, auth),

  // --- Management Overview (permission-scoped summary; replaces deriving
  // counts client-side from the full lists) ---
  // `fresh` bypasses the server's short TTL cache - the console passes it on a
  // post-mutation refresh so a widget reflects the change immediately.
  getOverviewSummary: (auth: AuthHeaders, fresh?: boolean) =>
    apiFetch<OverviewSummary>(
      `/api/v1/admin/overview-summary${fresh ? "?fresh=1" : ""}`,
      auth,
    ),

  // --- Per-user additive entitlements (Phase 5) ---
  getPermissionCatalogue: (auth: AuthHeaders) =>
    apiFetch<PermissionCatalogue>("/api/v1/admin/permission-catalogue", auth),
  getEffectiveAccess: (auth: AuthHeaders, userId: string) =>
    apiFetch<EffectiveAccess>(`/api/v1/admin/users/${userId}/effective-access`, auth),
  grantUserPermission: (auth: AuthHeaders, userId: string, permissionKey: string, reason: string) =>
    apiFetch<EffectiveAccess>(`/api/v1/admin/users/${userId}/permissions`, auth, {
      method: "POST",
      body: { permission_key: permissionKey, reason },
    }),
  revokeUserPermission: (auth: AuthHeaders, userId: string, permissionKey: string) =>
    apiFetch<EffectiveAccess>(
      `/api/v1/admin/users/${userId}/permissions/${encodeURIComponent(permissionKey)}`,
      auth,
      { method: "DELETE" },
    ),

  // --- Audit retention (Phase 7) ---
  getAuditRetentionConfig: (auth: AuthHeaders) =>
    apiFetch<AuditRetentionConfig>("/api/v1/admin/audit-retention-config", auth),
  updateAuditRetentionConfig: (
    auth: AuthHeaders,
    body: Partial<{
      auth_hot_days: number;
      admin_hot_days: number;
      operational_hot_days: number;
      cold_enabled: boolean;
      archive_destination: string;
    }>,
  ) => apiFetch<AuditRetentionConfig>("/api/v1/admin/audit-retention-config", auth, { method: "PUT", body }),
  getAuditRetentionProjection: (auth: AuthHeaders) =>
    apiFetch<AuditRetentionProjection>("/api/v1/admin/audit-retention-projection", auth),
  // Manual archive-eligibility check. dry_run: true (the only mode this UI
  // sends) reports what WOULD be archived/purged and touches nothing.
  runAuditRetentionDryRun: (auth: AuthHeaders) =>
    apiFetch<Record<string, unknown>>("/api/v1/admin/audit-retention/run", auth, {
      method: "POST",
      body: { dry_run: true },
    }),
  listAuditHolds: (auth: AuthHeaders, includeReleased = true) =>
    apiFetch<AuditHold[]>(
      `/api/v1/admin/audit-holds?include_released=${includeReleased ? "true" : "false"}`,
      auth,
    ),
  createAuditHold: (
    auth: AuthHeaders,
    body: { scope_kind: "all" | "action" | "actor" | "target"; scope_value: string; reason: string },
  ) => apiFetch<AuditHold>("/api/v1/admin/audit-holds", auth, { method: "POST", body }),
  releaseAuditHold: (auth: AuthHeaders, id: string) =>
    apiFetch<AuditHold>(`/api/v1/admin/audit-holds/${id}`, auth, { method: "DELETE" }),

  // --- Paginated Management lists (server-side; page metadata in headers) ---
  listAdminUsersPaged: (
    auth: AuthHeaders,
    opts: {
      q?: string;
      page: number;
      pageSize: number;
      sort?: string | null;
      dir?: "asc" | "desc";
      role?: string;
      active?: boolean;
      hasDirectGrant?: boolean;
      accessBasis?: string[];
    },
  ) => {
    const p = new URLSearchParams({ page: String(opts.page), page_size: String(opts.pageSize) });
    if (opts.q) p.set("q", opts.q);
    if (opts.sort) {
      p.set("sort", opts.sort);
      p.set("dir", opts.dir ?? "asc");
    }
    if (opts.role) p.set("role", opts.role);
    if (opts.active !== undefined) p.set("active", String(opts.active));
    if (opts.hasDirectGrant !== undefined) p.set("has_direct_grant", String(opts.hasDirectGrant));
    for (const b of opts.accessBasis ?? []) p.append("access_basis", b);
    return apiFetchPaged<AdminUser>(`/api/v1/admin/users?${p.toString()}`, auth);
  },
  listRelationshipsPaged: (
    auth: AuthHeaders,
    opts: {
      q?: string;
      page: number;
      pageSize: number;
      sort?: string | null;
      dir?: "asc" | "desc";
      status?: string;
      assignmentType?: string;
      source?: string;
    },
  ) => {
    const p = new URLSearchParams({ page: String(opts.page), page_size: String(opts.pageSize) });
    if (opts.q) p.set("q", opts.q);
    if (opts.sort) {
      p.set("sort", opts.sort);
      p.set("dir", opts.dir ?? "asc");
    }
    if (opts.status) p.set("status", opts.status);
    if (opts.assignmentType) p.set("assignment_type", opts.assignmentType);
    if (opts.source) p.set("source", opts.source);
    return apiFetchPaged<Relationship>(`/api/v1/admin/relationships?${p.toString()}`, auth);
  },
  listPreassignmentsPaged: (
    auth: AuthHeaders,
    opts: {
      q?: string;
      page: number;
      pageSize: number;
      sort?: string | null;
      dir?: "asc" | "desc";
      status?: string;
      intendedRole?: string;
    },
  ) => {
    const p = new URLSearchParams({ page: String(opts.page), page_size: String(opts.pageSize) });
    if (opts.q) p.set("q", opts.q);
    if (opts.sort) {
      p.set("sort", opts.sort);
      p.set("dir", opts.dir ?? "asc");
    }
    if (opts.status) p.set("status", opts.status);
    if (opts.intendedRole) p.set("intended_role", opts.intendedRole);
    return apiFetchPaged<Preassignment>(`/api/v1/admin/preassignments?${p.toString()}`, auth);
  },
  listAnnouncementsAdminPaged: (
    auth: AuthHeaders,
    opts: {
      q?: string;
      page: number;
      pageSize: number;
      sort?: string | null;
      dir?: "asc" | "desc";
      displayArea?: string;
      status?: string;
    },
  ) => {
    const p = new URLSearchParams({ page: String(opts.page), page_size: String(opts.pageSize) });
    if (opts.q) p.set("q", opts.q);
    if (opts.sort) {
      p.set("sort", opts.sort);
      p.set("dir", opts.dir ?? "asc");
    }
    if (opts.displayArea) p.set("display_area", opts.displayArea);
    if (opts.status) p.set("status", opts.status);
    return apiFetchPaged<PortalAnnouncementAdmin>(`/api/v1/admin/announcements?${p.toString()}`, auth);
  },
  // --- Portal Invitations ---
  listInvitationCandidates: (
    auth: AuthHeaders,
    opts: { q?: string; identityType?: string; invitationState?: string; firstLoginState?: string } = {},
  ) => {
    const p = new URLSearchParams();
    if (opts.q) p.set("q", opts.q);
    if (opts.identityType) p.set("identity_type", opts.identityType);
    if (opts.invitationState) p.set("invitation_state", opts.invitationState);
    if (opts.firstLoginState) p.set("first_login_state", opts.firstLoginState);
    const qs = p.toString();
    return apiFetch<InvitationCandidate[]>(
      `/api/v1/admin/invitation-candidates${qs ? `?${qs}` : ""}`,
      auth,
    );
  },
  listInvitationsPaged: (
    auth: AuthHeaders,
    opts: {
      q?: string;
      page: number;
      pageSize: number;
      sort?: string | null;
      dir?: "asc" | "desc";
      status?: string;
      cohort?: string;
    },
  ) => {
    const p = new URLSearchParams({ page: String(opts.page), page_size: String(opts.pageSize) });
    if (opts.q) p.set("q", opts.q);
    if (opts.sort) {
      p.set("sort", opts.sort);
      p.set("dir", opts.dir ?? "desc");
    }
    if (opts.status) p.set("status", opts.status);
    if (opts.cohort) p.set("cohort", opts.cohort);
    return apiFetchPaged<Invitation>(`/api/v1/admin/invitations?${p.toString()}`, auth);
  },
  createInvitation: (auth: AuthHeaders, body: { email: string; cohort?: string }) =>
    apiFetch<Invitation>("/api/v1/admin/invitations", auth, { method: "POST", body }),
  sendInvitation: (auth: AuthHeaders, id: string, force = false) =>
    apiFetch<Invitation>(`/api/v1/admin/invitations/${id}/send`, auth, { method: "POST", body: { force } }),
  resendInvitation: (auth: AuthHeaders, id: string, force = false) =>
    apiFetch<Invitation>(`/api/v1/admin/invitations/${id}/resend`, auth, { method: "POST", body: { force } }),
  // Reopen a REVOKED invitation into a valid sendable state and (by default)
  // send it. `send`/`resend` correctly 409 on a revoked row; this is the only
  // path that transitions `revoked` back. Returns the authoritative invitation
  // (may be `entra_unmatched` when there is no Entra match - not "resent").
  reopenInvitation: (auth: AuthHeaders, id: string, body?: { send?: boolean; force?: boolean }) =>
    apiFetch<Invitation>(`/api/v1/admin/invitations/${id}/reopen`, auth, {
      method: "POST",
      body: { send: true, force: true, ...(body ?? {}) },
    }),
  // Single-row read - used to re-sync one invitation after a 409.
  getInvitation: (auth: AuthHeaders, id: string) =>
    apiFetch<Invitation>(`/api/v1/admin/invitations/${id}`, auth),
  sendInvitationBatch: (auth: AuthHeaders, body: { ids?: string[]; cohort?: string; force?: boolean }) =>
    apiFetch<Invitation[]>("/api/v1/admin/invitations/send-batch", auth, { method: "POST", body }),
  revokeInvitation: (auth: AuthHeaders, id: string) =>
    apiFetch<Invitation>(`/api/v1/admin/invitations/${id}/revoke`, auth, { method: "POST" }),
  previewInvitation: (auth: AuthHeaders, id: string) =>
    apiFetch<InvitationPreview>(`/api/v1/admin/invitations/${id}/preview`, auth),
  entraB2bInvite: (auth: AuthHeaders, id: string) =>
    apiFetch<Invitation>(`/api/v1/admin/invitations/${id}/entra-b2b-invite`, auth, { method: "POST" }),
  getMailHealth: (auth: AuthHeaders) => apiFetch<MailHealth>("/api/v1/admin/mail/health", auth),
  getDeliveryTestConfig: (auth: AuthHeaders) =>
    apiFetch<DeliveryTestConfig>("/api/v1/admin/mail/delivery-test/config", auth),
  getDeliveryTestHistory: (auth: AuthHeaders) =>
    apiFetch<DeliveryTestResult[]>("/api/v1/admin/mail/delivery-test/history", auth),
  sendDeliveryTest: (auth: AuthHeaders, email: string) =>
    apiFetch<DeliveryTestResult>("/api/v1/admin/mail/delivery-test/send", auth, {
      method: "POST",
      body: { email },
    }),
  getInvitationDeliveryControls: (auth: AuthHeaders) =>
    apiFetch<DeliveryControls>("/api/v1/admin/invitation-delivery-controls", auth),
  addMailAllowlistEntry: (auth: AuthHeaders, body: { email: string; note?: string }) =>
    apiFetch<MailAllowlistEntry>("/api/v1/admin/mail-allowlist", auth, { method: "POST", body }),
  updateMailAllowlistEntry: (
    auth: AuthHeaders,
    id: string,
    body: { enabled?: boolean; note?: string },
  ) => apiFetch<MailAllowlistEntry>(`/api/v1/admin/mail-allowlist/${id}`, auth, { method: "PATCH", body }),
  deleteMailAllowlistEntry: (auth: AuthHeaders, id: string) =>
    apiFetch<{ deleted: boolean; normalized_email: string }>(
      `/api/v1/admin/mail-allowlist/${id}`,
      auth,
      { method: "DELETE" },
    ),
  refreshEntraDirectory: (auth: AuthHeaders) =>
    apiFetch<{
      synced: boolean;
      users_retrieved: number;
      created: number;
      updated: number;
      removed: number;
      unchanged: number;
      error: string | null;
      permission_denied: boolean;
    }>("/api/v1/admin/entra-directory/refresh", auth, { method: "POST" }),
  getEntraDirectoryStatus: (auth: AuthHeaders) =>
    apiFetch<{
      last_success_at: string | null;
      last_attempted_at: string | null;
      last_error: string;
    }>("/api/v1/admin/entra-directory/status", auth),

  listAuditEventsPaged: (auth: AuthHeaders, opts: { cursor?: string | null; limit?: number } = {}) => {
    const p = new URLSearchParams();
    if (opts.cursor) p.set("cursor", opts.cursor);
    if (opts.limit) p.set("limit", String(opts.limit));
    const qs = p.toString();
    return apiFetchPaged<AuditEvent>(`/api/v1/admin/audit-events${qs ? `?${qs}` : ""}`, auth);
  },
  listSyncRunsPaged: (
    auth: AuthHeaders,
    opts: { cursor?: string | null; limit?: number; status?: string; mode?: string; source?: string } = {},
  ) => {
    const p = new URLSearchParams();
    if (opts.cursor) p.set("cursor", opts.cursor);
    if (opts.limit) p.set("limit", String(opts.limit));
    if (opts.status) p.set("status", opts.status);
    if (opts.mode) p.set("mode", opts.mode);
    if (opts.source) p.set("source", opts.source);
    const qs = p.toString();
    return apiFetchPaged<SyncRun>(`/api/v1/admin/sync-runs${qs ? `?${qs}` : ""}`, auth);
  },

  // --- Application session (Phase 6) - best-effort logout close ---
  endAppSession: (auth: AuthHeaders, appSessionId?: string) =>
    apiFetch<void>("/api/v1/me/session/end", appSessionId ? { ...(auth ?? {}), "X-App-Session": appSessionId } : auth, {
      method: "POST",
    }),

  // --- v2.25.0: My Requests (customer) ---
  getMyMerchandiseRequests: (
    auth: AuthHeaders,
    opts: { client_id?: string; cursor?: string | null; limit?: number } = {},
  ) => {
    const p = new URLSearchParams();
    if (opts.client_id) p.set("client_id", opts.client_id);
    if (opts.cursor) p.set("cursor", opts.cursor);
    if (opts.limit) p.set("limit", String(opts.limit));
    const qs = p.toString();
    return apiFetch<MerchandiseMyRequestsPage>(`/api/v1/merchandise/my-requests${qs ? `?${qs}` : ""}`, auth);
  },
  getMyMerchandiseRequest: (auth: AuthHeaders, id: string) =>
    apiFetch<MerchandiseMyRequestOut>(`/api/v1/merchandise/my-requests/${id}`, auth),

  // --- v2.25.0: HubSpot owner runtime config ---
  getHubSpotOwners: (auth: AuthHeaders) =>
    apiFetch<HubSpotOwnersOut>("/api/v1/admin/merchandise-requests/hubspot/owners", auth),
  setHubSpotOwner: (auth: AuthHeaders, owner_id: string | null) =>
    apiFetch<HubSpotOwnerConfig>("/api/v1/admin/merchandise-requests/hubspot/owner", auth, {
      method: "PUT",
      body: { owner_id },
    }),

  // --- v2.25.0: Notification recipient runtime config ---
  getNotificationConfig: (auth: AuthHeaders) =>
    apiFetch<NotificationConfig>("/api/v1/admin/merchandise-requests/notification-config", auth),
  setNotificationConfig: (auth: AuthHeaders, recipients: string[]) =>
    apiFetch<NotificationConfig>("/api/v1/admin/merchandise-requests/notification-config", auth, {
      method: "PUT",
      body: { recipients },
    }),

  // --- v2.25.2: Entra directory search ---
  searchDirectoryRecipients: (auth: AuthHeaders, q: string) =>
    apiFetch<DirectoryRecipientSearchResult>(`/api/v1/admin/merchandise-requests/directory/search-recipients?q=${encodeURIComponent(q)}`, auth),
  searchDirectory: (auth: AuthHeaders, q: string) =>
    apiFetch<DirectorySearchResult>(`/api/v1/admin/merchandise-requests/directory/search?q=${encodeURIComponent(q)}`, auth),
  searchDirectoryOwners: (auth: AuthHeaders, q: string) =>
    apiFetch<DirectoryOwnerMatch[]>(`/api/v1/admin/merchandise-requests/directory/search-owners?q=${encodeURIComponent(q)}`, auth),
  directoryPhotoUrl: (objectId: string) =>
    `/api/v1/admin/merchandise-requests/directory/photo/${objectId}`,
};

/** v2.31.0 in-app Team Member Leave Approval notification. */
export type LeaveNotification = {
  id: string;
  request_id: string;
  team_member: string;
  client_name: string | null;
  leave_type: string | null;
  start_date: string;
  end_date: string;
  amount: number;
  units: string;
  created_at: string;
  status: "pending_approval" | "approved" | "rejected" | "cancelled" | "request_changed" | string;
  state: "awaiting" | "resolved";
  resolution: string;
  is_read: boolean;
  is_new: boolean;
  link: string;
};

export type LeaveNotificationList = {
  enabled: boolean;
  read_only: boolean;
  preview: boolean;
  unread: number;
  items: LeaveNotification[];
};
