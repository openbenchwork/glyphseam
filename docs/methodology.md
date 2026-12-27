# GlyphSeam methodology

This document describes how GlyphSeam derives, verifies and reports cross-subset shaping regressions, and states the scope and limitations of each step.

## 1. Pinned fonts and environment

- **Fonts** (static, hinted TTFs from `notofonts/noto-fonts`, commit `ffebf8c1ee449e544955a7e813c54f9b73848eac`, SIL OFL 1.1):
  - `NotoSans-Regular.ttf` — SHA-256 `b85c38ecea8a7cfb39c24e395a4007474fa5a4fc864f6ee33309eb4948d232d5`, 569,208 bytes (Latin, Greek, Cyrillic).
  - `NotoSansArabic-Regular.ttf` — SHA-256 `ceea25b464a656dc3b26849bab9356740401af62aedf1bfa8b7f0d9b75925b1b`, 240,456 bytes.
  - `NotoSansDevanagari-Regular.ttf` — SHA-256 `385e78e6359a9d88a0f243d53b1209d7548361ba2194e2b9ec779bcaa7e8949d`, 219,212 bytes.
  - License `OFL-Noto.txt` — SHA-256 `0dab92d0544f7b233403f14b84a663bdbfa746982eda629e7f4f9ffe1b036feb`; the license text is also checked in at `licenses/OFL-Noto.txt`.
- Downloads use only commit-pinned `raw.githubusercontent.com` URLs and are accepted only if size and SHA-256 match. Files live under `.runtime/fonts/` (ignored) and are never committed.
- Python packages are pinned in `pyproject.toml` / `uv.lock`: `fonttools==4.69.1`, `uharfbuzz==0.57.0`, `tinycss2==1.5.1`, `brotli==1.2.1`; dev `pytest==9.2.0`, `ruff==0.17.8`; browser extra `playwright==1.66.1`, `pillow==13.0.0`.
- No variable fonts, remote webfont fetching, paid APIs, GPU or persistent services/ports are used.

## 2. CSS, unicode-range and cmap

`glyphseam.css` parses stylesheets with tinycss2:

- Only `@font-face` rules are interpreted. `font-family`, `src` (first `url()`), `font-weight`, `font-style` and `unicode-range` are parsed; other descriptors and non-font-face rules are ignored. Malformed `@font-face` rules raise `CssParseError`.
- `unicode-range` is parsed strictly via tinycss2's `UnicodeRangeToken` into normalized inclusive intervals: wildcards (`U+4??`), single codepoints, ranges and comma lists are merged; reversed/out-of-bounds/malformed lists are rejected. A missing descriptor defaults to `U+0000-10FFFF`.
- **Selection semantics:** faces are considered in stylesheet order; a codepoint is handled by the first face whose `unicode-range` contains it. This models a composite `@font-face` family. No CSS cascade across different families, weights or styles is implemented.
- `FontCollection.from_css` resolves each `src` to a local file (relative to a base directory) or a `data:` URL. `http(s)` font URLs are rejected with an explicit error; GlyphSeam never fetches remote fonts.
- `glyphseam.cmap` compares advertised ranges against actual `cmap` coverage using interval arithmetic only. It reports advertised codepoints, actual cmap codepoints, covered cmap codepoints, advertised codepoints missing from the cmap, and cmap codepoints outside the advertised range. Huge ranges are never enumerated.

WOFF2 fonts are read with FontTools (via `brotli`). Because uharfbuzz does not decode WOFF2 itself, `glyphseam.fontio` decompresses WOFF2 to sfnt bytes with FontTools (`recalcTimestamp=False`) before handing them to HarfBuzz; this matches browser-side decompression before shaping.

## 3. Shaping relations extracted from the original font

`glyphseam.relations.extract_relations` traverses the full font's tables (unwrapping GSUB Extension type 7 and GPOS Extension type 9):

