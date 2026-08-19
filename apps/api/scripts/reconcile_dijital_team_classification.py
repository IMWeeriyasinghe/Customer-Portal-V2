"""
Standalone maintenance tool: safely re-classify employees currently
attached to a "needs_review" legacy Dijital Team / Internal Bench client
row (UAT Round 3) into the correct one of dijital_team / internal_bench /
external, using authoritative source evidence only. Never guesses.

Why this exists: before this fix, one Client row named "Dijital Team" was
unconditionally flagged is_internal_bench=True, so a genuine internal
Dijital Team employee and a genuine bench/unassigned employee were
indistinguishable. The migration that added Client.classification moved
every such row to classification="needs_review" and retired its
source_key - this script is how a needs_review employee gets safely
moved to their real bucket, employee by employee, with recorded evidence
- it is never a bulk rename of the client row itself.

IMPORTANT - source data availability: Employee/EmployeeClientAssignment
do not persist the raw BambooHR Department or explicit-Client-field value
that originally produced a needs_review assignment - only the already-
resolved client_id is stored. This script therefore CANNOT truthfully
re-derive a classification from the existing database alone. It only
proposes a reclassification when given an authoritative --source-file (a
JSON export of {bamboo_employee_id: {"department": ..., "explicit_client_field": ...}}
- the exact shape app/integrations/bamboo/source.py's build_sync_input()
already consumes per employee, supplied externally, never fetched live).
Without --source-file, this script runs in report-only mode: every
affected employee is listed with "no authoritative source evidence
available in this database - reclassification requires either a supplied
--source-file export or a future authorized live sync" and is left
exactly as-is (needs_review).

Dry-run by default, mirroring cleanup_inactive_employees.py's safety
pattern. --apply only ever creates a new, correctly-classified assignment
and closes the old one (never deletes, never bulk-relabels the client
row). An employee whose evidence is still insufficient/conflicting after
resolution is left as needs_review and flagged for manual review -
never auto-assigned to either bucket.

Usage (from apps/api, using its venv):
    # Report-only (no source file) - lists who is affected, no evidence available:
    .venv/Scripts/python.exe scripts/reconcile_dijital_team_classification.py \
        --database-url sqlite:///./data/dev-live.db

    # Dry-run reconciliation against a supplied authoritative export:
    .venv/Scripts/python.exe scripts/reconcile_dijital_team_classification.py \
        --database-url sqlite:///./data/dev-live.db --source-file export.json

    # Apply, once the dry-run report above has been reviewed and approved:
    .venv/Scripts/python.exe scripts/reconcile_dijital_team_classification.py \
        --database-url sqlite:///./data/dev-live.db --source-file export.json --apply

--source-file JSON shape:
    {
      "<bamboo_employee_id>": {"department": "...", "explicit_client_field": "..."},
      ...
    }
Either field may be blank/omitted; resolve_client_name() applies the same
priority order used by the live sync (app/integrations/bamboo/upsert_rules.py).
"""
import argparse
import json
import sys
import uuid
from datetime import UTC, datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))


