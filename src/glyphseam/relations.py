"""Extract cross-character shaping relationships from OpenType GPOS/GSUB tables.

The extractor is intentionally bounded to the mechanisms in the GlyphSeam MVP:

* GPOS ``PairPos`` adjustments (kerning) -- lookup type 2, formats 1 and 2.
* GPOS mark attachment -- ``MarkBasePos`` (type 4) and ``MarkMarkPos`` (type 6).
* GSUB ligature substitutions -- ``LigatureSubst`` (type 4).

Extension lookups (type 9 / 7) are unwrapped.  Contextual/chaining lookups,
cursive attachment and mark-to-ligature attachment are *not* extracted as
candidates (they still run during HarfBuzz verification, so extracted
candidates are always verified against real shaping).
"""

from __future__ import annotations

import unicodedata
from dataclasses import dataclass, field
from typing import Iterator

from fontTools.ttLib.tables import otTables

from .fontio import LoadedFont

PRESENTATION_RANGES = ((0xFB50, 0xFDFF), (0xFE70, 0xFEFF))


def _is_presentation(cp: int) -> bool:
    return any(lo <= cp <= hi for lo, hi in PRESENTATION_RANGES)


@dataclass(frozen=True)
class KernRule:
    left: str
    right: str
    value: int
    field: str
    lookup: int
    features: tuple[str, ...]
    mechanism: str = "GPOS PairPos"

    @property
    def text(self) -> str:
        return self.left + self.right


@dataclass(frozen=True)
class LigatureRule:
    components: tuple[str, ...]
    ligature_glyph: str
    lookup: int
    features: tuple[str, ...]
    mechanism: str = "GSUB LigatureSubst"

    @property
    def text(self) -> str:
        return "".join(self.components)


@dataclass(frozen=True)
class MarkRule:
    """A compact mark-attachment rule.

    ``anchors`` lists anchor characters (base glyph for MarkBasePos, preceding
    mark for MarkMarkPos) together with the anchor classes they support.
    ``marks_by_class`` lists positioned mark characters for each class.  A
    valid text sequence is ``anchor + mark`` for a mark in a supported class.
    """

    kind: str  # "mark-base" or "mark-mark"
    mechanism: str
    lookup: int
    features: tuple[str, ...]
    anchors: tuple[tuple[str, tuple[int, ...]], ...]
    marks_by_class: tuple[tuple[str, ...], ...]

    @property
    def pair_count(self) -> int:
        total = 0
        for _char, classes in self.anchors:
            for cls in classes:
                if 0 <= cls < len(self.marks_by_class):
                    total += len(self.marks_by_class[cls])
        return total


@dataclass
class RelationSet:
    kern: dict[tuple[str, str], KernRule] = field(default_factory=dict)
    ligatures: dict[str, LigatureRule] = field(default_factory=dict)
    mark_rules: tuple[MarkRule, ...] = ()

    def counts(self) -> dict:
        mark_pairs = sum(rule.pair_count for rule in self.mark_rules)
        return {
            "kern_pairs": len(self.kern),
            "ligatures": len(self.ligatures),
            "mark_rules": len(self.mark_rules),
            "mark_pairs": mark_pairs,
        }

    def iter_mark_pairs(self) -> Iterator[tuple[str, str, str, MarkRule]]:
        """Yield ``(kind, anchor_char, mark_char, rule)`` deterministically."""
        for rule in self.mark_rules:
            for anchor, classes in rule.anchors:
                seen: set[str] = set()
                for cls in classes:
                    if not (0 <= cls < len(rule.marks_by_class)):
                        continue
                    for mark in rule.marks_by_class[cls]:
                        if mark in seen:
                            continue
                        seen.add(mark)
                        yield rule.kind, anchor, mark, rule


def glyph_text_map(font) -> dict[str, str]:
    """Map glyph names to the single character they represent for candidate text.

    Direct cmap entries take precedence (excluding presentation forms and
    variation selectors).  Remaining glyphs are resolved from ``uniXXXX`` /
    ``uXXXXX`` names, with Unicode NFKC decomposition for Arabic presentation
    forms so contextual-form components (e.g. ``uniFEDF``) become their base
    letters.
    """
    cmap = font.getBestCmap() or {}
    mapping: dict[str, str] = {}
    for cp, glyph in sorted(cmap.items()):
        if _is_presentation(cp) or 0xFE00 <= cp <= 0xFE0F:
            continue
        mapping.setdefault(glyph, chr(cp))
    for glyph in font.getGlyphOrder():
        if glyph in mapping:
            continue
        base = glyph.split(".", 1)[0]
        cp: int | None = None
        try:
            if base.startswith("uni") and len(base) == 7:
                cp = int(base[3:], 16)
            elif base.startswith("u") and 5 <= len(base) <= 7:
                cp = int(base[1:], 16)
        except ValueError:
            cp = None
        if cp is None or cp > 0x10FFFF:
            continue
        if _is_presentation(cp):
            text = unicodedata.normalize("NFKC", chr(cp))
            if text and not any(_is_presentation(ord(ch)) for ch in text):
                mapping[glyph] = text
        else:
            mapping[glyph] = chr(cp)
    return mapping


