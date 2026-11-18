"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import { downloadName, formatDate, formatFileSize, openOrDownloadPdf } from "@/components/services/servicesShared";
import { Combobox } from "@/components/ui/Combobox";
import { EmptyState, ErrorState } from "@/components/ui/EmptyState";
import { SkeletonTableRows } from "@/components/ui/Skeleton";
import { api, ApiError, type AdminClientDocument, type AuthHeaders } from "@/lib/api";

const PAGE_SIZE = 25;
const MAX_BYTES = 20 * 1024 * 1024; // mirrors the API default; the server is authoritative

type ClientOption = { id: string; name: string };

function errorText(err: unknown, fallback: string): string {
  if (err instanceof ApiError) return err.message || fallback;
  return fallback;
}

function preCheckPdf(file: File | null): string | null {
  if (!file) return "Choose a PDF file.";
  if (!file.name.toLowerCase().endsWith(".pdf") && file.type !== "application/pdf") return "Only PDF files are accepted.";
  if (file.size > MAX_BYTES) return "The file exceeds the 20 MB limit.";
  return null;
}

/**
 * Management → Client Documents (client_documents.manage). Upload, rename,
 * replace and remove the PDFs each client sees in Client Services. Every
 * write is followed by an authoritative re-read of the list; a request
 * generation counter discards any older in-flight list response, so a stale
 * fetch can never repaint a row after a mutation.
 */
