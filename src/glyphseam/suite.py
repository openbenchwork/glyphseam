"""The deterministic GlyphSeam benchmark suite: 30 broken + 30 intact controls.

Every configuration is a CSS ``unicode-range`` partition of all codepoints in
the pinned original font's cmap, so every character remains available.  Broken
configurations cut at least one extracted GPOS kerning, mark-attachment or
GSUB ligature relationship; each carries a human-chosen ``probe`` string that
must shape differently under the split.  Controls either do not split at all,
keep every relation inside one subset, or isolate faces that are never selected.
"""

from __future__ import annotations

import unicodedata

from .analysis import relation_components
from .css import FULL_RANGE, Interval
from .relations import RelationSet
from .subsets import CollectionSpec, SubsetSpec, partition_specs

FONT_KEYS = ("noto-sans", "noto-sans-arabic", "noto-sans-devanagari")
FONT_SHORT = {
    "noto-sans": "notosans",
    "noto-sans-arabic": "arabic",
    "noto-sans-devanagari": "deva",
}
PUA_RANGE: tuple[Interval, ...] = ((0xE000, 0xF8FF),)
QUOTES = set("\"'\u00ab\u00bb\u2018\u2019\u201a\u201b\u201c\u201d\u201e\u201f\u2039\u203a")
DASHES = {"-", "\u2010", "\u2011", "\u2012", "\u2013", "\u2014", "\u2015"}
CYRILLIC_VOWELS = set("аеёиоуыэюяіїєѐђѓќўӑӓӗӛӥӧӯӱӵӹәөүұ")
ARABIC_BLOCKS = ((0x0600, 0x06FF), (0x0750, 0x077F), (0x08A0, 0x08FF), (0x0870, 0x089F))
VEDIC_RANGES = ((0x1CD0, 0x1CFF), (0xA8E0, 0xA8FF), (0x20F0, 0x20F0))


def _in(cp: int, ranges: tuple[tuple[int, int], ...]) -> bool:
    return any(lo <= cp <= hi for lo, hi in ranges)


def _is_mark(ch: str) -> bool:
    return unicodedata.category(ch).startswith("M")


def _is_arabic_script(cp: int) -> bool:
    return _in(cp, ARABIC_BLOCKS)


def _is_arabic_mark(cp: int) -> bool:
    return _is_arabic_script(cp) and _is_mark(chr(cp))


def _is_arabic_letter(cp: int) -> bool:
    return _is_arabic_script(cp) and unicodedata.category(chr(cp)) in ("Lo", "Lm")


def _is_deva_mark(cp: int) -> bool:
    return (0x0900 <= cp <= 0x097F or _in(cp, VEDIC_RANGES)) and _is_mark(chr(cp))


def _spec(font_key: str, short: str, slug: str, kind: str, groups: dict[str, list[int]], cmap, *, description: str, mechanisms: tuple[str, ...], probe: str | None = None) -> CollectionSpec:
    return CollectionSpec(
        config_id=f"{kind}-{short}-{slug}",
        font_key=font_key,
        subsets=partition_specs(font_key, cmap, groups),
        kind=kind,
        description=description,
        mechanisms=mechanisms,
        probe=probe,
    )


