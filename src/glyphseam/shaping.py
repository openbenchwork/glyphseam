"""HarfBuzz shaping of full fonts and of CSS ``unicode-range`` collections.

The split simulation follows how a browser uses a composite ``@font-face``:

1. each character is assigned to the first face whose ``unicode-range``
   contains it;
2. consecutive characters with the same face are shaped as one run with that
   face's font (HarfBuzz default features);
3. runs are concatenated in visual order (run order reversed for RTL text).

The simulation is single-paragraph and assumes one direction per input, which
covers the short diagnostic sequences GlyphSeam produces.  Every reported
difference is a real difference between shaping the whole string with the
original font and shaping the fallback runs against the actual subset files.
"""

from __future__ import annotations

from dataclasses import dataclass, field, replace

import uharfbuzz as hb

from .collection import FontCollection
from .fontio import LoadedFont


@dataclass(frozen=True)
class ShapeGlyph:
    gid: int
    cluster: int
    x_advance: int
    y_advance: int
    x_offset: int
    y_offset: int

    def as_tuple(self) -> tuple[int, int, int, int, int, int]:
        return (self.gid, self.cluster, self.x_advance, self.y_advance, self.x_offset, self.y_offset)


@dataclass(frozen=True)
class ShapingRun:
    start: int
    end: int
    face_index: int | None
    text: str
    glyph_count: int
    advance: int


@dataclass(frozen=True)
class ShapingResult:
    text: str
    direction: str
    script: str
    glyphs: tuple[ShapeGlyph, ...]
    advance: int
    runs: tuple[ShapingRun, ...] = field(default_factory=tuple)

    def glyph_tuples(self) -> list[tuple[int, int, int, int, int, int]]:
        return [glyph.as_tuple() for glyph in self.glyphs]

    def to_dict(self, names: LoadedFont | None = None) -> dict:
        glyphs = []
        for glyph in self.glyphs:
            item = {
                "gid": glyph.gid,
                "cluster": glyph.cluster,
                "x_advance": glyph.x_advance,
                "y_advance": glyph.y_advance,
                "x_offset": glyph.x_offset,
                "y_offset": glyph.y_offset,
            }
            if names is not None and glyph.gid >= 0:
                item["name"] = names.glyph_name(glyph.gid)
            glyphs.append(item)
        return {
            "text": self.text,
            "direction": self.direction,
            "script": self.script,
            "advance": self.advance,
            "glyphs": glyphs,
            "runs": [
                {
                    "start": run.start,
                    "end": run.end,
                    "face_index": run.face_index,
                    "text": run.text,
                    "glyph_count": run.glyph_count,
                    "advance": run.advance,
                }
                for run in self.runs
            ],
        }


@dataclass(frozen=True)
class ShapingDiff:
    full: ShapingResult
    split: ShapingResult
    advance_delta: int
    glyph_count_delta: int
    first_glyph_mismatch: int | None
    fields_changed: tuple[str, ...]
    missing_face: bool

    @property
    def advance_units(self) -> int:
        return self.split.advance - self.full.advance

    def summary(self) -> dict:
        return {
            "advance_full": self.full.advance,
            "advance_split": self.split.advance,
            "advance_delta": self.advance_delta,
            "glyph_count_full": len(self.full.glyphs),
            "glyph_count_split": len(self.split.glyphs),
            "glyph_count_delta": self.glyph_count_delta,
            "first_glyph_mismatch": self.first_glyph_mismatch,
            "fields_changed": list(self.fields_changed),
            "missing_face": self.missing_face,
        }


def _direction(value) -> str:
    text = str(value)
    return "rtl" if text.lower().endswith("rtl") else "ltr"


def _script(value) -> str:
    return str(value)


def shape_text(loaded: LoadedFont, text: str, features: dict | None = None) -> ShapingResult:
    """Shape text with one font using HarfBuzz default features."""
    if not text:
        return ShapingResult(text="", direction="ltr", script="", glyphs=(), advance=0)
    buffer = hb.Buffer()
    buffer.add_str(text)
    buffer.guess_segment_properties()
    hb.shape(loaded.hb_font, buffer, features)
    infos = buffer.glyph_infos
    positions = buffer.glyph_positions
    glyphs = tuple(
        ShapeGlyph(
            gid=int(info.codepoint),
            cluster=int(info.cluster),
            x_advance=int(pos.x_advance),
            y_advance=int(pos.y_advance),
            x_offset=int(pos.x_offset),
            y_offset=int(pos.y_offset),
        )
        for info, pos in zip(infos, positions)
    )
    return ShapingResult(
        text=text,
        direction=_direction(buffer.direction),
        script=_script(buffer.script),
        glyphs=glyphs,
        advance=sum(glyph.x_advance for glyph in glyphs),
    )


