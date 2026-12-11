"use client";

import { useMemo, useState } from "react";
import { EmptyState, ErrorState } from "@/components/ui/EmptyState";
import { SkeletonCard } from "@/components/ui/Skeleton";
import {
  api,
  ApiError,
  type ClientDocument,
  type ClientDocumentFilters,
  type ClientDocumentGroup,
} from "@/lib/api";
import { useAuthContext } from "@/lib/AuthContext";
import { useMe } from "@/lib/MeContext";
import { useResource } from "@/lib/useResource";
import { downloadName, formatDate, formatFileSize, openOrDownloadPdf, ServicesPageHeader } from "./servicesShared";

const ALL = "";

function DocActions({ doc, busy, onAct }: {
  doc: ClientDocument;
  busy: string | null;
  onAct: (doc: ClientDocument, mode: "view" | "download" | "open-link") => void;
}) {
  if (doc.resource_type === "external_link" && doc.external_url) {
    return (
      <a
        href={doc.external_url}
        target="_blank"
        rel="noopener noreferrer"
        className="rounded-md px-3 py-1.5 text-sm font-medium text-white"
        style={{ background: "var(--dt-brand-orange)" }}
      >
        Open Link ↗
      </a>
    );
  }
  return (
    <div className="flex shrink-0 gap-2">
      <button
        type="button"
        onClick={() => onAct(doc, "view")}
        disabled={busy !== null}
        aria-label={`View ${doc.title}`}
        className="rounded-md border px-3 py-1.5 text-sm font-medium hover:bg-orange-50 disabled:opacity-60"
        style={{ borderColor: "var(--dt-border-base)" }}
      >
        {busy === `${doc.id}:view` ? "Opening…" : "View"}
      </button>
      <button
        type="button"
        onClick={() => onAct(doc, "download")}
        disabled={busy !== null}
        aria-label={`Download ${doc.title}`}
        className="rounded-md px-3 py-1.5 text-sm font-medium text-white disabled:opacity-60"
        style={{ background: "var(--dt-brand-orange)" }}
      >
        {busy === `${doc.id}:download` ? "Downloading…" : "Download"}
      </button>
    </div>
  );
}

function DocMeta({ doc }: { doc: ClientDocument }) {
  if (doc.resource_type === "external_link") {
    return (
      <p className="mt-1 text-xs" style={{ color: "var(--dt-text-muted)" }}>
        External link · Updated {formatDate(doc.updated_at)}
      </p>
    );
  }
  return (
    <p className="mt-1 text-xs" style={{ color: "var(--dt-text-muted)" }}>
      Uploaded {formatDate(doc.uploaded_at)} · PDF
      {doc.size_bytes != null ? ` · ${formatFileSize(doc.size_bytes)}` : ""}
    </p>
  );
}

