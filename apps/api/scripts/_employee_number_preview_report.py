"""
One-off, genuinely read-only preview report (final identifier decision,
Section 17). Calls build_sync_input() ONLY - never run_full_sync - so
zero SQL writes happen anywhere, against data/dev-live.db directly (a
read-only Session query for known client names is the only DB access
build_sync_input performs). Never modifies dev.db or dev-live.db.

Usage: python scripts/_employee_number_preview_report.py
"""
import sys
from pathlib import Path

_API_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(_API_ROOT))

import os  # noqa: E402

os.environ["DATABASE_URL"] = f"sqlite:///{(_API_ROOT / 'data' / 'dev-live.db').as_posix()}"

from app.core.config import get_settings  # noqa: E402

get_settings.cache_clear()
settings = get_settings()

from sqlalchemy import create_engine  # noqa: E402
from sqlalchemy.orm import sessionmaker  # noqa: E402

from app.integrations.bamboo.client import BambooHRClient  # noqa: E402
from app.integrations.bamboo.source import build_sync_input  # noqa: E402

engine = create_engine(f"sqlite:///{(_API_ROOT / 'data' / 'dev-live.db').as_posix()}")
Session = sessionmaker(bind=engine)
db = Session()

client = BambooHRClient(company_domain=settings.bamboo_company_domain, api_key=settings.bamboo_api_key)
try:
    sync_input, report = build_sync_input(client, db)
finally:
    client.close()
    db.close()
    engine.dispose()

employees = sync_input.employee_rows  # Active-only, per the active-employees-only correction
active_ids = {r["bamboo_employee_id"] for r in employees}

with_number = [r for r in employees if r["employee_number"]]
missing_number = [r for r in employees if not r["employee_number"]]

number_to_bamboo_ids: dict[str, set[str]] = {}
for r in employees:
    if r["employee_number"]:
        number_to_bamboo_ids.setdefault(r["employee_number"], set()).add(r["bamboo_employee_id"])
duplicated_numbers = {n: ids for n, ids in number_to_bamboo_ids.items() if len(ids) > 1}

leading_zero = [r for r in with_number if r["employee_number"].startswith("0")]
malformed = [r for r in with_number if not r["employee_number"].strip().isdigit()]

with_manager_number = [r for r in employees if r["manager_bamboo_id"] and r["manager_employee_number"]]
manager_present_no_number = [r for r in employees if r["manager_bamboo_id"] and not r["manager_employee_number"]]

leave_balance_resolved = len(sync_input.leave_balance_rows)
leave_balance_unresolved = report.unresolved_leave_balance_employee_numbers

leave_request_resolved = len(sync_input.leave_request_rows)
leave_request_bamboo_ids = {r["employee_bamboo_id"] for r in sync_input.leave_request_rows}
leave_request_unresolved_bamboo_ids = leave_request_bamboo_ids - active_ids

print("=" * 70)
print("READ-ONLY EMPLOYEE NUMBER / MANAGER PREVIEW - data/dev-live.db")
print("(build_sync_input only - zero SQL writes performed)")
print("=" * 70)
print(f"Total active employees (this run): {len(employees)}")
print(f"  - with Employee Number:          {len(with_number)}")
print(f"  - missing Employee Number:       {len(missing_number)}")
print(f"Duplicate Employee Numbers (same number, different Bamboo ids): {len(duplicated_numbers)}")
for number, ids in list(duplicated_numbers.items())[:10]:
    print(f"    {number!r} -> bamboo ids {sorted(ids)}")
print(f"Employee Number mapped to multiple BambooHR IDs: {len(duplicated_numbers)} (same set as above)")
bamboo_to_numbers: dict[str, set[str]] = {}
for r in employees:
    if r["employee_number"]:
        bamboo_to_numbers.setdefault(r["bamboo_employee_id"], set()).add(r["employee_number"])
bamboo_with_multiple_numbers = {b: n for b, n in bamboo_to_numbers.items() if len(n) > 1}
print(f"BambooHR ID mapped to multiple Employee Numbers: {len(bamboo_with_multiple_numbers)}")
print(f"Leading-zero Employee Numbers: {len(leading_zero)}")
print(f"Malformed (non-numeric) Employee Numbers: {len(malformed)}")
for r in malformed[:5]:
    print(f"    bamboo id {r['bamboo_employee_id']!r} -> {r['employee_number']!r}")
print(f"Supervisors with a resolved Employee Number: {len(with_manager_number)}")
print(f"Supervisors present but missing an Employee Number: {len(manager_present_no_number)}")
print(f"Leave balance rows resolved by Employee Number: {leave_balance_resolved}")
print(f"Leave balance rows unresolved (missing/duplicate Employee Number): {leave_balance_unresolved}")
print(f"Time-off requests resolved by BambooHR ID: {leave_request_resolved}")
print(
    "Time-off requests referencing a BambooHR ID outside this run's active set: "
    f"{len(leave_request_unresolved_bamboo_ids)}"
)

print()
print("--- Madushanka Weeriyasinghe (confirmed real-world example) ---")
madu = next((r for r in employees if r["bamboo_employee_id"] == "366"), None)
if madu:
    print(f"  bamboo_employee_id: {madu['bamboo_employee_id']!r}")
    print(f"  employee_number:    {madu['employee_number']!r}")
    print(f"  manager_bamboo_id:  {madu['manager_bamboo_id']!r}")
    print(f"  manager_employee_number: {madu['manager_employee_number']!r}")
    print(f"  manager_name: {madu['manager_name']!r}")
else:
    print("  bamboo id 366 not found in this run's active population.")

print()
print("--- 5 additional safely summarized samples (bamboo id / employee_number / has manager number) ---")
for r in employees[:5]:
    print(
        f"  {r['bamboo_employee_id']!r}: employee_number={r['employee_number']!r}, "
        f"manager_employee_number={r['manager_employee_number']!r}"
    )
