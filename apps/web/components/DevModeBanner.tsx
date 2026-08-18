"use client";

import { useAuthContext } from "@/lib/AuthContext";

/**
 * Persistent "you are using the dev identity bypass" banner. Only ever
 * renders when the backend has already told us (via /api/v1/config) that
 * this is a dev deployment AND a dev identity is currently selected — see
 * lib/useAuth.ts.
 */
export function DevModeBanner() {
  const { mode, devEmail, selectDevIdentity } = useAuthContext();

  if (mode !== "dev") return null;

  return (
    <div className="flex items-center justify-center gap-3 bg-amber-400 px-4 py-1.5 text-xs font-medium text-amber-950">
      <span className="rounded bg-amber-950/10 px-2 py-0.5 uppercase tracking-wide">Dev mode</span>
      <span>Acting as {devEmail}</span>
      <button type="button" onClick={() => selectDevIdentity(null)} className="underline">
        Switch identity
      </button>
    </div>
  );
}