def _broken_noto_sans(cmap: dict[int, str]) -> list[CollectionSpec]:
    font_key, short = "noto-sans", "notosans"
    def cyr(cp: int) -> bool:
        return 0x0400 <= cp <= 0x052F

    def letters(cp: int) -> bool:
        return (0x41 <= cp <= 0x5A) or (0x61 <= cp <= 0x7A)

    def greek(cp: int) -> bool:
        return 0x0370 <= cp <= 0x03FF

    specs: list[CollectionSpec] = []

    def add(slug: str, label_fn, description: str, mechanisms: tuple[str, ...], probe: str) -> None:
        groups: dict[str, list[int]] = {}
        for cp in sorted(cmap):
            groups.setdefault(label_fn(cp), []).append(cp)
        specs.append(_spec(font_key, short, slug, "broken", groups, cmap, description=description, mechanisms=mechanisms, probe=probe))

    add(
        "cyr-punct",
        lambda cp: "cyrillic" if cyr(cp) else "rest",
        "Cyrillic block vs Latin/punctuation; reproduces W3C PFE cyrillic-period kerning loss",
        ("kern",),
        "Р.",
    )
    add(
        "cyr-quotes",
        lambda cp: "cyrillic" if cyr(cp) else ("quotes" if chr(cp) in QUOTES else "rest"),
        "Cyrillic letters separated from quotation marks",
        ("kern",),
        "Г«",
    )
    add(
        "cyr-hyphen",
        lambda cp: "cyrillic" if cyr(cp) else ("hyphen" if chr(cp) in DASHES else "rest"),
        "Cyrillic letters separated from hyphen and dashes",
        ("kern",),
        "Г-",
    )
    add(
        "cyr-case",
        lambda cp: ("cyr-upper" if chr(cp).isupper() else "cyr-lower") if cyr(cp) else "rest",
        "Cyrillic uppercase vs lowercase split (uppercase-lowercase kerning)",
        ("kern",),
        "То",
    )
    add(
        "cyr-vowels",
        lambda cp: ("cyr-vowels" if chr(cp).lower() in CYRILLIC_VOWELS else "cyr-consonants") if cyr(cp) else "rest",
        "Cyrillic vowels vs consonants split",
        ("kern",),
        "ГА",
    )
    add(
        "latin-punct",
        lambda cp: "latin" if letters(cp) else ("punct" if cp < 128 else "rest"),
        "ASCII letters separated from ASCII punctuation and digits",
        ("kern",),
        "P.",
    )
    add(
        "latin-quotes",
        lambda cp: "latin" if letters(cp) else ("quotes" if chr(cp) in QUOTES else "rest"),
        "Latin letters separated from quotation marks",
        ("kern",),
        "A\"",
    )
    add(
        "latin-hyphen",
        lambda cp: "latin" if letters(cp) else ("hyphen" if chr(cp) in DASHES else "rest"),
        "Latin letters separated from hyphen and dashes",
        ("kern",),
        "T-",
    )
    add(
        "latin-case",
        lambda cp: "upper" if 0x41 <= cp <= 0x5A else ("lower" if 0x61 <= cp <= 0x7A else "rest"),
        "ASCII uppercase vs lowercase split",
        ("kern",),
        "To",
    )
    add(
        "f-ligatures",
        lambda cp: "f" if cp == 0x66 else "rest",
        "Letter f isolated from the rest; breaks fi/fl/ff/ffi/ffl ligatures",
        ("ligature",),
        "fi",
    )
    add(
        "latin-marks",
        lambda cp: "latin" if letters(cp) else ("combining" if 0x0300 <= cp <= 0x036F else "rest"),
        "Latin letters separated from combining diacritical marks; breaks mark attachment and ccmp composition",
        ("mark", "ligature"),
        "q\u0301",
    )
    add(
        "greek-punct",
        lambda cp: "greek" if greek(cp) else "rest",
        "Greek block separated from punctuation",
        ("kern",),
        "Γ,",
    )
    return specs


def _broken_arabic(cmap: dict[int, str]) -> list[CollectionSpec]:
    font_key, short = "noto-sans-arabic", "arabic"
    specs: list[CollectionSpec] = []

    def add(slug: str, label_fn, description: str, mechanisms: tuple[str, ...], probe: str) -> None:
        groups: dict[str, list[int]] = {}
        for cp in sorted(cmap):
            groups.setdefault(label_fn(cp), []).append(cp)
        specs.append(_spec(font_key, short, slug, "broken", groups, cmap, description=description, mechanisms=mechanisms, probe=probe))

    LAM = 0x0644
    ALEF_FORMS = {0x0622, 0x0623, 0x0625, 0x0627, 0x0671}
    add(
        "lam-alef",
        lambda cp: "lam" if cp == LAM else "rest",
        "Arabic lam isolated from alef; breaks the lam-alef rlig ligature",
        ("ligature",),
        "لا",
    )
    add(
        "lam-alef-forms",
        lambda cp: "lam" if cp == LAM else ("alef-forms" if cp in ALEF_FORMS else "rest"),
        "Lam, alef variants and rest in three subsets; breaks lam-alef ligatures",
        ("ligature",),
        "لأ",
    )
    add(
        "marks",
        lambda cp: "marks" if _is_arabic_mark(cp) else "rest",
        "Arabic combining marks separated from all base characters; breaks mark positioning",
        ("mark", "ligature"),
        "ب\u064e",  # beh + fatha
    )
    add(
        "shadda",
        lambda cp: "shadda" if cp == 0x0651 else "rest",
        "Arabic shadda isolated from bases and other marks",
        ("mark",),
        "ب\u0651",  # beh + shadda
    )
    add(
        "digit-kerning",
        lambda cp: "digits-a" if 0x0664 <= cp <= 0x0667 else "rest",
        "Arabic-Indic digits split into two subsets, cutting digit kerning pairs",
        ("kern",),
        "٨٧",
    )
    add(
        "letters-vs-marks",
        lambda cp: "letters" if _is_arabic_letter(cp) else ("marks" if _is_arabic_mark(cp) else "rest"),
        "Arabic letters, Arabic marks and everything else in three subsets",
        ("mark",),
        "ب\u064e",
    )
    add(
        "tanwin-vs-shadda",
        lambda cp: "tanwin" if 0x064B <= cp <= 0x0650 else "rest",
        "Arabic tanwin/vowel marks separated from shadda; also cuts mark attachment to bases",
        ("ligature", "mark"),
        "\u064b\u0651",  # fathatan + shadda ccmp ligature
    )
    add(
        "sukun",
        lambda cp: "sukun" if cp == 0x0652 else "rest",
        "Arabic sukun isolated from base letters",
        ("mark",),
        "ب\u0652",  # beh + sukun
    )
    add(
        "lam-ya",
        lambda cp: "lam" if cp == LAM else ("alef-maksura" if cp == 0x0649 else "rest"),
        "Lam and alef maksura separated; breaks the lam-alef-maksura rlig ligature",
        ("ligature",),
        "لى",
    )
    return specs