| Mechanism | Table / lookup | Extracted data |
|---|---|---|
| Kerning / pair positioning | GPOS `PairPos`, lookup type 2, format 1 (explicit pairs) and format 2 (class pairs) | Non-zero `Value1`/`Value2` records; reports first non-zero field (`XAdvance`, `YAdvance`, `XPlacement`, `YPlacement`), lookup index and feature tags |
| Mark-to-base attachment | GPOS `MarkBasePos`, type 4 | Anchors that have a non-empty anchor class for at least one mark; marks grouped by anchor class with non-null mark anchors |
| Mark-to-mark attachment | GPOS `MarkMarkPos`, type 6 | Mark1 (positioned mark) records by class, Mark2 (preceding anchor mark) coverage with non-null anchors; candidate text order is anchor + positioned mark |
| Ligature substitution | GSUB `LigatureSubst`, type 4 | First glyph + component glyph sequence, ligature glyph, lookup and features |

Glyph names are mapped to single characters via the best Unicode `cmap` (presentation forms and variation selectors excluded). Glyphs without a direct cmap entry are resolved from `uniXXXX` / `uXXXXX` names; Arabic presentation-form codepoints are decomposed with Unicode NFKC, so contextual-form components such as `uniFEDF` (lam initial form) map back to `ل`. Only sequences whose components each map to one character are kept as typable candidates.

Deliberately **not** extracted as candidate sources (though they still run inside HarfBuzz during verification): contextual/chaining GSUB/GPOS lookups, single/alternate substitutions and contextual joining forms (Arabic `init/medi/fina/isol`), pre-base matra reordering, cursive attachment (GPOS type 3), mark-to-ligature attachment (type 5), legacy `kern` tables, and `MATH`/`BASE`.

In the pinned fonts the extractor finds:

| Font | PairPos pairs | Ligature rules | Mark rules | Mark pairs |
|---|---:|---:|---:|---:|
| Noto Sans | 35,420 | 198 | 5 | 463,720 |
| Noto Sans Arabic | 99 | 28 | 3 | 25,740 |
| Noto Sans Devanagari | 0 | 273 | 4 | 1,278 |

## 4. Candidate generation

`generate_candidates(collection, relations)` derives text sequences from relations:

- **Kern:** `left + right`; **ligature:** component characters in order; **mark:** anchor + mark from `MarkRule` classes.
- Each candidate's per-character face indices are computed with the collection's CSS selection. It is cross-subset when the characters map to more than one face (including uncovered `None`).
- Candidates are bucketed by `(kind, face-index tuple)`. Kerning buckets are ranked by `|value|` descending then text; ligatures by length descending then text. Mark pairs are consumed lazily in rule/anchor/mark order and the first candidates filling each bucket are kept. When every possible `(anchor face, mark face)` mark bucket is full, iteration stops early.
- Limits: `max_per_group=20` for cross-subset buckets, `max_within_per_group=3` for within-subset buckets, `max_per_kind=320`.
- A small sample of within-subset relations is included to catch subsetter-induced regressions inside a single run; `--cross-only` disables it.
- Ordering is deterministic: kind (kern, mark, ligature), cross-subset before within-subset, then face-index tuple.

This is a bounded, representative candidate set, not exhaustive enumeration of all separated pairs (which include hundreds of thousands of base-mark combinations).

## 5. Deterministic split-collection generation

`glyphseam.subsets` builds collections from the original pinned font with `fontTools.subset`:

- `retain_gids=True` keeps original glyph IDs for retained glyphs so shaping records from subsets and the full font are directly comparable.
- `layout_features=["*"]`, `layout_scripts=["*"]`, `name_IDs=["*"]`, `name_languages=["*"]` keep layout and naming tables.
- `notdef_outline=True`, `hinting=False` (smaller deterministic WOFF2; browser harness disables hinting), `recalc_timestamp=False`.
- Each subset keeps exactly the original cmap codepoints inside its CSS ranges. Characters are never dropped from the collection: the benchmark partitions all original cmap codepoints into subsets.
- Output is saved as TTF for HarfBuzz and re-loaded with `TTFont(..., recalcTimestamp=False)` before WOFF2 compression, then saved as WOFF2. `recalcTimestamp=False` is essential: FontTools otherwise rewrites `head.modified` to the current time, making WOFF2 hashes time-dependent.
- Artifacts are cached under `.runtime/cache/subsets/<font_key>/<sha256(font pin + ranges + pipeline version)>` as `.ttf`, `.woff2` and metadata JSON; cache reuse never changes bytes because the pipeline is deterministic.
- `partition_specs` converts a character partition to compact `unicode-range` intervals, merging adjacent intervals only across gaps that contain no available cmap codepoint from another group.

