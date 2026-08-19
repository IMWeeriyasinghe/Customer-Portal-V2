"use client";

import { useEffect, useState } from "react";
import { api, ApiError, type DevIdentity } from "@/lib/api";

/**
 * Development-only identity selector. Only ever rendered when the
 * backend's own /api/v1/config reports dev_auth_enabled=true (see
 * lib/useAuth.ts) — that flag is gated server-side by a literal
 * ENVIRONMENT=dev deployment setting the client cannot influence, so this
 * component structurally cannot appear against a UAT/Prod backend, no
 * matter what the frontend build was configured with.
 */
export function DevIdentitySelector({
  devEmail,
  onSelect,
}: {
  devEmail: string | null;
  onSelect: (email: string | null) => void;
}) {
  const [identities, setIdentities] = useState<DevIdentity[]>([]);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    api
      .listDevIdentities()
      .then(setIdentities)
      .catch((err) => setError(err instanceof ApiError ? err.message : "Could not load dev identities"));
  }, []);

  return (
    <div className="rounded-lg border-2 border-dashed border-amber-400 bg-amber-50 p-4">
      <div className="flex items-center gap-2 text-sm font-semibold text-amber-900">
        <span className="rounded bg-amber-400 px-2 py-0.5 text-xs uppercase tracking-wide text-amber-950">
          Dev mode
        </span>
        Local identity selector (never available outside a dev deployment)
      </div>

      {error && <p className="mt-2 text-sm text-red-700">{error}</p>}

      <label htmlFor="dev-identity-select" className="mt-3 block text-xs text-amber-900">
        Sign in as a seeded test identity
      </label>
      <select
        id="dev-identity-select"
        value={devEmail ?? ""}
        onChange={(e) => onSelect(e.target.value || null)}
        className="mt-1 w-full max-w-md rounded-md border border-amber-300 bg-white px-3 py-2 text-sm"
      >
        <option value="">Select an identity…</option>
        {identities.map((identity) => (
          <option key={identity.email} value={identity.email}>
            {identity.display_name} — {identity.email} ({identity.relationship_summary})
          </option>
        ))}
      </select>
    </div>
  );
}
