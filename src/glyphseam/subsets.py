"""Deterministic subset construction for split webfont collections.

Each subset is produced with ``fontTools.subset`` from the pinned original
font, with ``retain_gids=True`` so glyph IDs in a subset stay comparable to
the full font, and ``layout_features=['*']`` so OpenType layout tables are
subset rather than dropped wholesale.  WOFF2 output uses the pinned ``brotli``
package and reproducible options (no timestamp rewrite, no hinting).
"""

from __future__ import annotations

import hashlib
import io
import json
from dataclasses import dataclass
from pathlib import Path

from fontTools import subset
from fontTools.ttLib import TTFont

from .collection import FontCollection
from .css import (
    FULL_RANGE,
    FontFace,
    Interval,
    normalize_ranges,
    ranges_contain,
    ranges_from_codepoints,
    render_stylesheet,
)
from .fontio import LoadedFont, load_font_file
from .fonts import runtime_dir

SUBSET_PIPELINE_VERSION = "glyphseam-subset-v1"


def subset_options() -> subset.Options:
    """Reproducible subsetter options shared by every generated collection."""
    options = subset.Options()
    options.retain_gids = True
    options.layout_features = ["*"]
    options.layout_scripts = ["*"]
    options.name_IDs = ["*"]
    options.name_languages = ["*"]
    options.notdef_outline = True
    options.recalc_timestamp = False
    options.hinting = False
    options.glyph_names = True
    return options


def subset_codepoints(cmap: dict[int, str], ranges: tuple[Interval, ...] | list[Interval]) -> list[int]:
    """Codepoints available in the font and selected by the CSS ranges."""
    norm = normalize_ranges(ranges)
    return sorted(cp for cp in cmap if ranges_contain(norm, cp))


def build_subset_bytes(full: LoadedFont, ranges: tuple[Interval, ...] | list[Interval]) -> tuple[bytes, bytes, int]:
    """Subset ``full`` to ``ranges``; return ``(ttf_bytes, woff2_bytes, cmap_count)``."""
    norm = normalize_ranges(ranges)
    cps = subset_codepoints(full.cmap, norm)
    options = subset_options()
    font = subset.load_font(io.BytesIO(full.sfnt), options)
    subsetter = subset.Subsetter(options=options)
    subsetter.populate(unicodes=cps)
    subsetter.subset(font)
    ttf_buffer = io.BytesIO()
    font.flavor = None
    font.save(ttf_buffer)
    ttf_bytes = ttf_buffer.getvalue()
    # Re-load the saved TTF so WOFF2 compression starts from identical tables.
    # recalcTimestamp=False prevents head.modified from becoming "now".
    woff_font = TTFont(io.BytesIO(ttf_bytes), recalcTimestamp=False)
    woff_font.flavor = "woff2"
    woff_buffer = io.BytesIO()
    woff_font.save(woff_buffer)
    woff2_bytes = woff_buffer.getvalue()
    return ttf_bytes, woff2_bytes, len(cps)


def _sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


@dataclass(frozen=True)
class SubsetArtifacts:
    cache_key: str
    font_key: str
    ranges: tuple[Interval, ...]
    ttf_path: Path
    woff2_path: Path
    ttf_sha256: str
    woff2_sha256: str
    ttf_size: int
    woff2_size: int
    cmap_codepoints: int
    font_pin_sha256: str

    def as_dict(self) -> dict:
        return {
            "cache_key": self.cache_key,
            "font_key": self.font_key,
            "ranges": self.ranges,
            "ttf_sha256": self.ttf_sha256,
            "woff2_sha256": self.woff2_sha256,
            "ttf_size": self.ttf_size,
            "woff2_size": self.woff2_size,
            "cmap_codepoints": self.cmap_codepoints,
        }