`glyphseam build` and benchmark code write generated fonts + CSS, while the analysis collection loads the WOFF2 files through FontTools to exercise the deployed format.

## 6. Shaping simulation and comparison

`shape_text(font, text)` uses uharfbuzz with HarfBuzz default features, `guess_segment_properties()`, and UTF codepoint clusters (verified: `é.` yields clusters 0 and 1).

`shape_collection(collection, text)` simulates CSS fallback:

1. Assign each character the first matching face (`None` if uncovered).
2. Group consecutive characters with the same face into runs; shape each run with that face's font.
3. Offset run clusters by the run's start index in the whole string.
4. Order runs visually: LTR logical order, RTL reversed run order. Direction and script come from HarfBuzz's segment guess on the whole text using a collection font.

Records contain glyph ID, cluster, x/y advance and x/y offset. `compare_shapings` reports a difference when any tuple field or glyph count differs, summarising advance delta, glyph-count delta, first mismatch index, changed fields and coverage gaps. No rasterization is involved at this stage.

This simulation is single-direction and models per-run shaping. Real Chromium adds grapheme-cluster fallback and layout behavior that can differ quantitatively, which is why browser validation is separate.

## 7. Minimization

`minimize_sequence` greedily deletes single characters while the full-vs-split difference persists. For candidates that were cross-subset, a deletion is accepted only if the shorter text still spans at least two faces. Without that constraint, combining-mark candidates in subsets lacking U+25CC collapse to a lone mark whose HarfBuzz shaping differs because HarfBuzz's automatic dotted-circle insertion has no glyph to use. Requiring cross-subset witnesses keeps minimized sequences tied to the CSS boundary (for example `ffi` → `fi`, `कं` staying `कं`). Minimized witnesses with equal `(minimal_text, kind)` are deduplicated.

## 8. Benchmark suite: 30 broken + 30 controls

All configurations are partitions of every cmap codepoint in one pinned font, so every character remains available. Definitions live in `src/glyphseam/suite.py`; a broken configuration additionally carries a human probe text that is shaped independently as a label check and is not used by candidate generation.

**Broken (30):**

- Noto Sans (12): Cyrillic vs rest; Cyrillic vs quotes; Cyrillic vs hyphen/dashes; Cyrillic upper vs lower; Cyrillic vowels vs consonants; ASCII letters vs ASCII punctuation/digits; Latin vs quotes; Latin vs hyphen/dashes; ASCII upper vs lower; `f` isolated (fi/fl/ff/ffi/ffl ligatures); Latin letters vs combining diacritics U+0300–036F (mark positioning and ccmp); Greek vs punctuation.
- Noto Sans Arabic (9): lam isolated (lam-alef ligatures); lam vs alef forms vs rest; Arabic combining marks vs rest; shadda isolated; Arabic-Indic digits split (kerning); Arabic letters vs marks vs rest; tanwin/vowel marks vs shadda (ccmp mark ligature and marks); sukun isolated; lam vs alef maksura (lam-alef-maksura ligatures).
- Noto Sans Devanagari (9): virama isolated; `क` isolated; `र` isolated; consonants split into two halves; consonants vs marks; dependent vowel signs U+093E–094C vs rest; nukta isolated; anusvara/chandrabindu isolated; `क` + virama kept together vs rest.

**Controls (30, ten per font):**

1. Single face pointing at the unmodified original font.
2. Single fontTools subset containing all cmap characters, no CSS split.
3. Relation-component-preserving partition: multi-character relation components vs isolated singletons.
4. ASCII isolated singletons vs rest.
5. Non-ASCII isolated singletons vs rest.
6. Component groups: largest component, smaller multi-character components, isolated singletons (for Devanagari, whose marks and U+25CC merge into one component, main component vs ASCII/non-ASCII singletons).
7. Two identical full-cmap subset faces where the second is shadowed by the first.
8. Full subset plus unreachable empty face advertising only Private Use Area `U+E000-F8FF`.
9. Empty PUA face first, then full subset (first face never matches a real cmap codepoint).
10. Two faces with no `unicode-range` descriptor (default full range, first wins), second shadowed.

