"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import {
  api,
  type AuthHeaders,
  type DirectoryOwnerMatch,
  type DirectoryRecipient,
} from "@/lib/api";
import { Combobox, type ComboboxOption } from "@/components/ui/Combobox";

// ---------------------------------------------------------------------------
// DirectoryCombobox — async Entra directory search using the portal's existing
// Combobox component (same portal, keyboard nav, and styling as Relationships).
// Replaces the standalone DirectorySearchInput for the Settings tab fields.
// ---------------------------------------------------------------------------

const DEBOUNCE_MS = 300;
const MIN_QUERY = 2;

// ---- Owner picker (single-select, HubSpot match required) -----------------

interface DirectoryOwnerComboboxProps {
  headers: AuthHeaders;
  disabled?: boolean;
  onSelect: (match: DirectoryOwnerMatch) => void;
  placeholder?: string;
}

export function DirectoryOwnerCombobox({
  headers,
  disabled = false,
  onSelect,
  placeholder = "Search directory for ticket owner…",
}: DirectoryOwnerComboboxProps) {
  const [query, setQuery] = useState("");
  const [options, setOptions] = useState<ComboboxOption[]>([]);
  const [rawMatches, setRawMatches] = useState<DirectoryOwnerMatch[]>([]);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const debounceRef = useRef<ReturnType<typeof setTimeout> | undefined>(undefined);
  const latestQuery = useRef<string>("");

  const search = useCallback(
    async (q: string) => {
      if (q.length < MIN_QUERY) {
        setOptions([]);
        setRawMatches([]);
        return;
      }
      setLoading(true);
      setError(null);
      const thisQuery = q;
      latestQuery.current = thisQuery;
      try {
        const data = await api.searchDirectoryOwners(headers, q);
        if (latestQuery.current !== thisQuery) return; // stale
        setRawMatches(data);
        setOptions(
          data.map((m) => ({
            value: m.object_id,
            label: m.display_name,
            sublabel: `${m.email ?? m.upn ?? ""} · ${
              m.hubspot_match_status === "matched"
                ? "HubSpot ✓"
                : m.hubspot_match_status === "inactive"
                  ? "HubSpot (inactive)"
                  : "No HubSpot account"
            }`,
          })),
        );
      } catch {
        if (latestQuery.current !== thisQuery) return;
        setError("Directory search unavailable.");
        setOptions([]);
        setRawMatches([]);
      } finally {
        if (latestQuery.current === thisQuery) setLoading(false);
      }
    },
    [headers],
  );

  function handleQueryChange(q: string) {
    setQuery(q);
    if (debounceRef.current) clearTimeout(debounceRef.current);
    if (q.trim().length < MIN_QUERY) {
      setOptions([]);
      setRawMatches([]);
      return;
    }
    debounceRef.current = setTimeout(() => void search(q.trim()), DEBOUNCE_MS);
  }

  function handleChange(objectId: string) {
    const match = rawMatches.find((m) => m.object_id === objectId);
    if (match) {
      onSelect(match);
      setQuery("");
      setOptions([]);
      setRawMatches([]);
    }
  }

  useEffect(() => () => { if (debounceRef.current) clearTimeout(debounceRef.current); }, []);

  return (
    <div>
      <Combobox
        label="Search directory for ticket owner"
        value=""
        onChange={handleChange}
        options={options}
        placeholder={placeholder}
        disabled={disabled}
        filterMode="server"
        onQueryChange={handleQueryChange}
        loading={loading}
        menuWidth={480}
        emptyMessage={query.trim().length >= MIN_QUERY && !loading ? "No matches found." : "Type to search…"}
      />
      {error && <p className="mt-1 text-xs text-red-600">{error}</p>}
    </div>
  );
}

// ---- Recipient picker (multi-select: persons and groups) -------------------

interface DirectoryRecipientComboboxProps {
  headers: AuthHeaders;
  disabled?: boolean;
  onSelect: (recipient: DirectoryRecipient) => void;
  placeholder?: string;
}

export function DirectoryRecipientCombobox({
  headers,
  disabled = false,
  onSelect,
  placeholder = "Search by name or email…",
}: DirectoryRecipientComboboxProps) {
  const [options, setOptions] = useState<ComboboxOption[]>([]);
  const [rawResults, setRawResults] = useState<DirectoryRecipient[]>([]);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [groupsAvailable, setGroupsAvailable] = useState(true);
  const debounceRef = useRef<ReturnType<typeof setTimeout> | undefined>(undefined);
  const latestQuery = useRef<string>("");

  const search = useCallback(
    async (q: string) => {
      if (q.length < MIN_QUERY) {
        setOptions([]);
        setRawResults([]);
        return;
      }
      setLoading(true);
      setError(null);
      const thisQuery = q;
      latestQuery.current = thisQuery;
      try {
        const data = await api.searchDirectoryRecipients(headers, q);
        if (latestQuery.current !== thisQuery) return;
        setGroupsAvailable(data.group_search_available);
        setRawResults(data.results);
        setOptions(
          data.results.map((r) => ({
            value: r.object_id,
            label: r.display_name,
            sublabel:
              r.recipient_type === "group"
                ? `${r.email ?? ""} · Group`
                : `${r.email ?? r.upn ?? ""}${r.job_title ? ` · ${r.job_title}` : ""}`,
          })),
        );
      } catch {
        if (latestQuery.current !== thisQuery) return;
        setError("Directory search unavailable.");
        setOptions([]);
        setRawResults([]);
      } finally {
        if (latestQuery.current === thisQuery) setLoading(false);
      }
    },
    [headers],
  );

  function handleQueryChange(q: string) {
    if (debounceRef.current) clearTimeout(debounceRef.current);
    if (q.trim().length < MIN_QUERY) {
      setOptions([]);
      setRawResults([]);
      return;
    }
    debounceRef.current = setTimeout(() => void search(q.trim()), DEBOUNCE_MS);
  }

  function handleChange(objectId: string) {
    const result = rawResults.find((r) => r.object_id === objectId);
    if (result) {
      onSelect(result);
      setOptions([]);
      setRawResults([]);
    }
  }

  useEffect(() => () => { if (debounceRef.current) clearTimeout(debounceRef.current); }, []);

  return (
    <div>
      <Combobox
        label="Search directory for notification recipient"
        value=""
        onChange={handleChange}
        options={options}
        placeholder={placeholder}
        disabled={disabled}
        filterMode="server"
        onQueryChange={handleQueryChange}
        loading={loading}
        menuWidth={480}
        emptyMessage="No matches found."
      />
      {error && <p className="mt-1 text-xs text-red-600">{error}</p>}
      {!groupsAvailable && (
        <p className="mt-1 text-xs text-amber-700">
          Group search unavailable — searching individual users only. Contact your administrator to enable group search (requires Group.Read.All consent).
        </p>
      )}
    </div>
  );
}