def _broken_deva(cmap: dict[int, str]) -> list[CollectionSpec]:
    font_key, short = "noto-sans-devanagari", "deva"
    specs: list[CollectionSpec] = []

    def add(slug: str, label_fn, description: str, mechanisms: tuple[str, ...], probe: str) -> None:
        groups: dict[str, list[int]] = {}
        for cp in sorted(cmap):
            groups.setdefault(label_fn(cp), []).append(cp)
        specs.append(_spec(font_key, short, slug, "broken", groups, cmap, description=description, mechanisms=mechanisms, probe=probe))

    VIRAMA, KA, RA = 0x094D, 0x0915, 0x0930
    add(
        "virama",
        lambda cp: "virama" if cp == VIRAMA else "rest",
        "Devanagari virama isolated from consonants; breaks conjunct ligatures",
        ("ligature",),
        "क्ष",
    )
    add(
        "ka",
        lambda cp: "ka" if cp == KA else "rest",
        "Devanagari ka isolated from the rest; breaks ksa/kra and ka + matra marks",
        ("ligature", "mark"),
        "क्ष",
    )
    add(
        "ra",
        lambda cp: "ra" if cp == RA else "rest",
        "Devanagari ra isolated; breaks -ra conjunct ligatures",
        ("ligature",),
        "क्र",
    )
    add(
        "half-consonants",
        lambda cp: "ka-to-na" if 0x0915 <= cp <= 0x0928 else ("ta-to-ha" if 0x0929 <= cp <= 0x0939 else "rest"),
        "Consonants split into two halves with virama in the rest subset",
        ("ligature",),
        "क्ष",
    )
    add(
        "consonants-vs-marks",
        lambda cp: "marks" if _is_deva_mark(cp) else ("consonants" if 0x0915 <= cp <= 0x0939 else "rest"),
        "Devanagari consonants separated from dependent vowel signs and other marks",
        ("mark", "ligature"),
        "क\u0941",  # ka + u matra
    )
    add(
        "vowel-signs",
        lambda cp: "vowel-signs" if (0x093E <= cp <= 0x094C or 0x0962 <= cp <= 0x0963) else "rest",
        "Dependent vowel signs separated from consonants (virama stays with consonants)",
        ("mark",),
        "क\u0941",  # ka + u matra
    )
    add(
        "nukta",
        lambda cp: "nukta" if cp == 0x093C else "rest",
        "Nukta isolated from consonants; breaks nukta ligatures and attachment",
        ("ligature", "mark"),
        "क\u093c",  # ka + nukta
    )
    add(
        "anusvara",
        lambda cp: "anusvara" if cp in (0x0901, 0x0902) else "rest",
        "Anusvara and chandrabindu isolated from base letters",
        ("mark",),
        "क\u0902",  # ka + anusvara
    )
    add(
        "ka-virama",
        lambda cp: "ka-virama" if cp in (KA, VIRAMA) else "rest",
        "Ka and virama kept together but separated from the remaining consonants/marks",
        ("ligature", "mark"),
        "क्ष",
    )
    return specs


def _control_components(relations: RelationSet, cmap: dict[int, str]) -> list[list[int]]:
    """Relation components made safe for controls.

    HarfBuzz inserts U+25CC DOTTED CIRCLE before an isolated combining mark
    when the font has that glyph.  Controls therefore keep every character of
    Unicode category M* in the same subset as U+25CC (when the font has it),
    so a "relation-preserving" control cannot silently strand a mark without
    its dotted-circle fallback.
    """
    components = relation_components(relations, cmap)
    if 0x25CC not in cmap:
        return components
    target_index = next((i for i, comp in enumerate(components) if 0x25CC in comp), None)
    if target_index is None:
        return components
    merged = list(components[target_index])
    others: list[list[int]] = []
    for index, comp in enumerate(components):
        if index == target_index:
            continue
        if any(unicodedata.category(chr(cp)).startswith("M") for cp in comp):
            merged.extend(comp)
        else:
            others.append(comp)
    out = [sorted(merged)] + others
    out.sort(key=lambda comp: (-len(comp), comp[0]))
    return out


