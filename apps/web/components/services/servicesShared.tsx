"use client";

import Link from "next/link";
import type { ReactNode } from "react";
import type { AuthHeaders, ClientServiceKey } from "@/lib/api";
import { apiFetchBlob } from "@/lib/api";

/**
 * Client Services registry. Adding a future service = one entry here + its
 * route. A card only renders when /api/v1/me lists the service for this
 * identity (the API enforces the same rule on every endpoint).
 */
export interface ClientServiceDefinition {
  key: ClientServiceKey;
  title: string;
  description: string;
  href: string;
  icon: string;
}

export const CLIENT_SERVICES: readonly ClientServiceDefinition[] = [
  {
    key: "brochures",
    title: "Brochures & Documents",
    description: "View and download brochures and information documents shared by Dijital Team.",
    href: "/services/brochures",
    icon: "📚",
  },
  {
    key: "merchandise",
    title: "Merchandise Requests",
    description: "Request branded merchandise, gift vouchers, gift hampers, wellness packs - or anything else as a custom request.",
    href: "/services/merchandise",
    icon: "🎁",
  },
];

export function ServicesPageHeader({
  title,
  intro,
  breadcrumb,
}: {
  title: string;
  intro?: ReactNode;
  breadcrumb?: { href: string; label: string };
}) {
  return (
    <header className="mb-6">
      {breadcrumb ? (
        <nav aria-label="Breadcrumb" className="mb-2 text-sm" style={{ color: "var(--dt-text-muted)" }}>
          <Link href={breadcrumb.href} className="underline-offset-2 hover:underline focus-visible:outline-2">
            {breadcrumb.label}
          </Link>
          <span aria-hidden="true"> › </span>
          <span aria-current="page">{title}</span>
        </nav>
      ) : (
        <p className="text-xs font-semibold uppercase tracking-[0.16em]" style={{ color: "var(--dt-brand-red)" }}>
          Client Services
        </p>
      )}
      <h1 className="mt-1 text-xl font-semibold" style={{ color: "var(--dt-text-primary)" }}>
        {title}
      </h1>
      {intro && (
        <p className="mt-1 text-sm" style={{ color: "var(--dt-text-muted)" }}>
          {intro}
        </p>
      )}
    </header>
  );
}

export function formatFileSize(bytes: number): string {
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${Math.round(bytes / 1024)} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
}

export function formatDate(iso: string): string {
  const d = new Date(iso);
  return Number.isNaN(d.getTime())
    ? iso
    : d.toLocaleDateString(undefined, { day: "numeric", month: "short", year: "numeric" });
}

/** A filesystem-safe download name derived from the document title. */
export function downloadName(title: string): string {
  const base = title.replace(/[\\/:*?"<>|\u0000-\u001f]+/g, " ").replace(/\s+/g, " ").trim() || "document";
  return base.toLowerCase().endsWith(".pdf") ? base : `${base}.pdf`;
}

/**
 * Fetch a PDF with the caller's auth headers (a plain link cannot carry the
 * bearer token) and either open it in a new tab or save it. The tab is
 * opened synchronously inside the click so popup blockers allow it, then
 * pointed at the blob once it has loaded.
 */
export async function openOrDownloadPdf(
  path: string,
  headers: AuthHeaders,
  mode: "view" | "download",
  filename: string,
): Promise<void> {
  const tab = mode === "view" ? window.open("", "_blank") : null;
  try {
    const blob = await apiFetchBlob(path, headers);
    const url = URL.createObjectURL(new Blob([blob], { type: "application/pdf" }));
    if (mode === "view") {
      if (tab) {
        tab.location.href = url;
      } else {
        window.location.assign(url);
      }
      // Give the viewer time to load before releasing the object URL.
      window.setTimeout(() => URL.revokeObjectURL(url), 60_000);
    } else {
      const a = document.createElement("a");
      a.href = url;
      a.download = filename;
      document.body.appendChild(a);
      a.click();
      a.remove();
      window.setTimeout(() => URL.revokeObjectURL(url), 1_000);
    }
  } catch (err) {
    tab?.close();
    throw err;
  }
}