def shape_collection(collection: FontCollection, text: str, features: dict | None = None) -> ShapingResult:
    """Shape text by splitting it into per-face runs and concatenating results."""
    if not text:
        return ShapingResult(text="", direction="ltr", script="", glyphs=(), advance=0)
    runs = collection.runs(text)
    # Direction/script of the whole sequence come from HarfBuzz's segment guess
    # on the full text (needed to order RTL runs visually).
    probe = shape_text(collection.fonts[0], text, features)
    direction = probe.direction
    script = probe.script
    shaped_runs: list[tuple[ShapingRun, list[ShapeGlyph]]] = []
    for run in runs:
        run_text = text[run.start : run.end]
        if run.face_index is None:
            glyphs = [
                ShapeGlyph(
                    gid=-1,
                    cluster=run.start + offset,
                    x_advance=0,
                    y_advance=0,
                    x_offset=0,
                    y_offset=0,
                )
                for offset in range(len(run_text))
            ]
            shaped_runs.append(
                (ShapingRun(run.start, run.end, None, run_text, len(glyphs), 0), glyphs)
            )
            continue
        result = shape_text(collection.fonts[run.face_index], run_text, features)
        glyphs = [replace(glyph, cluster=glyph.cluster + run.start) for glyph in result.glyphs]
        shaped_runs.append(
            (
                ShapingRun(
                    run.start,
                    run.end,
                    run.face_index,
                    run_text,
                    len(glyphs),
                    result.advance,
                ),
                glyphs,
            )
        )
    ordered = list(reversed(shaped_runs)) if direction == "rtl" else shaped_runs
    all_glyphs = tuple(glyph for _run, glyphs in ordered for glyph in glyphs)
    run_summaries = tuple(
        ShapingRun(run.start, run.end, run.face_index, run.text, run.glyph_count, run.advance)
        for run, _glyphs in shaped_runs
    )
    return ShapingResult(
        text=text,
        direction=direction,
        script=script,
        glyphs=all_glyphs,
        advance=sum(glyph.x_advance for glyph in all_glyphs),
        runs=run_summaries,
    )


def _glyph_dict(glyph: ShapeGlyph) -> dict:
    return {
        "gid": glyph.gid,
        "cluster": glyph.cluster,
        "x_advance": glyph.x_advance,
        "y_advance": glyph.y_advance,
        "x_offset": glyph.x_offset,
        "y_offset": glyph.y_offset,
    }


def compare_shapings(full: ShapingResult, split: ShapingResult) -> ShapingDiff | None:
    """Return a diff if the glyph streams differ in any field, else ``None``."""
    if full.glyph_tuples() == split.glyph_tuples():
        return None
    fields = ("gid", "cluster", "x_advance", "y_advance", "x_offset", "y_offset")
    changed: list[str] = []
    first_mismatch: int | None = None
    common = min(len(full.glyphs), len(split.glyphs))
    for index in range(common):
        a = full.glyphs[index]
        b = split.glyphs[index]
        row_changed = False
        for name, left, right in zip(fields, a.as_tuple(), b.as_tuple()):
            if left != right:
                row_changed = True
                if name not in changed:
                    changed.append(name)
        if row_changed and first_mismatch is None:
            first_mismatch = index
    if len(full.glyphs) != len(split.glyphs):
        changed.append("glyph_count")
        if first_mismatch is None:
            first_mismatch = common
    return ShapingDiff(
        full=full,
        split=split,
        advance_delta=split.advance - full.advance,
        glyph_count_delta=len(split.glyphs) - len(full.glyphs),
        first_glyph_mismatch=first_mismatch,
        fields_changed=tuple(changed),
        missing_face=any(run.face_index is None for run in split.runs),
    )
