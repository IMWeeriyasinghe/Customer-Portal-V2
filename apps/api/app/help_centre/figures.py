"""
Screenshot manifest: one entry per image in app/help_centre/assets/.

Written by apps/web/e2e/help_screenshots.spec.ts. An entry holds no audience:
who may see an image is decided only by the article blocks that use it.
Callout positions are percentages of the image, so they are drawn by the web
app over an unmodified PNG.
"""
import json
from dataclasses import dataclass
from pathlib import Path

ASSETS_DIR = Path(__file__).resolve().parent / "assets"
MANIFEST = ASSETS_DIR / "manifest.json"


@dataclass(frozen=True)
class Callout:
    number: int
    label: str
    x: float
    y: float
    width: float
    height: float


@dataclass(frozen=True)
class Figure:
    id: str
    alt: str
    caption: str
    width: int
    height: int
    sha256: str
    # Synthetic role the image was captured as. Never sent to the browser.
    role: str
    callouts: tuple[Callout, ...] = ()

    @property
    def path(self) -> Path:
        return ASSETS_DIR / f"{self.id}.png"


def load_figures(manifest: Path = MANIFEST) -> dict[str, Figure]:
    raw = json.loads(manifest.read_text(encoding="utf-8"))["figures"]
    return {
        key: Figure(
            id=key,
            alt=v["alt"],
            caption=v["caption"],
            width=v["width"],
            height=v["height"],
            sha256=v["sha256"],
            role=v["role"],
            callouts=tuple(Callout(**c) for c in v.get("callouts", ())),
        )
        for key, v in raw.items()
    }


FIGURES: dict[str, Figure] = load_figures()
