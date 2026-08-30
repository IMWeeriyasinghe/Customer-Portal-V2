"use client";

import { useState } from "react";
import { useAuthContext } from "@/lib/AuthContext";
import { api } from "@/lib/api";
import { useMe } from "@/lib/MeContext";

/**
 * Persistent "Viewing as" indicator (UAT Round 3 §6) - rendered whenever
 * /me's viewing_as reflects an active session for THIS request (i.e.
 * this tab actually holds the session key, not just "some admin
 * somewhere has a session running"). Always visible while active, never
 * a dismissible toast - a real admin identity is doing something on
 * someone else's behalf and that must stay obvious the whole time.
 */
export function ViewAsBanner() {
  const { headers, viewAsKey, setViewAsKey } = useAuthContext();
  const { me } = useMe();
  const [exiting, setExiting] = useState(false);

  const viewingAs = me?.viewing_as;
  if (!viewingAs || !viewAsKey) return null;

  async function handleExit() {
    if (!headers || exiting) return;
    setExiting(true);
    try {
      await api.endViewAs(headers, viewingAs!.session_id);
    } catch {
      // Even if the end call fails (already expired/ended server-side),
      // clearing the local key is always safe - a stale/garbage key
      // just resolves as the admin's own scope (app/api/deps.py).
    } finally {
      setViewAsKey(null);
      setExiting(false);
    }
  }

  const expires = new Date(viewingAs.expires_at);
  const expiresLabel = Number.isNaN(expires.getTime())
    ? ""
    : expires.toLocaleTimeString(undefined, { hour: "2-digit", minute: "2-digit" });

  // A PROSPECTIVE preview (Task 5) gets a visually distinct treatment -
  // never identical to an ordinary "viewing a real user" session, so an
  // admin can never mistake a preview for the genuine article.
  const isProspective = viewingAs.is_prospective;
  const bannerStyle = isProspective
    ? { background: "#e0e7ff", color: "#3730a3", borderBottom: "1px solid #c7d2fe" }
    : { background: "#fff3cd", color: "#664d03", borderBottom: "1px solid #ffe69c" };
  const buttonStyle = isProspective
    ? { borderColor: "#3730a3", color: "#3730a3", background: "rgba(255,255,255,0.5)" }
    : { borderColor: "#664d03", color: "#664d03", background: "rgba(255,255,255,0.5)" };

  return (
    <div
      role="status"
      aria-live="polite"
      className="flex flex-wrap items-center justify-between gap-2 px-4 py-2 text-sm sm:px-6"
      style={bannerStyle}
    >
      <span>
        <strong>{isProspective ? "Preview — not yet signed in" : "Viewing as"}</strong>{" "}
        {viewingAs.target_display_name || viewingAs.target_email}{" "}
        <span style={{ opacity: 0.85 }}>({viewingAs.target_email})</span>
        {expiresLabel && <span style={{ opacity: 0.85 }}> · expires {expiresLabel}</span>}
      </span>
      <button
        type="button"
        onClick={handleExit}
        disabled={exiting}
        className="rounded-full border px-3 py-1 text-xs font-semibold"
        style={buttonStyle}
      >
        {exiting ? "Exiting…" : isProspective ? "Exit preview" : "Exit view"}
      </button>
    </div>
  );
}
