"""Run the GlyphSeam benchmark suite and assemble JSON-ready evidence."""

from __future__ import annotations

import importlib.metadata
import platform
from dataclasses import dataclass, field

from . import __version__
from .analysis import DetectionResult, Witness, detect, shape_and_compare
from .browser import BrowserCase
from .fontio import LoadedFont, load_font_file
from .fonts import FONT_PINS, NOTO_COMMIT, ensure_fonts
from .relations import RelationSet, extract_relations
from .repro import ReproSpec
from .shaping import ShapingDiff, ShapingResult
from .subsets import BuiltCollection, CollectionSpec, build_collection
from .suite import FONT_KEYS, build_benchmark_specs

DEFAULT_MAX_PER_GROUP = 20
DEFAULT_MAX_PER_KIND = 320
REPRO_CONFIG_IDS: tuple[str, ...] = (
    "broken-notosans-cyr-punct",
    "broken-notosans-latin-case",
    "broken-notosans-f-ligatures",
    "broken-notosans-latin-marks",
    "broken-arabic-lam-alef",
    "broken-arabic-marks",
    "broken-arabic-digit-kerning",
    "broken-deva-virama",
    "broken-deva-consonants-vs-marks",
    "broken-deva-nukta",
)
REPRO_TITLES = {
    "broken-notosans-cyr-punct": "W3C PFE style Cyrillic + period kerning loss",
    "broken-notosans-latin-case": "Uppercase/lowercase kerning across a unicode-range split",
    "broken-notosans-f-ligatures": "fi ligature broken by isolating f",
    "broken-notosans-latin-marks": "Combining mark attachment lost when letters and marks are split",
    "broken-arabic-lam-alef": "Arabic lam-alef ligature broken across subsets",
    "broken-arabic-marks": "Arabic haraka positioning lost across subsets",
    "broken-arabic-digit-kerning": "Arabic-Indic digit kerning cut by a digit subset",
    "broken-deva-virama": "Devanagari conjunct broken when virama is isolated",
    "broken-deva-consonants-vs-marks": "Devanagari vowel sign detached from its consonant",
    "broken-deva-nukta": "Devanagari nukta ligature lost when nukta is isolated",
}
BROWSER_CONTROL_SUFFIXES: tuple[str, ...] = (
    "single-original",
    "single-subset-all",
    "safe-main-isolated",
    "safe-components",
)
CONTROL_TEXTS = {
    "noto-sans": "To Р. fi",
    "noto-sans-arabic": "لا بَ ٨٧",
    "noto-sans-devanagari": "क्ष कु",
}


@dataclass
class ConfigOutcome:
    spec: CollectionSpec
    built: BuiltCollection
    detection: DetectionResult
    probe_full: ShapingResult | None = None
    probe_split: ShapingResult | None = None
    probe_diff: ShapingDiff | None = None
    headline: Witness | None = None


@dataclass
class BenchmarkRun:
    environment: dict
    full_fonts: dict[str, LoadedFont]
    relations: dict[str, RelationSet]
    outcomes: list[ConfigOutcome]
    parameters: dict = field(default_factory=dict)
    full_woff2: dict[str, bytes] = field(default_factory=dict)

    def by_id(self) -> dict[str, ConfigOutcome]:
        return {outcome.spec.config_id: outcome for outcome in self.outcomes}


def environment_info() -> dict:
    def _version(distribution: str) -> str:
        try:
            return importlib.metadata.version(distribution)
        except importlib.metadata.PackageNotFoundError:
            return "not-installed"

    return {
        "glyphseam": __version__,
        "python": platform.python_version(),
        "platform": f"{platform.system()} {platform.machine()}",
        "fonttools": _version("fonttools"),
        "uharfbuzz": _version("uharfbuzz"),
        "tinycss2": _version("tinycss2"),
        "brotli": _version("brotli"),
        "noto_fonts_commit": NOTO_COMMIT,
        "fonts": {
            key: {
                "title": pin.title,
                "filename": pin.filename,
                "url": pin.url,
                "sha256": pin.sha256,
                "bytes": pin.size,
                "license": pin.license,
            }
            for key, pin in FONT_PINS.items()
        },
    }


