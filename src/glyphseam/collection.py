"""A deployed font collection: parsed CSS faces plus the fonts they point to."""

from __future__ import annotations

import base64
import binascii
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import unquote, urlparse

from .css import (
    FULL_RANGE,
    CssParseError,
    FontFace,
    parse_font_faces,
    select_face_index,
)
from .fontio import LoadedFont, load_font_bytes, load_font_file


class CollectionError(ValueError):
    """Raised when a collection's font sources cannot be resolved or loaded."""


@dataclass(frozen=True)
class TextRun:
    start: int
    end: int
    face_index: int | None


def _resolve_src(src: str, base_dir: Path | None) -> tuple[LoadedFont, Path | None]:
    """Load a local file path or a ``data:`` URL referenced by ``@font-face``."""
    if src.startswith("data:"):
        header, _, payload = src.partition(",")
        if not payload:
            raise CollectionError("malformed data: URL in src")
        if ";base64" in header.lower():
            try:
                data = base64.b64decode(payload, validate=True)
            except (binascii.Error, ValueError) as exc:
                raise CollectionError(f"invalid base64 data URL: {exc}") from exc
        else:
            data = unquote(payload).encode("latin-1")
        return load_font_bytes(data, source="<data-url>"), None
    parsed = urlparse(src)
    if parsed.scheme in ("http", "https"):
        raise CollectionError(
            "remote font URLs are never fetched; download the font and reference a local file (first release excludes remote fetching)"
        )
    if parsed.scheme == "file":
        path = Path(unquote(parsed.path))
    elif parsed.scheme == "":
        path = Path(unquote(parsed.path))
        if not path.is_absolute():
            if base_dir is None:
                raise CollectionError(f"relative src {src!r} requires a base directory")
            path = base_dir / path
    else:
        raise CollectionError(f"unsupported src scheme in {src!r}")
    if not path.is_file():
        raise CollectionError(f"font file not found: {path}")
    return load_font_file(path), path


@dataclass
class FontCollection:
    """Ordered ``@font-face`` faces for one family and their loaded fonts."""

    name: str
    faces: tuple[FontFace, ...]
    fonts: tuple[LoadedFont, ...]
    family: str | None = None
    paths: tuple[Path | None, ...] = ()

    def __post_init__(self) -> None:
        if len(self.faces) != len(self.fonts):
            raise ValueError("faces and fonts must have the same length")
        if not self.faces:
            raise ValueError("a collection needs at least one font face")
        if not self.paths:
            self.paths = (None,) * len(self.faces)

    @classmethod
    def from_css(cls, css_text: str, *, base_dir: str | Path | None = None, family: str | None = None, name: str = "collection") -> "FontCollection":
        """Parse CSS with tinycss2 and load each referenced local font."""
        try:
            parsed = parse_font_faces(css_text)
        except CssParseError as exc:
            raise CollectionError(str(exc)) from exc
        if family is not None:
            parsed = [face for face in parsed if face.family == family]
            if not parsed:
                raise CollectionError(f"no @font-face rules for family {family!r}")
        base = Path(base_dir) if base_dir is not None else None
        fonts: list[LoadedFont] = []
        paths: list[Path | None] = []
        for face in parsed:
            loaded, path = _resolve_src(face.src, base)
            fonts.append(loaded)
            paths.append(path)
        return cls(
            name=name,
            faces=tuple(parsed),
            fonts=tuple(fonts),
            family=family if family is not None else parsed[0].family,
            paths=tuple(paths),
        )

    @classmethod
    def single(cls, loaded: LoadedFont, *, name: str = "full", family: str = "GlyphSeam Full") -> "FontCollection":
        """A one-face collection covering the whole font (the baseline)."""
        face = FontFace(family=family, src=loaded.source, unicode_range=FULL_RANGE, unicode_range_explicit=False)
        return cls(name=name, faces=(face,), fonts=(loaded,), family=family, paths=(None,))

    def face_index_for_cp(self, codepoint: int) -> int | None:
        return select_face_index(self.faces, codepoint)

    def face_indices(self, text: str) -> tuple[int | None, ...]:
        return tuple(self.face_index_for_cp(ord(ch)) for ch in text)

    def is_cross_subset(self, text: str) -> bool:
        return len(set(self.face_indices(text))) > 1

    def runs(self, text: str) -> list[TextRun]:
        """Split text into consecutive runs handled by the same face."""
        runs: list[TextRun] = []
        for index, char in enumerate(text):
            face_index = self.face_index_for_cp(ord(char))
            if runs and runs[-1].face_index == face_index:
                last = runs[-1]
                runs[-1] = TextRun(last.start, index + 1, face_index)
            else:
                runs.append(TextRun(index, index + 1, face_index))
        return runs

    def ranges_text(self, face_index: int) -> str:
        return self.faces[face_index].ranges_text

    def to_css(self) -> str:
        from .css import render_stylesheet

        return render_stylesheet(self.faces, family=self.family)
