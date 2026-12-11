#!/usr/bin/env python3
"""
Builds docs/help/COVERAGE_MATRIX.csv and SCREENSHOT_INVENTORY.csv.

Inputs: docs/help/controls.json (every labelled control, from
`node apps/web/scripts/help-controls.mjs`) and the Help catalogue. A
meaningful control is "Documented" only when its guide names it.

    cd apps/web && node scripts/help-controls.mjs > ../../docs/help/controls.json
    apps/api/.venv/bin/python scripts/help_coverage.py          # rewrite the CSVs
    apps/api/.venv/bin/python scripts/help_coverage.py --check  # fail on a gap or an out-of-date file

Importing the catalogue also builds the app's settings, so it calls
help_safe.isolate() first.
"""
from __future__ import annotations

import csv
import io
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "apps/api"))

sys.path.insert(0, str(Path(__file__).resolve().parent))
from help_safe import isolate  # noqa: E402

isolate()  # fails closed: no .env file, no network and no live settings

from app.help_centre.catalogue import ARTICLES  # noqa: E402
from app.help_centre.features import FEATURES_BY_ID  # noqa: E402
from app.help_centre.figures import FIGURES  # noqa: E402
from app.help_centre.search import normalise  # noqa: E402
from app.services.content_applicability import Applicability  # noqa: E402

DOCS = ROOT / "docs/help"
BY_ID = {a.id: a for a in ARTICLES}

# file -> (feature id, main guide). "" = used on every page.
FILES: dict[str, tuple[str, str]] = {
    "AdminView": ("management-overview", "management-overview"),
    "CalendarView": ("calendar", "calendar"),
    "DashboardView": ("dashboard", "dashboard"),
    "LeaveView": ("leave", "leave"),
    "LeaveApprovalsPanel": ("leave-approvals", "leave-approvals"),
    "LeaveApprovalIndicators": ("leave-approvals", "leave-approvals"),
    "LeaveNotificationsBell": ("leave-approvals", "leave-approvals"),
    "LeaveRequestDrawer": ("leave-approvals", "leave-approvals"),
    "SignInButton": ("", "sign-in"),
    "AuthErrorState": ("", "sign-in-problems"),
    "AuthGate": ("", "sign-in-problems"),
    "not-found": ("", "feature-missing"),
    "StaffTable": ("assigned-team", "assigned-team"),
    "AccessLookupSection": ("access-lookup", "access-lookup"),
    "AnnouncementsSection": ("dashboard-content", "dashboard-content"),
    "AuditHistorySection": ("audit-log", "audit-log"),
    "ClientDocumentsSection": ("client-documents", "client-documents-manage"),
    "DataExplorerSection": ("data-explorer", "data-explorer"),
    "DeliveryControlsPanel": ("delivery-controls", "delivery-controls"),
    "DeliveryTestPanel": ("delivery-test", "delivery-test"),
    "DerivedAccessSection": ("derived-access", "derived-access"),
    "DirectoryCombobox": ("merchandise-settings", "merchandise-settings"),
    "DirectorySearchInput": ("merchandise-settings", "merchandise-settings"),
    "EffectiveAccessPanel": ("effective-access", "effective-access"),
    "ImpersonationSection": ("impersonation", "impersonation"),
    "InvitationsSection": ("invitation-history", "invitation-send"),
    "ManagementLoader": ("management-overview", "management-overview"),
    "MerchandiseCatalogueSection": ("merchandise-catalogue", "merchandise-catalogue-manage"),
    "MerchandiseRequestsSection": ("merchandise-admin", "merchandise-admin-requests"),
    "OverviewSection": ("management-overview", "management-overview"),
    "PreassignmentsSection": ("preassignments", "preassignments"),
    "RelationshipsSection": ("relationships", "relationships-manage"),
    "RetentionPanel": ("audit-retention", "audit-retention"),
    "SyncHistoryPanel": ("data-sync", "data-synchronization"),
    "SyncSection": ("data-sync", "data-synchronization"),
    "SyncStatusOverview": ("data-sync", "data-synchronization"),
    "TeamAssignmentsSection": ("team-assignments", "team-assignments"),
    "UsersSection": ("users", "users"),
    "adminShared": ("users", "users"),
    "AssistantLauncher": ("help-centre", "portal-assistant"),
    "AssistantPanel": ("help-centre", "portal-assistant"),
    "HelpArticleBody": ("help-centre", "product-tours-help"),
    "HelpCentre": ("help-centre", "product-tours-help"),
    "HelpDrawer": ("help-centre", "product-tours-help"),
    "HelpFigureView": ("help-centre", "product-tours-help"),
    "HelpLink": ("help-centre", "product-tours-help"),
    "TourButtons": ("help-centre", "product-tours-help"),
    "BrochuresView": ("brochures", "brochures"),
    "MerchandiseRequestView": ("merchandise", "merchandise-request"),
    "ServicesHub": ("client-services", "client-services"),
    "merchandiseProducts": ("merchandise", "merchandise-request"),
    "servicesShared": ("client-services", "client-services"),
    "MobileDrawer": ("", "navigate-portal"),
    "Sidebar": ("", "navigate-portal"),
    "TopHeader": ("", "navigate-portal"),
    "UserMenu": ("", "navigate-portal"),
    "ViewAsBanner": ("impersonation", "impersonation"),
    "ProductToursMenu": ("help-centre", "product-tours-help"),
    "TourOverlay": ("help-centre", "product-tours-help"),
    "WhatsNewDiscovery": ("whats-new", "product-tours-help"),
    "WhatsNewView": ("whats-new", "product-tours-help"),
}

