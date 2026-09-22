"use client";

import { buildInfo, shortVersionLabel } from "@/lib/config";

/**
 * Subtle build/version stamp pinned to the bottom of the sidebar. Muted,
 * small, non-interactive; full metadata (build id + time) is in the
 * hover/focus title. Values are inlined at build time (see lib/config.ts)
 * and reflect the actually-deployed commit, never a hard-coded example.
 */
export function VersionFooter({ collapsed }: { collapsed: boolean }) {
  const label = shortVersionLabel();
  if (!label && !collapsed) return null;

  const full = [
    "Customer Portal V2",
    buildInfo.appVersion ? `v${buildInfo.appVersion}` : null,
    buildInfo.environment ? buildInfo.environment.toUpperCase() : null,
    buildInfo.gitSha ? `commit ${buildInfo.gitSha.slice(0, 12)}` : null,
    buildInfo.buildId ? `build ${buildInfo.buildId}` : null,
    buildInfo.buildTime ? buildInfo.buildTime : null,
    buildInfo.releaseDate ? `released ${buildInfo.releaseDate}` : null,
  ]
    .filter(Boolean)
    .join(" · ");

  return (
    <div
      className="min-w-0 border-t px-3 py-2 text-[10px] leading-tight break-words"
      style={{ borderColor: "var(--dt-border-base)", color: "var(--dt-text-muted)" }}
      title={full}
    >
      {collapsed ? (
        <span className="block text-center">{buildInfo.appVersion ? `v${buildInfo.appVersion}` : "—"}</span>
      ) : (
        <>
          <span className="block font-medium" style={{ color: "var(--dt-text-secondary)" }}>
            Customer Portal V2
          </span>
          <span className="block">{label}</span>
          {buildInfo.releaseDate && <span className="block">Released {buildInfo.releaseDate}</span>}
        </>
      )}
    </div>
  );
}