Control components are computed from extracted relations (kerning union, ligature hyperedges, mark class cliques) and then, because the fonts contain U+25CC, every component containing a Unicode `M*` character is merged with the dotted-circle component. This discovered edge case is discussed in findings: without it, splitting U+0903 (Devanagari visarga) from U+25CC produced a real single-character shaping difference due to HarfBuzz's dotted-circle fallback, not a GPOS/GSUB relation.

## 9. Headless Chromium validation

`glyphseam.browser` uses Playwright with Chromium (161.0.8219.4 in the pinned `playwright==1.66.1`) launched headless with `--disable-gpu`, `--disable-lcd-text`, `--font-render-hinting=none`, `--force-color-profile=srgb` and related deterministic flags. One browser/page is used at a time; each case is set as a standalone HTML document with WOFF2 fonts embedded as `data:` URLs (72 px text on a fixed 520×150 white canvas).

**Fontconfig restriction.** Chromium falls back to a system font for the whole grapheme cluster when a base character and a combining mark belong to different `unicode-range` faces. On a host with Noto Sans Arabic/Devanagari installed, the fallback can match the original webfont pixel-for-pixel and hide the regression. The harness writes a fontconfig file exposing only DejaVu fonts (found at `/usr/share/fonts/truetype/dejavu` or via `fc-match`; override with `GLYPHSEAM_DEJAVU_DIR`), so fallback is deterministic DejaVu rather than an installed copy of the tested font.

**Measurements (3 repeats per sample):**

- DOM Range and element widths/heights and bbox relative to canvas.
- Screenshot of each fixed canvas, compared with Pillow: per-pixel maximum RGB channel difference via channel-wise `lighter`; counts `pixels_any`, `pixels_gt8`, `max_diff`, diff bbox, fraction.
- Repeat noise: baseline-vs-baseline and split-vs-split screenshot diffs; width/bbox repeat equality.
- CDP `CSS.getPlatformFontsForNode` records whether baseline/split used custom web fonts or system fallback.
- `deterministic` requires equal widths, equal bboxes, identical repeat pixel diff metrics and zero repeat noise.
- `browser_visible_difference` is true when width, layout bbox or pixel differences exceed thresholds (0.01 px / above repeat noise) in every repeat.

Cases: all 30 broken probe sequences plus 12 controls (single-original, single-subset-all, safe-main-isolated, safe-components for each font) = 42 cases. Screenshots for the 10 curated repro probes are embedded in `reports/repros/*.html` as data URLs; PNG files also exist under `.runtime/browser/` and are not committed.

The browser run requires Playwright Chromium and DejaVu fonts; it is optional for core detection and marked as a separate `browser` test/CI job.

## 10. Gate and reproducibility

`experiments/check_gate.py` reads `reports/benchmark.json`, `reports/browser_validation.json` and `reports/prior_art.json`, computes S1–S4 and K1–K3 from the observed values, records evidence SHA-256 hashes and writes `reports/gate.json`. Thresholds match `GATE.md`. The script exits non-zero when the gate fails. `tests/test_gate.py` recomputes the checked-in gate and mutates synthetic copies of the evidence to verify each failure/trigger path, so the gate cannot pass from hardcoded outputs.

`experiments/run_experiments.py --with-browser --output-dir reports` regenerates reports; running it twice in the documented environment produced byte-identical `benchmark.json`, `benchmark.csv`, `summary.md`, `browser_validation.json`, `gate.json`, and all 10 repro HTML pages. Cross-environment browser pixel counts may differ because FreeType/Chromium builds differ; HarfBuzz benchmark evidence and gate structure are the stable cross-environment checks.

## 11. What was and was not run

Run locally:

- Pinned-font fetch/verify, FontTools extraction, fontTools subsetting and WOFF2 generation, HarfBuzz shaping for all 60 configurations, all tests (54 offline, 10 live, 2 browser), full 42-case Chromium validation, screenshot capture, gate evaluation.

Not run:

- Firefox validation (mentioned in the five-week proposal, not part of this v0.1.0 implementation).
- Analysis of live third-party web pages or deployed CDN stylesheets.
- Variable-font instancing/axes, remote font downloading, legacy `kern` table extraction, contextual/chaining candidate extraction.
- PyPI publication, npm wrapper, automatic GitHub integration, or upstream issue/PR filing.