export function ClientDocumentsSection({
  headers,
  active,
  canManage,
  viewAsActive,
}: {
  headers: AuthHeaders;
  active: boolean;
  canManage: boolean;
  viewAsActive: boolean;
}) {
  const [clients, setClients] = useState<ClientOption[]>([]);
  const [clientsLoading, setClientsLoading] = useState(false);
  const [clientsError, setClientsError] = useState<string | null>(null);
  const [clientsAttempt, setClientsAttempt] = useState(0);
  const [clientFilter, setClientFilter] = useState("");
  const [q, setQ] = useState("");
  const [page, setPage] = useState(1);
  const [items, setItems] = useState<AdminClientDocument[]>([]);
  const [total, setTotal] = useState(0);
  const [loading, setLoading] = useState(false);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [notice, setNotice] = useState<{ kind: "ok" | "error"; text: string } | null>(null);
  const [busyId, setBusyId] = useState<string | null>(null);
  const generation = useRef(0);

  // upload form
  const [upClient, setUpClient] = useState("");
  const [upTitle, setUpTitle] = useState("");
  const [upDescription, setUpDescription] = useState("");
  const [upFile, setUpFile] = useState<File | null>(null);
  const [uploading, setUploading] = useState(false);
  const fileInput = useRef<HTMLInputElement>(null);

  // inline edit / delete confirm
  const [editingId, setEditingId] = useState<string | null>(null);
  const [editTitle, setEditTitle] = useState("");
  const [editDescription, setEditDescription] = useState("");
  const [confirmDeleteId, setConfirmDeleteId] = useState<string | null>(null);

  const writesDisabled = !canManage || viewAsActive;

  const load = useCallback(async () => {
    if (!headers) return;
    const mine = ++generation.current;
    setLoading(true);
    setLoadError(null);
    try {
      const res = await api.listAdminClientDocuments(headers, {
        clientId: clientFilter || undefined,
        q: q.trim() || undefined,
        page,
        pageSize: PAGE_SIZE,
      });
      if (mine !== generation.current) return;
      setItems(res.items);
      setTotal(res.total);
    } catch (err) {
      if (mine !== generation.current) return;
      setLoadError(errorText(err, "The documents could not be loaded."));
    } finally {
      if (mine === generation.current) setLoading(false);
    }
  }, [headers, clientFilter, q, page]);

  // Clients a document may be uploaded for. A failure is shown (with a retry),
  // never silently rendered as an empty picker - v2.16.0 hid a 500 that way.
  useEffect(() => {
    if (!active || !headers) return;
    let cancelled = false;
    setClientsLoading(true);
    setClientsError(null);
    api
      .listDocumentClients(headers)
      .then((rows) => {
        if (!cancelled) setClients(rows);
      })
      .catch((err) => {
        if (cancelled) return;
        setClients([]);
        setClientsError(
          err instanceof ApiError && err.status === 403
            ? "You do not have permission to choose clients for documents."
            : errorText(err, "The client list could not be loaded."),
        );
      })
      .finally(() => {
        if (!cancelled) setClientsLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, [active, headers, clientsAttempt]);

  const clientOptions = clients.map((c) => ({ value: c.id, label: c.name }));
  const clientPlaceholder = clientsLoading
    ? "Loading clients…"
    : clientsError
      ? "Unable to load clients"
      : clients.length === 0
        ? "No eligible clients"
        : "Search for a client…";

  useEffect(() => {
    if (!active) return;
    const t = window.setTimeout(() => void load(), q ? 300 : 0);
    return () => window.clearTimeout(t);
  }, [active, load, q]);

  async function upload(e: React.FormEvent) {
    e.preventDefault();
    if (!headers || uploading) return;
    const problem = !upClient ? "Choose a client." : !upTitle.trim() ? "Enter a document name." : preCheckPdf(upFile);
    if (problem) {
      setNotice({ kind: "error", text: problem });
      return;
    }
    setUploading(true);
    setNotice(null);
    try {
      const doc = await api.uploadClientDocument(headers, {
        clientId: upClient,
        title: upTitle.trim(),
        description: upDescription.trim(),
        file: upFile as File,
      });
      setNotice({ kind: "ok", text: `Uploaded “${doc.title}” for ${doc.client_name}.` });
      setUpTitle("");
      setUpDescription("");
      setUpFile(null);
      if (fileInput.current) fileInput.current.value = "";
      await load();
    } catch (err) {
      setNotice({ kind: "error", text: errorText(err, "The upload failed. Nothing was saved.") });
    } finally {
      setUploading(false);
    }
  }

  async function saveEdit(doc: AdminClientDocument) {
    if (!headers) return;
    if (!editTitle.trim()) {
      setNotice({ kind: "error", text: "Enter a document name." });
      return;
    }
    setBusyId(doc.id);
    setNotice(null);
    try {
      await api.updateClientDocument(headers, doc.id, {
        title: editTitle.trim(),
        description: editDescription.trim() || null,
      });
      setEditingId(null);
      setNotice({ kind: "ok", text: "Document details saved." });
      await load();
    } catch (err) {
      setNotice({ kind: "error", text: errorText(err, "The changes could not be saved.") });
    } finally {
      setBusyId(null);
    }
  }

  async function replace(doc: AdminClientDocument, file: File | null) {
    if (!headers) return;
    const problem = preCheckPdf(file);
    if (problem) {
      setNotice({ kind: "error", text: problem });
      return;
    }
    setBusyId(doc.id);
    setNotice(null);
    try {
      await api.replaceClientDocumentFile(headers, doc.id, file as File);
      setNotice({ kind: "ok", text: `Replaced the file for “${doc.title}”.` });
      await load();
    } catch (err) {
      setNotice({ kind: "error", text: errorText(err, "The file could not be replaced. The previous file is unchanged.") });
    } finally {
      setBusyId(null);
    }
  }

  async function remove(doc: AdminClientDocument) {
    if (!headers) return;
    setBusyId(doc.id);
    setNotice(null);
    try {
      await api.deleteClientDocument(headers, doc.id);
      setConfirmDeleteId(null);
      setNotice({ kind: "ok", text: `Removed “${doc.title}”.` });
      await load();
    } catch (err) {
      setNotice({ kind: "error", text: errorText(err, "The document could not be removed.") });
    } finally {
      setBusyId(null);
    }
  }

  async function view(doc: AdminClientDocument) {
    setNotice(null);
    try {
      await openOrDownloadPdf(
        `/api/v1/admin/client-documents/${doc.id}/content?disposition=inline`,
        headers,
        "view",
        downloadName(doc.title),
      );
    } catch (err) {
      setNotice({ kind: "error", text: errorText(err, "The document could not be opened.") });
    }
  }

  const pages = Math.max(1, Math.ceil(total / PAGE_SIZE));
  const inputClass = "w-full rounded-md border bg-white px-3 py-2 text-sm";
  const border = { borderColor: "var(--dt-border-base)" };

  return (
    <div className="space-y-6">
      <div>
        <h2 className="text-lg font-semibold" style={{ color: "var(--dt-text-primary)" }}>
          Client Documents
        </h2>
        <p className="mt-1 text-sm text-slate-500">
          PDF brochures and documents shown to each client&apos;s users in Client Services → Brochures &amp;
          Documents. Only users with an active relationship to that client can see them.
        </p>
      </div>

      {viewAsActive && (
        <p className="rounded-md border border-amber-200 bg-amber-50 px-3 py-2 text-sm text-amber-900">
          Changes are disabled while View-As is active.
        </p>
      )}

      {notice && (
        <p
          role={notice.kind === "error" ? "alert" : "status"}
          className={`rounded-md border px-3 py-2 text-sm ${
            notice.kind === "error" ? "border-red-200 bg-red-50 text-red-800" : "border-green-200 bg-green-50 text-green-900"
          }`}
        >
          {notice.text}
        </p>
      )}

      {canManage && (
        <form onSubmit={upload} className="grid gap-3 rounded-2xl border bg-white p-4 md:grid-cols-2" style={border} aria-label="Upload a client document">
          <div>
            <span className="mb-1 block text-sm font-medium">Client</span>
            <Combobox
              label="Upload for client"
              value={upClient}
              onChange={setUpClient}
              options={clientOptions}
              placeholder={clientPlaceholder}
              emptyMessage={clientsError ? "Unable to load clients" : "No matching active client"}
              loading={clientsLoading}
              disabled={writesDisabled || clientsLoading || !!clientsError}
              menuWidth={360}
              className="w-full"
              showDropdownIndicator
            />
            {clientsError ? (
              <p role="alert" className="mt-1 text-xs text-red-700">
                {clientsError}{" "}
                <button type="button" className="underline" onClick={() => setClientsAttempt((n) => n + 1)}>
                  Try again
                </button>
              </p>
            ) : !clientsLoading && clients.length === 0 ? (
              <p className="mt-1 text-xs text-slate-500">There are no active external clients to upload documents for.</p>
            ) : null}
          </div>
          <div>
            <label htmlFor="cd-title" className="mb-1 block text-sm font-medium">Document name</label>
            <input id="cd-title" value={upTitle} maxLength={200} onChange={(e) => setUpTitle(e.target.value)} className={inputClass} style={border} disabled={writesDisabled} />
          </div>
          <div className="md:col-span-2">
            <label htmlFor="cd-description" className="mb-1 block text-sm font-medium">Description (optional)</label>
            <textarea id="cd-description" value={upDescription} maxLength={1000} rows={2} onChange={(e) => setUpDescription(e.target.value)} className={inputClass} style={border} disabled={writesDisabled} />
          </div>
          <div>
            <label htmlFor="cd-file" className="mb-1 block text-sm font-medium">PDF file (max 20 MB)</label>
            <input id="cd-file" ref={fileInput} type="file" accept="application/pdf,.pdf" onChange={(e) => setUpFile(e.target.files?.[0] ?? null)} className="text-sm" disabled={writesDisabled} />
          </div>
          <div className="flex items-end justify-end">
            <button type="submit" disabled={writesDisabled || uploading} className="rounded-md px-4 py-2 text-sm font-medium text-white disabled:opacity-60" style={{ background: "var(--dt-brand-orange)" }}>
              {uploading ? "Uploading…" : "Upload document"}
            </button>
          </div>
        </form>
      )}

      <div className="flex flex-wrap gap-3">
        <Combobox
          label="Filter by client"
          value={clientFilter}
          onChange={(v) => {
            setClientFilter(v);
            setPage(1);
          }}
          options={[{ value: "", label: "All clients" }, ...clientOptions]}
          placeholder="All clients"
          loading={clientsLoading}
          menuWidth={360}
        />
        <input aria-label="Search documents" placeholder="Search by name" value={q} onChange={(e) => { setQ(e.target.value); setPage(1); }} className="rounded-md border bg-white px-3 py-2 text-sm" style={border} />
      </div>

      {loadError ? (
        <ErrorState message={loadError} onRetry={() => void load()} />
      ) : loading && items.length === 0 ? (
        <table className="w-full"><tbody><SkeletonTableRows columns={4} rows={3} /></tbody></table>
      ) : items.length === 0 ? (
        <EmptyState title="No documents found." subtitle={clientFilter || q ? "Try a different client or search." : "Upload the first document above."} />
      ) : (
        <ul className="space-y-2" aria-label="Client documents" aria-busy={loading}>
          {items.map((doc) => {
            const busy = busyId === doc.id;
            const editing = editingId === doc.id;
            return (
              <li key={doc.id} className="rounded-xl border bg-white p-4" style={border}>
                {editing ? (
                  <div className="grid gap-2">
                    <label className="text-sm font-medium" htmlFor={`edit-title-${doc.id}`}>Document name</label>
                    <input id={`edit-title-${doc.id}`} value={editTitle} maxLength={200} onChange={(e) => setEditTitle(e.target.value)} className={inputClass} style={border} />
                    <label className="text-sm font-medium" htmlFor={`edit-desc-${doc.id}`}>Description</label>
                    <textarea id={`edit-desc-${doc.id}`} value={editDescription} maxLength={1000} rows={2} onChange={(e) => setEditDescription(e.target.value)} className={inputClass} style={border} />
                    <div className="flex gap-2">
                      <button type="button" disabled={busy} onClick={() => void saveEdit(doc)} className="rounded-md px-3 py-1.5 text-sm font-medium text-white disabled:opacity-60" style={{ background: "var(--dt-brand-orange)" }}>Save</button>
                      <button type="button" disabled={busy} onClick={() => setEditingId(null)} className="rounded-md border px-3 py-1.5 text-sm" style={border}>Cancel</button>
                    </div>
                  </div>
                ) : (
                  <div className="flex flex-col gap-3 lg:flex-row lg:items-start lg:justify-between">
                    <div className="min-w-0">
                      <p className="font-medium" style={{ color: "var(--dt-text-primary)" }}>{doc.title}</p>
                      <p className="text-xs font-semibold uppercase tracking-wide text-slate-500">{doc.client_name}</p>
                      {doc.description && <p className="mt-1 text-sm text-slate-600">{doc.description}</p>}
                      <p className="mt-1 text-xs text-slate-500">
                        {doc.original_filename} · {formatFileSize(doc.size_bytes)} · uploaded {formatDate(doc.uploaded_at)}
                        {doc.uploaded_by_label ? ` by ${doc.uploaded_by_label}` : ""}
                        {doc.file_replaced_at ? ` · file replaced ${formatDate(doc.file_replaced_at)}` : ""}
                      </p>
                    </div>
                    <div className="flex shrink-0 flex-wrap gap-2">
                      <button type="button" onClick={() => void view(doc)} className="rounded-md border px-3 py-1.5 text-sm" style={border} aria-label={`View ${doc.title}`}>View</button>
                      {canManage && (
                        <>
                          <button type="button" disabled={writesDisabled || busy} onClick={() => { setEditingId(doc.id); setEditTitle(doc.title); setEditDescription(doc.description ?? ""); }} className="rounded-md border px-3 py-1.5 text-sm disabled:opacity-60" style={border} aria-label={`Edit ${doc.title}`}>Edit</button>
                          <label className={`rounded-md border px-3 py-1.5 text-sm ${writesDisabled || busy ? "pointer-events-none opacity-60" : "cursor-pointer"}`} style={border}>
                            Replace file
                            <input type="file" accept="application/pdf,.pdf" className="sr-only" aria-label={`Replace file for ${doc.title}`} disabled={writesDisabled || busy} onChange={(e) => { const f = e.target.files?.[0] ?? null; e.target.value = ""; void replace(doc, f); }} />
                          </label>
                          {confirmDeleteId === doc.id ? (
                            <span className="flex items-center gap-2 text-sm">
                              Remove this document?
                              <button type="button" disabled={busy} onClick={() => void remove(doc)} className="rounded-md bg-red-700 px-3 py-1.5 text-sm font-medium text-white disabled:opacity-60">Remove</button>
                              <button type="button" onClick={() => setConfirmDeleteId(null)} className="rounded-md border px-3 py-1.5 text-sm" style={border}>Keep</button>
                            </span>
                          ) : (
                            <button type="button" disabled={writesDisabled || busy} onClick={() => setConfirmDeleteId(doc.id)} className="rounded-md border border-red-200 px-3 py-1.5 text-sm text-red-800 disabled:opacity-60" aria-label={`Remove ${doc.title}`}>Remove</button>
                          )}
                        </>
                      )}
                    </div>
                  </div>
                )}
              </li>
            );
          })}
        </ul>
      )}

      {pages > 1 && (
        <nav aria-label="Pagination" className="flex items-center justify-between text-sm">
          <button type="button" disabled={page <= 1} onClick={() => setPage((p) => p - 1)} className="rounded-md border px-3 py-1.5 disabled:opacity-50" style={border}>Previous</button>
          <span>Page {page} of {pages} · {total} documents</span>
          <button type="button" disabled={page >= pages} onClick={() => setPage((p) => p + 1)} className="rounded-md border px-3 py-1.5 disabled:opacity-50" style={border}>Next</button>
        </nav>
      )}
    </div>
  );
}
