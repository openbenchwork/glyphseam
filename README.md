# GlyphSeam

[![CI](https://github.com/openbenchwork/glyphseam/actions/workflows/ci.yml/badge.svg)](https://github.com/openbenchwork/glyphseam/actions/workflows/ci.yml)

**Find text that shapes or renders incorrectly because a webfont was split across CSS `unicode-range` subsets.**

Webfont optimization commonly splits one font into several subset files served through `@font-face` rules with `unicode-range`. Every character can remain available while the *relationships* between characters disappear: kerning pairs, mark attachment and ligatures only exist inside one font file. GlyphSeam parses the CSS and subset `cmap` tables, derives candidate sequences from the original font's GPOS/GSUB tables and CSS boundaries, verifies them with real HarfBuzz shaping (and optionally headless Chromium), minimizes the failing text, and emits JSON/CSV/Markdown evidence plus standalone HTML reproductions.

Everything ran locally on CPU with pinned open-source dependencies and pinned open-licensed static fonts. No paid APIs, GPUs, remote font fetching, or services/ports are used.

## Gate result (pre-registered)

Pre-registered criteria and exact thresholds are in [`GATE.md`](GATE.md); the automated check [`experiments/check_gate.py`](experiments/check_gate.py) evaluates them from checked-in evidence and writes [`reports/gate.json`](reports/gate.json).

| Criterion | Threshold | Observed | Result |
|---|---|---|---|
| S1 W3C PFE cross-subset kerning reproduction | `Р.` Δ ≥ 100 units, `Г.` Δ ≥ 50 units (only `x_advance`); Chromium Δ ≥ 5 px, zero noise | `Р.` +130 units / +9.359 px; `Г.` +60 units | **PASS** |
| S2 Detect deliberately broken configurations | ≥ 90% of 30; all 30 probes confirmed; 0 invalid | 30 / 30 (100%); 30 / 30 probes; 0 invalid | **PASS** |
| S3 Confirmed regressions across published font families | ≥ 5 HarfBuzz + deterministic Chromium; ≥ 3 font families | 30 confirmed regressions; 3 families (`noto-sans`, `noto-sans-arabic`, `noto-sans-devanagari`) | **PASS** |
| S4 False positives on intact controls | < 5% for 30 HarfBuzz controls and 12 browser controls | 0 / 30 (0.0%); 0 / 12 (0.0%) | **PASS** |
| K1 Browser rasterization noise | Trigger if noise > 0 or non-deterministic cases | 42 / 42 deterministic; pixel noise max 0 | not triggered |
| K2 Meaningful deployed-collection examples | Trigger if < 50 configs or < 2 confirmed regressions | 60 configs; 30 confirmed regressions | not triggered |
| K3 Existing tool covers both wedge capabilities | Trigger if reviewed tool has both capabilities | 0 of 8 reviewed tools | not triggered |

`all_success_passed = true`, `kill_triggered = false`, **`gate_passed = true`**.

Honest interpretation: the 30 broken configurations are **deliberately constructed** split collections built from three separately published Noto font families pinned by commit and SHA-256. They are confirmed in HarfBuzz and headless Chromium, not bugs discovered on third-party live websites, and all three families come from the Noto project (three distinct published font configurations, not three independent publishers). See [`docs/prior-art.md`](docs/prior-art.md) and [`reports/findings.md`](reports/findings.md).

## Snapshot (2026-12-27)

| Item | Value |
|---|---|
| Pinned fonts | `NotoSans-Regular.ttf`, `NotoSansArabic-Regular.ttf`, `NotoSansDevanagari-Regular.ttf` from `notofonts/noto-fonts@ffebf8c1ee449e544955a7e813c54f9b73848eac` (OFL-1.1, SHA-256 verified) |
| Dependencies | `fonttools==4.69.1`, `uharfbuzz==0.57.0`, `tinycss2==1.5.1`, `brotli==1.2.1`; dev `pytest==9.2.0`, `ruff==0.17.8`; optional `playwright==1.66.1`, `pillow==13.0.0` |
| Runtime | Python 3.12.13, Linux x86_64 (no GPU) |
| Benchmark suite | 30 deliberately broken + 30 intact control configurations (60 total; 128 subset entries with WOFF2 hashes recorded) |
| HarfBuzz detection | **30 / 30 broken detected (100%)**, 30 / 30 probes independently confirmed, **0 / 30 controls flagged (0.0%)**; 3,567 candidate sequences shaped; 2,403 witness sequences (kern 934, mark 1,013, ligature 456) |
| W3C PFE reproduction | Noto Sans `Р.` 743 → 873 units (+130; +9.36 px at 72 px), `Г.` 732 → 792 (+60; +4.32 px); only `x_advance` changes |
| Chromium validation | Playwright Chromium 161.0.8219.4 headless, software rendering, 3 repeats/case: **30 / 30 broken probes browser-visible** (27 width-changed, 30 pixel-changed), **0 / 12 controls flagged**, 42 / 42 deterministic, repeat pixel noise max 0 |
| Standalone repros | 10 checked-in self-contained HTML pages under [`reports/repros/`](reports/repros/) with embedded WOFF2 fonts and before/after Chromium screenshots |
| Tests | **67 passed**: 55 offline, 10 live (pinned fonts + fontTools subsetting + HarfBuzz), 2 browser (Playwright Chromium) |

### W3C PFE reproduction detail

The W3C [Progressive Font Enrichment Evaluation Report](https://www.w3.org/TR/PFE-evaluation/), section 2.8, describes a font split into Latin and Cyrillic static subsets where Cyrillic text using the period from the Latin subset loses kerning. GlyphSeam reproduces that concept with Noto Sans:

| Text | Codepoints | Full advance | Split advance | Delta | Chromium width delta | Fields changed |
|---|---|---:|---:|---:|---:|---|
| `Р.` | U+0420 U+002E | 743 | 873 | **+130 units (+9.36 px @ 72 px)** | +9.359 px, 168 px diff | `x_advance` |
| `Г.` | U+0413 U+002E | 732 | 792 | **+60 units (+4.32 px @ 72 px)** | — | `x_advance` |

See [`reports/repros/broken-notosans-cyr-punct.html`](reports/repros/broken-notosans-cyr-punct.html).

## How it works

1. **CSS + `cmap`** — tinycss2 parses local `@font-face` rules and `unicode-range`; FontTools reads the WOFF2/TTF `cmap`. Coverage reports compare advertised ranges with actual glyphs without expanding huge wildcard ranges.
2. **Relation extraction** — from the original full font: GPOS `PairPos` (formats 1 and 2, Extension unwrapped), GPOS `MarkBasePos`, GPOS `MarkMarkPos`, and GSUB `LigatureSubst`. Presentation-form glyph names are mapped back to base characters via Unicode NFKC so Arabic contextual forms yield typable sequences.
3. **Candidate generation** — relations whose characters fall in different CSS faces become cross-subset candidates, grouped by `(kind, face-index tuple)` and capped deterministically. A small sample of within-subset relations checks subsetter fidelity.
4. **Shaping verification** — HarfBuzz shapes the original full string, then shapes the CSS fallback runs (first matching face per character, concatenated in visual order) with the actual generated WOFF2 subsets. Glyph IDs, clusters, advances and offsets are compared (`retain_gids=True` keeps IDs comparable).
5. **Minimization** — greedy character deletion while the difference persists; trials must remain cross-subset so minimized witnesses stay tied to the CSS boundary.
6. **Deterministic split collections** — `fontTools.subset` builds WOFF2 subsets (and TTF for shaping) reproducibly; `partition_specs` turns character groups into compact CSS ranges.
7. **Browser validation (optional, actually run)** — headless Chromium measures text width, layout bbox and canvas pixels across repeated runs, recording repeat noise and only asserting deterministic differences.
8. **Reporting** — JSON, CSV, Markdown, gate JSON, and standalone HTML reproduction pages embedding fonts and Chromium screenshots.

Full methodology: [`docs/methodology.md`](docs/methodology.md). Findings: [`reports/findings.md`](reports/findings.md). Benchmark tables: [`reports/summary.md`](reports/summary.md).

## Quick start

Requires Python `>=3.11,<4` (tested on 3.12.13) and [`uv`](https://docs.astral.sh/uv/).

```bash
uv sync --extra dev                    # core + test tooling
uv run glyphseam fonts fetch           # download + SHA-256 verify pinned fonts into .runtime/fonts
uv run pytest -q -m "not live and not browser"   # fast offline tests
uv run pytest -q                       # offline + live HarfBuzz; browser tests need extra
```

Browser validation (optional, requires Playwright Chromium and DejaVu fonts):

```bash
uv sync --extra dev --extra browser
uv run playwright install chromium --only-shell
uv run pytest -q -m browser
uv run python experiments/run_experiments.py --with-browser --output-dir reports
uv run python experiments/check_gate.py
```

`experiments/run_experiments.py` regenerates `reports/benchmark.json`, `benchmark.csv`, `summary.md`, `repros/*.html`, and (when the browser report and prior-art matrix are present) `gate.json`. With `--with-browser` it also writes `browser_validation.json` and embeds Chromium screenshots in repro pages. Output is deterministic in this environment.

### CLI

```bash
# Fetch/verify pinned fonts
uv run glyphseam fonts fetch

# Parse @font-face rules / unicode-range from any local CSS
uv run glyphseam parse-css path/to/fonts.css --json

# Compare advertised unicode-range against actual subset cmap coverage
uv run glyphseam coverage path/to/fonts.css --base-dir path/to/dir --json

# Detect cross-subset shaping differences in an existing local CSS collection
uv run glyphseam detect --css path/to/fonts.css --font noto-sans --base-dir path/to/dir --json
#   add --fail-on-difference to exit 1 when a witness is found

# Explore/build the built-in benchmark configurations
uv run glyphseam list-configs
uv run glyphseam build --config-id broken-notosans-cyr-punct --out /tmp/glyphseam-split

# Run benchmark + reports (optionally with Chromium validation)
uv run glyphseam benchmark --output-dir reports --with-browser
```

`detect` only reads local font files referenced by CSS; remote `http(s)` font URLs are never fetched. Supported original font keys are the three pinned Noto fonts; CSS collections may use any locally generated WOFF2/TTF subsets.

### Python API sketch

```python
from glyphseam.collection import FontCollection
from glyphseam.fontio import load_font_file
from glyphseam.fonts import ensure_fonts
from glyphseam.relations import extract_relations
from glyphseam.analysis import detect

full = load_font_file(ensure_fonts(["noto-sans"])["noto-sans"])
collection = FontCollection.from_css(open("split/glyphseam.css").read(), base_dir="split")
result = detect(full, collection, extract_relations(full))
for witness in result.witnesses:
    print(witness.kind, witness.minimal_text, witness.diff.summary())
```

## Built-in benchmark

The suite (`glyphseam/suite.py`) defines 30 broken configurations and 30 intact controls over the three static fonts:

- **Noto Sans (12 broken):** Cyrillic and Latin/Greek kerning split from punctuation, quotes, hyphens, case and Cyrillic vowels; `f`/`fi`/`fl` ligatures; combining marks and ccmp composition.
- **Noto Sans Arabic (9 broken):** lam-alef and lam-alef-forms ligatures (`rlig`), lam-alef-maksura ligature, haraka mark attachment, shadda and sukun splits, tanwin-shadda ccmp mark ligature, Arabic-Indic digit kerning, letters vs marks.
- **Noto Sans Devanagari (9 broken):** virama/consonant conjunct ligatures (`akhn`, `rkrf`, `cjct`), consonant splits, nukta, anusvara, vowel-sign attachment and reordering-adjacent splits.
- **30 controls:** single original font; single full-cmap subset; relation-component-preserving partitions (main vs relation-free isolated singletons, ASCII/non-ASCII isolated, component groups); shadowed duplicate full subset; unreachable empty PUA face; empty first face; two faces with no `unicode-range` descriptor.

Every broken configuration has a human-chosen probe confirmed independently by direct full-vs-split shaping (`30 / 30`). Control partitions keep every character in the same subset as each extracted kerning/mark/ligature partner and (where applicable) U+25CC dotted circle for combining marks.

## Reports and evidence

- [`reports/benchmark.json`](reports/benchmark.json) — full results, subset SHA-256s, probes, headline witnesses with glyph records.
- [`reports/benchmark.csv`](reports/benchmark.csv) — one row per configuration.
- [`reports/summary.md`](reports/summary.md) — generated tables for all 60 configurations.
- [`reports/browser_validation.json`](reports/browser_validation.json) — Chromium widths, bboxes, pixel diffs, repeat noise, CDP font usage.
- [`reports/repros/*.html`](reports/repros/) — 10 standalone repro pages (Cyrillic kerning, Latin case kerning, `fi` ligature, Latin marks, Arabic lam-alef, Arabic marks, Arabic digit kerning, Devanagari virama, vowel sign, nukta).
- [`reports/gate.json`](reports/gate.json) — automated gate outcome and evidence hashes.
- [`reports/findings.md`](reports/findings.md) — narrative findings and limitations.
- [`reports/prior_art.json`](reports/prior_art.json) — bounded prior-art matrix used by kill criterion K3.

Font binaries, subset artifacts and Chromium installs live under ignored `.runtime/`; no binaries are committed.

## Prior art and limitations

Closest prior art and the gap are detailed in [`docs/prior-art.md`](docs/prior-art.md). In short: W3C PFE §2.8 documents the broken-kerning phenomenon; [Google Fonts #10599](https://github.com/google/fonts/issues/10599) reports a deployed Material Symbols `unicode-range` misalignment (open; not reproduced here); [Diffenator2](https://github.com/googlefonts/diffenator2) compares fonts in browsers given specimens; [Font Ranger](https://github.com/doasync/font-ranger) subsets fonts; [Cleome](https://github.com/myakura/cleome/blob/main/docs/architecture-and-rationale.md) analyzes range-vs-coverage gaps; [Google Fonts Slice](https://googlefonts.github.io/slice-web/evidence/) compares positioning/kerning for instancing; `arabic-webfont-subset` (found in targeted search) checks HarfBuzz fidelity of a single subset replacement on supplied site strings. Within this bounded review, none derives boundary-sensitive sequences from GPOS/GSUB + CSS boundaries and verifies a composite `unicode-range` collection in a real browser.

Limitations to keep in mind:

- **Constructed benchmark, not production-site scraping.** The 30 regressions are in deliberately split collections from the three pinned Noto families (all from one project); no live third-party sites were analyzed.
- **Extraction is bounded.** Contextual/chaining GSUB/GPOS (including pre-base matra reordering for Devanagari `ि` and contextual Arabic joining forms), cursive attachment, mark-to-ligature positioning and legacy `kern` tables are not candidate sources. They still execute inside HarfBuzz when a candidate is verified. A split that breaks none of the extracted relation types can be missed (for example isolating only Devanagari U+093F i-matra).
- **Candidates are sampled.** Group caps (`max_per_group=20`, `max_per_kind=320`) and deterministic ranking mean detection reports representative witnesses, not every broken pair. Probes are independent labels and are not fed to the detector.
- **Browser behavior differs from pure run splitting.** Chromium falls back to a system font for a whole grapheme cluster when a base and combining mark land in different `unicode-range` faces. With a normal host font set that includes the same Noto fonts, pixels can look identical even though HarfBuzz run simulation shows offset loss; the validation harness restricts fontconfig to DejaVu so the substitution is visible and reproducible. Six of the 30 broken probes used the DejaVu fallback in Chromium; the rest rendered with subset web fonts. Browser width deltas can differ quantitatively from HarfBuzz run-simulation deltas.
- **HarfBuzz dotted-circle fallback.** An isolated combining mark in a subset lacking U+25CC can shape differently for an implicit reason unrelated to GPOS/GSUB. Controls keep marks with U+25CC, and minimization requires witnesses to remain cross-subset to avoid collapsing to that single-character effect.
- **Scope exclusions:** static fonts only (no variable axes), single-direction short sequences, HarfBuzz defaults, first-declared-face CSS selection, no remote font fetching, no Firefox validation (proposed Week 4, not run), no npm wrapper or PyPI publication (post-release distribution).
- **Browser numbers are environment-specific** (Chromium 161.0.8219.4, FreeType/fontconfig of the host). The checked-in browser evidence is deterministic in this environment; CI browser tests assert structural outcomes (differences, no control false positives, zero noise), while HarfBuzz benchmark/CSV/summary artifacts are expected to regenerate byte-identically.

## Development

```bash
uv sync --extra dev --extra browser
uv run ruff check .
uv run pytest -q
uv run python experiments/run_experiments.py --with-browser --output-dir reports
uv run python experiments/check_gate.py
uv build
```

See [`AGENTS.md`](AGENTS.md) for project rules and pinned state, [`CHANGELOG.md`](CHANGELOG.md) for release notes.

## License

Apache-2.0 for the code (`LICENSE`). The pinned Noto fonts are licensed under the SIL Open Font License 1.1; the upstream license text is included at [`licenses/OFL-Noto.txt`](licenses/OFL-Noto.txt) and is downloaded alongside the fonts.