def _probe_assignment(built: BuiltCollection, text: str) -> list[dict]:
    indices = built.collection.face_indices(text)
    labels = (
        ["original"]
        if built.spec.use_original or not built.artifacts
        else [subset.name for subset in built.spec.subsets]
    )
    rows = []
    for char, index in zip(text, indices):
        rows.append(
            {
                "char": char,
                "codepoint": f"U+{ord(char):04X}",
                "face_index": index,
                "subset": "uncovered" if index is None else labels[index],
                "unicode_range": "uncovered" if index is None else built.faces[index].ranges_text,
            }
        )
    return rows


def choose_headline_witness(detection: DetectionResult, probe: str | None) -> Witness | None:
    witnesses = detection.witnesses
    if not witnesses:
        return None
    if probe is not None:
        for witness in witnesses:
            if witness.minimal_text == probe:
                return witness
    return sorted(
        witnesses,
        key=lambda w: (
            not w.cross_subset,
            -(abs(w.diff.advance_delta) + 1000 * abs(w.diff.glyph_count_delta)),
            w.kind,
            w.minimal_text,
        ),
    )[0]


def run_benchmark(
    *,
    max_per_group: int = DEFAULT_MAX_PER_GROUP,
    max_per_kind: int = DEFAULT_MAX_PER_KIND,
    include_within: bool = True,
    minimize: bool = True,
    use_cache: bool = True,
    font_keys: tuple[str, ...] = FONT_KEYS,
    progress=None,
) -> BenchmarkRun:
    """Build every suite collection and detect shaping differences."""
    paths = ensure_fonts(list(font_keys))
    full_fonts = {key: load_font_file(paths[key]) for key in font_keys}
    relations = {key: extract_relations(full_fonts[key]) for key in font_keys}
    cmaps = {key: full_fonts[key].cmap for key in font_keys}
    specs = build_benchmark_specs(cmaps, relations)
    full_woff2 = {}
    outcomes: list[ConfigOutcome] = []
    for spec in specs:
        built = build_collection(spec, full_fonts[spec.font_key], FONT_PINS[spec.font_key].sha256, use_cache=use_cache)
        detection = detect(
            full_fonts[spec.font_key],
            built.collection,
            relations[spec.font_key],
            max_per_group=max_per_group,
            max_per_kind=max_per_kind,
            include_within=include_within,
            minimize=minimize,
        )
        probe_full = probe_split = probe_diff = None
        if spec.probe is not None:
            probe_full, probe_split, probe_diff = shape_and_compare(
                full_fonts[spec.font_key], built.collection, spec.probe
            )
        outcome = ConfigOutcome(
            spec=spec,
            built=built,
            detection=detection,
            probe_full=probe_full,
            probe_split=probe_split,
            probe_diff=probe_diff,
            headline=choose_headline_witness(detection, spec.probe),
        )
        outcomes.append(outcome)
        if progress is not None:
            progress(outcome)
    environment = environment_info()
    environment["fonts"] = {key: environment["fonts"][key] for key in font_keys}
    return BenchmarkRun(
        environment=environment,
        full_fonts=full_fonts,
        relations=relations,
        outcomes=outcomes,
        parameters={
            "max_per_group": max_per_group,
            "max_per_kind": max_per_kind,
            "include_within": include_within,
            "minimize": minimize,
            "candidate_sources": ["GPOS PairPos", "GPOS MarkBasePos", "GPOS MarkMarkPos", "GSUB LigatureSubst"],
        },
        full_woff2=full_woff2,
    )


