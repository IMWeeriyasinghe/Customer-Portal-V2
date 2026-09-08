"""
scripts/check_version.py - the release-version classifier/guard.

Covers: valid patch / minor bumps, an unchanged version, a forbidden 4-part
version, a skipped bump, an UNAPPROVED major bump (blocked) vs an approved one,
the RELEASE_MANIFEST classification field, --compute, and the pre/post tag
checks. Each test builds a throwaway git repo so the script's git calls are
deterministic.
"""
import importlib.util
import subprocess
import sys
from pathlib import Path

import pytest

_SCRIPT = Path(__file__).resolve().parents[3] / "scripts" / "check_version.py"


def _load_module(repo_root: Path):
    """Import check_version.py with its REPO_ROOT pointed at a scratch repo."""
    spec = importlib.util.spec_from_file_location(f"cv_{repo_root.name}", _SCRIPT)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    mod.REPO_ROOT = repo_root
    mod.VERSION_FILE = repo_root / "VERSION"
    mod.APPROVAL_FILE = repo_root / "RELEASE_APPROVAL"
    mod.MANIFEST_FILE = repo_root / "RELEASE_MANIFEST"
    return mod


@pytest.fixture()
def repo(tmp_path):
    subprocess.run(["git", "init", "-q"], cwd=tmp_path, check=True)
    subprocess.run(["git", "config", "user.email", "t@example.com"], cwd=tmp_path, check=True)
    subprocess.run(["git", "config", "user.name", "t"], cwd=tmp_path, check=True)
    (tmp_path / "apps" / "api").mkdir(parents=True)
    (tmp_path / "apps" / "web").mkdir(parents=True)

    def write_version(v: str):
        (tmp_path / "VERSION").write_text(v + "\n", encoding="utf-8")

    def commit(msg="c"):
        subprocess.run(["git", "add", "-A"], cwd=tmp_path, check=True)
        subprocess.run(["git", "commit", "-qm", msg], cwd=tmp_path, check=True)

    def tag(v: str):
        subprocess.run(["git", "tag", f"v{v}"], cwd=tmp_path, check=True)

    write_version("2.1.1")
    commit("base")
    tag("2.1.1")
    return type("R", (), {"path": tmp_path, "write_version": staticmethod(write_version),
                          "commit": staticmethod(commit), "tag": staticmethod(tag)})


def _run(mod, *args) -> int:
    try:
        return mod.main(list(args))
    except SystemExit as e:
        return int(e.code)


def test_valid_patch_bump(repo):
    repo.write_version("2.1.2")
    repo.commit()
    mod = _load_module(repo.path)
    assert _run(mod) == 0
    assert _run(mod, "--expect", "patch") == 0
    assert _run(mod, "--expect", "minor") == 1


def test_valid_minor_bump(repo):
    repo.write_version("2.2.0")
    repo.commit()
    mod = _load_module(repo.path)
    assert _run(mod, "--expect", "minor") == 0


def test_unchanged_version_is_none_bump(repo):
    (repo.path / "apps" / "api" / "x.py").write_text("# redeploy\n", encoding="utf-8")
    repo.commit("redeploy")  # source changed, VERSION unchanged
    mod = _load_module(repo.path)
    assert _run(mod, "--expect", "none") == 0
    assert _run(mod, "--expect", "patch") == 1


def test_four_part_version_is_rejected(repo):
    repo.write_version("2.1.1.1")
    repo.commit()
    mod = _load_module(repo.path)
    assert _run(mod) == 1


def test_skipped_bump_is_rejected(repo):
    repo.write_version("2.4.0")
    repo.commit()
    mod = _load_module(repo.path)
    assert _run(mod) == 1


def test_unapproved_major_is_blocked_then_allowed_with_approval(repo):
    repo.write_version("3.0.0")
    repo.commit()
    mod = _load_module(repo.path)
    assert _run(mod) == 1  # no RELEASE_APPROVAL
    (repo.path / "RELEASE_APPROVAL").write_text("APPROVE-MAJOR-3.0.0\n", encoding="utf-8")
    repo.commit("approve")
    assert _run(mod) == 0


def test_release_manifest_classification_must_match_reality(repo):
    repo.write_version("2.2.0")
    (repo.path / "RELEASE_MANIFEST").write_text('{"classification": "patch"}', encoding="utf-8")
    repo.commit()
    mod = _load_module(repo.path)
    assert _run(mod) == 1  # manifest says patch, VERSION reflects minor
    (repo.path / "RELEASE_MANIFEST").write_text('{"classification": "minor"}', encoding="utf-8")
    repo.commit("fix manifest")
    assert _run(mod) == 0
    assert _run(mod, "--from-manifest") == 0


def test_compute_next_from_manifest(repo):
    (repo.path / "RELEASE_MANIFEST").write_text('{"classification": "minor"}', encoding="utf-8")
    repo.commit()
    mod = _load_module(repo.path)
    # captured via capsys in the caller
    import contextlib
    import io
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        assert _run(mod, "--compute", "--from-manifest") == 0
    assert buf.getvalue().strip() == "2.2.0"


def test_pre_tag_check_refuses_an_existing_tag(repo):
    repo.write_version("2.2.0")
    repo.commit()
    repo.tag("2.2.0")
    mod = _load_module(repo.path)
    assert _run(mod, "--check-tag", "pre") == 1


def test_post_tag_check_requires_the_tag(repo):
    repo.write_version("2.2.0")
    repo.commit()
    mod = _load_module(repo.path)
    assert _run(mod, "--check-tag", "post") == 1
    repo.tag("2.2.0")
    assert _run(mod, "--check-tag", "post") == 0


def test_build_parity_check(repo):
    repo.write_version("2.2.0")
    repo.commit()
    mod = _load_module(repo.path)
    assert _run(mod, "--api-version", "2.2.0", "--frontend-version", "2.2.0") == 0
    assert _run(mod, "--api-version", "2.1.9") == 1


def test_script_runs_as_a_subprocess_on_the_real_repo():
    # smoke: the real repo's VERSION is valid 3-part SemVer
    r = subprocess.run([sys.executable, str(_SCRIPT)], capture_output=True, text=True)
    assert r.returncode == 0, r.stderr
