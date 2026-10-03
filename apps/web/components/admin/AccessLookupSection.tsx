"use client";

import { useEffect, useRef, useState } from "react";

import {
  api,
  ApiError,
  type AccessLookupDetail,
  type AccessLookupSummary,
  type AuthHeaders,
} from "@/lib/api";

import { InlineLoader } from "./InlineLoader";
import { selectCls } from "./adminShared";

/**
 * Access Lookup (v2.9.0) - Management -> Access & Relationships -> Access
 * Lookup. A consolidated, read-only inspection tool: search any email /
 * name / client, see every source the portal and BambooHR already know
 * about that identity, before ever creating a pre-assignment or sending an
 * invitation. Never grants, revokes, hides, restores, invites or sends -
 * purely a lookup, same as docs/ACCESS_LOOKUP.md describes.
 *
 * Deliberately a self-contained, on-demand section (like Derived Access'
 * own status fetch) rather than wired into AdminView's shared preload
 * registry - nothing here is useful to fetch before an admin actually
 * types a query.
 */

const DEBOUNCE_MS = 300;

function badgeStyle(kind: string): { background: string; color: string } {
  switch (kind) {
    case "BambooHR":
    case "BUSINESS_PARTNER":
    case "CLIENT_MANAGER":
      return { background: "#fff3e6", color: "#9a4a1c" };
    case "Portal preassignment":
    case "CLIENT_USER":
      return { background: "#fef3c7", color: "#92400e" };
    case "Portal added":
      return { background: "#dcfce7", color: "#166534" };
    case "Hidden":
      return { background: "#fee2e2", color: "#991b1b" };
    case "Invitation":
      return { background: "#e0e7ff", color: "#3730a3" };
    default:
      return { background: "#f3f4f6", color: "#374151" };
  }
}

function Badge({ children }: { children: string }) {
  const style = badgeStyle(children);
  return (
    <span
      className="inline-flex items-center rounded-full px-2 py-0.5 text-[11px] font-semibold"
      style={{ background: style.background, color: style.color }}
    >
      {children}
    </span>
  );
}

function SectionCard({ title, children }: { title: string; children: React.ReactNode }) {
  return (
    <div
      className="rounded-xl border p-4"
      style={{ borderColor: "var(--dt-border-base, #ead9c9)", background: "var(--dt-surface-raised, #fffaf5)" }}
    >
      <h4 className="text-sm font-semibold" style={{ color: "var(--dt-text-primary)" }}>
        {title}
      </h4>
      <div className="mt-2 text-sm" style={{ color: "var(--dt-text-secondary)" }}>
        {children}
      </div>
    </div>
  );
}