def _control_specs(font_key: str, cmap: dict[int, str], relations: RelationSet) -> list[CollectionSpec]:
    short = FONT_SHORT[font_key]
    components = _control_components(relations, cmap)
    multi = [comp for comp in components if len(comp) > 1]
    largest = multi[0] if multi else []
    small = sorted(cp for comp in multi[1:] for cp in comp)
    main_cps = sorted(cp for comp in multi for cp in comp)
    isolated = sorted(cp for comp in components if len(comp) == 1 for cp in comp)
    ascii_isolated = [cp for cp in isolated if cp < 128]
    nonascii_isolated = [cp for cp in isolated if cp >= 128]
    all_cps = sorted(cmap)
    all_ranges = _compact_all_ranges(cmap)
    specs: list[CollectionSpec] = []

    def add(slug: str, subsets: tuple[SubsetSpec, ...], description: str, *, use_original: bool = False) -> None:
        specs.append(
            CollectionSpec(
                config_id=f"control-{short}-{slug}",
                font_key=font_key,
                subsets=subsets,
                kind="control",
                description=description,
                use_original=use_original,
            )
        )

    add("single-original", (), "One @font-face pointing at the unmodified original font", use_original=True)
    add(
        "single-subset-all",
        (SubsetSpec("all", all_ranges, css_omit_range=True),),
        "All cmap characters in one fontTools subset (no CSS split)",
    )
    add(
        "safe-main-isolated",
        partition_specs(font_key, cmap, {"main-relations": main_cps, "isolated": isolated}),
        "Multi-character relation components kept together; relation-free singletons in a second subset",
    )
    add(
        "safe-ascii-isolated",
        partition_specs(font_key, cmap, {"ascii-isolated": ascii_isolated, "rest": [cp for cp in all_cps if cp not in set(ascii_isolated)]}),
        "Relation-free ASCII singletons separated from the rest",
    )
    add(
        "safe-nonascii-isolated",
        partition_specs(font_key, cmap, {"nonascii-isolated": nonascii_isolated, "rest": [cp for cp in all_cps if cp not in set(nonascii_isolated)]}),
        "Relation-free non-ASCII singletons separated from the rest",
    )
    if multi[1:]:
        component_groups = {"main": largest, "small-components": small, "isolated": isolated}
        component_description = "Largest relation component, smaller relation components and singletons in three subsets"
    else:
        component_groups = {"main": main_cps, "ascii-isolated": ascii_isolated, "nonascii-isolated": nonascii_isolated}
        component_description = "Sole relation component (with marks and dotted circle) plus ASCII/non-ASCII singleton subsets"
    add(
        "safe-components",
        partition_specs(font_key, cmap, component_groups),
        component_description,
    )
    add(
        "shadowed-duplicate",
        (SubsetSpec("all-first", all_ranges), SubsetSpec("all-second", all_ranges)),
        "Two identical full-cmap subset faces; the second is shadowed by the first",
    )
    add(
        "unreachable-extra",
        (SubsetSpec("all", all_ranges), SubsetSpec("pua-unreachable", PUA_RANGE)),
        "Full subset plus an unreachable empty face advertising only Private Use Area codepoints",
    )
    add(
        "empty-first-face",
        (SubsetSpec("pua-empty", PUA_RANGE), SubsetSpec("all", all_ranges)),
        "An empty face advertising Private Use Area ranges precedes the full subset; it never matches",
    )
    add(
        "no-unicode-range",
        (SubsetSpec("all", all_ranges, css_omit_range=True), SubsetSpec("pua-shadow", PUA_RANGE, css_omit_range=True)),
        "Two faces without unicode-range descriptors (default full range); first face wins",
    )
    return specs


def _compact_all_ranges(cmap: dict[int, str]) -> tuple[Interval, ...]:
    from .css import ranges_from_codepoints

    return ranges_from_codepoints(cmap)


def build_benchmark_specs(cmaps: dict[str, dict[int, str]], relations: dict[str, RelationSet]) -> list[CollectionSpec]:
    """Return 30 broken and 30 control configurations in deterministic order."""
    broken: list[CollectionSpec] = []
    broken.extend(_broken_noto_sans(cmaps["noto-sans"]))
    broken.extend(_broken_arabic(cmaps["noto-sans-arabic"]))
    broken.extend(_broken_deva(cmaps["noto-sans-devanagari"]))
    controls: list[CollectionSpec] = []
    for font_key in FONT_KEYS:
        controls.extend(_control_specs(font_key, cmaps[font_key], relations[font_key]))
    for spec in broken:
        assert spec.subsets and not spec.use_original
    for spec in controls:
        if not spec.use_original:
            assert spec.subsets
    assert len(broken) == 30, len(broken)
    assert len(controls) == 30, len(controls)
    return broken + controls


__all__ = ["FONT_KEYS", "FONT_SHORT", "FULL_RANGE", "build_benchmark_specs"]