# (file, start of the label) -> (feature, guide) where a file serves several.
OVERRIDES: dict[tuple[str, str], tuple[str, str]] = {
    ("InvitationsSection", "Add"): ("eligible-recipients", "eligible-recipients"),
    ("InvitationsSection", "Checking Entra"): ("eligible-recipients", "entra-match"),
    ("InvitationsSection", "Open Delivery"): ("eligible-recipients", "eligible-recipients"),
    ("InvitationsSection", "Entra B2B"): ("invitation-history", "invitation-send"),
    ("MerchandiseRequestsSection", "Saving… / Save owner"): ("merchandise-settings", "merchandise-settings"),
    ("MerchandiseRequestsSection", "Saving… / Save recipients"): ("merchandise-settings", "merchandise-settings"),
    ("MerchandiseRequestsSection", "Clear owner"): ("merchandise-settings", "merchandise-settings"),
    ("MerchandiseRequestsSection", "e.g."): ("merchandise-settings", "merchandise-settings"),
    ("MerchandiseRequestsSection", "Add"): ("merchandise-settings", "merchandise-settings"),
    ("MerchandiseRequestsSection", "Remove"): ("merchandise-settings", "merchandise-settings"),
    ("MerchandiseRequestView", "View details"): ("my-requests", "merchandise-track"),
    ("MerchandiseRequestView", "View in My"): ("my-requests", "merchandise-track"),
    ("MerchandiseRequestView", "Branding artwork"): ("merchandise", "merchandise-artwork"),
    ("MerchandiseRequestView", "Use Other"): ("merchandise", "merchandise-gifts"),
    ("MerchandiseRequestView", "Custom item name"): ("merchandise", "merchandise-gifts"),
    ("UsersSection", "Suppress"): ("users", "derived-access-suppression"),
    ("UsersSection", "Lift suppression"): ("users", "derived-access-suppression"),
    ("TeamAssignmentsSection", "Hide"): ("team-assignments", "team-exclusions"),
    ("TeamAssignmentsSection", "Restore"): ("team-assignments", "team-exclusions"),
    ("TeamAssignmentsSection", "Add to pending"): ("access-lookup", "pending-manager-team"),
    ("TeamAssignmentsSection", "Prospective"): ("access-lookup", "pending-manager-team"),
    ("AccessLookupSection", "Manage team"): ("access-lookup", "pending-manager-team"),
    ("PreassignmentsSection", "Edit team"): ("preassignments", "pending-manager-team"),
    ("adminShared", "Edit"): ("dashboard-content", "dashboard-content"),
    ("adminShared", "Delete"): ("dashboard-content", "dashboard-content"),
    ("adminShared", "Deactivate"): ("dashboard-content", "dashboard-content"),
    ("adminShared", "Search title"): ("dashboard-content", "dashboard-content"),
    ("adminShared", "Area"): ("dashboard-content", "dashboard-content"),
    ("adminShared", "Status"): ("dashboard-content", "dashboard-content"),
    ("LeaveView", "99+"): ("leave-approvals", "leave-approvals"),
}

