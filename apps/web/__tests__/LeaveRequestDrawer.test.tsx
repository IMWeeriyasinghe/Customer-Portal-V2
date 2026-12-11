import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import type { ApprovalHistoryEvent, ApprovalProvenance } from "@/lib/api";
import {
  ApprovalHistoryList,
  ApprovalSourceCell,
  ProvenanceDetails,
  UNVERIFIED_SYNC_LABEL,
} from "@/components/leave/ApprovalProvenance";
import { DrawerShell } from "@/components/leave/LeaveRequestDrawer";

function prov(over: Partial<ApprovalProvenance> = {}): ApprovalProvenance {
  return {
    origin: "customer_portal",
    origin_label: "Customer Portal",
    decision: "approve",
    approver_name: "Casey Approver",
    approver_email: "casey@example.com",
    approver_role: "client_manager",
    approver_note: "Enjoy",
    decided_at: "2026-12-02T10:00:00Z",
    confirmation: "confirmed",
    synthetic: false,
    synthetic_label: "",
    approver_verified: true,
    ...over,
  };
}

describe("Leave request drawer - decision section (v2.30.0)", () => {
  it("shows a verified portal approver with role, email and comment", () => {
    render(<ProvenanceDetails approval={prov()} statusLabel="Approved" />);
    const d = screen.getByTestId("provenance-details");
    expect(d).toHaveTextContent("Approved by");
    expect(d).toHaveTextContent("Casey Approver");
    expect(d).toHaveTextContent("Client Manager");
    expect(d).toHaveTextContent("casey@example.com");
    expect(d).toHaveTextContent("Confirmed by BambooHR");
    expect(screen.getByTestId("approval-origin")).toHaveAttribute("data-origin", "customer_portal");
    expect(screen.queryByTestId("approver-unverified")).not.toBeInTheDocument();
  });

  it("never says 'Decided in BambooHR' for a sync observation and never names an approver", () => {
    render(
      <ProvenanceDetails
        approval={prov({
          origin: "unverified",
          origin_label: UNVERIFIED_SYNC_LABEL,
          approver_name: null,
          approver_email: null,
          approver_role: null,
          approver_note: "",
          last_modified_by_name: "Bamboo Manager",
          last_modified_by_email: "bm@example.com",
        })}
        statusLabel="Approved"
      />,
    );
    const d = screen.getByTestId("provenance-details");
    expect(d).toHaveTextContent(UNVERIFIED_SYNC_LABEL);
    expect(d).not.toHaveTextContent(/Decided in BambooHR/);
    expect(within(screen.getByTestId("approver-row")).getByText("Approver information unavailable")).toBeInTheDocument();
    // BambooHR's last modifier is shown separately, never as "Approved by".
    expect(within(screen.getByTestId("approver-row")).queryByText("Bamboo Manager")).not.toBeInTheDocument();
    const last = screen.getByTestId("last-modified-row");
    expect(last).toHaveTextContent("Last status change in BambooHR by");
    expect(last).toHaveTextContent("Bamboo Manager");
    expect(last).toHaveTextContent("Not necessarily the approver");
  });

  it("flags a backfilled approver snapshot as not verified", () => {
    render(
      <ProvenanceDetails
        approval={prov({ approver_verified: false, approver_snapshot_note: "Name taken from the current user record" })}
      />,
    );
    expect(screen.getByTestId("approver-unverified")).toHaveTextContent("Name taken from the current user record");
    render(<ApprovalSourceCell approval={prov({ approver_verified: false })} />);
    expect(screen.getByText(/Casey Approver \(unverified\)/)).toBeInTheDocument();
  });

  it("renders a timeline with sources, system observations, unavailable information and synthetic labels", () => {
    const events: ApprovalHistoryEvent[] = [
      { at: "2026-11-20T08:00:00Z", kind: "submitted", label: "Submitted in BambooHR", available: true, source: "bamboohr", actor_type: "human" },
      { at: "2026-11-20T09:00:00Z", kind: "synced_into_portal", label: "Synced into the Customer Portal", available: true, source: "bamboohr_sync", actor_type: "system" },
      {
        at: null,
        kind: "synced_decision",
        label: `Decision - ${UNVERIFIED_SYNC_LABEL}`,
        available: false,
        source: "bamboohr_sync",
        actor_type: "system",
        actor_unavailable_reason: "Approver information unavailable",
        synthetic: true,
      },
    ];
    render(<ApprovalHistoryList events={events} />);
    const list = screen.getByTestId("approval-history");
    expect(list).toHaveAttribute("aria-label", "Activity timeline");
    expect(list).toHaveTextContent("BambooHR sync · system");
    expect(list).toHaveTextContent("Time not recorded");
    expect(list).toHaveTextContent("(information unavailable)");
    expect(list).toHaveTextContent("Approver information unavailable");
    expect(within(list).getByTestId("synthetic-label")).toBeInTheDocument();
  });
});

describe("DrawerShell", () => {
  it("focuses close, traps Tab and closes on Escape unless busy", async () => {
    const user = userEvent.setup();
    const onClose = vi.fn();
    const { rerender } = render(
      <DrawerShell titleId="t" onClose={onClose} footer={<button type="button">Approve</button>}>
        <h3 id="t">Title</h3>
        <button type="button" data-drawer-close onClick={onClose}>Close</button>
      </DrawerShell>,
    );
    expect(screen.getByRole("dialog", { name: "Title" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Close" })).toHaveFocus();
    await user.tab();
    expect(screen.getByRole("button", { name: "Approve" })).toHaveFocus();
    await user.tab();
    expect(screen.getByRole("button", { name: "Close" })).toHaveFocus();
    await user.keyboard("{Escape}");
    expect(onClose).toHaveBeenCalledTimes(1);
    rerender(
      <DrawerShell titleId="t" onClose={onClose} busy>
        <h3 id="t">Title</h3>
      </DrawerShell>,
    );
    await user.keyboard("{Escape}");
    expect(onClose).toHaveBeenCalledTimes(1);
  });
});
