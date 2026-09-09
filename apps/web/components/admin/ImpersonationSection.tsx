"use client";

import { useState } from "react";

import { api, type AuthHeaders, type ViewAsCandidate, type ViewAsSession } from "@/lib/api";

import { Combobox, CONTROL_HEIGHT_CLS } from "../ui/Combobox";
import { Field, ineligibleReasonLabel, primaryBtnCls, viewAsCandidateOptions } from "./adminShared";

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
}: {
  hidden: boolean;
  headers: AuthHeaders;
  viewAsCandidates: ViewAsCandidate[];
  activeViewAsSession: ViewAsSession | null;
  setActiveViewAsSession: (s: ViewAsSession | null) => void;
  setViewAsKey: (k: string | null) => void;
  runAction: RunAction;
  onNavigateHome: () => void;
}) {
  const [viewAsTarget, setViewAsTarget] = useState("");
  const [viewAsReason, setViewAsReason] = useState("");

  const selected = viewAsCandidates.find((c) => c.email_normalized === viewAsTarget);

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
            runAction(async () => {
              const session = await api.startViewAs(
                headers,
                candidate.target_user_id
                  ? { userId: candidate.target_user_id }
                  : { email: candidate.email_normalized },
                viewAsReason.trim(),
              );
              if (session.session_key) setViewAsKey(session.session_key);
              setActiveViewAsSession(session);
              setViewAsReason("");
              setViewAsTarget("");
              onNavigateHome();
            });
          }}
          className="mt-3 flex flex-wrap items-end gap-3 rounded-lg border p-4"
          style={{ borderColor: "var(--dt-border-base)" }}
        >
          <Field label="Target person">
            <Combobox
              label="View-As: target person"
              value={viewAsTarget}
              onChange={setViewAsTarget}
              options={[{ value: "", label: "Select…" }, ...viewAsCandidateOptions(viewAsCandidates)]}
              placeholder="Search by name, email, or role…"
              menuWidth={420}
            />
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
            disabled={!viewAsTarget || !viewAsReason.trim() || !selected?.eligible}
            className={primaryBtnCls}
          >
            {selected?.target_user_id ? "Start view-as" : "Start preview"}
          </button>
        </form>
      )}
      {viewAsTarget && selected && !selected.eligible && (
        <p className="mt-2 text-sm text-red-700">
          Not eligible: {ineligibleReasonLabel(selected.ineligible_reason)}
        </p>
      )}
    </section>
  );
}