def subset_cache_key(font_pin_sha256: str, ranges: list[Interval] | tuple[Interval, ...]) -> str:
    norm = normalize_ranges(ranges)
    payload = json.dumps([SUBSET_PIPELINE_VERSION, font_pin_sha256, [list(item) for item in norm]], separators=(",", ":"))
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def materialize_subset(
    full: LoadedFont,
    font_key: str,
    font_pin_sha256: str,
    ranges: list[Interval] | tuple[Interval, ...],
    *,
    use_cache: bool = True,
    cache_root: Path | None = None,
) -> SubsetArtifacts:
    """Build (or reuse) deterministic TTF and WOFF2 subset artifacts."""
    norm = normalize_ranges(ranges)
    key = subset_cache_key(font_pin_sha256, norm)
    root = (cache_root or (runtime_dir() / "cache" / "subsets")) / font_key
    ttf_path = root / f"{key[:24]}.ttf"
    woff2_path = root / f"{key[:24]}.woff2"
    meta_path = root / f"{key[:24]}.json"
    if use_cache and ttf_path.is_file() and woff2_path.is_file() and meta_path.is_file():
        meta = json.loads(meta_path.read_text(encoding="utf-8"))
        return SubsetArtifacts(
            cache_key=key,
            font_key=font_key,
            ranges=norm,
            ttf_path=ttf_path,
            woff2_path=woff2_path,
            ttf_sha256=meta["ttf_sha256"],
            woff2_sha256=meta["woff2_sha256"],
            ttf_size=ttf_path.stat().st_size,
            woff2_size=woff2_path.stat().st_size,
            cmap_codepoints=meta["cmap_codepoints"],
            font_pin_sha256=font_pin_sha256,
        )
    ttf_bytes, woff2_bytes, cmap_count = build_subset_bytes(full, norm)
    ttf_sha = _sha256(ttf_bytes)
    woff2_sha = _sha256(woff2_bytes)
    if use_cache:
        root.mkdir(parents=True, exist_ok=True)
        tmp_ttf = ttf_path.with_suffix(".ttf.part")
        tmp_woff = woff2_path.with_suffix(".woff2.part")
        tmp_ttf.write_bytes(ttf_bytes)
        tmp_woff.write_bytes(woff2_bytes)
        tmp_ttf.replace(ttf_path)
        tmp_woff.replace(woff2_path)
        meta_path.write_text(
            json.dumps(
                {"ttf_sha256": ttf_sha, "woff2_sha256": woff2_sha, "cmap_codepoints": cmap_count},
                sort_keys=True,
            )
            + "\n",
            encoding="utf-8",
        )
    else:
        root.mkdir(parents=True, exist_ok=True)
        ttf_path.write_bytes(ttf_bytes)
        woff2_path.write_bytes(woff2_bytes)
    return SubsetArtifacts(
        cache_key=key,
        font_key=font_key,
        ranges=norm,
        ttf_path=ttf_path,
        woff2_path=woff2_path,
        ttf_sha256=ttf_sha,
        woff2_sha256=woff2_sha,
        ttf_size=len(ttf_bytes),
        woff2_size=len(woff2_bytes),
        cmap_codepoints=cmap_count,
        font_pin_sha256=font_pin_sha256,
    )


@dataclass(frozen=True)
class SubsetSpec:
    name: str
    ranges: tuple[Interval, ...]
    css_omit_range: bool = False

    def __post_init__(self) -> None:
        object.__setattr__(self, "ranges", normalize_ranges(self.ranges))


@dataclass(frozen=True)
class CollectionSpec:
    """A deterministic split-collection definition."""

    config_id: str
    font_key: str
    subsets: tuple[SubsetSpec, ...]
    kind: str = "custom"  # "broken" | "control" | "custom"
    description: str = ""
    mechanisms: tuple[str, ...] = ()
    probe: str | None = None
    use_original: bool = False  # control: one face pointing at the unmodified font


def partition_specs(font_key: str, cmap: dict[int, str], groups: dict[str, list[int]]) -> tuple[SubsetSpec, ...]:
    """Turn a partition of cmap codepoints into compact CSS subset specs.

    Adjacent intervals in a group are merged across gaps that contain no font
    cmap codepoint at all, so the resulting CSS ``unicode-range`` selects
    exactly the intended available characters.
    """
    assigned: dict[int, str] = {}
    for name, cps in groups.items():
        for cp in cps:
            if cp not in cmap:
                raise ValueError(f"group {name!r} contains U+{cp:04X}, not present in font cmap")
            if cp in assigned:
                raise ValueError(f"U+{cp:04X} assigned to both {assigned[cp]!r} and {name!r}")
            assigned[cp] = name
    missing = sorted(set(cmap) - set(assigned))
    if missing:
        raise ValueError(f"{len(missing)} cmap codepoints unassigned (first U+{missing[0]:04X})")
    cmap_sorted = sorted(cmap)
    cmap_set = set(cmap_sorted)
    specs: list[SubsetSpec] = []
    for name, cps in groups.items():
        base = ranges_from_codepoints(cps)
        merged: list[Interval] = []
        for start, end in base:
            if merged:
                prev_start, prev_end = merged[-1]
                # Merge only if no *other* available cmap codepoint sits in the gap.
                gap_has_cmap = any(prev_end < cp < start for cp in cmap_sorted)
                if not gap_has_cmap:
                    merged[-1] = (prev_start, end)
                    continue
            merged.append((start, end))
        _ = cmap_set
        specs.append(SubsetSpec(name=name, ranges=tuple(merged)))
    return tuple(specs)


