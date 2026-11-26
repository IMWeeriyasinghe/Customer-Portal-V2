"use client";

import { useCallback, useState } from "react";

import { api, ApiError, type AuthHeaders, type PortalAnnouncementAdmin } from "@/lib/api";
import { config } from "@/lib/config";
import { isRichTextEmpty, richTextToPlain } from "@/lib/richText";
import { useServerTable, type ServerTableQuery } from "@/lib/useServerTable";

import { AuthenticatedImage } from "../ui/AuthenticatedImage";
import { Pagination } from "../ui/Pagination";
import { RichTextEditor } from "../ui/RichTextEditor";
import {
  AnnouncementsTable,
  announcementStatus,
  announcementStatusBadgeCls,
  Field,
  filterOutlineBtnCls,
  primaryBtnCls,
  selectCls,
} from "./adminShared";

type RunAction = (
  action: () => Promise<unknown>,
  keys?: readonly string[],
  opts?: { apply?: (result: unknown) => void; bumpOverview?: boolean },
) => Promise<void>;

/**
 * Dashboard Content management - the create/edit form + the sortable
 * existing-content table. All form state is local to this component; every
 * mutation goes through the parent's runAction / confirmedAction so targeted
 * refresh + the Overview bump stay centralised.
 */
export function AnnouncementsSection({
  hidden,
  headers,
  announcements,
  setAnnouncements,
  runAction,
  announcementKeys,
  onError,
}: {
  hidden: boolean;
  headers: AuthHeaders;
  announcements: PortalAnnouncementAdmin[];
  setAnnouncements: React.Dispatch<React.SetStateAction<PortalAnnouncementAdmin[]>>;
  runAction: RunAction;
  announcementKeys: readonly string[];
  onError: (message: string | null) => void;
}) {
  const [annEditingId, setAnnEditingId] = useState<string | null>(null);
  const [annTitle, setAnnTitle] = useState("");
  const [annSubtitle, setAnnSubtitle] = useState("");
  const [annCtaLabel, setAnnCtaLabel] = useState("");
  const [annCtaUrl, setAnnCtaUrl] = useState("");
  const [annImageUrl, setAnnImageUrl] = useState("");
  const [annAltText, setAnnAltText] = useState("");
  const [annArea, setAnnArea] = useState("News");
  const [annSortOrder, setAnnSortOrder] = useState(0);
  const [annStartDate, setAnnStartDate] = useState("");
  const [annEndDate, setAnnEndDate] = useState("");
  const [annUploading, setAnnUploading] = useState(false);
  const [annAttachmentName, setAnnAttachmentName] = useState("");
  const [annAttachmentMime, setAnnAttachmentMime] = useState("");
  const [annAttachmentUrl, setAnnAttachmentUrl] = useState("");
  const [annAttachmentUploading, setAnnAttachmentUploading] = useState(false);
  const [annDownloading, setAnnDownloading] = useState(false);
  const [annStagedImageUrl, setAnnStagedImageUrl] = useState<string | null>(null);
  const [annStagedAttachmentUrl, setAnnStagedAttachmentUrl] = useState<string | null>(null);

  // Server-driven existing-content table (Phase 4): search / area / status
  // / column sort / pagination all round-trip to the API.
  const annFetcher = useCallback(
    (q: ServerTableQuery) =>
      api.listAnnouncementsAdminPaged(headers, {
        q: q.q || undefined,
        page: q.page,
        pageSize: q.pageSize,
        sort: q.sort,
        dir: q.dir,
        displayArea: q.filters.display_area || undefined,
        status: q.filters.status || undefined,
      }),
    [headers],
  );
  const annTable = useServerTable<PortalAnnouncementAdmin>({
    urlKey: "ann",
    fetcher: annFetcher,
    enabled: !hidden,
    defaultSort: { col: "sort_order", dir: "asc" },
    filterKeys: ["display_area", "status"],
  });

  /** Best-effort cleanup of a THIS-SESSION staged (not-yet-saved) upload. */
  function cleanupStagedUpload(url: string | null) {
    if (!url) return;
    api.deleteStagedAnnouncementMedia(headers, url).catch(() => {});
  }

  /** Clears every form field, without touching any staged upload (used after a
   *  successful save - the staged file is now persisted). */
  function clearAnnouncementFormFields() {
    setAnnEditingId(null);
    setAnnTitle("");
    setAnnSubtitle("");
    setAnnCtaLabel("");
    setAnnCtaUrl("");
    setAnnImageUrl("");
    setAnnAltText("");
    setAnnArea("News");
    setAnnSortOrder(0);
    setAnnStartDate("");
    setAnnEndDate("");
    setAnnAttachmentUrl("");
    setAnnAttachmentName("");
    setAnnAttachmentMime("");
    setAnnStagedImageUrl(null);
    setAnnStagedAttachmentUrl(null);
  }

  /** Full reset/cancel - also cleans up any this-session staged upload. */
  function resetAnnouncementForm() {
    cleanupStagedUpload(annStagedImageUrl);
    cleanupStagedUpload(annStagedAttachmentUrl);
    clearAnnouncementFormFields();
  }

  function beginEditAnnouncement(a: PortalAnnouncementAdmin) {
    cleanupStagedUpload(annStagedImageUrl);
    cleanupStagedUpload(annStagedAttachmentUrl);
    setAnnEditingId(a.id);
    setAnnTitle(a.title ?? "");
    setAnnSubtitle(a.subtitle ?? "");
    setAnnCtaLabel(a.cta_label ?? "");
    setAnnCtaUrl(a.cta_url ?? "");
    setAnnImageUrl(a.image_url ?? "");
    setAnnAltText(a.alt_text ?? "");
    setAnnArea(a.display_area ?? "News");
    setAnnSortOrder(a.sort_order ?? 0);
    setAnnStartDate(a.start_date ?? "");
    setAnnEndDate(a.end_date ?? "");
    setAnnAttachmentUrl(a.attachment_url ?? "");
    setAnnAttachmentName(a.attachment_name ?? "");
    setAnnAttachmentMime(a.attachment_mime ?? "");
    setAnnStagedImageUrl(null);
    setAnnStagedAttachmentUrl(null);
  }

  function scrollToEditor(block: ScrollLogicalPosition = "nearest") {
    const editor = document.getElementById("dashboard-content-editor");
    if (editor && typeof editor.scrollIntoView === "function") {
      editor.scrollIntoView({ behavior: "smooth", block });
    }
  }

  return (
    <section
      id="admin-announcements"
      hidden={hidden}
      role="tabpanel"
      aria-labelledby="admin-tab-content"
    >
      <h2 className="text-lg font-semibold" style={{ color: "var(--dt-text-primary)" }}>
        Dashboard content management
      </h2>
      <p className="mt-1 text-sm" style={{ color: "var(--dt-text-muted)" }}>
        Review existing content and create or edit the selected item without leaving this workspace.
      </p>

      <div
        className="mt-4 flex flex-wrap items-center justify-between gap-3 rounded-xl border px-4 py-3"
        style={{
          borderColor: "var(--dt-border-base)",
          background: "linear-gradient(105deg, var(--dt-surface-50), color-mix(in srgb, var(--dt-warning, #f5b800) 9%, white))",
        }}
      >
        <div>
          <p className="text-sm font-semibold" style={{ color: "var(--dt-text-primary)" }}>
            Content workspace
          </p>
          <p className="text-xs" style={{ color: "var(--dt-text-muted)" }}>
            Select Edit from the library to load an item into the editor. Scheduling and publishing behaviour is unchanged.
          </p>
        </div>
        <button
          type="button"
          className={filterOutlineBtnCls}
          onClick={() => {
            resetAnnouncementForm();
            scrollToEditor("start");
          }}
        >
          + Create new content
        </button>
      </div>

      <div className="mt-4 grid min-w-0 items-start gap-5 xl:grid-cols-[minmax(0,1.35fr)_minmax(420px,0.85fr)]">
        <div className="min-w-0 xl:order-2 xl:sticky xl:top-[calc(var(--dt-header-height)+5.5rem)]">
          <div
            id="dashboard-content-editor"
            className="scroll-mt-36 overflow-hidden rounded-xl border shadow-sm"
            style={{ borderColor: "var(--dt-border-base)", background: "var(--dt-surface-0, white)" }}
          >
            <div
              className="flex items-center justify-between gap-3 border-b px-4 py-3"
              style={{ borderColor: "var(--dt-border-base)", background: "var(--dt-surface-50)" }}
            >
              <div>
                <p className="text-sm font-semibold" style={{ color: "var(--dt-text-primary)" }}>
                  {annEditingId ? "Edit dashboard content" : "Create dashboard content"}
                </p>
                <p className="text-xs" style={{ color: "var(--dt-text-muted)" }}>
                  {annEditingId ? "Update the selected library item." : "Prepare a new hero or news item."}
                </p>
              </div>
              <span
                className="rounded-full px-2.5 py-1 text-xs font-semibold"
                style={{ background: "var(--dt-pill-active-bg)", color: "var(--dt-pill-active-text)" }}
              >
                {annArea}
              </span>
            </div>

      <form
        onSubmit={(e) => {
          e.preventDefault();
          if (isRichTextEmpty(annTitle)) return;
          const body = {
            title: annTitle,
            subtitle: annSubtitle,
            cta_label: annCtaLabel,
            cta_url: annCtaUrl,
            image_url: annImageUrl,
            alt_text: annAltText,
            attachment_url: annAttachmentUrl,
            attachment_name: annAttachmentName,
            attachment_mime: annAttachmentMime,
            display_area: annArea,
            sort_order: annSortOrder,
            start_date: annStartDate || null,
            end_date: annEndDate || null,
          };
          const editingId = annEditingId;
          const action = editingId
            ? () => api.updateAnnouncement(headers, editingId, body)
            : () => api.createAnnouncement(headers, { ...body, is_active: true });
          runAction(action, announcementKeys, {
            apply: (row) => {
              const ann = row as PortalAnnouncementAdmin;
              setAnnouncements((prev) =>
                editingId
                  ? prev.map((x) => (x.id === ann.id ? ann : x))
                  : [ann, ...prev.filter((x) => x.id !== ann.id)],
              );
              if (editingId) annTable.mutateRow((x) => x.id === ann.id, () => ann);
              else annTable.reload();
            },
            bumpOverview: true,
          }).then(() => clearAnnouncementFormFields());
        }}
        data-testid="announcement-form"
        className="space-y-4 p-4"
      >
        <div className="grid gap-3 sm:grid-cols-[1.1fr_1fr]">
          <div className="min-w-0">
            <label className="dt-control-label">Title</label>
            <RichTextEditor
              value={annTitle}
              onChange={setAnnTitle}
              ariaLabel="Announcement title"
              minHeight="4rem"
              placeholder="Announcement title — emoji welcome 🎉"
            />
          </div>
          <div className="min-w-0">
            <label className="dt-control-label">Subtitle</label>
            <RichTextEditor
              value={annSubtitle}
              onChange={setAnnSubtitle}
              ariaLabel="Announcement subtitle"
              minHeight="4rem"
              placeholder="Optional supporting text"
            />
          </div>
        </div>

        <div className="grid gap-3 sm:grid-cols-[1fr_2fr]">
          <Field label="CTA label" className="min-w-0">
            <input value={annCtaLabel} onChange={(e) => setAnnCtaLabel(e.target.value)} className="w-full dt-control" />
          </Field>
          <Field label="CTA URL" className="min-w-0">
            <input
              value={annCtaUrl}
              onChange={(e) => setAnnCtaUrl(e.target.value)}
              placeholder="https://…"
              className="w-full dt-control"
            />
          </Field>
        </div>

        <div className="grid gap-3 sm:grid-cols-[minmax(0,1fr)_minmax(0,1.2fr)]">
          <Field label="Image" className="min-w-0">
            <div className="flex items-start gap-2">
              {annImageUrl && (
                <div className="flex flex-col items-center gap-1">
                  <AuthenticatedImage src={annImageUrl} alt="Preview" className="h-12 w-12 rounded object-cover" />
                  <button
                    type="button"
                    onClick={() => {
                      if (annStagedImageUrl === annImageUrl) {
                        cleanupStagedUpload(annStagedImageUrl);
                        setAnnStagedImageUrl(null);
                      }
                      setAnnImageUrl("");
                    }}
                    className="text-xs text-red-700 underline"
                  >
                    Remove
                  </button>
                </div>
              )}
              <div className="flex min-w-0 flex-1 flex-col gap-1">
                <input
                  value={annImageUrl}
                  onChange={(e) => setAnnImageUrl(e.target.value)}
                  placeholder="https://… or upload"
                  className="w-full dt-control"
                />
                <label
                  className="cursor-pointer rounded-md border px-2 py-1 text-center text-xs font-medium"
                  style={{ borderColor: "var(--dt-border-medium)" }}
                >
                  {annUploading ? "Uploading…" : "Upload image"}
                  <input
                    type="file"
                    accept="image/jpeg,image/png,image/gif,image/webp"
                    className="hidden"
                    disabled={annUploading}
                    onChange={async (e) => {
                      const file = e.target.files?.[0];
                      e.target.value = "";
                      if (!file) return;
                      setAnnUploading(true);
                      onError(null);
                      try {
                        const { url } = await api.uploadAnnouncementMedia(headers, file);
                        if (annStagedImageUrl) cleanupStagedUpload(annStagedImageUrl);
                        setAnnStagedImageUrl(url);
                        setAnnImageUrl(url);
                      } catch (err) {
                        onError(err instanceof ApiError ? err.message : "Image upload failed");
                      } finally {
                        setAnnUploading(false);
                      }
                    }}
                  />
                </label>
              </div>
            </div>
          </Field>
          <Field label="Image alt text" className="min-w-0">
            <input
              value={annAltText}
              onChange={(e) => setAnnAltText(e.target.value)}
              placeholder="Describes the image for screen readers"
              className="w-full dt-control"
            />
          </Field>
        </div>

        <div className="grid gap-3 sm:grid-cols-4">
          <Field label="Area" className="min-w-0">
            <select value={annArea} onChange={(e) => setAnnArea(e.target.value)} className={`w-full ${selectCls}`}>
              <option value="Hero">Hero</option>
              <option value="News">News</option>
            </select>
          </Field>
          <Field label="Sort order" className="min-w-0">
            <input
              type="number"
              value={annSortOrder}
              onChange={(e) => setAnnSortOrder(Number(e.target.value))}
              className="w-full dt-control"
            />
          </Field>
          <Field label="Start date" className="min-w-0">
            <input
              type="date"
              value={annStartDate}
              onChange={(e) => setAnnStartDate(e.target.value)}
              className="w-full dt-control"
            />
          </Field>
          <Field label="End date" className="min-w-0">
            <input
              type="date"
              value={annEndDate}
              onChange={(e) => setAnnEndDate(e.target.value)}
              className="w-full dt-control"
            />
          </Field>
        </div>

        <div
          className="flex flex-wrap items-end justify-between gap-3 border-t pt-4"
          style={{ borderColor: "var(--dt-border-base)" }}
        >
          <Field label="Attachment (PDF)">
            <div className="flex flex-col gap-1">
              {annAttachmentUrl && (
                <div className="flex items-center gap-2 text-xs">
                  <span className="truncate" style={{ maxWidth: "8rem" }}>
                    {annAttachmentName || "attachment.pdf"}
                  </span>
                  {annEditingId && (
                    <button
                      type="button"
                      disabled={annDownloading}
                      onClick={async () => {
                        setAnnDownloading(true);
                        onError(null);
                        try {
                          const res = await fetch(
                            `${config.apiBaseUrl}/api/v1/dashboard/announcements/${annEditingId}/attachment`,
                            { headers: headers ?? undefined },
                          );
                          if (!res.ok) throw new Error(`Download failed (${res.status})`);
                          const blob = await res.blob();
                          const objectUrl = URL.createObjectURL(blob);
                          const a = document.createElement("a");
                          a.href = objectUrl;
                          a.download = annAttachmentName || "attachment.pdf";
                          document.body.appendChild(a);
                          a.click();
                          a.remove();
                          URL.revokeObjectURL(objectUrl);
                        } catch (err) {
                          onError(err instanceof Error ? err.message : "Attachment download failed");
                        } finally {
                          setAnnDownloading(false);
                        }
                      }}
                      className="text-blue-700 underline"
                    >
                      {annDownloading ? "Downloading…" : "Download"}
                    </button>
                  )}
                  <button
                    type="button"
                    onClick={() => {
                      if (annStagedAttachmentUrl === annAttachmentUrl) {
                        cleanupStagedUpload(annStagedAttachmentUrl);
                        setAnnStagedAttachmentUrl(null);
                      }
                      setAnnAttachmentUrl("");
                      setAnnAttachmentName("");
                      setAnnAttachmentMime("");
                    }}
                    className="text-red-700 underline"
                  >
                    Remove
                  </button>
                </div>
              )}
              <label
                className="cursor-pointer rounded-md border px-2 py-1 text-center text-xs font-medium"
                style={{ borderColor: "var(--dt-border-medium)" }}
              >
                {annAttachmentUploading ? "Uploading…" : "Upload PDF"}
                <input
                  type="file"
                  accept="application/pdf"
                  className="hidden"
                  disabled={annAttachmentUploading}
                  onChange={async (e) => {
                    const file = e.target.files?.[0];
                    e.target.value = "";
                    if (!file) return;
                    setAnnAttachmentUploading(true);
                    onError(null);
                    try {
                      const result = await api.uploadAnnouncementAttachment(headers, file);
                      if (annStagedAttachmentUrl) cleanupStagedUpload(annStagedAttachmentUrl);
                      setAnnStagedAttachmentUrl(result.url);
                      setAnnAttachmentUrl(result.url);
                      setAnnAttachmentName(result.name);
                      setAnnAttachmentMime(result.mime);
                    } catch (err) {
                      onError(err instanceof ApiError ? err.message : "Attachment upload failed");
                    } finally {
                      setAnnAttachmentUploading(false);
                    }
                  }}
                />
              </label>
            </div>
          </Field>
          <div className="flex items-center gap-3">
            {annEditingId && (
              <button type="button" onClick={resetAnnouncementForm} className={filterOutlineBtnCls}>
                Cancel edit
              </button>
            )}
            <button type="submit" disabled={isRichTextEmpty(annTitle)} className={primaryBtnCls}>
              {annEditingId ? "Save changes" : "Create"}
            </button>
          </div>
        </div>
      </form>

          </div>
        </div>

        <div className="min-w-0 xl:order-1">
          <div className="mb-2 flex items-end justify-between gap-3">
            <div>
              <h3 className="text-base font-semibold" style={{ color: "var(--dt-text-primary)" }}>Content library</h3>
              <p className="text-xs" style={{ color: "var(--dt-text-muted)" }}>Search, filter and manage existing dashboard items.</p>
            </div>
          </div>
          <AnnouncementsTable
            announcements={announcements}
            server={annTable}
            Pagination={Pagination}
            statusOf={announcementStatus}
            statusBadgeCls={announcementStatusBadgeCls}
            onEdit={(a) => {
              beginEditAnnouncement(a);
              requestAnimationFrame(() => scrollToEditor());
            }}
            onToggleActive={(a) =>
              runAction(() => api.updateAnnouncement(headers, a.id, { is_active: !a.is_active }), undefined, {
                apply: (row) => {
                  const ann = row as PortalAnnouncementAdmin;
                  setAnnouncements((prev) => prev.map((x) => (x.id === ann.id ? ann : x)));
                  annTable.mutateRow((x) => x.id === ann.id, () => ann);
                },
                bumpOverview: true,
              })
            }
            onDelete={(a) => {
              if (!window.confirm(`Delete the announcement "${richTextToPlain(a.title)}"? This cannot be undone.`)) return;
              runAction(() => api.deleteAnnouncement(headers, a.id), announcementKeys, {
                apply: () => {
                  setAnnouncements((prev) => prev.filter((x) => x.id !== a.id));
                  annTable.removeRow((x) => x.id === a.id);
                },
                bumpOverview: true,
              });
            }}
          />
        </div>
      </div>
    </section>
  );
}