# Screen-reader or placeholder wording -> the words people see on the page.
VISIBLE = {
    "99+ , pending": "Leave Approvals",
    "99+ pending , pending 99+ new , new": "Leave Approvals",
    "99+": "Leave approval notifications",
    "Team Member Leave Approval leave request is / requests are waiting for your approval. Revi":
        "Team Member Leave Approval",
    "Submitting… / Yes, …": "Yes, approve",
    "\u2013": "Pending",
    "Client All clients": "Client",
    "Leave type All types": "Leave type",
    "Note to BambooHR (optional) /": "Note to BambooHR",
    "View-As: target person": "Target person",
    "Upload for client": "Client",
    "Data Explorer table": "Table",
    "Team assignment: employee": "Employee",
    "Prospective team: employee": "Employee",
    "Team assignment: team-scoped manager relationship": "Team-scoped manager relationship",
    "Grant relationship: user": "User",
    "Grant relationship: client": "Client",
    "Preassignment: client / Preassignment: client (optional)": "Client",
    "e.g. cs@dijitalteam.com": "Enter manually",
    "Announcement title — emoji welcome 🎉": "Announcement title",
    "Dijital Team Customer Portal - go to Dashboard": "Portal logo",
    "Not yet available · … FUTURE_STARTER": "Future starter",
    "Move … earlier": "Move earlier",
    "SKU for …": "SKU",
    "Replace file for …": "Replace file",
    "▶": "Play",
    "Open · … clients →": "Open",
    "Available to request (untick to show the product as currently unavailable)": "Available to request",
    "Dry run (no writes) Preview changes safely before choosing a live synchronization.": "Dry run (no writes)",
    "Individual capability grants Effective access (per-user permissions) Preview inherited and":
        "Individual capability grants",
}

EXCLUDED = {
    "DevIdentitySelector": "Local development only. It cannot be turned on in UAT or Production.",
    "DevModeBanner": "Local development only. It cannot be turned on in UAT or Production.",
    "Combobox": "Shared building block. Each place that uses it has its own row.",
    "EmptyState": "Shared building block. Each place that uses it has its own row.",
    "Pagination": "Shared building block. Page controls are covered with each list.",
    "RichTextEditor": "Shared building block. Covered with the Dashboard Content editor.",
}
EXCLUDED_LABELS = {("AuthErrorState", "Choose a dev identity again"): EXCLUDED["DevModeBanner"]}