def _new_classification_for(name: str, method: str) -> str:
    """
    Maps a resolve_client_name() outcome to one of the three real buckets.
    A blank name (method == "not_resolved") is never reached here - the
    caller only calls this when a name was actually resolved.
    """
    from app.integrations.bamboo.upsert_rules import (
        BENCH_CLIENT_NAME_NORMALIZED,
        DIJITAL_TEAM_CLIENT_NAME_NORMALIZED,
        normalize_key,
    )

    key = normalize_key(name)
    if key == BENCH_CLIENT_NAME_NORMALIZED or method == "bench_department_default":
        return "internal_bench"
    if key == DIJITAL_TEAM_CLIENT_NAME_NORMALIZED:
        return "dijital_team"
    return "external"


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--database-url", required=True, help="e.g. sqlite:///./data/dev-live.db")
    parser.add_argument(
        "--source-file", default=None,
        help="Path to an authoritative JSON export of per-employee Department/explicit-Client evidence. "
        "Without this, the script runs in report-only mode - no reclassification is proposed.",
    )
    parser.add_argument(
        "--apply", action="store_true", help="Actually reclassify. Default is a dry run (report only)."
    )
    parser.add_argument(
        "--actor-email", default=None, help="Email of the Portal Admin to attribute this run to."
    )
    args = parser.parse_args()

    import os

    os.environ["DATABASE_URL"] = args.database_url

    from sqlalchemy import create_engine
    from sqlalchemy.orm import sessionmaker

    from app.integrations.bamboo.upsert_rules import resolve_client_name
    from app.models.audit import AuditEvent
    from app.models.client import Client
    from app.models.employee import Employee, EmployeeClientAssignment
    from app.models.user import User
    from app.repositories.clients import load_known_client_names_normalized, upsert_client

    engine = create_engine(args.database_url)
    SessionLocal = sessionmaker(bind=engine)
    db = SessionLocal()
    try:
        needs_review_client_ids = {
            row[0] for row in db.query(Client.id).filter(Client.classification == "needs_review").all()
        }
        if not needs_review_client_ids:
            print("Nothing to reconcile - no needs_review client rows found.")
            return

        affected = (
            db.query(EmployeeClientAssignment, Employee)
            .join(Employee, Employee.id == EmployeeClientAssignment.employee_id)
            .filter(
                EmployeeClientAssignment.client_id.in_(needs_review_client_ids),
                EmployeeClientAssignment.status == "CURRENT",
            )
            .all()
        )

        if not affected:
            print("Nothing to reconcile - no CURRENT assignments point at a needs_review client.")
            return

        print(f"{len(affected)} employee(s) currently on a needs_review client row:\n")

        source_evidence: dict[str, dict[str, str]] = {}
        if args.source_file:
            source_evidence = json.loads(Path(args.source_file).read_text(encoding="utf-8"))
        else:
            print(
                "No --source-file supplied: no authoritative source evidence available in this "
                "database - reclassification requires either a supplied --source-file export or a "
                "future authorized live sync. Every affected employee below is reported (and left) "
                "as needs_review.\n"
            )

        known_client_names_normalized = load_known_client_names_normalized(db)
        proposals: list[dict] = []

        for assignment, employee in affected:
            evidence = source_evidence.get(employee.bamboo_employee_id)
            if evidence is None:
                proposals.append(
                    {
                        "bamboo_employee_id": employee.bamboo_employee_id,
                        "old_classification": "needs_review",
                        "proposed_classification": "needs_review",
                        "evidence": "none supplied",
                        "action": "left unchanged - no source evidence",
                    }
                )
                continue

            name, method = resolve_client_name(
                explicit_client_field=evidence.get("explicit_client_field", ""),
                department=evidence.get("department", ""),
                known_client_names_normalized=known_client_names_normalized,
            )
            if not name:
                proposals.append(
                    {
                        "bamboo_employee_id": employee.bamboo_employee_id,
                        "old_classification": "needs_review",
                        "proposed_classification": "needs_review",
                        "evidence": f"department={evidence.get('department', '')!r} "
                        f"explicit_client_field={evidence.get('explicit_client_field', '')!r} -> not_resolved",
                        "action": "left unchanged - evidence insufficient",
                    }
                )
                continue

            new_classification = _new_classification_for(name, method)
            proposals.append(
                {
                    "bamboo_employee_id": employee.bamboo_employee_id,
                    "old_classification": "needs_review",
                    "proposed_classification": new_classification,
                    "evidence": f"department={evidence.get('department', '')!r} "
                    f"explicit_client_field={evidence.get('explicit_client_field', '')!r} "
                    f"-> resolved_name={name!r} via {method}",
                    "action": "would reassign" if not args.apply else "reassigning",
                    "_resolved_name": name,
                    "_assignment": assignment,
                }
            )

        for p in proposals:
            print(
                f"  {p['bamboo_employee_id']}: {p['old_classification']} -> {p['proposed_classification']}  "
                f"[{p['evidence']}]  ({p['action']})"
            )

        actionable = [p for p in proposals if p["proposed_classification"] != "needs_review"]
        print(
            f"\n{len(actionable)} of {len(proposals)} employee(s) have sufficient evidence to reclassify; "
            f"{len(proposals) - len(actionable)} remain needs_review (manual/business review)."
        )

        if not args.apply:
            print("\nDRY RUN - no changes made. Re-run with --apply once this report has been reviewed.")
            return

        if not actionable:
            print("Nothing actionable to apply.")
            return

        actor = None
        if args.actor_email:
            actor = db.query(User).filter(User.email_normalized == args.actor_email.strip().lower()).first()
        if actor is None:
            actor = db.query(User).filter(User.is_portal_admin.is_(True)).order_by(User.created_at).first()
        if actor is None:
            print(
                "REFUSED: no Portal Admin user exists in this database to attribute this run to. "
                "No changes made."
            )
            sys.exit(1)

        today = datetime.now(UTC).date()
        correlation_id = str(uuid.uuid4())
        for p in actionable:
            resolved_name = p["_resolved_name"]
            old_assignment: EmployeeClientAssignment = p["_assignment"]
            new_client, _ = upsert_client(
                db, name=resolved_name, source_key=resolved_name.strip().lower().replace(" ", "")
            )
            old_assignment.status = "CLOSED"
            old_assignment.end_date = today
            new_assignment = EmployeeClientAssignment(
                employee_id=old_assignment.employee_id,
                client_id=new_client.id,
                source_key=f"reconcile:{p['bamboo_employee_id']}:{today.isoformat()}",
                status="CURRENT",
                start_date=today,
            )
            db.add(new_assignment)
            db.add(
                AuditEvent(
                    actor_user_id=actor.id,
                    action="client_classification.reconciled",
                    correlation_id=correlation_id,
                    target_type="employee",
                    target_id=p["bamboo_employee_id"],
                    details={
                        "old_classification": "needs_review",
                        "new_classification": p["proposed_classification"],
                        "evidence": p["evidence"],
                    },
                )
            )

        db.commit()
        print(f"\nAPPLIED. Attributed to: {actor.email} (id={actor.id}). Correlation id: {correlation_id}")
    finally:
        db.close()


if __name__ == "__main__":
    main()
