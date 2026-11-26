#!/usr/bin/env python3
"""
Release-version guard + classifier (docs/releases/RELEASING.md).

One canonical source of truth: the repo-root ``VERSION`` file, strict 3-part
SemVer ``MAJOR.MINOR.PATCH`` (never a 4-part ``2.1.1.1`` - the Git SHA + build
id already identify a build).

The **release classification** ("is this release a patch, a minor, or a
major?") is not a free choice at deploy time. It comes from an explicit,
committed source, in priority order:

  1. ``--expect {patch|minor|major|none}`` on the command line (e.g. wired
     from a required release-PR label ``release:minor`` in CI), else
  2. the ``classification`` field of a committed repo-root ``RELEASE_MANIFEST``
     (JSON: ``{"classification": "minor", "notes": "..."}``).

``check_version.py`` then asserts the ``VERSION`` file's actual delta from the
last released tag matches that classification, and can COMPUTE the next
version for you.

Usage:

    python scripts/check_version.py                     # validate VERSION + classify vs the last tag
    python scripts/check_version.py --from-manifest     # also assert the RELEASE_MANIFEST classification
    python scripts/check_version.py --expect minor      # assert the bump size explicitly
    python scripts/check_version.py --compute           # print the next version implied by the classification
    python scripts/check_version.py --check-tag pre     # refuse if a v<VERSION> tag already exists
    python scripts/check_version.py --check-tag post    # require a v<VERSION> tag at HEAD
    python scripts/check_version.py --previous 2.1.1
    python scripts/check_version.py --deploy-target dev --deployed-version 2.2.0 \
        --api-version 2.2.0 --frontend-version 2.2.0    # promotion + build parity

Exit 0 = ok. Exit 1 = a blocking problem. Warnings print to stderr and do not
fail.

MAJOR bumps are blocked unless a committed ``RELEASE_APPROVAL`` file at the
repo root contains the exact line ``APPROVE-MAJOR-<newversion>``.
"""
from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
VERSION_FILE = REPO_ROOT / "VERSION"
APPROVAL_FILE = REPO_ROOT / "RELEASE_APPROVAL"
MANIFEST_FILE = REPO_ROOT / "RELEASE_MANIFEST"

_SEMVER_RE = re.compile(r"^(0|[1-9]\d*)\.(0|[1-9]\d*)\.(0|[1-9]\d*)$")
_CLASSIFICATIONS = ("none", "patch", "minor", "major")


def _fail(msg: str) -> None:
    print(f"check_version: ERROR: {msg}", file=sys.stderr)
    raise SystemExit(1)


def _warn(msg: str) -> None:
    print(f"check_version: warning: {msg}", file=sys.stderr)


def parse_semver(value: str, *, where: str) -> tuple[int, int, int]:
    value = value.strip()
    if value.count(".") >= 3:
        _fail(
            f"{where}: {value!r} is a 4-part version. Use strict 3-part SemVer "
            "MAJOR.MINOR.PATCH - the Git SHA and build id identify individual builds."
        )
    m = _SEMVER_RE.match(value)
    if not m:
        _fail(f"{where}: {value!r} is not a valid 3-part SemVer (MAJOR.MINOR.PATCH).")
    return int(m.group(1)), int(m.group(2)), int(m.group(3))


def read_manifest_classification() -> str | None:
    if not MANIFEST_FILE.exists():
        return None
    try:
        data = json.loads(MANIFEST_FILE.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        _fail(f"RELEASE_MANIFEST is not valid JSON: {exc}")
    cls = str(data.get("classification", "")).strip().lower()
    if cls not in _CLASSIFICATIONS:
        _fail(
            f"RELEASE_MANIFEST.classification must be one of {list(_CLASSIFICATIONS)}, got {cls!r}."
        )
    return cls


def last_released_version() -> str | None:
    """Newest ``vX.Y.Z`` git tag, or None if there are none yet."""
    try:
        out = subprocess.check_output(
            ["git", "tag", "--list", "v[0-9]*.[0-9]*.[0-9]*", "--sort=-v:refname"],
            cwd=REPO_ROOT, text=True,
        )
    except (OSError, subprocess.CalledProcessError):
        return None
    for line in out.splitlines():
        line = line.strip()
        if line.startswith("v") and _SEMVER_RE.match(line[1:]):
            return line[1:]
    return None


def tag_exists(version: str) -> bool:
    try:
        out = subprocess.check_output(["git", "tag", "--list", f"v{version}"], cwd=REPO_ROOT, text=True)
    except (OSError, subprocess.CalledProcessError):
        return False
    return bool(out.strip())


def tag_points_at_head(version: str) -> bool:
    try:
        head = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=REPO_ROOT, text=True).strip()
        tag = subprocess.check_output(["git", "rev-list", "-n", "1", f"v{version}"], cwd=REPO_ROOT, text=True).strip()
    except (OSError, subprocess.CalledProcessError):
        return False
    return bool(head) and head == tag