@dataclass
class BuiltCollection:
    spec: CollectionSpec
    family: str
    faces: tuple[FontFace, ...]
    artifacts: tuple[SubsetArtifacts, ...]
    collection: FontCollection
    css: str
    out_dir: Path | None = None


def _safe_name(name: str) -> str:
    return "".join(ch if ch.isalnum() or ch in "-_." else "-" for ch in name)


def build_collection(
    spec: CollectionSpec,
    full: LoadedFont,
    font_pin_sha256: str,
    *,
    family: str | None = None,
    out_dir: Path | None = None,
    use_cache: bool = True,
) -> BuiltCollection:
    """Materialize all subsets of ``spec`` and build a loadable CSS collection."""
    family = family or f"GlyphSeam-{spec.config_id}"
    if spec.use_original:
        face = FontFace(
            family=family,
            src=f"{spec.font_key}-original.ttf",
            unicode_range=FULL_RANGE,
            order=0,
            unicode_range_explicit=False,
        )
        css = render_stylesheet((face,), family=family)
        if out_dir is not None:
            out_dir.mkdir(parents=True, exist_ok=True)
            (out_dir / face.src).write_bytes(full.sfnt)
            (out_dir / "glyphseam.css").write_text(css, encoding="utf-8")
        collection = FontCollection(name=spec.config_id, faces=(face,), fonts=(full,), family=family)
        return BuiltCollection(
            spec=spec,
            family=family,
            faces=(face,),
            artifacts=(),
            collection=collection,
            css=css,
            out_dir=out_dir,
        )
    artifacts: list[SubsetArtifacts] = []
    faces: list[FontFace] = []
    loaded_fonts: list[LoadedFont] = []
    for index, subset_spec in enumerate(spec.subsets):
        artifact = materialize_subset(full, spec.font_key, font_pin_sha256, subset_spec.ranges, use_cache=use_cache)
        artifacts.append(artifact)
        src_name = f"{_safe_name(subset_spec.name)}.woff2"
        faces.append(
            FontFace(
                family=family,
                src=src_name,
                unicode_range=subset_spec.ranges,
                order=index,
                unicode_range_explicit=not subset_spec.css_omit_range,
            )
        )
        # Load from the WOFF2 artifact: this exercises the real web format.
        loaded_fonts.append(load_font_file(artifact.woff2_path))
    face_tuple = tuple(faces)
    if out_dir is not None:
        out_dir.mkdir(parents=True, exist_ok=True)
        for artifact, face in zip(artifacts, face_tuple):
            target = out_dir / face.src
            target.write_bytes(artifact.woff2_path.read_bytes())
        css = render_stylesheet(face_tuple, family=family)
        (out_dir / "glyphseam.css").write_text(css, encoding="utf-8")
    else:
        css = render_stylesheet(face_tuple, family=family)
    collection = FontCollection(
        name=spec.config_id,
        faces=face_tuple,
        fonts=tuple(loaded_fonts),
        family=family,
    )
    return BuiltCollection(
        spec=spec,
        family=family,
        faces=face_tuple,
        artifacts=tuple(artifacts),
        collection=collection,
        css=css,
        out_dir=out_dir,
    )


__all__ = [
    "BuiltCollection",
    "CollectionSpec",
    "FULL_RANGE",
    "SubsetArtifacts",
    "SubsetSpec",
    "build_collection",
    "build_subset_bytes",
    "materialize_subset",
    "partition_specs",
    "subset_cache_key",
    "subset_codepoints",
    "subset_options",
]
