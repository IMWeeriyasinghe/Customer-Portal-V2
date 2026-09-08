#!/usr/bin/env python3
"""
Release-version guard (docs/RELEASING.md).

One canonical source of truth: the repo-root ``VERSION`` file, strict 3-part
SemVer ``MAJOR.MINOR.PATCH`` (never a 4-part ``2.1.1.1`` - the Git SHA + build
id already identify a build). Run from the repo root, in the release PR's CI
check and again as a pre-deploy step:

    python scripts/check_version.py                       # validate + compare to the last release
    python scripts/check_version.py --expect minor        # also assert the bump size
    python scripts/check_version.py --previous 2.1.1      # compare against an explicit prior version
    python scripts/check_version.py --deploy-target dev --deployed-version 2.2.0
                                                          # promotion-parity: refuse env drift

Exit 0 = ok. Exit 1 = a blocking problem (invalid version, skipped bump,
un-approved MAJOR bump, or an environment about to receive a different version
than the one it should be promoting). Warnings print to stderr and do not fail.

MAJOR bumps are blocked unless a committed ``RELEASE_APPROVAL`` file at the repo
root contains the exact line ``APPROVE-MAJOR-<newversion>`` - the owner's
explicit sign-off. Never bypass this.
"""
from __future__ import annotations

import argparse
import re
import subprocess
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
VERSION_FILE = REPO_ROOT / "VERSION"
APPROVAL_FILE = REPO_ROOT / "RELEASE_APPROVAL"

_SEMVER_RE = re.compile(r"^(0|[1-9]\d*)\.(0|[1-9]\d*)\.(0|[1-9]\d*)$")


def _fail(msg: str) -> None:
    print(f"check_version: ERROR: {msg}", file=sys.stderr)
    raise SystemExit(1)


def _warn(msg: str) -> None:
    print(f"check_version: warning: {msg}", file=sys.stderr)


def parse_semver(value: str, *, where: str) -> tuple[int, int, int]:
    value = value.strip()
    if value.count(".") == 3:
        _fail(
            f"{where}: {value!r} is a 4-part version. Use strict 3-part SemVer "
            "MAJOR.MINOR.PATCH - the Git SHA and build id identify individual builds."
        )
    m = _SEMVER_RE.match(value)
    if not m:
        _fail(f"{where}: {value!r} is not a valid 3-part SemVer (MAJOR.MINOR.PATCH).")
    return int(m.group(1)), int(m.group(2)), int(m.group(3))


def last_released_version() -> str | None:
    """Newest ``vX.Y.Z`` git tag, or None if there are none yet."""
    try:
        out = subprocess.check_output(
            ["git", "tag", "--list", "v[0-9]*.[0-9]*.[0-9]*", "--sort=-v:refname"],
            cwd=REPO_ROOT,
            text=True,
        )
    except (OSError, subprocess.CalledProcessError):
        return None
    for line in out.splitlines():
        line = line.strip()
        if line.startswith("v") and _SEMVER_RE.match(line[1:]):
            return line[1:]
    return None


def source_changed_since(ref: str) -> bool:
    """True if apps/api or apps/web source changed since ``ref`` (best-effort)."""
    try:
        out = subprocess.check_output(
            ["git", "diff", "--name-only", f"{ref}...HEAD", "--", "apps/api", "apps/web"],
            cwd=REPO_ROOT,
            text=True,
        )
    except (OSError, subprocess.CalledProcessError):
        return False
    return any(line.strip() for line in out.splitlines())


def classify_bump(prev: tuple[int, int, int], cur: tuple[int, int, int]) -> str:
    if cur == prev:
        return "none"
    if cur < prev:
        _fail(f"VERSION {'.'.join(map(str, cur))} is LOWER than the last release "
              f"{'.'.join(map(str, prev))}. A release never decrements the version.")
    pmaj, pmin, ppat = prev
    cmaj, cmin, cpat = cur
    if cmaj == pmaj + 1 and (cmin, cpat) == (0, 0):
        return "major"
    if cmaj == pmaj and cmin == pmin + 1 and cpat == 0:
        return "minor"
    if cmaj == pmaj and cmin == pmin and cpat == ppat + 1:
        return "patch"
    _fail(
        f"VERSION jump {'.'.join(map(str, prev))} -> {'.'.join(map(str, cur))} skips a step. "
        "Bump exactly one of: PATCH (x.y.Z+1), MINOR (x.Y+1.0), MAJOR (X+1.0.0)."
    )
    return "unreachable"


def approved_major(new_version: str) -> bool:
    if not APPROVAL_FILE.exists():
        return False
    token = f"APPROVE-MAJOR-{new_version}"
    return any(line.strip() == token for line in APPROVAL_FILE.read_text(encoding="utf-8").splitlines())


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--expect", choices=["patch", "minor", "major", "none"], default=None,
                    help="assert the bump size (e.g. from the release PR label)")
    ap.add_argument("--previous", default=None, help="prior version to compare against (default: newest git tag)")
    ap.add_argument("--deploy-target", default=None, help="environment about to be deployed (dev/uat/prod)")
    ap.add_argument("--deployed-version", default=None,
                    help="version currently live on the environment BELOW this one in the promotion chain")
    args = ap.parse_args()

    if not VERSION_FILE.exists():
        _fail("no VERSION file at the repo root.")
    raw = VERSION_FILE.read_text(encoding="utf-8").strip()
    cur = parse_semver(raw, where="VERSION")
    cur_str = ".".join(map(str, cur))

    prev_str = args.previous or last_released_version()
    if prev_str is None:
        _warn("no previous release found (no vX.Y.Z tag) - skipping bump classification.")
        bump = "none"
    else:
        prev = parse_semver(prev_str, where="previous version")
        bump = classify_bump(prev, cur)
        if bump == "none":
            if prev_str and source_changed_since(f"v{prev_str}"):
                _warn(
                    f"VERSION is unchanged at {cur_str} but apps/api/apps/web changed since "
                    f"v{prev_str}. Fine for a re-deploy or an environment promotion of the SAME "
                    "release; if this carries NEW user-facing behaviour, bump VERSION."
                )
        elif bump == "major" and not approved_major(cur_str):
            _fail(
                f"MAJOR version bump {prev_str} -> {cur_str} requires explicit owner approval. "
                f"Add a committed RELEASE_APPROVAL file at the repo root containing the line "
                f"'APPROVE-MAJOR-{cur_str}'. Never bypass this."
            )

    if args.expect and args.expect != bump:
        _fail(f"expected a {args.expect!r} bump (from the release label) but VERSION reflects {bump!r} "
              f"({prev_str or '?'} -> {cur_str}).")

    if args.deploy_target and args.deployed_version:
        promoted = parse_semver(args.deployed_version, where="deployed-version")
        if promoted != cur:
            _fail(
                f"promotion parity: about to deploy VERSION {cur_str} to {args.deploy_target}, but the "
                f"environment below reports {'.'.join(map(str, promoted))}. Promote the SAME release "
                "string end to end - do not re-generate or drift the version per environment."
            )

    print(f"check_version: OK  VERSION={cur_str}  previous={prev_str or 'none'}  bump={bump}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
