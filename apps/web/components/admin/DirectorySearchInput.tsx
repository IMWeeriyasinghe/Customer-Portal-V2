"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import {
  api,
  type AuthHeaders,
  type DirectoryPerson,
  type DirectoryOwnerMatch,
} from "@/lib/api";

// ---------------------------------------------------------------------------
// Shared directory autocomplete for Entra ID user/group search.
// Used by HubSpotOwnerPanel (single-select + HubSpot match) and
// NotificationRecipientsPanel (multi-select, email output).
// ---------------------------------------------------------------------------

const DEBOUNCE_MS = 300;
const MIN_QUERY = 2;

interface DirectorySearchInputProps {
  headers: AuthHeaders;
  placeholder?: string;
  disabled?: boolean;
  onSelect: (person: DirectoryPerson) => void;
  mode?: "person" | "owner";
  className?: string;
}

export function DirectorySearchInput({
  headers,
  placeholder = "Search by name or email…",
  disabled = false,
  onSelect,
  mode = "person",
  className = "",
}: DirectorySearchInputProps) {
  const [query, setQuery] = useState("");
  const [results, setResults] = useState<(DirectoryPerson | DirectoryOwnerMatch)[]>([]);
  const [loading, setLoading] = useState(false);
  const [open, setOpen] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [activeIdx, setActiveIdx] = useState(-1);
  const debounceRef = useRef<ReturnType<typeof setTimeout> | undefined>(undefined);
  const containerRef = useRef<HTMLDivElement>(null);

  const search = useCallback(
    async (q: string) => {
      if (q.length < MIN_QUERY) {
        setResults([]);
        setOpen(false);
        return;
      }
      setLoading(true);
      setError(null);
      try {
        if (mode === "owner") {
          const data = await api.searchDirectoryOwners(headers, q);
          setResults(data);
        } else {
          const data = await api.searchDirectory(headers, q);
          setResults(data.results);
        }
        setOpen(true);
        setActiveIdx(-1);
      } catch {
        setError("Directory search unavailable.");
        setResults([]);
      } finally {
        setLoading(false);
      }
    },
    [headers, mode],
  );

  function handleChange(value: string) {
    setQuery(value);
    if (debounceRef.current) clearTimeout(debounceRef.current);
    if (value.trim().length < MIN_QUERY) {
      setResults([]);
      setOpen(false);
      return;
    }
    debounceRef.current = setTimeout(() => void search(value.trim()), DEBOUNCE_MS);
  }

  function handleSelect(person: DirectoryPerson | DirectoryOwnerMatch) {
    onSelect(person);
    setQuery("");
    setResults([]);
    setOpen(false);
  }

  function handleKeyDown(e: React.KeyboardEvent) {
    if (!open || results.length === 0) return;
    if (e.key === "ArrowDown") {
      e.preventDefault();
      setActiveIdx((i) => Math.min(i + 1, results.length - 1));
    } else if (e.key === "ArrowUp") {
      e.preventDefault();
      setActiveIdx((i) => Math.max(i - 1, 0));
    } else if (e.key === "Enter" && activeIdx >= 0) {
      e.preventDefault();
      handleSelect(results[activeIdx]);
    } else if (e.key === "Escape") {
      setOpen(false);
    }
  }

  useEffect(() => {
    function handleClickOutside(e: MouseEvent) {
      if (containerRef.current && !containerRef.current.contains(e.target as Node)) {
        setOpen(false);
      }
    }
    document.addEventListener("mousedown", handleClickOutside);
    return () => document.removeEventListener("mousedown", handleClickOutside);
  }, []);

  return (
    <div ref={containerRef} className={`relative ${className}`}>
      <div className="flex items-center gap-2">
        <input
          type="text"
          value={query}
          onChange={(e) => handleChange(e.target.value)}
          onKeyDown={handleKeyDown}
          onFocus={() => results.length > 0 && setOpen(true)}
          placeholder={placeholder}
          disabled={disabled}
          className="w-full rounded-md border px-3 py-1.5 text-sm disabled:opacity-60"
          style={{ borderColor: "var(--dt-border-base)" }}
          aria-expanded={open}
          aria-haspopup="listbox"
          aria-controls="directory-search-listbox"
          role="combobox"
          autoComplete="off"
        />
        {loading && (
          <span className="text-xs text-slate-400 whitespace-nowrap">Searching…</span>
        )}
      </div>
      {error && <p className="mt-1 text-xs text-red-600">{error}</p>}
      {open && results.length > 0 && (
        <ul
          id="directory-search-listbox"
          role="listbox"
          className="absolute z-50 mt-1 max-h-64 w-full overflow-auto rounded-lg border bg-white shadow-lg"
          style={{ borderColor: "var(--dt-border-base)" }}
        >
          {results.map((person, idx) => {
            const isOwnerMatch = mode === "owner" && "hubspot_match_status" in person;
            const ownerPerson = isOwnerMatch ? (person as DirectoryOwnerMatch) : null;
            return (
              <li
                key={person.object_id}
                role="option"
                aria-selected={idx === activeIdx}
                className={`flex cursor-pointer items-center gap-3 px-3 py-2 text-sm ${
                  idx === activeIdx ? "bg-slate-100" : "hover:bg-slate-50"
                }`}
                onClick={() => handleSelect(person)}
                onMouseEnter={() => setActiveIdx(idx)}
              >
                <DirectoryAvatar objectId={person.object_id} name={person.display_name} />
                <div className="min-w-0 flex-1">
                  <div className="font-medium truncate" style={{ color: "var(--dt-text-primary)" }}>
                    {person.display_name}
                  </div>
                  <div className="text-xs text-slate-500 truncate">
                    {person.email || person.upn || "No email"}
                    {person.job_title ? ` · ${person.job_title}` : ""}
                  </div>
                </div>
                {ownerPerson && (
                  <OwnerMatchBadge status={ownerPerson.hubspot_match_status} />
                )}
              </li>
            );
          })}
        </ul>
      )}
      {open && results.length === 0 && !loading && query.length >= MIN_QUERY && (
        <div
          className="absolute z-50 mt-1 w-full rounded-lg border bg-white px-3 py-2 text-sm text-slate-500 shadow-lg"
          style={{ borderColor: "var(--dt-border-base)" }}
        >
          No results found.
        </div>
      )}
    </div>
  );
}