def source_changed_since(ref: str) -> bool:
    try:
        out = subprocess.check_output(
            ["git", "diff", "--name-only", f"{ref}...HEAD", "--", "apps/api", "apps/web"],
            cwd=REPO_ROOT, text=True,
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


def compute_next(prev: tuple[int, int, int], classification: str) -> str:
    maj, minor, pat = prev
    if classification == "none":
        return f"{maj}.{minor}.{pat}"
    if classification == "patch":
        return f"{maj}.{minor}.{pat + 1}"
    if classification == "minor":
        return f"{maj}.{minor + 1}.0"
    if classification == "major":
        return f"{maj + 1}.0.0"
    _fail(f"unknown classification {classification!r}")
    return "unreachable"


def approved_major(new_version: str) -> bool:
    if not APPROVAL_FILE.exists():
        return False
    token = f"APPROVE-MAJOR-{new_version}"
    return any(line.strip() == token for line in APPROVAL_FILE.read_text(encoding="utf-8").splitlines())


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--expect", choices=list(_CLASSIFICATIONS), default=None,
                    help="assert the bump size (e.g. from a release-PR label)")
    ap.add_argument("--from-manifest", action="store_true",
                    help="assert the RELEASE_MANIFEST.classification (fails if the manifest is absent)")
    ap.add_argument("--compute", action="store_true",
                    help="print the next version implied by the classification + last tag, then exit")
    ap.add_argument("--check-tag", choices=["pre", "post"], default=None,
                    help="pre: refuse if v<VERSION> already tagged; post: require v<VERSION> at HEAD")
    ap.add_argument("--previous", default=None, help="prior version (default: newest git tag)")
    ap.add_argument("--deploy-target", default=None)
    ap.add_argument("--deployed-version", default=None,
                    help="version live on the environment BELOW this one in the promotion chain")
    ap.add_argument("--api-version", default=None, help="version the built API reports (parity check)")
    ap.add_argument("--frontend-version", default=None, help="version the built frontend reports (parity check)")
    args = ap.parse_args(argv)

    if not VERSION_FILE.exists():
        _fail("no VERSION file at the repo root.")
    raw = VERSION_FILE.read_text(encoding="utf-8").strip()
    cur = parse_semver(raw, where="VERSION")
    cur_str = ".".join(map(str, cur))

    prev_str = args.previous or last_released_version()
    prev = parse_semver(prev_str, where="previous version") if prev_str else cur

    manifest_cls = read_manifest_classification()

    if args.compute:
        classification = args.expect or manifest_cls
        if classification is None:
            _fail("--compute needs a classification: pass --expect, or commit a RELEASE_MANIFEST.")
        print(compute_next(prev, classification))
        return 0

    if prev_str is None:
        _warn("no previous release found (no vX.Y.Z tag) - skipping bump classification.")
        bump = "none"
    else:
        bump = classify_bump(prev, cur)
        if bump == "none" and source_changed_since(f"v{prev_str}"):
            _warn(
                f"VERSION is unchanged at {cur_str} but apps/api/apps/web changed since v{prev_str}. "
                "Fine for a re-deploy or an environment promotion of the SAME release; if this carries "
                "NEW user-facing behaviour, bump VERSION."
            )
        elif bump == "major" and not approved_major(cur_str):
            _fail(
                f"MAJOR version bump {prev_str} -> {cur_str} requires explicit owner approval. Add a "
                f"committed RELEASE_APPROVAL file containing the line 'APPROVE-MAJOR-{cur_str}'."
            )

    expected = args.expect
    if expected is None and args.from_manifest:
        if manifest_cls is None:
            _fail("--from-manifest given but no committed RELEASE_MANIFEST at the repo root.")
        expected = manifest_cls
    # If a manifest is present AND there is a prior release to classify against,
    # its classification must not contradict reality - a silent mismatch is a
    # release-process bug. (With no vX.Y.Z tag yet the bump is unknowable, so
    # the manifest is informational only.)
    if expected is None and manifest_cls is not None and prev_str is not None and manifest_cls != bump:
        _fail(
            f"RELEASE_MANIFEST.classification is {manifest_cls!r} but VERSION reflects {bump!r} "
            f"({prev_str} -> {cur_str}). Fix one."
        )
    if expected is not None and expected != bump:
        _fail(f"expected a {expected!r} bump but VERSION reflects {bump!r} ({prev_str or '?'} -> {cur_str}).")

    if args.check_tag == "pre" and tag_exists(cur_str):
        _fail(f"a v{cur_str} tag already exists - either this release is already cut, or bump VERSION.")
    if args.check_tag == "post":
        if not tag_exists(cur_str):
            _fail(f"no v{cur_str} tag. Create the annotated release tag before/at deploy.")
        if not tag_points_at_head(cur_str):
            _warn(f"v{cur_str} exists but does not point at HEAD.")

    for label, val in (("API", args.api_version), ("frontend", args.frontend_version)):
        if val and parse_semver(val, where=f"{label}-version") != cur:
            _fail(f"{label} build reports {val} but VERSION is {cur_str}. Build from the release commit.")

    if args.deploy_target and args.deployed_version:
        promoted = parse_semver(args.deployed_version, where="deployed-version")
        if promoted != cur:
            _fail(
                f"promotion parity: about to deploy VERSION {cur_str} to {args.deploy_target}, but the "
                f"environment below reports {'.'.join(map(str, promoted))}. Promote the SAME string end "
                "to end."
            )

    print(
        f"check_version: OK  VERSION={cur_str}  previous={prev_str or 'none'}  bump={bump}"
        f"  manifest={manifest_cls or 'none'}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