export function BrochuresView() {
  const { headers, viewAsKey } = useAuthContext();
  const { me, loading: meLoading } = useMe();

  // v2.30.0: a Portal Super Administrator (effective identity - View-As
  // shows the target's roles) gets the global view with server-side client
  // and audience filters. The backend decides eligibility; this only picks
  // which controls to show, and `global_view` must also be confirmed by it.
  const maybeGlobal = Boolean(me?.roles?.includes("portal_super_administrator"));
  const filters = useResource<ClientDocumentFilters>(
    `client-document-filters:${me?.user_id ?? "anon"}:${viewAsKey ?? ""}`,
    () => api.listClientDocumentFilters(headers),
    { enabled: Boolean(headers) && Boolean(me) && maybeGlobal },
  );
  const globalView = maybeGlobal && Boolean(filters.data?.global_view);
  const [clientFilter, setClientFilter] = useState(ALL);
  const [audienceFilter, setAudienceFilter] = useState<"" | "client_specific" | "all_clients">("");
  const serverClient = globalView ? clientFilter : ALL;
  const serverAudience = globalView ? audienceFilter : "";

  const resource = useResource<ClientDocumentGroup[]>(
    `client-documents:${me?.user_id ?? "anon"}:${viewAsKey ?? ""}${globalView ? `:${serverClient}:${serverAudience}` : ""}`,
    () =>
      api.listClientDocuments(headers, {
        clientId: serverClient || undefined,
        audience: serverAudience || undefined,
      }),
    { enabled: Boolean(headers) && Boolean(me) },
  );
  const [busy, setBusy] = useState<string | null>(null);
  const [actionError, setActionError] = useState<string | null>(null);

  const groups = useMemo(() => resource.data ?? [], [resource.data]);
  const shown = clientFilter && !globalView
    ? groups.filter((g) => g.client_id === clientFilter || g.client_id === null)
    : groups;
  const namedGroups = groups.filter((g) => g.client_id !== null);
  const multiClient = globalView || namedGroups.length > 1;

  async function act(doc: ClientDocument, mode: "view" | "download") {
    setActionError(null);
    setBusy(`${doc.id}:${mode}`);
    try {
      await openOrDownloadPdf(
        `/api/v1/client-documents/${doc.id}/content?disposition=${mode === "view" ? "inline" : "attachment"}`,
        headers,
        mode,
        downloadName(doc.title),
      );
    } catch (err) {
      setActionError(
        err instanceof ApiError && err.status === 404
          ? "This document is no longer available. Refresh the list to see the latest documents."
          : "The document could not be opened. Please try again.",
      );
    } finally {
      setBusy(null);
    }
  }

  const hasAnyDocs = groups.some((g) => g.documents.length > 0);

  return (
    <div className="mx-auto max-w-[1600px] px-4 py-6 sm:px-6 sm:py-8 lg:px-8">
      <ServicesPageHeader
        title="Brochures & Documents"
        intro="Brochures, information documents and resources shared by Dijital Team."
        breadcrumb={{ href: "/services", label: "Client Services" }}
      />

      {meLoading && !me ? (
        <SkeletonCard className="h-40" />
      ) : resource.error ? (
        <ErrorState message="The documents could not be loaded." onRetry={() => void resource.refetch()} />
      ) : resource.loading && !resource.data ? (
        <div className="space-y-3" aria-busy="true">
          <SkeletonCard className="h-20" />
          <SkeletonCard className="h-20" />
        </div>
      ) : (
        <>
          {globalView && (
            <div className="mb-4 flex flex-wrap items-center gap-x-4 gap-y-2" data-testid="brochure-global-filters">
              <div className="flex items-center gap-2">
                <label htmlFor="brochure-client-filter" className="text-sm" style={{ color: "var(--dt-text-secondary)" }}>
                  Client
                </label>
                <select
                  id="brochure-client-filter"
                  value={clientFilter}
                  onChange={(e) => setClientFilter(e.target.value)}
                  className="rounded-md border bg-white px-3 py-1.5 text-sm"
                  style={{ borderColor: "var(--dt-border-base)" }}
                >
                  <option value={ALL}>All clients</option>
                  {(filters.data?.clients ?? []).map((c) => (
                    <option key={c.id} value={c.id}>
                      {c.name}
                    </option>
                  ))}
                </select>
              </div>
              <div className="flex items-center gap-2">
                <label htmlFor="brochure-audience-filter" className="text-sm" style={{ color: "var(--dt-text-secondary)" }}>
                  Audience
                </label>
                <select
                  id="brochure-audience-filter"
                  value={audienceFilter}
                  onChange={(e) => setAudienceFilter(e.target.value as "" | "client_specific" | "all_clients")}
                  className="rounded-md border bg-white px-3 py-1.5 text-sm"
                  style={{ borderColor: "var(--dt-border-base)" }}
                >
                  <option value="">All audiences</option>
                  <option value="client_specific">Client-specific</option>
                  <option value="all_clients">All users</option>
                </select>
              </div>
              <p className="w-full text-xs" style={{ color: "var(--dt-text-muted)" }}>
                Super Administrator view: documents for every active client. Use the filters to narrow the list.
              </p>
            </div>
          )}
          {multiClient && !globalView && (
            <div className="mb-4 flex flex-wrap items-center gap-2">
              <label htmlFor="brochure-client-filter" className="text-sm" style={{ color: "var(--dt-text-secondary)" }}>
                Client
              </label>
              <select
                id="brochure-client-filter"
                value={clientFilter}
                onChange={(e) => setClientFilter(e.target.value)}
                className="rounded-md border bg-white px-3 py-1.5 text-sm"
                style={{ borderColor: "var(--dt-border-base)" }}
              >
                <option value={ALL}>All clients</option>
                {namedGroups.map((g) => (
                  <option key={g.client_id!} value={g.client_id!}>
                    {g.client_name}
                  </option>
                ))}
              </select>
            </div>
          )}

          {actionError && (
            <p role="alert" className="mb-4 rounded-md border border-red-200 bg-red-50 px-3 py-2 text-sm text-red-800">
              {actionError}
            </p>
          )}

          {!hasAnyDocs ? (
            <EmptyState
              title="No documents have been shared yet."
              subtitle="Documents and resources uploaded by Dijital Team will appear here."
            />
          ) : (
            <div className="space-y-6">
              {shown
                .filter((g) => g.documents.length > 0)
                .map((group) => {
                  const isAllClients = group.client_id === null;
                  return (
                    <section key={group.client_id ?? "all_clients"} aria-labelledby={`group-${group.client_id ?? "all_clients"}`}>
                      {(multiClient || isAllClients) && (
                        <div className="mb-2 flex items-center gap-2">
                          {isAllClients && (
                            <span
                              className="rounded px-1.5 py-0.5 text-xs font-semibold uppercase tracking-wide"
                              style={{ background: "var(--dt-brand-orange)", color: "#fff", opacity: 0.9 }}
                            >
                              All Users
                            </span>
                          )}
                          <h2
                            id={`group-${group.client_id ?? "all_clients"}`}
                            className="text-sm font-semibold uppercase tracking-wide"
                            style={{ color: "var(--dt-text-secondary)" }}
                          >
                            {group.client_name}
                          </h2>
                        </div>
                      )}
                      <ul className="space-y-2" aria-label={`Documents for ${group.client_name}`}>
                        {group.documents.map((doc) => (
                          <li
                            key={doc.id}
                            className="flex flex-col gap-3 rounded-xl border bg-white p-4 sm:flex-row sm:items-center sm:justify-between"
                            style={{ borderColor: "var(--dt-border-base)" }}
                          >
                            <div className="min-w-0 flex items-start gap-3">
                              {doc.resource_type === "external_link" ? (
                                <span
                                  className="mt-0.5 shrink-0 rounded-md px-1.5 py-0.5 text-xs font-medium"
                                  style={{ background: "#eff6ff", color: "#1d4ed8", border: "1px solid #bfdbfe" }}
                                  title="External link"
                                >
                                  Link
                                </span>
                              ) : (
                                <span
                                  className="mt-0.5 shrink-0 rounded-md px-1.5 py-0.5 text-xs font-medium"
                                  style={{ background: "#f0fdf4", color: "#166534", border: "1px solid #bbf7d0" }}
                                  title="PDF document"
                                >
                                  PDF
                                </span>
                              )}
                              <div>
                                <p className="font-medium" style={{ color: "var(--dt-text-primary)" }}>
                                  {doc.title}
                                </p>
                                {doc.description && (
                                  <p className="mt-0.5 line-clamp-2 text-sm" style={{ color: "var(--dt-text-muted)" }}>
                                    {doc.description}
                                  </p>
                                )}
                                <DocMeta doc={doc} />
                              </div>
                            </div>
                            <DocActions doc={doc} busy={busy} onAct={(d, mode) => void act(d, mode as "view" | "download")} />
                          </li>
                        ))}
                      </ul>
                    </section>
                  );
                })}
            </div>
          )}
        </>
      )}
    </div>
  );
}
