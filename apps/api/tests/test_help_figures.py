"""Every screenshot is described, unmodified, within budget, used, and matched to written steps."""
import hashlib
import struct

from app.help_centre.catalogue import ARTICLES
from app.help_centre.figures import ASSETS_DIR, FIGURES

MAX_BYTES = 600 * 1024
_USED = {b.figure_id for a in ARTICLES for b in a.blocks if b.figure_id}


def test_files_manifest_and_articles_agree_exactly():
    files = {p.stem for p in ASSETS_DIR.glob("*.png")}
    assert files == set(FIGURES), "image files and manifest entries differ"
    assert set(FIGURES) == _USED, "every image must be used, and every used image must exist"
    assert {p.name for p in ASSETS_DIR.iterdir() if p.suffix != ".png"} == {"manifest.json"}


def test_each_image_matches_its_manifest_entry():
    for figure in FIGURES.values():
        data = figure.path.read_bytes()
        assert data[:8] == b"\x89PNG\r\n\x1a\n", figure.id
        assert struct.unpack(">II", data[16:24]) == (figure.width, figure.height), figure.id
        assert hashlib.sha256(data).hexdigest() == figure.sha256, f"{figure.id}: edited after capture"
        assert len(data) <= MAX_BYTES, f"{figure.id}: {len(data) // 1024} KB"


def test_each_image_is_described():
    for figure in FIGURES.values():
        assert len(figure.alt) >= 20, figure.id
        assert figure.caption and figure.role, figure.id


def test_callouts_are_numbered_in_order_and_inside_the_image():
    for figure in FIGURES.values():
        assert [c.number for c in figure.callouts] == list(range(1, len(figure.callouts) + 1)), figure.id
        for c in figure.callouts:
            assert c.label, figure.id
            assert c.x >= 0 and c.y >= 0 and c.width > 0 and c.height > 0, figure.id
            assert c.x + c.width <= 100.01 and c.y + c.height <= 100.01, figure.id


def test_the_release_build_does_not_skip_the_assets_folder():
    # The API zip build skips folders with these names.
    assert not {"tests", "data", "__pycache__", ".venv"}.intersection(ASSETS_DIR.parts[-3:])