export function AccessLookupSection({ headers, hidden }: { headers: AuthHeaders; hidden: boolean }) {
  const [query, setQuery] = useState("");
  const [results, setResults] = useState<AccessLookupSummary[] | null>(null);
  const [searchLoading, setSearchLoading] = useState(false);
  const [searchError, setSearchError] = useState<string | null>(null);

  const [selected, setSelected] = useState<string | null>(null);
  const [detail, setDetail] = useState<AccessLookupDetail | null>(null);
  const [detailLoading, setDetailLoading] = useState(false);
  const [detailError, setDetailError] = useState<string | null>(null);

  const debounceRef = useRef<ReturnType<typeof setTimeout> | null>(null);
  const requestIdRef = useRef(0);

  function runSearch(q: string) {
    const trimmed = q.trim();
    if (!trimmed) {
      setResults(null);
      setSearchError(null);
      setSearchLoading(false);
      return;
    }
    const myRequestId = ++requestIdRef.current;
    setSearchLoading(true);
    setSearchError(null);
    api
      .searchAccessLookup(headers, trimmed, 25)
      .then((rows) => {
        if (myRequestId !== requestIdRef.current) return; // stale response, discarded
        setResults(rows);
      })
      .catch((err) => {
        if (myRequestId !== requestIdRef.current) return;
        setSearchError(err instanceof ApiError ? err.message : "Could not search Access Lookup.");
      })
      .finally(() => {
        if (myRequestId !== requestIdRef.current) return;
        setSearchLoading(false);
      });
  }

  useEffect(() => {
    if (hidden) return;
    if (debounceRef.current) clearTimeout(debounceRef.current);
    debounceRef.current = setTimeout(() => runSearch(query), DEBOUNCE_MS);
    return () => {
      if (debounceRef.current) clearTimeout(debounceRef.current);
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [query, hidden]);

  function openDetail(email: string) {
    setSelected(email);
    setDetail(null);
    setDetailError(null);
    setDetailLoading(true);
    api
      .getAccessLookupDetail(headers, email)
      .then(setDetail)
      .catch((err) => {
        setDetailError(err instanceof ApiError ? err.message : "Could not load this identity's access detail.");
      })
      .finally(() => setDetailLoading(false));
  }

  return (
    <section
      id="admin-access-lookup"
      className="scroll-mt-36 mt-8 border-t pt-7"
      style={{ borderColor: "var(--dt-border-base)" }}
      hidden={hidden}
      role="tabpanel"
      aria-labelledby="admin-tab-access-lookup"
    >
      <h3 className="text-lg font-semibold" style={{ color: "var(--dt-text-primary)" }}>
        Access Lookup
      </h3>
      <p className="mt-1 text-sm" style={{ color: "var(--dt-text-muted)" }}>
        Search any email, name or client to see everything the portal and BambooHR already know about that
        person - before creating a pre-assignment or sending an invitation. Read-only: this never grants,
        revokes, hides, restores or sends anything.
      </p>

      <div className="mt-4 max-w-md">
        <label htmlFor="access-lookup-query" className="dt-control-label">
          Search by email, name or client
        </label>
        <input
          id="access-lookup-query"
          type="search"
          className={`${selectCls} w-full`}
          placeholder="e.g. jane.doe@client.com"
          value={query}
          onChange={(e) => setQuery(e.target.value)}
          aria-describedby="access-lookup-query-hint"
        />
        <p id="access-lookup-query-hint" className="mt-1 text-xs" style={{ color: "var(--dt-text-muted)" }}>
          Matches provisioned users, pre-assignments, invitations and BambooHR-sourced contacts alike.
        </p>
      </div>

      <div className="mt-4 grid gap-4 lg:grid-cols-[minmax(0,320px)_1fr]">
        <div>
          {searchLoading && <InlineLoader label="Searching…" size="xs" />}
          {!searchLoading && searchError && (
            <div className="rounded-lg border p-3 text-sm" style={{ borderColor: "#fca5a5", color: "#991b1b" }}>
              {searchError}{" "}
              <button
                type="button"
                className="font-semibold underline"
                onClick={() => runSearch(query)}
              >
                Retry
              </button>
            </div>
          )}
          {!searchLoading && !searchError && results !== null && results.length === 0 && (
            <div
              className="rounded-lg border border-dashed p-4 text-sm"
              style={{ borderColor: "var(--dt-border-muted, #e7d9c8)", color: "var(--dt-text-muted)" }}
            >
              No matches found for &ldquo;{query.trim()}&rdquo;.
            </div>
          )}
          {!searchLoading && results === null && (
            <div
              className="rounded-lg border border-dashed p-4 text-sm"
              style={{ borderColor: "var(--dt-border-muted, #e7d9c8)", color: "var(--dt-text-muted)" }}
            >
              Start typing to search.
            </div>
          )}
          {!searchLoading && results && results.length > 0 && (
            <ul className="space-y-1.5" aria-label="Access Lookup search results">
              {results.map((r) => (
                <li key={r.email_normalized}>
                  <button
                    type="button"
                    onClick={() => openDetail(r.email_normalized)}
                    aria-current={selected === r.email_normalized}
                    className="w-full rounded-lg border px-3 py-2 text-left transition focus-visible:outline-2 focus-visible:outline-offset-2"
                    style={
                      selected === r.email_normalized
                        ? { borderColor: "var(--dt-brand-red, #c2410c)", background: "#fff3e6" }
                        : { borderColor: "var(--dt-border-base, #ead9c9)", background: "#fff" }
                    }
                  >
                    <span className="block text-sm font-semibold" style={{ color: "var(--dt-text-primary)" }}>
                      {r.display_name || r.email_normalized}
                    </span>
                    <span className="block text-xs" style={{ color: "var(--dt-text-muted)" }}>
                      {r.email_normalized}
                    </span>
                    <span className="mt-1 flex flex-wrap gap-1">
                      <Badge>
                        {r.provisioning_state === "provisioned"
                          ? "Provisioned"
                          : r.provisioning_state === "inactive"
                            ? "Inactive"
                            : "Not yet signed in"}
                      </Badge>
                      {r.access_types.map((t) => (
                        <Badge key={t}>{t}</Badge>
                      ))}
                    </span>
                  </button>
                </li>
              ))}
            </ul>
          )}
        </div>

        <div>
          {!selected && (
            <div
              className="flex h-full min-h-[160px] items-center justify-center rounded-xl border border-dashed p-6 text-sm"
              style={{ borderColor: "var(--dt-border-muted, #e7d9c8)", color: "var(--dt-text-muted)" }}
            >
              Select a search result to see its full access detail.
            </div>
          )}
          {selected && detailLoading && <InlineLoader label="Loading access detail…" size="sm" />}
          {selected && !detailLoading && detailError && (
            <div className="rounded-lg border p-3 text-sm" style={{ borderColor: "#fca5a5", color: "#991b1b" }}>
              {detailError}{" "}
              <button type="button" className="font-semibold underline" onClick={() => openDetail(selected)}>
                Retry
              </button>
            </div>
          )}
          {selected && !detailLoading && !detailError && detail && (
            <div className="space-y-3">
              <div className="rounded-xl border p-4" style={{ borderColor: "var(--dt-border-base, #ead9c9)" }}>
                <h4 className="text-base font-semibold" style={{ color: "var(--dt-text-primary)" }}>
                  {detail.display_name || detail.email_normalized}
                </h4>
                <p className="text-sm" style={{ color: "var(--dt-text-muted)" }}>
                  {detail.email_normalized}
                </p>
                <p className="mt-1 text-sm">
                  Effective employees visible: <strong>{detail.effective_access.employee_total}</strong>
                </p>
              </div>

              <SectionCard title="BambooHR relationships">
                {detail.bamboo_relationships.length === 0 ? (
                  <p>No BambooHR relationship found.</p>
                ) : (
                  <ul className="space-y-2">
                    {detail.bamboo_relationships.map((rel, i) => (
                      <li key={i}>
                        <Badge>{rel.relationship_type}</Badge> <Badge>{rel.source_label}</Badge>{" "}
                        {!rel.is_active && <Badge>Hidden</Badge>}
                        <div>
                          {rel.client_name} - {rel.employee_count} employee{rel.employee_count === 1 ? "" : "s"}
                        </div>
                        {rel.employee_names.length > 0 && (
                          <div className="text-xs" style={{ color: "var(--dt-text-muted)" }}>
                            {rel.employee_names.join(", ")}
                          </div>
                        )}
                      </li>
                    ))}
                  </ul>
                )}
              </SectionCard>

              <SectionCard title="Portal Preassignment">
                {!detail.preassignment ? (
                  <p>No pre-assignment exists for this identity.</p>
                ) : (
                  <div>
                    <Badge>Portal preassignment</Badge>
                    <div className="mt-1">
                      Intended role: <strong>{detail.preassignment.intended_role}</strong>
                      {detail.preassignment.client_hint_name ? ` at ${detail.preassignment.client_hint_name}` : ""}
                    </div>
                    {detail.preassignment.manager_scope && (
                      <div>Manager scope: {detail.preassignment.manager_scope}</div>
                    )}
                    {detail.preassignment.selected_team_member_names.length > 0 && (
                      <div>Selected team: {detail.preassignment.selected_team_member_names.join(", ")}</div>
                    )}
                    <div>Status: {detail.preassignment.status}</div>
                    <div>Conversion state: {detail.preassignment.conversion_state}</div>
                  </div>
                )}
              </SectionCard>

              <SectionCard title="Provisioned portal access">
                {!detail.provisioned_access ? (
                  <p>This person has not yet signed in.</p>
                ) : (
                  <div>
                    <Badge>{detail.provisioned_access.user_status === "active" ? "Active" : "Inactive"}</Badge>
                    {detail.provisioned_access.is_portal_admin && <Badge>Portal Admin</Badge>}
                    <ul className="mt-1 space-y-1">
                      {detail.provisioned_access.client_relationships.map((rel, i) => (
                        <li key={i}>
                          {rel.client_name} - {rel.assignment_type}
                          {rel.manager_scope ? ` (${rel.manager_scope})` : ""}
                        </li>
                      ))}
                    </ul>
                    <div className="mt-1 text-xs" style={{ color: "var(--dt-text-muted)" }}>
                      {detail.provisioned_access.direct_manager_employee_assignment_count} direct manager-employee
                      assignment(s).
                    </div>
                  </div>
                )}
              </SectionCard>

              <SectionCard title="Portal overrides">
                {detail.overrides.portal_added_employee_names.length === 0 &&
                detail.overrides.hidden_employee_names.length === 0 ? (
                  <p>No overrides on top of BambooHR defaults.</p>
                ) : (
                  <div>
                    {detail.overrides.portal_added_employee_names.length > 0 && (
                      <div>
                        <Badge>Portal added</Badge> {detail.overrides.portal_added_employee_names.join(", ")}
                      </div>
                    )}
                    {detail.overrides.hidden_employee_names.length > 0 && (
                      <div>
                        <Badge>Hidden</Badge> {detail.overrides.hidden_employee_names.join(", ")}
                      </div>
                    )}
                  </div>
                )}
              </SectionCard>

              <SectionCard title="Invitation">
                {!detail.invitation ? (
                  <p>No invitation has been created for this identity.</p>
                ) : (
                  <div>
                    <Badge>Invitation</Badge>
                    <div>Status: {detail.invitation.status}</div>
                    <div>Delivery: {detail.invitation.delivery_status}</div>
                    {detail.invitation.sent_at && <div>Sent: {new Date(detail.invitation.sent_at).toLocaleString()}</div>}
                    {detail.invitation.first_login_at && (
                      <div>First login: {new Date(detail.invitation.first_login_at).toLocaleString()}</div>
                    )}
                  </div>
                )}
              </SectionCard>

              <SectionCard title="Effective access preview">
                <div>
                  Total employees visible: <strong>{detail.effective_access.employee_total}</strong>
                </div>
                {Object.keys(detail.effective_access.breakdown_by_source).length > 0 && (
                  <ul className="mt-1">
                    {Object.entries(detail.effective_access.breakdown_by_source).map(([source, count]) => (
                      <li key={source}>
                        {source.replaceAll("_", " ")}: {count}
                      </li>
                    ))}
                  </ul>
                )}
                {detail.effective_access.employee_names.length > 0 && (
                  <div className="mt-1 text-xs" style={{ color: "var(--dt-text-muted)" }}>
                    {detail.effective_access.employee_names.join(", ")}
                  </div>
                )}
              </SectionCard>
            </div>
          )}
        </div>
      </div>
    </section>
  );
}