function DirectoryAvatar({
  objectId,
  name,
}: {
  objectId: string;
  name: string;
}) {
  const [imgError, setImgError] = useState(false);
  const photoUrl = api.directoryPhotoUrl(objectId);
  const initials = name
    .split(/\s+/)
    .slice(0, 2)
    .map((w) => w[0] || "")
    .join("")
    .toUpperCase();

  if (imgError) {
    return (
      <span
        className="flex h-8 w-8 flex-shrink-0 items-center justify-center rounded-full text-xs font-medium text-white"
        style={{ background: "var(--dt-brand-orange, #E84C1E)" }}
      >
        {initials}
      </span>
    );
  }

  return (
    <img
      src={photoUrl}
      alt=""
      className="h-8 w-8 flex-shrink-0 rounded-full object-cover"
      onError={() => setImgError(true)}
    />
  );
}

function OwnerMatchBadge({ status }: { status: string }) {
  if (status === "matched") {
    return (
      <span className="inline-flex items-center rounded-full bg-green-100 px-2 py-0.5 text-xs font-medium text-green-800">
        HubSpot ✓
      </span>
    );
  }
  if (status === "inactive") {
    return (
      <span className="inline-flex items-center rounded-full bg-amber-100 px-2 py-0.5 text-xs font-medium text-amber-800">
        Inactive
      </span>
    );
  }
  return (
    <span className="inline-flex items-center rounded-full bg-slate-100 px-2 py-0.5 text-xs font-medium text-slate-600">
      No HubSpot
    </span>
  );
}

export { DirectoryAvatar, OwnerMatchBadge };
export type { DirectorySearchInputProps };