# Search, filter, sort, paging, opening and closing: documented once per list.
ROUTINE = re.compile(
    r"^(search\b|filter\b|sort\b|find a user|clear\b|close\b|cancel|keep\b|retry|try again|dismiss|refresh$|↻|back$|"
    r"next\b|previous\b|←|page size|.*rows per page|load(ing)?\b.*(more)|only users with|direct grant only|active only|"
    r"expand|collapse|open navigation|status\b|type any|source any|role any|access basis|signed in any|invitation any|"
    r"entra match any|mode$|source$|area$|show photograph|go to |reset filters|(show|hide) |technical details|"
    r"audit history date|today$|▲|✕|→$|↗|…|\(icon|\( \)|undefined|continue current|copy$|retry refresh|"
    r"team member$|client$|total balance|amount|start date$|end date$|span|name$|email$|dob$|active$|cohort|"
    r"sent at|employee$|manager$|user$|intended role$|item\(s\) need|need attention|clear filters|"
    r"hide preview|1 article|user guide$|next:|on this page|guide home|go to the guide|revoked direct grants)",
    re.I,
)
_SORTERS = {"SortableTh", "TeamSortTh", "ReqSortTh"}
_FORM_FIELDS = ("Start date", "End date", "Role", "Type", "Client", "Intended role", "Manager scope")
_COLUMNS = (
    "module", "route", "page", "tab", "sub_tab", "feature_id", "control", "control_type", "role", "permission",
    "environment", "existing_status", "required_action", "article_id", "screenshot_requirement",
    "annotation_requirement", "assistant_discoverability", "keywords_intents", "navigation_destination",
    "validation_method", "final_status", "source_file",
)


def guide_text(article_id: str) -> str:
    a = BY_ID[article_id]
    parts = [a.title, a.summary, a.answer]
    for b in a.blocks:
        parts += [b.heading, *b.paragraphs, *b.steps, *b.stages]
        parts += [f"{e.term} {e.detail}" for e in b.entries]
        for c in b.controls:
            parts += [str(v) for v in vars(c).values()]
    return normalise(" ".join(parts))


def names(label: str) -> list[str]:
    """A control's readable names. "Saving… / Save owner" becomes ["Save owner"]."""
    out = []
    for part in label.split(" / "):
        if "…" in part and part.rstrip().endswith("…") and " / " in label:
            continue  # what the button says while it is working
        part = re.sub(r"\((optional|mandatory|required|max[^)]*)\)", "", part.replace("…", " "), flags=re.I)
        if word := normalise(part):
            out.append(word)
    return out


def audience(rule: Applicability) -> tuple[str, str, str]:
    permissions = " + ".join(rule.all_permissions)
    if rule.any_permissions:
        permissions = " + ".join(filter(None, (permissions, "any of: " + ", ".join(rule.any_permissions))))
    if rule.client_services:
        permissions = "eligible for: " + ", ".join(rule.client_services)
    if rule.any_of:
        permissions = " + ".join(filter(None, (permissions, "one of several extra rules")))
    role = ", ".join(rule.roles) or ("Management access" if rule.any_permissions or rule.all_permissions else
                                     "Eligible customers" if rule.client_services else "Any signed-in user")
    return role, permissions or "none beyond sign-in", ", ".join(rule.environments) or "all"


