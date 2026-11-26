"use client";

import { useMemo, useState } from "react";
import { EmptyState, ErrorState } from "@/components/ui/EmptyState";
import { SkeletonCard } from "@/components/ui/Skeleton";
import { api, ApiError, clientServiceClientIds, type ClientDocument, type ClientDocumentGroup } from "@/lib/api";
import { useAuthContext } from "@/lib/AuthContext";
import { useMe } from "@/lib/MeContext";
import { useResource } from "@/lib/useResource";
import { downloadName, formatDate, formatFileSize, openOrDownloadPdf, ServicesPageHeader } from "./servicesShared";

const ALL = "";

export function BrochuresView() {
  const { headers, viewAsKey } = useAuthContext();
  const { me, loading: meLoading } = useMe();
  const eligible = clientServiceClientIds(me, "brochures").length > 0;

  // View-As-aware cache key, so a previewed identity never sees another's list.
  const resource = useResource<ClientDocumentGroup[]>(
    `client-documents:${me?.user_id ?? "anon"}:${viewAsKey ?? ""}`,
    () => api.listClientDocuments(headers),
    { enabled: Boolean(headers) && eligible },
  );
  const [clientFilter, setClientFilter] = useState(ALL);
  const [busy, setBusy] = useState<string | null>(null);
  const [actionError, setActionError] = useState<string | null>(null);

  const groups = useMemo(() => resource.data ?? [], [resource.data]);
  const shown = clientFilter ? groups.filter((g) => g.client_id === clientFilter) : groups;
  const multiClient = groups.length > 1;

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

  return (
    <div className="mx-auto max-w-[1600px] px-4 py-6 sm:px-6 sm:py-8 lg:px-8">
      <ServicesPageHeader
        title="Brochures & Documents"
        intro="Brochures and information documents shared with your organisation by Dijital Team."
        breadcrumb={{ href: "/services", label: "Client Services" }}
      />

      {meLoading && !me ? (
        <SkeletonCard className="h-40" />
      ) : !eligible ? (
        <EmptyState
          title="Brochures & Documents is not available for your account."
          subtitle="Documents are shared with users linked to a client organisation."
        />
      ) : resource.error ? (
        <ErrorState message="The documents could not be loaded." onRetry={() => void resource.refetch()} />
      ) : resource.loading && !resource.data ? (
        <div className="space-y-3" aria-busy="true">
          <SkeletonCard className="h-20" />
          <SkeletonCard className="h-20" />
        </div>
      ) : (
        <>
          {multiClient && (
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
                {groups.map((g) => (
                  <option key={g.client_id} value={g.client_id}>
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

          {shown.every((g) => g.documents.length === 0) ? (
            <EmptyState
              title="No documents have been shared yet."
              subtitle="Documents uploaded by Dijital Team for your organisation will appear here."
            />
          ) : (
            <div className="space-y-6">
              {shown
                .filter((g) => g.documents.length > 0)
                .map((group) => (
                  <section key={group.client_id} aria-labelledby={`client-${group.client_id}`}>
                    {multiClient && (
                      <h2
                        id={`client-${group.client_id}`}
                        className="mb-2 text-sm font-semibold uppercase tracking-wide"
                        style={{ color: "var(--dt-text-secondary)" }}
                      >
                        {group.client_name}
                      </h2>
                    )}
                    <ul className="space-y-2" aria-label={`Documents for ${group.client_name}`}>
                      {group.documents.map((doc) => (
                        <li
                          key={doc.id}
                          className="flex flex-col gap-3 rounded-xl border bg-white p-4 sm:flex-row sm:items-center sm:justify-between"
                          style={{ borderColor: "var(--dt-border-base)" }}
                        >
                          <div className="min-w-0">
                            <p className="font-medium" style={{ color: "var(--dt-text-primary)" }}>
                              {doc.title}
                            </p>
                            {doc.description && (
                              <p className="mt-0.5 line-clamp-2 text-sm" style={{ color: "var(--dt-text-muted)" }}>
                                {doc.description}
                              </p>
                            )}
                            <p className="mt-1 text-xs" style={{ color: "var(--dt-text-muted)" }}>
                              Uploaded {formatDate(doc.uploaded_at)} · PDF · {formatFileSize(doc.size_bytes)}
                            </p>
                          </div>
                          <div className="flex shrink-0 gap-2">
                            <button
                              type="button"
                              onClick={() => void act(doc, "view")}
                              disabled={busy !== null}
                              aria-label={`View ${doc.title}`}
                              className="rounded-md border px-3 py-1.5 text-sm font-medium hover:bg-orange-50 disabled:opacity-60"
                              style={{ borderColor: "var(--dt-border-base)" }}
                            >
                              {busy === `${doc.id}:view` ? "Opening…" : "View"}
                            </button>
                            <button
                              type="button"
                              onClick={() => void act(doc, "download")}
                              disabled={busy !== null}
                              aria-label={`Download ${doc.title}`}
                              className="rounded-md px-3 py-1.5 text-sm font-medium text-white disabled:opacity-60"
                              style={{ background: "var(--dt-brand-orange)" }}
                            >
                              {busy === `${doc.id}:download` ? "Downloading…" : "Download"}
                            </button>
                          </div>
                        </li>
                      ))}
                    </ul>
                  </section>
                ))}
            </div>
          )}
        </>
      )}
    </div>
  );
}
