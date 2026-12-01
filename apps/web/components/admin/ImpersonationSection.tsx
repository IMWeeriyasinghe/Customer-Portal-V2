"use client";

import { HelpLink } from "@/components/help/HelpLink";
import { useState } from "react";

import { api, ApiError, type AuthHeaders, type ViewAsCandidate, type ViewAsSession } from "@/lib/api";

import { Combobox, CONTROL_HEIGHT_CLS } from "../ui/Combobox";
import { Field, ineligibleReasonLabel, neutralOutlineBtnCls, primaryBtnCls, viewAsCandidateOptions } from "./adminShared";
import { InlineLoader } from "./InlineLoader";

// What the admin was trying to start when the backend 409'd because their
// own session is already active (item 1) - kept so the override action can
// retry with the EXACT same target/reason the admin already chose, never a
// stale or re-derived one.
type PendingViewAsStart = {
  target: { userId?: string; email?: string };
  reason: string;
};

type RunAction = (
  action: () => Promise<unknown>,
  keys?: readonly string[],
  opts?: { apply?: (result: unknown) => void; bumpOverview?: boolean },
) => Promise<void>;

export function ImpersonationSection({
  hidden,
  headers,
  viewAsCandidates,
  activeViewAsSession,
  setActiveViewAsSession,
  setViewAsKey,
  runAction,
  onNavigateHome,
  candidatesLoading = false,
  candidatesError = null,
  onRetryCandidates,
}: {
  hidden: boolean;
  headers: AuthHeaders;
  viewAsCandidates: ViewAsCandidate[];
  activeViewAsSession: ViewAsSession | null;
  setActiveViewAsSession: (s: ViewAsSession | null) => void;
  setViewAsKey: (k: string | null) => void;
  runAction: RunAction;
  onNavigateHome: () => void;
  candidatesLoading?: boolean;
  candidatesError?: string | null;
  onRetryCandidates?: () => void;
}) {
  const [viewAsTarget, setViewAsTarget] = useState("");
  const [viewAsReason, setViewAsReason] = useState("");
  // Active-session conflict (item 1): populated only when a start attempt
  // 409s on the admin's OWN already-active session (every view-as query is
  // actor-scoped server-side - see admin.py::start_view_as - so this can
  // never be a different administrator's session). Drives the confirmation
  // dialog below; cleared on any of its three actions.
  const [conflict, setConflict] = useState<{ active: ViewAsSession; pending: PendingViewAsStart } | null>(null);
  const [conflictBusy, setConflictBusy] = useState<"exit" | "replace" | null>(null);
  const [conflictError, setConflictError] = useState<string | null>(null);

  const selected = viewAsCandidates.find((c) => c.email_normalized === viewAsTarget);

  async function attemptStart(pending: PendingViewAsStart, override: boolean): Promise<void> {
    const session = await api.startViewAs(headers, pending.target, pending.reason, override);
    if (session.session_key) setViewAsKey(session.session_key);
    setActiveViewAsSession(session);
    setViewAsReason("");
    setViewAsTarget("");
    setConflict(null);
    onNavigateHome();
  }

  return (
    <section id="admin-viewas" hidden={hidden} role="tabpanel" aria-labelledby="admin-tab-impersonation">
      <h2 className="text-lg font-semibold" style={{ color: "var(--dt-text-primary)" }}>
        Impersonate a user
      </h2>
      <p className="mt-1 max-w-2xl text-sm" style={{ color: "var(--dt-text-muted)" }}>
        Pick any portal user below to see the portal exactly as they would - Client User, Client
        Manager, Diji CS, Business Partner, or any other role, computed by the same authorization rules
        that apply to them. This is entirely read-only (write actions are blocked while active),
        time-limited, and every session is recorded in the Audit Log. Each option shows that
        user&apos;s current client relationship(s), if any.
      </p>
      <HelpLink article="impersonation" about="View-As" />

      {activeViewAsSession ? (
        <div
          className="mt-3 flex flex-wrap items-center gap-3 rounded-lg border p-4 text-sm"
          style={
            activeViewAsSession.is_prospective
              ? { borderColor: "#c7d2fe", background: "#e0e7ff" }
              : { borderColor: "#fde68a", background: "#fffbeb" }
          }
        >
          <span>
            <strong>{activeViewAsSession.is_prospective ? "Previewing (not yet signed in)" : "Viewing as"}</strong>{" "}
            <strong>{activeViewAsSession.target_display_name || activeViewAsSession.target_email}</strong> (
            {activeViewAsSession.target_email}) — expires{" "}
            {new Date(activeViewAsSession.expires_at).toLocaleTimeString(undefined, {
              hour: "2-digit",
              minute: "2-digit",
            })}
          </span>
          <button
            type="button"
            onClick={() =>
              runAction(() => api.endViewAs(headers, activeViewAsSession.id)).then(() => {
                setViewAsKey(null);
                setActiveViewAsSession(null);
              })
            }
            className="text-red-700 underline"
          >
            {activeViewAsSession.is_prospective ? "End preview" : "End view-as"}
          </button>
        </div>
      ) : (
        <form
          onSubmit={(e) => {
            e.preventDefault();
            const candidate = viewAsCandidates.find((c) => c.email_normalized === viewAsTarget);
            if (!candidate || !candidate.eligible || !viewAsReason.trim()) return;
            const pending: PendingViewAsStart = {
              target: candidate.target_user_id
                ? { userId: candidate.target_user_id }
                : { email: candidate.email_normalized },
              reason: viewAsReason.trim(),
            };
            runAction(async () => {
              try {
                await attemptStart(pending, false);
              } catch (e) {
                // Only the admin's-own-active-session conflict gets the
                // rich dialog below - any other error (403 containment,
                // validation, network, etc.) surfaces exactly as before
                // via runAction's own error handling.
                if (e instanceof ApiError && e.status === 409 && e.errorCode === "view_as_session_active") {
                  setConflictError(null);
                  const active = await api.getActiveViewAs(headers).catch(() => null);
                  if (active) {
                    setConflict({ active, pending });
                    return;
                  }
                }
                throw e;
              }
            });
          }}
          className="mt-4 flex max-w-4xl flex-wrap items-end gap-3 rounded-xl border bg-white p-4 shadow-sm"
          style={{ borderColor: "#eadfd8" }}
        >
          <Field label="Target person">
            <div className="relative min-w-[18rem]" aria-busy={candidatesLoading}>
              <Combobox
                label="View-As: target person"
                value={viewAsTarget}
                onChange={setViewAsTarget}
                options={[{ value: "", label: "Select…" }, ...viewAsCandidateOptions(viewAsCandidates)]}
                placeholder={candidatesLoading ? "Loading available users…" : "Search by name, email, or role…"}
                menuWidth={420}
                disabled={candidatesLoading || Boolean(candidatesError)}
              />
              {candidatesLoading && (
                <div className="pointer-events-none absolute inset-y-0 right-9 flex items-center">
                  <InlineLoader label="Loading available users…" size="xs" visuallyHiddenLabel />
                </div>
              )}
            </div>
          </Field>
          <Field label="Reason (mandatory)">
            <input
              value={viewAsReason}
              onChange={(e) => setViewAsReason(e.target.value)}
              className={`${CONTROL_HEIGHT_CLS} w-64 rounded-md border px-3 text-sm`}
              style={{ borderColor: "var(--dt-border-medium)" }}
              placeholder="e.g. support ticket #123"
            />
          </Field>
          <button
            type="submit"
            disabled={candidatesLoading || !viewAsTarget || !viewAsReason.trim() || !selected?.eligible}
            className={primaryBtnCls}
          >
            {selected?.target_user_id ? "Start view-as" : "Start preview"}
          </button>
        </form>
      )}

      {conflict && (
        <div
          role="alertdialog"
          aria-modal="true"
          aria-labelledby="viewas-conflict-title"
          aria-describedby="viewas-conflict-desc"
          className="fixed inset-0 z-50 flex items-center justify-center bg-black/40 p-4"
        >
          <div
            className="w-full max-w-lg rounded-xl border bg-white p-5 shadow-xl"
            style={{ borderColor: "var(--dt-border-base)" }}
          >
            <h3 id="viewas-conflict-title" className="text-base font-semibold" style={{ color: "var(--dt-text-primary)" }}>
              You already have an active View-As session
            </h3>
            <p id="viewas-conflict-desc" className="mt-2 text-sm" style={{ color: "var(--dt-text-secondary)" }}>
              This is your own session - no other administrator is involved. Decide what to do before starting a new
              one.
            </p>

            <dl className="mt-3 space-y-1.5 rounded-lg border p-3 text-sm" style={{ borderColor: "var(--dt-border-base)", background: "var(--dt-surface-50)" }}>
              <div className="flex justify-between gap-3">
                <dt className="font-medium" style={{ color: "var(--dt-text-muted)" }}>Currently viewing as</dt>
                <dd className="text-right font-semibold" style={{ color: "var(--dt-text-primary)" }}>
                  {conflict.active.target_display_name || conflict.active.target_email}
                </dd>
              </div>
              <div className="flex justify-between gap-3">
                <dt className="font-medium" style={{ color: "var(--dt-text-muted)" }}>Email</dt>
                <dd className="text-right" style={{ color: "var(--dt-text-secondary)" }}>{conflict.active.target_email}</dd>
              </div>
              <div className="flex justify-between gap-3">
                <dt className="font-medium" style={{ color: "var(--dt-text-muted)" }}>Started</dt>
                <dd className="text-right" style={{ color: "var(--dt-text-secondary)" }}>
                  {new Date(conflict.active.started_at).toLocaleTimeString(undefined, { hour: "2-digit", minute: "2-digit" })}
                </dd>
              </div>
              <div className="flex justify-between gap-3">
                <dt className="font-medium" style={{ color: "var(--dt-text-muted)" }}>Expires</dt>
                <dd className="text-right" style={{ color: "var(--dt-text-secondary)" }}>
                  {new Date(conflict.active.expires_at).toLocaleTimeString(undefined, { hour: "2-digit", minute: "2-digit" })}
                </dd>
              </div>
            </dl>

            <p className="mt-3 text-sm" style={{ color: "var(--dt-text-secondary)" }}>
              Ending it now will start viewing as{" "}
              <strong>{selected?.display_name || conflict.pending.target.email || "the newly selected person"}</strong>{" "}
              instead. The ended session is recorded as superseded in the Audit Log.
            </p>

            {conflictError && (
              <p className="mt-2 text-sm" role="alert" style={{ color: "var(--dt-brand-red)" }}>
                {conflictError}
              </p>
            )}

            <div className="mt-4 flex flex-wrap justify-end gap-2">
              <button
                type="button"
                className={neutralOutlineBtnCls}
                disabled={conflictBusy !== null}
                onClick={() => setConflict(null)}
              >
                Continue current session
              </button>
              <button
                type="button"
                className={neutralOutlineBtnCls}
                disabled={conflictBusy !== null}
                onClick={async () => {
                  setConflictBusy("exit");
                  setConflictError(null);
                  try {
                    await api.endViewAs(headers, conflict.active.id);
                    setActiveViewAsSession(null);
                    setViewAsKey(null);
                    setConflict(null);
                  } catch (e) {
                    setConflictError(e instanceof ApiError ? e.message : "Could not end the session. Please retry.");
                  } finally {
                    setConflictBusy(null);
                  }
                }}
              >
                {conflictBusy === "exit" ? "Ending…" : "Exit current session"}
              </button>
              <button
                type="button"
                className={primaryBtnCls}
                disabled={conflictBusy !== null}
                onClick={async () => {
                  setConflictBusy("replace");
                  setConflictError(null);
                  try {
                    await attemptStart(conflict.pending, true);
                  } catch (e) {
                    setConflictError(
                      e instanceof ApiError ? e.message : "Could not switch sessions. Please retry."
                    );
                  } finally {
                    setConflictBusy(null);
                  }
                }}
              >
                {conflictBusy === "replace" ? "Switching…" : "End current session and start new one"}
              </button>
            </div>
          </div>
        </div>
      )}

      {viewAsTarget && selected && !selected.eligible && (
        <p className="mt-2 text-sm text-red-700">
          Not eligible: {ineligibleReasonLabel(selected.ineligible_reason)}
        </p>
      )}
      {!candidatesLoading && !candidatesError && viewAsCandidates.length === 0 && !activeViewAsSession && (
        <p className="mt-2 text-sm" role="status" style={{ color: "var(--dt-text-muted)" }}>
          No eligible users are currently available for View-As.
        </p>
      )}
      {candidatesError && (
        <div className="mt-2 flex items-center gap-3 rounded-lg border border-red-200 bg-red-50 p-3 text-sm text-red-800">
          <span>{candidatesError}</span>
          {onRetryCandidates && (
            <button type="button" onClick={onRetryCandidates} className="font-semibold underline">
              Retry
            </button>
          )}
        </div>
      )}
    </section>
  );
}
