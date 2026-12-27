"""Pinned open-licensed static fonts.

Only commit-pinned URLs with SHA-256 verification are accepted.  Files are
downloaded into ``.runtime/fonts`` (or ``$GLYPHSEAM_RUNTIME/fonts``) on demand;
no font binaries are checked into the repository.
"""

from __future__ import annotations

import hashlib
import os
import urllib.error
import urllib.request
from dataclasses import dataclass
from pathlib import Path

NOTO_COMMIT = "ffebf8c1ee449e544955a7e813c54f9b73848eac"
NOTO_BASE = f"https://raw.githubusercontent.com/notofonts/noto-fonts/{NOTO_COMMIT}"


@dataclass(frozen=True)
class FontPin:
    key: str
    title: str
    filename: str
    url: str
    sha256: str
    size: int
    scripts: tuple[str, ...]
    license: str = "OFL-1.1"
    upstream: str = "https://github.com/notofonts/noto-fonts"


FONT_PINS: dict[str, FontPin] = {
    "noto-sans": FontPin(
        key="noto-sans",
        title="Noto Sans Regular (Latin, Greek, Cyrillic)",
        filename="NotoSans-Regular.ttf",
        url=f"{NOTO_BASE}/hinted/ttf/NotoSans/NotoSans-Regular.ttf",
        sha256="b85c38ecea8a7cfb39c24e395a4007474fa5a4fc864f6ee33309eb4948d232d5",
        size=569208,
        scripts=("Latn", "Grek", "Cyrl"),
    ),
    "noto-sans-arabic": FontPin(
        key="noto-sans-arabic",
        title="Noto Sans Arabic Regular",
        filename="NotoSansArabic-Regular.ttf",
        url=f"{NOTO_BASE}/hinted/ttf/NotoSansArabic/NotoSansArabic-Regular.ttf",
        sha256="ceea25b464a656dc3b26849bab9356740401af62aedf1bfa8b7f0d9b75925b1b",
        size=240456,
        scripts=("Arab",),
    ),
    "noto-sans-devanagari": FontPin(
        key="noto-sans-devanagari",
        title="Noto Sans Devanagari Regular",
        filename="NotoSansDevanagari-Regular.ttf",
        url=f"{NOTO_BASE}/hinted/ttf/NotoSansDevanagari/NotoSansDevanagari-Regular.ttf",
        sha256="385e78e6359a9d88a0f243d53b1209d7548361ba2194e2b9ec779bcaa7e8949d",
        size=219212,
        scripts=("Deva",),
    ),
}

LICENSE_PIN = FontPin(
    key="ofl-noto",
    title="SIL Open Font License 1.1 (Noto fonts)",
    filename="OFL-Noto.txt",
    url=f"{NOTO_BASE}/LICENSE",
    sha256="0dab92d0544f7b233403f14b84a663bdbfa746982eda629e7f4f9ffe1b036feb",
    size=4377,
    scripts=(),
    license="OFL-1.1",
)


class FontFetchError(RuntimeError):
    """Raised when a pinned font cannot be fetched or fails verification."""


def runtime_dir() -> Path:
    """Project-local runtime directory (ignored by git)."""
    env = os.environ.get("GLYPHSEAM_RUNTIME")
    if env:
        return Path(env).expanduser().resolve()
    here = Path(__file__).resolve()
    # Editable/source checkout: <repo>/src/glyphseam/fonts.py
    candidate = here.parents[2]
    if (candidate / "pyproject.toml").is_file():
        return candidate / ".runtime"
    return Path.cwd() / ".runtime"


def fonts_dir() -> Path:
    return runtime_dir() / "fonts"


def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def verify_pin(pin: FontPin, path: Path) -> bool:
    return path.is_file() and path.stat().st_size == pin.size and _sha256_file(path) == pin.sha256


def ensure_font(key: str, *, download: bool = True) -> Path:
    """Return a verified local path for a pinned font, downloading if needed."""
    if key == LICENSE_PIN.key:
        pin = LICENSE_PIN
    elif key in FONT_PINS:
        pin = FONT_PINS[key]
    else:
        raise KeyError(f"unknown font pin: {key}")
    target = fonts_dir() / pin.filename
    if verify_pin(pin, target):
        return target
    if target.exists():
        target.unlink()
    if not download:
        raise FontFetchError(f"{pin.filename} missing at {target}; run `glyphseam fonts fetch`")
    target.parent.mkdir(parents=True, exist_ok=True)
    tmp = target.with_suffix(target.suffix + ".part")
    try:
        with urllib.request.urlopen(pin.url, timeout=60) as response:
            data = response.read()
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        raise FontFetchError(f"could not download {pin.url}: {exc}") from exc
    digest = hashlib.sha256(data).hexdigest()
    if digest != pin.sha256 or len(data) != pin.size:
        tmp.unlink(missing_ok=True)
        raise FontFetchError(
            f"checksum mismatch for {pin.filename}: got {digest} ({len(data)} bytes), "
            f"expected {pin.sha256} ({pin.size} bytes)"
        )
    tmp.write_bytes(data)
    tmp.replace(target)
    return target


def ensure_fonts(keys: list[str] | None = None, *, download: bool = True) -> dict[str, Path]:
    """Ensure all (or selected) pinned fonts are present and verified."""
    selected = keys if keys is not None else list(FONT_PINS)
    paths = {key: ensure_font(key, download=download) for key in selected}
    ensure_font("ofl-noto", download=download)  # keep the license alongside the fonts
    return paths


def font_path(key: str) -> Path:
    """Path of an already-fetched pinned font (raises if it is not available)."""
    if key not in FONT_PINS:
        raise KeyError(f"unknown font pin: {key}")
    return ensure_font(key, download=False)
