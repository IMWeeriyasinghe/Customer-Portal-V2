"use client";

import { useCallback, useEffect, useMemo, useState } from "react";

import {
  api,
  ApiError,
  type AccessLookupDetail,
  type AdminEmployee,
  type AdminUser,
  type AuthHeaders,
  type EffectiveTeamMember,
  type ManagerEmployeeAssignmentRow,
  type Relationship,
} from "@/lib/api";
import { useServerTable, type ServerTableQuery } from "@/lib/useServerTable";

import { Combobox } from "../ui/Combobox";
import { EmployeeAvatar } from "../ui/EmployeeAvatar";
import { Pagination } from "../ui/Pagination";
import { Field, neutralOutlineBtnCls, primaryBtnCls, SortableTh } from "./adminShared";

type RunAction = (
  action: () => Promise<unknown>,
  keys?: readonly string[],
  opts?: { apply?: (result: unknown) => void; bumpOverview?: boolean },
) => Promise<void>;

function spinner(label: string) {
  return (
    <span className="inline-flex items-center gap-2 text-xs font-medium" role="status" aria-live="polite">
      <svg
        className="h-4 w-4 animate-spin motion-reduce:animate-none"
        viewBox="0 0 24 24"
        fill="none"
        aria-hidden="true"
      >
        <circle cx="12" cy="12" r="9" stroke="currentColor" strokeWidth="3" opacity="0.2" />
        <path d="M21 12a9 9 0 0 0-9-9" stroke="#f05a28" strokeWidth="3" strokeLinecap="round" />
        <path d="M12 3a9 9 0 0 0-6.4 2.6" stroke="#c92a2a" strokeWidth="3" strokeLinecap="round" />
      </svg>
      {label}
    </span>
  );
}