def build() -> tuple[list[dict], list[str]]:
    rows, problems = [], []
    for c in json.loads((DOCS / "controls.json").read_text(encoding="utf-8")):
        stem, label, kind = Path(c["file"]).stem, c["label"], c["kind"]
        base = {"control": label, "control_type": kind, "source_file": f"apps/web/{c['file']}"}
        reason = EXCLUDED.get(stem) or EXCLUDED_LABELS.get((stem, label))
        if reason:
            rows.append({k: "" for k in _COLUMNS} | base | {
                "module": "Not documented", "required_action": reason, "final_status": "Excluded",
            })
            continue
        if stem not in FILES:
            problems.append(f"{c['file']}: add this file to FILES or EXCLUDED in scripts/help_coverage.py")
            continue
        feature_id, article_id = FILES[stem]
        for (file, prefix), target in OVERRIDES.items():
            if file == stem and label.startswith(prefix):
                feature_id, article_id = target
                break
        field = label in _FORM_FIELDS and kind not in _SORTERS and stem not in ("SyncHistoryPanel",)
        routine = (kind in _SORTERS
            or (bool(ROUTINE.search(label)) and not (field and stem == "AnnouncementsSection"))
        )
        article, feature = BY_ID[article_id], FEATURES_BY_ID.get(feature_id)
        text = guide_text(article_id)
        documented = routine or any(n in text for n in names(VISIBLE.get(label, label)))
        if not documented:
            problems.append(f"{stem}: '{label}' is not named in the guide '{article_id}'")
        role, permission, environment = audience(feature.applies if feature else article.applies)
        href = feature.href if feature else ""
        query = dict(p.split("=") for p in href.partition("?")[2].split("&") if "=" in p)
        figure = next((b.figure_id for b in article.blocks if b.figure_id), "")
        callouts = [x.label for x in FIGURES[figure].callouts] if figure else []
        rows.append(base | {
            "module": feature.module if feature else "Every page",
            "route": href.partition("?")[0] or "all",
            "page": feature.name if feature else "Portal header, menu or sign-in",
            "tab": query.get("tab", ""),
            "sub_tab": next((v for k, v in query.items() if k != "tab"), ""),
            "feature_id": feature_id, "role": role, "permission": permission, "environment": environment,
            "existing_status": "Grouped (routine)" if routine else "Meaningful",
            "required_action": "Document as part of its list" if routine else "Name it in the guide",
            "article_id": article_id,
            "screenshot_requirement": f"figure: {figure}" if figure else "not needed: text is enough",
            "annotation_requirement": "see image: " + "; ".join(callouts) if callouts else "none",
            "assistant_discoverability": f"yes: {article.questions[0]}",
            "keywords_intents": "; ".join((*article.keywords[:4], *article.intents)),
            "navigation_destination": href or "none",
            "validation_method": "scripts/help_coverage.py --check; test_help_catalogue.py; test_help_access.py",
            "final_status": "Grouped" if routine else "Documented" if documented else "MISSING",
        })
    used = {Path(c["source_file"]).stem for c in rows}
    for stem in (set(FILES) | set(EXCLUDED)) - used:
        problems.append(f"{stem}: listed in scripts/help_coverage.py but has no controls")
    return rows, problems


def figures() -> list[dict]:
    used = {b.figure_id: a.id for a in ARTICLES for b in a.blocks if b.figure_id}
    return [{
        "figure_id": f.id, "article_id": used.get(f.id, "UNUSED"), "captured_as": f.role,
        "width": f.width, "height": f.height, "kilobytes": round(f.path.stat().st_size / 1024),
        "annotations": "; ".join(f"{c.number}. {c.label}" for c in f.callouts) or "none",
        "caption": f.caption, "alt_text": f.alt, "sha256": f.sha256,
        "data": "synthetic", "access": "protected: same audience as the guide section",
    } for f in FIGURES.values()]


def to_csv(rows: list[dict], columns) -> str:
    out = io.StringIO()
    writer = csv.DictWriter(out, fieldnames=list(columns), lineterminator="\n")
    writer.writeheader()
    writer.writerows(rows)
    return out.getvalue()


def main() -> int:
    rows, problems = build()
    shots = figures()
    outputs = {"COVERAGE_MATRIX.csv": to_csv(rows, _COLUMNS), "SCREENSHOT_INVENTORY.csv": to_csv(shots, shots[0])}
    for name, content in outputs.items():
        path = DOCS / name
        if "--check" not in sys.argv:
            path.write_text(content, encoding="utf-8")
        elif not path.exists() or path.read_text(encoding="utf-8") != content:
            problems.append(f"docs/help/{name} is out of date: run scripts/help_coverage.py")
    counts: dict[str, int] = {}
    for row in rows:
        counts[row["final_status"]] = counts.get(row["final_status"], 0) + 1
    print(f"{len(rows)} controls: {counts}; {len(shots)} screenshots")
    print("\n".join(problems))
    return 1 if problems else 0


if __name__ == "__main__":
    raise SystemExit(main())