def _iter_subtables(lookup: otTables.Lookup) -> Iterator[tuple[int, object]]:
    """Yield ``(effective_lookup_type, subtable)`` with Extension lookups unwrapped."""
    for subtable in lookup.SubTable:
        if lookup.LookupType in (7, 9) and hasattr(subtable, "ExtSubTable"):
            yield subtable.ExtensionLookupType, subtable.ExtSubTable
        else:
            yield lookup.LookupType, subtable


def _lookup_features(table) -> dict[int, tuple[str, ...]]:
    tags: dict[int, set[str]] = {}
    feature_list = getattr(table, "FeatureList", None)
    if feature_list is None:
        return {}
    for record in feature_list.FeatureRecord:
        feature = record.Feature
        if feature is None:
            continue
        for index in feature.LookupListIndex or []:
            tags.setdefault(index, set()).add(record.FeatureTag)
    return {index: tuple(sorted(values)) for index, values in tags.items()}


def _value_fields(value) -> tuple[str, int] | None:
    """Return the first non-zero positioning field in a ValueRecord."""
    if value is None:
        return None
    for name in ("XAdvance", "YAdvance", "XPlacement", "YPlacement"):
        amount = getattr(value, name, 0) or 0
        if amount:
            return name, int(amount)
    return None


def _extract_pairpos(st: object, lookup_index: int, features: tuple[str, ...], gmap: dict[str, str], out: dict) -> None:
    if getattr(st, "Format", None) == 1:
        coverage = st.Coverage.glyphs
        for first, pair_set in zip(coverage, st.PairSet):
            for record in pair_set.PairValueRecord:
                second = record.SecondGlyph
                v1 = _value_fields(record.Value1)
                v2 = _value_fields(record.Value2)
                if not v1 and not v2:
                    continue
                left = gmap.get(first)
                right = gmap.get(second)
                if left is None or right is None or len(left) != 1 or len(right) != 1:
                    continue
                field_name, value = v1 if v1 else v2
                key = (left, right)
                if key not in out:
                    out[key] = KernRule(
                        left=left,
                        right=right,
                        value=value,
                        field=field_name + (" (1)" if v1 else " (2)"),
                        lookup=lookup_index,
                        features=features,
                    )
        return
    if getattr(st, "Format", None) != 2:
        return
    class_def1 = st.ClassDef1.classDefs if st.ClassDef1 is not None else {}
    class_def2 = st.ClassDef2.classDefs if st.ClassDef2 is not None else {}
    # Class 1 glyphs must be in Coverage.
    class1_chars: dict[int, list[str]] = {}
    for glyph in st.Coverage.glyphs:
        text = gmap.get(glyph)
        if text is not None and len(text) == 1:
            cls = class_def1.get(glyph, 0)
            class1_chars.setdefault(cls, []).append(text)
    # Class 2 applies to every glyph not listed in ClassDef2 (class 0).
    class2_chars: dict[int, list[str]] = {}
    for glyph, text in gmap.items():
        if len(text) != 1:
            continue
        cls = class_def2.get(glyph, 0)
        class2_chars.setdefault(cls, []).append(text)
    for class1, record1 in enumerate(st.Class1Record):
        lefts = class1_chars.get(class1)
        if not lefts:
            continue
        for class2, record2 in enumerate(record1.Class2Record):
            v1 = _value_fields(record2.Value1)
            v2 = _value_fields(record2.Value2)
            if not v1 and not v2:
                continue
            rights = class2_chars.get(class2)
            if not rights:
                continue
            field_name, value = v1 if v1 else v2
            for left in lefts:
                for right in rights:
                    key = (left, right)
                    if key in out:
                        continue
                    out[key] = KernRule(
                        left=left,
                        right=right,
                        value=value,
                        field=field_name + (" (1)" if v1 else " (2)"),
                        lookup=lookup_index,
                        features=features,
                    )


def _extract_ligature_subst(st: object, lookup_index: int, features: tuple[str, ...], gmap: dict[str, str], out: dict) -> None:
    ligatures = getattr(st, "ligatures", None)
    if not ligatures:
        return
    for first, ligature_list in ligatures.items():
        first_text = gmap.get(first)
        if first_text is None or len(first_text) != 1:
            continue
        for ligature in ligature_list:
            components = [first] + list(ligature.Component)
            chars: list[str] = []
            for glyph in components:
                text = gmap.get(glyph)
                if text is None or len(text) != 1:
                    chars = []
                    break
                chars.append(text)
            if not chars:
                continue
            text = "".join(chars)
            if text in out:
                continue
            out[text] = LigatureRule(
                components=tuple(chars),
                ligature_glyph=ligature.LigGlyph,
                lookup=lookup_index,
                features=features,
            )


