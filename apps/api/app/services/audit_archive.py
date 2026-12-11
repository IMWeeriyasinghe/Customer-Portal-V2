"""
Cold-storage archive adapters for the audit retention job.

The job (app/services/audit_retention.py::run_retention_job) is written
against this small ``ArchiveAdapter`` protocol so it is fully testable and
Dev-runnable WITHOUT provisioning an Azure Storage Account. Two adapters ship:

  * ``LocalFileArchiveAdapter`` - writes newline-delimited JSON to a local
    directory (Settings.audit_archive_local_dir) and computes a sha256
    checksum. This is the "mock/local adapter" used for Dev + tests.
  * ``NullArchiveAdapter`` - used for a dry run: computes what WOULD be
    written (count + checksum) but writes nothing.

A real Azure Blob (cool tier + WORM for the security class) adapter is the
only piece that needs a cloud resource - listed as blocked-on-approval in
docs/operations/AUDIT_RETENTION.md. It would implement the same protocol.
"""
from __future__ import annotations

import hashlib
import json
import os
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Protocol


def _serialise_batch(records: list[dict]) -> bytes:
    """Deterministic NDJSON: one compact JSON object per line, keys sorted."""
    lines = [json.dumps(r, sort_keys=True, separators=(",", ":"), default=str) for r in records]
    return ("\n".join(lines) + ("\n" if lines else "")).encode("utf-8")


def batch_checksum(records: list[dict]) -> str:
    return hashlib.sha256(_serialise_batch(records)).hexdigest()


@dataclass(frozen=True)
class ArchiveResult:
    location: str          # where the batch was written ("" for a dry run)
    count: int
    checksum: str          # sha256 of the deterministic NDJSON serialisation
    written: bool          # False for a dry run


class ArchiveAdapter(Protocol):
    name: str

    def write_batch(self, records: list[dict]) -> ArchiveResult: ...

    def verify(self, result: ArchiveResult, records: list[dict]) -> bool: ...


class NullArchiveAdapter:
    """Dry run: never writes; verify() is a no-op that always returns True for a consistent checksum."""

    name = "null"

    def write_batch(self, records: list[dict]) -> ArchiveResult:
        return ArchiveResult(location="", count=len(records), checksum=batch_checksum(records), written=False)

    def verify(self, result: ArchiveResult, records: list[dict]) -> bool:
        return result.checksum == batch_checksum(records)


class LocalFileArchiveAdapter:
    """Writes NDJSON batches to ``base_dir/audit-archive/<utc-date>/<run-id>.ndjson``."""

    name = "local_file"

    def __init__(self, base_dir: str) -> None:
        self._base = Path(base_dir)

    def write_batch(self, records: list[dict]) -> ArchiveResult:
        run_dir = self._base / "audit-archive" / datetime.now(UTC).strftime("%Y-%m-%d")
        run_dir.mkdir(parents=True, exist_ok=True)
        path = run_dir / f"{uuid.uuid4().hex}.ndjson"
        payload = _serialise_batch(records)
        path.write_bytes(payload)
        # fsync-ish: re-read on verify() below rather than trusting the OS cache
        return ArchiveResult(
            location=str(path),
            count=len(records),
            checksum=hashlib.sha256(payload).hexdigest(),
            written=True,
        )

    def verify(self, result: ArchiveResult, records: list[dict]) -> bool:
        if not result.location or not os.path.exists(result.location):
            return False
        on_disk = Path(result.location).read_bytes()
        return (
            hashlib.sha256(on_disk).hexdigest() == result.checksum == batch_checksum(records)
            and on_disk.count(b"\n") == len(records)
        )


def get_archive_adapter(base_dir: str) -> LocalFileArchiveAdapter:
    """Local-file adapter for a configured directory. Raises when unset (cloud adapter is blocked-on-approval)."""
    if not base_dir:
        raise RuntimeError(
            "No archive destination configured. Set AUDIT_ARCHIVE_LOCAL_DIR for the local-file adapter, "
            "or provision an Azure Blob container "
            "(blocked pending approval - see docs/operations/AUDIT_RETENTION.md)."
        )
    return LocalFileArchiveAdapter(base_dir)