export function TeamAssignmentsSection({
  hidden,
  headers,
  users,
  employees,
  relationships,
  runAction,
  teamKeys,
  prospectiveTarget,
  onClearProspectiveTarget,
  canManageAssignments,
  canManageExclusions,
}: {
  hidden: boolean;
  headers: AuthHeaders;
  users: AdminUser[];
  employees: AdminEmployee[];
  relationships: Relationship[];
  runAction: RunAction;
  teamKeys: readonly string[];
  /**
   * v2.10.0 (approved plan §3/§4): "Manage team visibility", a contextual
   * navigation action from Access Lookup. Lifted state on AdminView, never
   * a URL param (keeps a normalized personal email out of browser
   * history/logs). Re-resolved server-side here via the SAME
   * GET /admin/access-lookup/{email} call Access Lookup itself uses - no
   * third identity-resolution implementation, and navigation state is
   * NEVER trusted as authorization on its own.
   */
  prospectiveTarget?: { email_normalized: string; client_id: string } | null;
  onClearProspectiveTarget?: () => void;
  /**
   * v2.11.0 - granular frontend enforcement, matching the backend's own
   * `team_assignments.manage_assignments` / `.manage_exclusions` split
   * (plus each one's legacy `team_assignments.manage`/`access.manage`
   * equivalent, folded in by the caller). Backend enforcement is
   * authoritative and unchanged; this only controls which action controls
   * render here, consistent with the pattern already used in
   * AccessLookupSection.tsx/PreassignmentsSection.tsx - hidden, not
   * merely disabled, for a holder who lacks the capability. Applies in
   * BOTH prospective (pre-login) and post-login modes below. A
   * view-only holder (neither flag true) sees the roster with no
   * mutation controls at all.
   */
  canManageAssignments: boolean;
  canManageExclusions: boolean;
}) {
  const [teamAssignmentId, setTeamAssignmentId] = useState("");
  const [teamEmployeeId, setTeamEmployeeId] = useState("");
  const [addingMember, setAddingMember] = useState(false);
  const [busyRowId, setBusyRowId] = useState<string | null>(null);

  const fetcher = useCallback(
    (q: ServerTableQuery) =>
      api.listManagerEmployeeAssignmentsPaged(headers, {
        q: q.q || undefined,
        page: q.page,
        pageSize: q.pageSize,
        sort: q.sort,
        dir: q.dir,
        status: q.filters.status || undefined,
        userClientAssignmentId: q.filters.relationship || undefined,
      }),
    [headers],
  );
  const table = useServerTable<ManagerEmployeeAssignmentRow>({
    urlKey: "team",
    fetcher,
    enabled: !hidden,
    defaultSort: { col: "status", dir: "asc" },
    filterKeys: ["status", "relationship"],
  });

  const teamScopedRelationships = useMemo(
    () =>
      relationships.filter(
        (r) =>
          r.assignment_type === "CLIENT_MANAGER" &&
          r.manager_scope === "TEAM_SCOPED" &&
          r.status === "ACTIVE",
      ),
    [relationships],
  );

  const selectedRelationship = useMemo(
    () => teamScopedRelationships.find((relationship) => relationship.id === teamAssignmentId),
    [teamAssignmentId, teamScopedRelationships],
  );
  const selectedEmployee = useMemo(
    () => employees.find((employee) => employee.id === teamEmployeeId) ?? null,
    [employees, teamEmployeeId],
  );
  const activeOnPage = useMemo(() => table.rows.filter((row) => row.status === "ACTIVE").length, [table.rows]);
  const revokedOnPage = useMemo(() => table.rows.filter((row) => row.status === "REVOKED").length, [table.rows]);

  // BambooHR Team Defaults with Portal Add/Hide Overrides (v2.7.0): the
  // effective-team view for whichever Team-scoped relationship is
  // selected in the form above, so an admin sees BambooHR-default,
  // portal-added and hidden members together, with Hide/Restore actions.
  const [effectiveTeam, setEffectiveTeam] = useState<EffectiveTeamMember[]>([]);
  const [effectiveTeamLoading, setEffectiveTeamLoading] = useState(false);
  const [effectiveTeamError, setEffectiveTeamError] = useState<string | null>(null);
  const [overrideBusyId, setOverrideBusyId] = useState<string | null>(null);

  const reloadEffectiveTeam = useCallback(() => {
    if (!teamAssignmentId) {
      setEffectiveTeam([]);
      return;
    }
    setEffectiveTeamLoading(true);
    setEffectiveTeamError(null);
    api
      .getEffectiveTeam(headers, teamAssignmentId)
      .then((rows) => setEffectiveTeam(rows))
      .catch(() => setEffectiveTeamError("Could not load the effective team. Please retry."))
      .finally(() => setEffectiveTeamLoading(false));
  }, [headers, teamAssignmentId]);

  useEffect(() => {
    reloadEffectiveTeam();
  }, [reloadEffectiveTeam]);

  // Prospective (pre-login) mode (v2.10.0 §3/§4): resolve the identity
  // Access Lookup handed off, branch on what it actually is, and never
  // silently no-op on an unsupported case.
  const [prospectiveDetail, setProspectiveDetail] = useState<AccessLookupDetail | null>(null);
  const [prospectiveResolving, setProspectiveResolving] = useState(false);
  const [prospectiveResolveError, setProspectiveResolveError] = useState<string | null>(null);
  const [prospectiveEffectiveTeam, setProspectiveEffectiveTeam] = useState<EffectiveTeamMember[]>([]);
  const [prospectiveTeamLoading, setProspectiveTeamLoading] = useState(false);
  const [prospectiveTeamError, setProspectiveTeamError] = useState<string | null>(null);
  const [prospectiveBusyId, setProspectiveBusyId] = useState<string | null>(null);
  const [prospectiveEligible, setProspectiveEligible] = useState<AdminEmployee[]>([]);
  const [prospectiveNewEmployeeId, setProspectiveNewEmployeeId] = useState("");
  const [prospectiveAdding, setProspectiveAdding] = useState(false);

  const resolvedPreassignment =
    prospectiveDetail?.preassignment &&
    prospectiveDetail.preassignment.id &&
    prospectiveDetail.preassignment.client_id &&
    prospectiveDetail.preassignment.intended_role === "CLIENT_MANAGER" &&
    prospectiveDetail.preassignment.manager_scope === "TEAM_SCOPED" &&
    (prospectiveDetail.preassignment.status === "PENDING" || prospectiveDetail.preassignment.status === "APPROVED")
      ? prospectiveDetail.preassignment
      : null;

  const reloadProspectiveTeam = useCallback(
    (preassignmentId: string) => {
      setProspectiveTeamLoading(true);
      setProspectiveTeamError(null);
      api
        .getPreassignmentEffectiveTeam(headers, preassignmentId)
        .then((rows) => setProspectiveEffectiveTeam(rows))
        .catch(() => setProspectiveTeamError("Could not load the prospective team. Please retry."))
        .finally(() => setProspectiveTeamLoading(false));
    },
    [headers],
  );

  useEffect(() => {
    if (!prospectiveTarget) {
      setProspectiveDetail(null);
      setProspectiveResolveError(null);
      setProspectiveEffectiveTeam([]);
      return;
    }
    setProspectiveResolving(true);
    setProspectiveResolveError(null);
    setProspectiveDetail(null);
    api
      .getAccessLookupDetail(headers, prospectiveTarget.email_normalized)
      .then((detail) => {
        // Already provisioned: fall straight into the normal picker at
        // that relationship rather than a redundant "prospective" view.
        if (detail.provisioned_access) {
          const match = relationships.find(
            (r) =>
              r.client_id === prospectiveTarget.client_id &&
              r.assignment_type === "CLIENT_MANAGER" &&
              r.manager_scope === "TEAM_SCOPED" &&
              r.status === "ACTIVE",
          );
          if (match) setTeamAssignmentId(match.id);
          onClearProspectiveTarget?.();
          return;
        }
        setProspectiveDetail(detail);
      })
      .catch((err) => {
        setProspectiveResolveError(
          err instanceof ApiError ? err.message : "Could not resolve this identity.",
        );
      })
      .finally(() => setProspectiveResolving(false));
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [prospectiveTarget, headers]);

  useEffect(() => {
    if (!resolvedPreassignment) return;
    reloadProspectiveTeam(resolvedPreassignment.id);
    if (resolvedPreassignment.client_id) {
      api
        .listPreassignmentEligibleEmployees(headers, resolvedPreassignment.client_id)
        .then(setProspectiveEligible)
        .catch(() => setProspectiveEligible([]));
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [resolvedPreassignment?.id]);

  const currentPortalSelectedIds = useMemo(
    () =>
      prospectiveEffectiveTeam
        .filter((m) => m.portal_added_assignment_id)
        .map((m) => m.employee_id),
    [prospectiveEffectiveTeam],
  );

  async function prospectiveReplaceTeam(employeeIds: string[]) {
    if (!resolvedPreassignment) return;
    await runAction(
      () =>
        api.patchPreassignmentTeam(headers, resolvedPreassignment.id, {
          manager_scope: "TEAM_SCOPED",
          employee_ids: employeeIds,
        }),
      teamKeys,
      { apply: () => reloadProspectiveTeam(resolvedPreassignment.id), bumpOverview: true },
    );
  }

  return (
    <section id="admin-team" data-tour="team-assignments" hidden={hidden} role="tabpanel" aria-labelledby="admin-tab-team">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div>
          <p className="text-xs font-semibold uppercase tracking-[0.16em]" style={{ color: "var(--dt-brand-red, #c92a2a)" }}>
            Access workspace
          </p>
          <h2 className="mt-1 text-xl font-semibold" style={{ color: "var(--dt-text-primary)" }}>
            Team assignments
          </h2>
          <p className="mt-1 max-w-3xl text-sm" style={{ color: "var(--dt-text-muted)" }}>
            Connect employees to team-scoped Client Managers. The API validates that the employee belongs to the
            same client before saving.
          </p>
        </div>
        <span
          className="rounded-full border px-3 py-1.5 text-xs font-semibold"
          style={{
            borderColor: "var(--dt-border-base)",
            background: "var(--dt-surface-50)",
            color: "var(--dt-text-secondary)",
          }}
        >
          {table.totalCount ?? "—"} assignment{table.totalCount === 1 ? "" : "s"}
        </span>
      </div>

      {prospectiveTarget && (
        <div
          className="mt-5 rounded-xl border p-4"
          style={{ borderColor: "#f5b800", background: "#fffaf0" }}
          aria-labelledby="prospective-team-title"
        >
          {prospectiveResolving && spinner("Resolving identity…")}
          {!prospectiveResolving && prospectiveResolveError && (
            <div className="flex items-center justify-between gap-3 text-sm" style={{ color: "#7a1f1f" }}>
              <span>{prospectiveResolveError}</span>
              <button type="button" onClick={onClearProspectiveTarget} className={neutralOutlineBtnCls}>
                Dismiss
              </button>
            </div>
          )}
          {!prospectiveResolving && !prospectiveResolveError && prospectiveDetail && !resolvedPreassignment && (
            <div className="flex items-center justify-between gap-3 text-sm">
              <span style={{ color: "var(--dt-text-secondary)" }}>
                Team visibility doesn&apos;t apply to this identity — it has no pending, Team-scoped Client Manager
                pre-assignment to manage.
              </span>
              <button type="button" onClick={onClearProspectiveTarget} className={neutralOutlineBtnCls}>
                Dismiss
              </button>
            </div>
          )}
          {!prospectiveResolving && resolvedPreassignment && (
            <>
              <div className="flex flex-wrap items-start justify-between gap-3">
                <div>
                  <h3 id="prospective-team-title" className="text-base font-semibold" style={{ color: "var(--dt-text-primary)" }}>
                    {prospectiveDetail?.display_name || prospectiveDetail?.email_normalized}
                  </h3>
                  <p className="mt-0.5 text-xs" style={{ color: "var(--dt-text-muted)" }}>
                    {prospectiveDetail?.email_normalized} · {resolvedPreassignment.client_hint_name ?? "—"} ·{" "}
                    <span className="font-semibold">Pending — not yet signed in</span>
                  </p>
                </div>
                <button type="button" onClick={onClearProspectiveTarget} className={neutralOutlineBtnCls}>
                  Switch relationship
                </button>
              </div>

              {canManageAssignments && (
                <div className="mt-4 flex flex-wrap items-end gap-3">
                  <div className="min-w-[220px] flex-1">
                    <Field label="Add a portal team member">
                      <Combobox
                        label="Prospective team: employee"
                        value={prospectiveNewEmployeeId}
                        onChange={setProspectiveNewEmployeeId}
                        options={[
                          { value: "", label: "Select employee…" },
                          ...prospectiveEligible
                            .filter((emp) => !currentPortalSelectedIds.includes(emp.id))
                            .map((emp) => ({
                              value: emp.id,
                              label: emp.display_name,
                              sublabel: emp.client_name ?? undefined,
                            })),
                        ]}
                        placeholder="Select employee…"
                      />
                    </Field>
                  </div>
                  <button
                    type="button"
                    disabled={!prospectiveNewEmployeeId || prospectiveAdding}
                    onClick={async () => {
                      setProspectiveAdding(true);
                      try {
                        await prospectiveReplaceTeam([...currentPortalSelectedIds, prospectiveNewEmployeeId]);
                        setProspectiveNewEmployeeId("");
                      } finally {
                        setProspectiveAdding(false);
                      }
                    }}
                    className={primaryBtnCls}
                  >
                    {prospectiveAdding ? spinner("Adding…") : "Add to pending team"}
                  </button>
                </div>
              )}

              <div className="mt-4">
                {prospectiveTeamLoading ? (
                  spinner("Loading prospective team…")
                ) : prospectiveTeamError ? (
                  <div className="flex items-center justify-between gap-3 rounded-lg border p-3 text-sm" style={{ borderColor: "#efb4ba", background: "#fff5f5", color: "#7a1f1f" }}>
                    <span>{prospectiveTeamError}</span>
                    <button type="button" onClick={() => reloadProspectiveTeam(resolvedPreassignment.id)} className={neutralOutlineBtnCls}>
                      Retry
                    </button>
                  </div>
                ) : prospectiveEffectiveTeam.length === 0 ? (
                  <p className="py-4 text-center text-sm" style={{ color: "var(--dt-text-muted)" }}>
                    No BambooHR-derived or portal-selected members yet for this pending pre-assignment.
                  </p>
                ) : (
                  <ul className="flex flex-col">
                    {prospectiveEffectiveTeam.map((m, index) => {
                      const busy = prospectiveBusyId === m.employee_id;
                      return (
                        <li
                          key={m.employee_id}
                          className="flex flex-col gap-3 px-1 py-3 sm:flex-row sm:items-center sm:justify-between"
                          style={index > 0 ? { borderTop: "1px solid var(--dt-border-base)" } : undefined}
                        >
                          <div className="flex min-w-0 items-center gap-3">
                            <EmployeeAvatar employeeId={m.employee_id} hasPhoto={m.has_photo} name={m.employee_display_name} size="sm" />
                            <div className="min-w-0">
                              <p className="truncate font-medium" style={{ color: "var(--dt-text-primary)" }}>{m.employee_display_name}</p>
                              <span
                                className="mt-1 inline-flex rounded-full px-2.5 py-0.5 text-xs font-semibold"
                                style={
                                  m.hidden
                                    ? { background: "var(--dt-surface-100)", color: "var(--dt-text-secondary)" }
                                    : m.source_label === "Portal added"
                                      ? { background: "var(--dt-surface-100)", color: "var(--dt-text-secondary)" }
                                      : { background: "var(--dt-status-success-bg)", color: "var(--dt-status-success-text)" }
                                }
                              >
                                {m.source_label}
                              </span>
                            </div>
                          </div>
                          <div className="flex min-h-[2rem] items-center justify-end gap-2 sm:min-w-[6.5rem]">
                            {busy ? (
                              spinner("Updating…")
                            ) : m.hidden ? (
                              canManageExclusions ? (
                                <button
                                  type="button"
                                  disabled={prospectiveBusyId !== null}
                                  onClick={async () => {
                                    setProspectiveBusyId(m.employee_id);
                                    try {
                                      await runAction(
                                        () => api.restorePreassignmentTeamMember(headers, resolvedPreassignment.id, m.employee_id),
                                        teamKeys,
                                        { apply: () => reloadProspectiveTeam(resolvedPreassignment.id), bumpOverview: true },
                                      );
                                    } finally {
                                      setProspectiveBusyId(null);
                                    }
                                  }}
                                  className={`${neutralOutlineBtnCls} w-full justify-center sm:w-auto`}
                                  aria-label={`Restore ${m.employee_display_name}`}
                                >
                                  Restore
                                </button>
                              ) : (
                                <span className="text-xs text-slate-400">No action</span>
                              )
                            ) : m.in_bamboo ? (
                              canManageExclusions ? (
                                <button
                                  type="button"
                                  disabled={prospectiveBusyId !== null}
                                  onClick={async () => {
                                    if (
                                      !window.confirm(
                                        `Hide ${m.employee_display_name} from this pending pre-assignment's portal preview? This never changes BambooHR, and can be reversed with Restore.`,
                                      )
                                    )
                                      return;
                                    setProspectiveBusyId(m.employee_id);
                                    try {
                                      await runAction(
                                        () => api.hidePreassignmentTeamMember(headers, resolvedPreassignment.id, m.employee_id),
                                        teamKeys,
                                        { apply: () => reloadProspectiveTeam(resolvedPreassignment.id), bumpOverview: true },
                                      );
                                    } finally {
                                      setProspectiveBusyId(null);
                                    }
                                  }}
                                  className="w-full rounded-md border px-3 py-1.5 text-xs font-semibold sm:w-auto"
                                  style={{ borderColor: "#f0c36a", color: "#92400e" }}
                                  aria-label={`Hide ${m.employee_display_name}`}
                                >
                                  Hide
                                </button>
                              ) : (
                                <span className="text-xs text-slate-400">No action</span>
                              )
                            ) : canManageAssignments ? (
                              <button
                                type="button"
                                disabled={prospectiveBusyId !== null}
                                onClick={async () => {
                                  if (!window.confirm(`Remove ${m.employee_display_name} from this pending pre-assignment's portal-selected team?`)) return;
                                  setProspectiveBusyId(m.employee_id);
                                  try {
                                    await prospectiveReplaceTeam(currentPortalSelectedIds.filter((id) => id !== m.employee_id));
                                  } finally {
                                    setProspectiveBusyId(null);
                                  }
                                }}
                                className="w-full rounded-md border px-3 py-1.5 text-xs font-semibold text-red-700 sm:w-auto"
                                style={{ borderColor: "#efb4ba" }}
                                aria-label={`Remove ${m.employee_display_name}`}
                              >
                                Remove
                              </button>
                            ) : (
                              <span className="text-xs text-slate-400">No action</span>
                            )}
                          </div>
                        </li>
                      );
                    })}
                  </ul>
                )}
              </div>
            </>
          )}
        </div>
      )}

      {!prospectiveTarget && (
      <>
      <div className="mt-5 grid gap-3 sm:grid-cols-3">
        {[
          { label: "Eligible manager relationships", value: teamScopedRelationships.length, colour: "#f05a28" },
          { label: "Active on this page", value: activeOnPage, colour: "#d99a00" },
          { label: "Revoked on this page", value: revokedOnPage, colour: "#c92a2a" },
        ].map((metric) => (
          <div
            key={metric.label}
            className="relative overflow-hidden rounded-xl border p-4 shadow-sm"
            style={{ borderColor: "var(--dt-border-base)", background: "var(--dt-surface-0, white)" }}
          >
            <span className="absolute inset-y-0 left-0 w-1" style={{ background: metric.colour }} aria-hidden="true" />
            <p className="text-2xl font-semibold tabular-nums" style={{ color: "var(--dt-text-primary)" }}>{metric.value}</p>
            <p className="mt-1 text-xs" style={{ color: "var(--dt-text-muted)" }}>{metric.label}</p>
          </div>
        ))}
      </div>

      <div className="mt-5 grid min-w-0 items-start gap-5 xl:grid-cols-[minmax(320px,0.72fr)_minmax(0,1.5fr)]">
        <aside
          className="overflow-hidden rounded-xl border shadow-sm xl:sticky xl:top-[calc(var(--dt-header-height)+5.5rem)]"
          style={{ borderColor: "var(--dt-border-base)", background: "var(--dt-surface-0, white)" }}
          aria-labelledby="team-assignment-form-title"
        >
          <div
            className="border-b px-4 py-3"
            style={{
              borderColor: "var(--dt-border-base)",
              background: "linear-gradient(110deg, var(--dt-surface-50), color-mix(in srgb, #f5b800 10%, white))",
            }}
          >
            <h3 id="team-assignment-form-title" className="text-base font-semibold" style={{ color: "var(--dt-text-primary)" }}>
              {canManageAssignments ? "Add a team member" : "Choose a relationship"}
            </h3>
            <p className="mt-0.5 text-xs" style={{ color: "var(--dt-text-muted)" }}>
              {canManageAssignments
                ? "Choose the manager relationship first, then select an employee."
                : "Choose a manager relationship to view its effective team below."}
            </p>
          </div>

          {/* The relationship picker itself is a view mechanism, not a
              mutation - always shown (an exclusions-only or view-only
              holder still needs it to reach the Effective Team panel
              below). Only the employee field and submit button, which
              actually add a member, are gated on canManageAssignments. */}
          <form
            onSubmit={async (e) => {
              e.preventDefault();
              if (!canManageAssignments || !teamAssignmentId || !teamEmployeeId || addingMember) return;
              setAddingMember(true);
              try {
                await runAction(() => api.addTeamMember(headers, teamAssignmentId, teamEmployeeId), teamKeys, {
                  apply: () => {
                    table.reload();
                    reloadEffectiveTeam();
                    setTeamEmployeeId("");
                  },
                  bumpOverview: true,
                });
              } finally {
                setAddingMember(false);
              }
            }}
            className="space-y-4 p-4"
            aria-busy={addingMember}
          >
            <Field label="Team-scoped manager relationship">
              <Combobox
                label="Team assignment: team-scoped manager relationship"
                value={teamAssignmentId}
                onChange={setTeamAssignmentId}
                options={[
                  { value: "", label: "Select manager and client…" },
                  ...teamScopedRelationships.map((r) => {
                    const managerName = users.find((u) => u.id === r.user_id)?.display_name;
                    const hasName = Boolean(managerName && managerName.trim() && managerName !== r.user_email);
                    return {
                      value: r.id,
                      label: hasName ? `${managerName} — ${r.client_name}` : `${r.user_email} — ${r.client_name}`,
                      sublabel: hasName ? r.user_email : undefined,
                      searchText: `${managerName ?? ""} ${r.user_email} ${r.client_name}`,
                    };
                  }),
                ]}
                placeholder="Select manager and client…"
                menuWidth={360}
              />
            </Field>

            {selectedRelationship && (
              <div className="rounded-lg border p-3 text-xs" style={{ borderColor: "#f5b800", background: "#fffaf0" }}>
                <p className="font-semibold" style={{ color: "var(--dt-text-primary)" }}>{selectedRelationship.client_name}</p>
                <p className="mt-0.5 break-all" style={{ color: "var(--dt-text-muted)" }}>{selectedRelationship.user_email}</p>
              </div>
            )}

            {canManageAssignments && (
            <>
            <Field label="Employee">
              <Combobox
                label="Team assignment: employee"
                value={teamEmployeeId}
                onChange={setTeamEmployeeId}
                options={[
                  { value: "", label: "Select employee…" },
                  ...employees.map((emp) => ({
                    value: emp.id,
                    label: emp.display_name,
                    sublabel: emp.client_name ?? "No client",
                    searchText: `${emp.display_name} ${emp.first_name} ${emp.last_name} ${emp.preferred_name} ${emp.employee_number} ${emp.client_name ?? ""}`,
                  })),
                ]}
                placeholder="Select employee…"
                menuWidth={360}
              />
            </Field>

            {selectedEmployee && (
              <div className="rounded-lg border p-3 text-xs" style={{ borderColor: "var(--dt-border-base)", background: "var(--dt-surface-50)" }}>
                <p className="font-semibold" style={{ color: "var(--dt-text-primary)" }}>{selectedEmployee.display_name}</p>
                <p className="mt-0.5" style={{ color: "var(--dt-text-muted)" }}>
                  {selectedEmployee.client_name ?? "No client assigned"}
                  {selectedEmployee.employee_number ? ` · ${selectedEmployee.employee_number}` : ""}
                </p>
              </div>
            )}

            <button
              type="submit"
              disabled={!teamAssignmentId || !teamEmployeeId || addingMember}
              className={`${primaryBtnCls} w-full justify-center`}
            >
              {addingMember ? spinner("Adding member…") : "Add to team"}
            </button>
            </>
            )}
          </form>
        </aside>

        <div className="min-w-0 rounded-xl border shadow-sm" data-tour="team-assignments-exclusions" style={{ borderColor: "var(--dt-border-base)", background: "var(--dt-surface-0, white)" }}>
          <div className="border-b p-4" style={{ borderColor: "var(--dt-border-base)" }}>
            <h3 className="text-base font-semibold" style={{ color: "var(--dt-text-primary)" }}>Current team members</h3>
            <p className="mt-0.5 text-xs" style={{ color: "var(--dt-text-muted)" }}>
              Search, sort and review assignment status. Removing an assignment affects only that record.
            </p>

            <div className="mt-4 grid gap-3 sm:grid-cols-[minmax(0,1fr)_160px_auto] sm:items-end">
              <Field label="Search assignments">
                <input
                  type="search"
                  value={table.q}
                  onChange={(e) => table.setQ(e.target.value)}
                  placeholder="Manager, client or employee…"
                  aria-label="Search team members"
                  className="w-full dt-control"
                />
              </Field>
              <Field label="Status">
                <select
                  value={table.filters.status ?? ""}
                  onChange={(e) => table.setFilter("status", e.target.value)}
                  className="w-full dt-control"
                >
                  <option value="">Any status</option>
                  <option value="ACTIVE">Active</option>
                  <option value="REVOKED">Revoked</option>
                </select>
              </Field>
              {(Boolean(table.q) || Object.values(table.filters).some(Boolean)) && (
                <button type="button" onClick={table.clearFilters} className={neutralOutlineBtnCls}>Clear filters</button>
              )}
            </div>

            <div className="mt-3 flex min-h-5 items-center justify-between gap-3 text-xs" style={{ color: "var(--dt-text-muted)" }}>
              <span>{table.totalCount ?? "…"} result{table.totalCount === 1 ? "" : "s"}</span>
              {table.loading && spinner("Refreshing assignments…")}
            </div>
          </div>

          <div className="hidden overflow-x-auto md:block">
            <table className="w-full text-left text-sm">
              <thead style={{ background: "var(--dt-surface-50)" }}>
                <tr>
                  <SortableTh col="manager_email" label="Manager" sort={table.sort} dir={table.dir} onSort={table.toggleSort} />
                  <th className="px-4 py-3 whitespace-nowrap">Client</th>
                  <SortableTh col="employee_display_name" label="Employee" sort={table.sort} dir={table.dir} onSort={table.toggleSort} />
                  <SortableTh col="status" label="Status" sort={table.sort} dir={table.dir} onSort={table.toggleSort} />
                  <th className="px-4 py-3 whitespace-nowrap"><span className="sr-only">Actions</span></th>
                </tr>
              </thead>
              <tbody>
                {table.rows.length === 0 && !table.loading ? (
                  <tr><td colSpan={5} className="px-4 py-10 text-center text-sm text-slate-500">No team assignments match these filters.</td></tr>
                ) : (
                  table.rows.map((m) => (
                    <tr
                      key={m.id}
                      className={`border-t transition-colors ${busyRowId === m.id ? "bg-orange-50/70" : "hover:bg-slate-50/70"}`}
                      style={{ borderColor: "var(--dt-border-base)" }}
                      aria-busy={busyRowId === m.id}
                    >
                      <td className="max-w-[15rem] px-4 py-3 break-all font-medium">{m.manager_email ?? "—"}</td>
                      <td className="px-4 py-3">{m.client_name ?? "—"}</td>
                      <td className="px-4 py-3">{m.employee_display_name ?? "—"}</td>
                      <td className="px-4 py-3">
                        <span
                          className="inline-flex rounded-full px-2.5 py-1 text-xs font-semibold"
                          style={m.status === "ACTIVE"
                            ? { background: "#e8f7ed", color: "#176b35" }
                            : { background: "#f2f3f5", color: "#5f6673" }}
                        >
                          {m.status === "ACTIVE" ? "Active" : "Revoked"}
                        </span>
                      </td>
                      <td className="px-4 py-3 text-right">
                        {busyRowId === m.id ? spinner("Removing…") : m.status === "ACTIVE" && canManageAssignments ? (
                          <button
                            type="button"
                            disabled={busyRowId !== null}
                            onClick={async () => {
                              if (!window.confirm(`Remove ${m.employee_display_name ?? "this member"} from the team?`)) return;
                              setBusyRowId(m.id);
                              try {
                                await runAction(() => api.revokeTeamMember(headers, m.id), teamKeys, {
                                  apply: () => table.mutateRow((x) => x.id === m.id, (x) => ({ ...x, status: "REVOKED" })),
                                  bumpOverview: true,
                                });
                              } finally {
                                setBusyRowId(null);
                              }
                            }}
                            className="rounded-md border px-3 py-1.5 text-xs font-semibold text-red-700 hover:bg-red-50 disabled:cursor-not-allowed disabled:opacity-50"
                            style={{ borderColor: "#efb4ba" }}
                          >
                            Remove
                          </button>
                        ) : <span className="text-xs text-slate-400">No action</span>}
                      </td>
                    </tr>
                  ))
                )}
              </tbody>
            </table>
          </div>

          <div className="divide-y md:hidden" style={{ borderColor: "var(--dt-border-base)" }}>
            {table.rows.length === 0 && !table.loading ? (
              <p className="px-4 py-10 text-center text-sm text-slate-500">No team assignments match these filters.</p>
            ) : table.rows.map((m) => (
              <article key={m.id} className={`p-4 ${busyRowId === m.id ? "bg-orange-50/70" : ""}`} aria-busy={busyRowId === m.id}>
                <div className="flex items-start justify-between gap-3">
                  <div className="min-w-0">
                    <h4 className="font-semibold" style={{ color: "var(--dt-text-primary)" }}>{m.employee_display_name ?? "Unnamed employee"}</h4>
                    <p className="mt-0.5 text-xs" style={{ color: "var(--dt-text-muted)" }}>{m.client_name ?? "No client"}</p>
                  </div>
                  <span className="shrink-0 rounded-full px-2.5 py-1 text-xs font-semibold" style={m.status === "ACTIVE" ? { background: "#e8f7ed", color: "#176b35" } : { background: "#f2f3f5", color: "#5f6673" }}>
                    {m.status === "ACTIVE" ? "Active" : "Revoked"}
                  </span>
                </div>
                <p className="mt-3 break-all text-xs" style={{ color: "var(--dt-text-secondary)" }}><span className="font-semibold">Manager:</span> {m.manager_email ?? "—"}</p>
                <div className="mt-3 flex justify-end">
                  {busyRowId === m.id ? spinner("Removing…") : m.status === "ACTIVE" && canManageAssignments ? (
                    <button
                      type="button"
                      disabled={busyRowId !== null}
                      onClick={async () => {
                        if (!window.confirm(`Remove ${m.employee_display_name ?? "this member"} from the team?`)) return;
                        setBusyRowId(m.id);
                        try {
                          await runAction(() => api.revokeTeamMember(headers, m.id), teamKeys, {
                            apply: () => table.mutateRow((x) => x.id === m.id, (x) => ({ ...x, status: "REVOKED" })),
                            bumpOverview: true,
                          });
                        } finally {
                          setBusyRowId(null);
                        }
                      }}
                      className="rounded-md border px-3 py-1.5 text-xs font-semibold text-red-700"
                      style={{ borderColor: "#efb4ba" }}
                    >Remove</button>
                  ) : null}
                </div>
              </article>
            ))}
          </div>

          <div className="border-t px-4 py-3" style={{ borderColor: "var(--dt-border-base)" }}>
            <Pagination page={table.page} totalPages={table.totalPages} onChange={table.setPage} />
          </div>
        </div>
      </div>

      {/* Effective Team (item 4, mgmt-ux-viewas): intentionally placed BELOW
          the assignment controls above, not above them - the admin picks
          or reviews the manager/client relationship first, then sees its
          calculated effective team underneath. Updates whenever
          teamAssignmentId changes (reloadEffectiveTeam's effect, above),
          exactly as before this reorder - no business logic, filtering,
          or calculation changed here, only position in the DOM. */}
      {selectedRelationship && (
        <div
          className="mt-5 rounded-xl border shadow-sm"
          style={{ borderColor: "var(--dt-border-base)", background: "var(--dt-surface-0, white)" }}
          aria-labelledby="effective-team-title"
        >
          <div className="border-b p-4" style={{ borderColor: "var(--dt-border-base)" }}>
            <h3 id="effective-team-title" className="text-base font-semibold" style={{ color: "var(--dt-text-primary)" }}>
              Effective team — {selectedRelationship.client_name}
            </h3>
            <p className="mt-1 max-w-3xl text-xs" style={{ color: "var(--dt-text-muted)" }}>
              BambooHR provides the default team. Portal changes below affect Customer Portal visibility only and do
              not update BambooHR.
            </p>
          </div>

          <div className="p-4">
            {effectiveTeamLoading ? (
              spinner("Loading effective team…")
            ) : effectiveTeamError ? (
              <div className="flex items-center justify-between gap-3 rounded-lg border p-3 text-sm" style={{ borderColor: "#efb4ba", background: "#fff5f5", color: "#7a1f1f" }}>
                <span>{effectiveTeamError}</span>
                <button type="button" onClick={reloadEffectiveTeam} className={neutralOutlineBtnCls}>Retry</button>
              </div>
            ) : effectiveTeam.length === 0 ? (
              <p className="py-6 text-center text-sm" style={{ color: "var(--dt-text-muted)" }}>
                No BambooHR-derived or portal-added members yet for this manager.
              </p>
            ) : (
              <ul className="flex flex-col">
                {effectiveTeam.map((m, index) => {
                  // Tokens, not ad-hoc colours: each badge reuses the same
                  // neutral/status palette as the rest of this admin console
                  // (SyncStatusBadge, RoleBadges) rather than a one-off hue.
                  const badgeStyle = m.hidden
                    ? { background: "var(--dt-surface-100)", color: "var(--dt-text-secondary)" }
                    : m.source_label === "Portal added"
                      ? { background: "var(--dt-surface-100)", color: "var(--dt-text-secondary)" }
                      : m.source_label === "BambooHR + Portal added"
                        ? { background: "#fde9d9", color: "#9a3412" } // same warm accent as RoleBadges' admin chip
                        : { background: "var(--dt-status-success-bg)", color: "var(--dt-status-success-text)" };
                  const busy = overrideBusyId === m.employee_id;
                  return (
                    <li
                      key={m.employee_id}
                      className="flex flex-col gap-3 px-1 py-3 transition-colors motion-reduce:transition-none sm:flex-row sm:items-center sm:justify-between hover:bg-[var(--dt-surface-50)]"
                      style={index > 0 ? { borderTop: "1px solid var(--dt-border-base)" } : undefined}
                    >
                      <div className="flex min-w-0 items-center gap-3">
                        <EmployeeAvatar
                          employeeId={m.employee_id}
                          hasPhoto={m.has_photo}
                          name={m.employee_display_name}
                          size="sm"
                        />
                        <div className="min-w-0">
                          <p className="truncate font-medium" style={{ color: "var(--dt-text-primary)" }}>{m.employee_display_name}</p>
                          <span className="mt-1 inline-flex rounded-full px-2.5 py-0.5 text-xs font-semibold" style={badgeStyle}>
                            {m.source_label}
                          </span>
                        </div>
                      </div>
                      {/* min-h/min-w reserve the action slot's footprint so
                          swapping button <-> spinner never shifts the row. */}
                      <div className="flex min-h-[2rem] items-center justify-end gap-2 sm:min-w-[6.5rem]">
                        {busy ? (
                          spinner("Updating…")
                        ) : m.hidden ? (
                          canManageExclusions ? (
                          <button
                            type="button"
                            disabled={overrideBusyId !== null}
                            onClick={async () => {
                              setOverrideBusyId(m.employee_id);
                              try {
                                await runAction(
                                  () => api.restoreTeamMember(headers, teamAssignmentId, m.employee_id),
                                  teamKeys,
                                  { apply: reloadEffectiveTeam, bumpOverview: true },
                                );
                              } finally {
                                setOverrideBusyId(null);
                              }
                            }}
                            className={`${neutralOutlineBtnCls} w-full justify-center transition-colors motion-reduce:transition-none focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-offset-1 sm:w-auto`}
                            style={{ "--tw-ring-color": "var(--dt-brand-red, #c92a2a)" } as React.CSSProperties}
                            aria-label={`Restore ${m.employee_display_name}`}
                          >
                            Restore
                          </button>
                          ) : (
                            <span className="text-xs text-slate-400">No action</span>
                          )
                        ) : m.in_bamboo ? (
                          canManageExclusions ? (
                          // BambooHR-only or dual-source (BambooHR + Portal
                          // added): Hide is allowed - it suppresses the
                          // COMPLETE effective relationship (both sources,
                          // if both are present), reversible via Restore.
                          // Deliberately NOT the destructive-red treatment
                          // Remove uses below: Hide only changes portal
                          // visibility, it never deletes a relationship, so
                          // it reads as a calmer, amber "visibility" action.
                          <button
                            type="button"
                            disabled={overrideBusyId !== null}
                            onClick={async () => {
                              if (
                                !window.confirm(
                                  `Hide ${m.employee_display_name} from this manager's portal view? This hides the BambooHR-derived relationship from Customer Portal only - it never changes BambooHR, and can be reversed with Restore.`,
                                )
                              )
                                return;
                              setOverrideBusyId(m.employee_id);
                              try {
                                await runAction(
                                  () => api.hideTeamMember(headers, teamAssignmentId, m.employee_id),
                                  teamKeys,
                                  { apply: reloadEffectiveTeam, bumpOverview: true },
                                );
                              } finally {
                                setOverrideBusyId(null);
                              }
                            }}
                            className="w-full rounded-md border px-3 py-1.5 text-xs font-semibold transition-colors motion-reduce:transition-none hover:bg-[#fff3e0] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-offset-1 disabled:cursor-not-allowed disabled:opacity-50 sm:w-auto"
                            style={{ borderColor: "#f0c36a", color: "#92400e", "--tw-ring-color": "#f0c36a" } as React.CSSProperties}
                            aria-label={`Hide ${m.employee_display_name}`}
                          >
                            Hide
                          </button>
                          ) : (
                            <span className="text-xs text-slate-400">No action</span>
                          )
                        ) : canManageAssignments ? (
                          // Portal-only member: no BambooHR relationship
                          // exists for a hide/restore to act on - this must
                          // go through the existing portal-team-member
                          // removal workflow instead (never Hide). Stays
                          // visually destructive (red) - it permanently
                          // deletes the portal relationship, not just its
                          // portal visibility.
                          <button
                            type="button"
                            disabled={overrideBusyId !== null || !m.portal_added_assignment_id}
                            onClick={async () => {
                              if (!m.portal_added_assignment_id) return;
                              if (
                                !window.confirm(
                                  `Remove ${m.employee_display_name} from this manager's portal-added team? This removes the portal-only relationship - it was never part of BambooHR.`,
                                )
                              )
                                return;
                              setOverrideBusyId(m.employee_id);
                              try {
                                await runAction(
                                  () => api.revokeTeamMember(headers, m.portal_added_assignment_id as string),
                                  teamKeys,
                                  { apply: reloadEffectiveTeam, bumpOverview: true },
                                );
                              } finally {
                                setOverrideBusyId(null);
                              }
                            }}
                            className="w-full rounded-md border px-3 py-1.5 text-xs font-semibold text-red-700 transition-colors motion-reduce:transition-none hover:bg-red-50 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-red-400 focus-visible:ring-offset-1 disabled:cursor-not-allowed disabled:opacity-50 sm:w-auto"
                            style={{ borderColor: "#efb4ba" }}
                            aria-label={`Remove ${m.employee_display_name}`}
                          >
                            Remove
                          </button>
                        ) : (
                          <span className="text-xs text-slate-400">No action</span>
                        )}
                      </div>
                    </li>
                  );
                })}
              </ul>
            )}
          </div>
        </div>
      )}
      </>
      )}
    </section>
  );
}