def _extract_mark_base(st: object, lookup_index: int, features: tuple[str, ...], gmap: dict[str, str]) -> MarkRule | None:
    mark_cov = st.MarkCoverage.glyphs
    base_cov = st.BaseCoverage.glyphs
    marks_by_class: dict[int, set[str]] = {}
    for mi, glyph in enumerate(mark_cov):
        record = st.MarkArray.MarkRecord[mi]
        text = gmap.get(glyph)
        if record.MarkAnchor is None or text is None or len(text) != 1:
            continue
        marks_by_class.setdefault(record.Class, set()).add(text)
    if not marks_by_class:
        return None
    anchors: dict[str, set[int]] = {}
    for bi, glyph in enumerate(base_cov):
        text = gmap.get(glyph)
        if text is None or len(text) != 1:
            continue
        base_record = st.BaseArray.BaseRecord[bi]
        for cls, anchor in enumerate(base_record.BaseAnchor):
            if anchor is None:
                continue
            if marks_by_class.get(cls):
                anchors.setdefault(text, set()).add(cls)
    if not anchors:
        return None
    max_class = max(marks_by_class) + 1
    marks_tuple = tuple(tuple(sorted(marks_by_class.get(cls, set()))) for cls in range(max_class))
    anchors_tuple = tuple(sorted((char, tuple(sorted(classes))) for char, classes in anchors.items()))
    return MarkRule(
        kind="mark-base",
        mechanism="GPOS MarkBasePos",
        lookup=lookup_index,
        features=features,
        anchors=anchors_tuple,
        marks_by_class=marks_tuple,
    )


def _extract_mark_mark(st: object, lookup_index: int, features: tuple[str, ...], gmap: dict[str, str]) -> MarkRule | None:
    mark1_cov = st.Mark1Coverage.glyphs
    mark2_cov = st.Mark2Coverage.glyphs
    if not mark1_cov or not mark2_cov:
        return None
    class_count = st.ClassCount
    marks_by_class: dict[int, set[str]] = {}
    for mi, glyph in enumerate(mark1_cov):
        record = st.Mark1Array.MarkRecord[mi]
        if getattr(record, "MarkAnchor", None) is None:
            continue
        text = gmap.get(glyph)
        if text is None or len(text) != 1:
            continue
        marks_by_class.setdefault(record.Class, set()).add(text)
    if not marks_by_class:
        return None
    anchors: dict[str, set[int]] = {}
    for mj, glyph in enumerate(mark2_cov):
        text = gmap.get(glyph)
        if text is None or len(text) != 1:
            continue
        record = st.Mark2Array.Mark2Record[mj]
        for cls in range(class_count):
            if cls >= len(record.Mark2Anchor):
                break
            if record.Mark2Anchor[cls] is None:
                continue
            if marks_by_class.get(cls):
                anchors.setdefault(text, set()).add(cls)
    if not anchors:
        return None
    marks_tuple = tuple(tuple(sorted(marks_by_class.get(cls, set()))) for cls in range(class_count))
    anchors_tuple = tuple(sorted((char, tuple(sorted(classes))) for char, classes in anchors.items()))
    return MarkRule(
        kind="mark-mark",
        mechanism="GPOS MarkMarkPos",
        lookup=lookup_index,
        features=features,
        anchors=anchors_tuple,
        marks_by_class=marks_tuple,
    )


def extract_relations(loaded: LoadedFont) -> RelationSet:
    """Extract kerning pairs, mark attachment rules and ligature rules."""
    font = loaded.ttf
    font.ensureDecompiled()
    gmap = glyph_text_map(font)
    result = RelationSet()
    mark_rules: list[MarkRule] = []
    if "GSUB" in font:
        table = font["GSUB"].table
        features = _lookup_features(table)
        lookup_list = table.LookupList.Lookup if table.LookupList is not None else []
        for lookup_index, lookup in enumerate(lookup_list):
            tags = features.get(lookup_index, ())
            for sub_type, subtable in _iter_subtables(lookup):
                if sub_type == 4:
                    _extract_ligature_subst(subtable, lookup_index, tags, gmap, result.ligatures)
    if "GPOS" in font:
        table = font["GPOS"].table
        features = _lookup_features(table)
        lookup_list = table.LookupList.Lookup if table.LookupList is not None else []
        for lookup_index, lookup in enumerate(lookup_list):
            tags = features.get(lookup_index, ())
            for sub_type, subtable in _iter_subtables(lookup):
                if sub_type == 2:
                    _extract_pairpos(subtable, lookup_index, tags, gmap, result.kern)
                elif sub_type == 4:
                    rule = _extract_mark_base(subtable, lookup_index, tags, gmap)
                    if rule is not None:
                        mark_rules.append(rule)
                elif sub_type == 6:
                    rule = _extract_mark_mark(subtable, lookup_index, tags, gmap)
                    if rule is not None:
                        mark_rules.append(rule)
    result.mark_rules = tuple(mark_rules)
    return result