def benchmark_summary(run: BenchmarkRun) -> dict:
    broken = [o for o in run.outcomes if o.spec.kind == "broken"]
    controls = [o for o in run.outcomes if o.spec.kind == "control"]
    broken_detected = sum(1 for o in broken if o.detection.detected)
    broken_probes_valid = sum(1 for o in broken if o.probe_diff is not None)
    controls_flagged = [o.spec.config_id for o in controls if o.detection.detected]
    missed = [o.spec.config_id for o in broken if not o.detection.detected]
    invalid_probes = [o.spec.config_id for o in broken if o.probe_diff is None]
    by_font: dict[str, dict] = {}
    for key in FONT_KEYS:
        font_broken = [o for o in broken if o.spec.font_key == key]
        font_controls = [o for o in controls if o.spec.font_key == key]
        by_font[key] = {
            "broken": len(font_broken),
            "broken_detected": sum(1 for o in font_broken if o.detection.detected),
            "controls": len(font_controls),
            "controls_flagged": sum(1 for o in font_controls if o.detection.detected),
        }
    witness_kinds: dict[str, int] = {}
    for outcome in run.outcomes:
        for witness in outcome.detection.witnesses:
            witness_kinds[witness.kind] = witness_kinds.get(witness.kind, 0) + 1
    return {
        "broken_total": len(broken),
        "broken_detected": broken_detected,
        "broken_detection_rate": broken_detected / len(broken) if broken else 0.0,
        "broken_probes_confirmed": broken_probes_valid,
        "broken_invalid_probes": invalid_probes,
        "missed_broken": missed,
        "controls_total": len(controls),
        "controls_flagged": len(controls_flagged),
        "false_positive_rate": len(controls_flagged) / len(controls) if controls else 0.0,
        "false_positive_ids": controls_flagged,
        "by_font": by_font,
        "witness_kinds": witness_kinds,
        "candidates_tested_total": sum(o.detection.candidates_tested for o in run.outcomes),
    }


def w3c_pfe_reproduction(run: BenchmarkRun) -> dict:
    outcome = run.by_id().get("broken-notosans-cyr-punct")
    if outcome is None:
        return {}
    full = run.full_fonts["noto-sans"]
    units_per_em = int(full.ttf["head"].unitsPerEm)
    examples = []
    for text in ("Р.", "Г."):
        full_result, split_result, diff = shape_and_compare(full, outcome.built.collection, text)
        examples.append(
            {
                "text": text,
                "codepoints": [f"U+{ord(ch):04X}" for ch in text],
                "assignment": _probe_assignment(outcome.built, text),
                "advance_full_units": full_result.advance,
                "advance_split_units": split_result.advance,
                "advance_delta_units": None if diff is None else diff.advance_delta,
                "advance_delta_px_at_72": None
                if diff is None
                else round(diff.advance_delta * 72 / units_per_em, 3),
                "units_per_em": units_per_em,
                "glyph_count_delta": None if diff is None else diff.glyph_count_delta,
                "fields_changed": [] if diff is None else list(diff.fields_changed),
                "full_glyphs": [full.glyph_name(g.gid) for g in full_result.glyphs],
                "split_glyphs": [full.glyph_name(g.gid) for g in split_result.glyphs],
            }
        )
    return {
        "reference": "W3C Progressive Font Enrichment: Evaluation Report (2020), section 2.8 'Failure: Difficulty with subsetting'",
        "url": "https://www.w3.org/TR/PFE-evaluation/",
        "config_id": outcome.spec.config_id,
        "description": outcome.spec.description,
        "examples": examples,
    }


def config_to_dict(outcome: ConfigOutcome, names: LoadedFont | None = None, *, include_css: bool = True) -> dict:
    spec = outcome.spec
    built = outcome.built
    subsets = []
    if not spec.use_original:
        for index, (subset, artifact) in enumerate(zip(spec.subsets, built.artifacts)):
            subsets.append(
                {
                    "name": subset.name,
                    "ranges_text": built.faces[index].ranges_text,
                    "ranges": [list(item) for item in subset.ranges],
                    "cmap_codepoints": artifact.cmap_codepoints,
                    "woff2_bytes": artifact.woff2_size,
                    "woff2_sha256": artifact.woff2_sha256,
                    "ttf_bytes": artifact.ttf_size,
                    "ttf_sha256": artifact.ttf_sha256,
                }
            )
    detection = outcome.detection
    minimal_sequences = []
    seen = set()
    for witness in detection.witnesses:
        key = (witness.minimal_text, witness.kind)
        if key in seen:
            continue
        seen.add(key)
        minimal_sequences.append(
            {
                "text": witness.minimal_text,
                "codepoints": [f"U+{ord(ch):04X}" for ch in witness.minimal_text],
                "kind": witness.kind,
                "advance_delta": witness.diff.advance_delta,
                "glyph_count_delta": witness.diff.glyph_count_delta,
                "fields_changed": list(witness.diff.fields_changed),
                "cross_subset": witness.cross_subset,
            }
        )
        if len(minimal_sequences) >= 12:
            break
    headline_dict = None
    if outcome.headline is not None:
        # Glyph names use the full font's glyph order; subset fonts retain GIDs.
        headline_dict = outcome.headline.as_dict(names)
    entry = {
        "id": spec.config_id,
        "kind": spec.kind,
        "font": spec.font_key,
        "description": spec.description,
        "mechanisms": list(spec.mechanisms),
        "probe": spec.probe,
        "use_original": spec.use_original,
        "subsets": subsets,
        "css": built.css if include_css else None,
        "probe_check": None,
        "detection": {
            "candidates_tested": detection.candidates_tested,
            "candidates_by_kind": detection.candidates_by_kind,
            "witnesses": len(detection.witnesses),
            "detected": detection.detected,
            "minimal_sequences": minimal_sequences,
        },
        "headline_witness": headline_dict,
    }
    if spec.probe is not None:
        entry["probe_check"] = {
            "text": spec.probe,
            "codepoints": [f"U+{ord(ch):04X}" for ch in spec.probe],
            "assignment": _probe_assignment(built, spec.probe),
            "diff": None if outcome.probe_diff is None else outcome.probe_diff.summary(),
            "full_glyphs": None
            if outcome.probe_full is None
            else outcome.probe_full.to_dict(names)["glyphs"],
            "split_glyphs": None
            if outcome.probe_split is None
            else outcome.probe_split.to_dict(names)["glyphs"],
            "split_runs": None
            if outcome.probe_split is None
            else outcome.probe_split.to_dict()["runs"],
        }
    return entry


def benchmark_to_json(run: BenchmarkRun) -> dict:
    summary = benchmark_summary(run)
    return {
        "meta": {
            "generator": "experiments/run_experiments.py",
            "environment": run.environment,
            "parameters": run.parameters,
            "notes": [
                "Detection is HarfBuzz shaping of the original full font versus simulated CSS unicode-range fallback runs using the generated WOFF2 subsets (decompressed with FontTools for HarfBuzz).",
                "Glyph IDs are comparable because subset fonts are built with fontTools retain_gids=True.",
                "Subset fonts, CSS and HTML are regenerated deterministically; font binaries live under .runtime and are not committed.",
                "Browser measurements are recorded separately in browser_validation.json.",
            ],
        },
        "summary": summary,
        "w3c_pfe_reproduction": w3c_pfe_reproduction(run),
        "configs": [
            config_to_dict(outcome, run.full_fonts[outcome.spec.font_key]) for outcome in run.outcomes
        ],
    }


def build_browser_cases(run: BenchmarkRun) -> list[BrowserCase]:
    """All 30 broken probe cases plus 12 controls (4 per font)."""
    cases: list[BrowserCase] = []
    for outcome in run.outcomes:
        if outcome.spec.kind == "broken":
            if outcome.spec.probe is None:
                continue
            cases.append(
                BrowserCase(
                    case_id=f"probe:{outcome.spec.config_id}",
                    config_id=outcome.spec.config_id,
                    kind="broken",
                    text=outcome.spec.probe,
                    built=outcome.built,
                    full_font=run.full_fonts[outcome.spec.font_key],
                )
            )
    for key in FONT_KEYS:
        text = CONTROL_TEXTS[key]
        for suffix in BROWSER_CONTROL_SUFFIXES:
            config_id = f"control-{_short(key)}-{suffix}"
            outcome = run.by_id().get(config_id)
            if outcome is None:
                continue
            cases.append(
                BrowserCase(
                    case_id=f"control:{config_id}",
                    config_id=config_id,
                    kind="control",
                    text=text,
                    built=outcome.built,
                    full_font=run.full_fonts[key],
                )
            )
    return cases


def _short(font_key: str) -> str:
    from .suite import FONT_SHORT

    return FONT_SHORT[font_key]


def build_repro_specs(run: BenchmarkRun) -> list[ReproSpec]:
    by_id = run.by_id()
    specs: list[ReproSpec] = []
    for config_id in REPRO_CONFIG_IDS:
        outcome = by_id.get(config_id)
        if outcome is None or outcome.spec.probe is None:
            continue
        specs.append(
            ReproSpec(
                case_id=f"probe:{config_id}",
                config_id=config_id,
                title=REPRO_TITLES.get(config_id, config_id),
                description=outcome.spec.description,
                text=outcome.spec.probe,
                built=outcome.built,
                full_font=run.full_fonts[outcome.spec.font_key],
                kind="broken",
            )
        )
    return specs
