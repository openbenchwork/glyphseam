# Prior art and positioning (bounded review, 2026-12-27)

GlyphSeam sits between webfont subsetting, font QA/comparison, and font-engineering analysis. Font tooling is crowded; this review records what the proposal's cited prior art already does and which narrow combination is not covered by the tools reviewed. The machine-readable matrix used by gate kill criterion K3 is [`reports/prior_art.json`](../reports/prior_art.json).

**Review scope and caveat:** this is a bounded review of the proposal's citations plus two targeted web searches ("webfont unicode-range subset kerning broken detect tool browser HarfBuzz" and "font subsetting unicode-range kerning test strings GPOS GSUB boundary tool"). It is not a systematic review. Absence of a covering tool is not proof that none exists; capability flags for search-discovered tools are judged from public README/descriptions and have not been audited in source.

## The two-part wedge

1. **Boundary-sensitive sequence generation:** derive character sequences from the original font's shaping tables (GPOS kerning, mark positioning, GSUB ligatures) *and* the CSS `unicode-range` boundaries of a split collection.
2. **Deployed-collection verification:** verify the actual composite `@font-face` collection (one family, multiple `unicode-range` faces) in real browsers, comparing with the original full font.

## Proposal-cited prior art

| Work | What it does | Generates boundary sequences (GPOS/GSUB + CSS)? | Verifies composite unicode-range collection in browser? | Notes |
|---|---|---|---|---|
| [W3C Progressive Font Enrichment: Evaluation Report](https://www.w3.org/TR/PFE-evaluation/) (2020) | Evaluates progressive font enrichment approaches; §2.8 "Failure: Difficulty with subsetting" documents lost kerning between Cyrillic characters and punctuation from a Latin subset, and shaping failures when shared characters are split across subsets. | No (evaluation report) | No | Directly motivates the W3C reproduction (S1). GlyphSeam reproduces the §2.8 kerning concept with Noto Sans (`Р.` +130 units, `Г.` +60 units) and Chrome (+9.359 px for `Р.`). |
| [Google Fonts issue #10599](https://github.com/google/fonts/issues/10599) (open, 2026-06-06) | Reports that served Material Symbols `icon_names` `@font-face` rules carried a `unicode-range` covering ligature input characters but omitting icons' PUA codepoints, causing ~3.5 px downward misalignment at 24 px in Chromium and failing codepoint-addressed icons. | No (bug report) | No | A concrete deployed `unicode-range` regression, but not a general detector. GlyphSeam does not include Material Symbols; this issue is prior-art context, not reproduced or independently confirmed here. |
| [Diffenator2](https://github.com/googlefonts/diffenator2) | Font-family comparison with HTML specimens, browser screenshots and bitmap/outline diffs. | No | No | Powerful when texts/specimens are supplied and whole font builds are compared. Does not derive candidates from GPOS/GSUB+Css boundaries or model a composite `unicode-range` family (base and mark in different faces). |
| [Font Ranger](https://github.com/doasync/font-ranger) | Generates Unicode-range based webfont subsets. | No | No | Subsetting producer, not a shaping-regression detector. |
| [Cleome design docs](https://github.com/myakura/cleome/blob/main/docs/architecture-and-rationale.md) | Analyzes discrepancies between advertised Unicode ranges and actual Japanese font coverage. | No | No | Coverage-oriented analysis; does not cover cross-subset shaping relations in browsers. |
| [Google Fonts Slice evidence](https://googlefonts.github.io/slice-web/evidence/) | Automated positioning/kerning comparisons for font instancing/slicing evidence. | No | No | Static comparison evidence for instancing, not CSS unicode-range collection verification in a browser. |

## Related tools found in targeted searches

| Tool | What it does | Gap relative to GlyphSeam |
|---|---|---|
| [`arabic-webfont-subset`](https://github.com/Revaluar/arabic-webfont-subset) | Subsets a font and shapes strings already rendered by a site with HarfBuzz against the original font; fails if glyph IDs/advances/offsets differ, keeping the original. | Closest functional neighbor found. It checks single-font replacement on supplied strings and does not generate boundary-sensitive candidates from GPOS/GSUB+CSS or verify a multi-face `unicode-range` collection in a browser. Assessment from public README, not source audit. |
| [`font-fallback-audit`](https://github.com/stqnbapxao-source/font-fallback-audit) | Parses cmap + CSS `@font-face` `unicode-range` against locale character sets; reports missing glyphs/range exclusions; related CDP fallback diagnostics. | Coverage/fallback focused; does not derive sequences from kerning/mark/ligature relationships crossing subset boundaries. Assessment from public descriptions, not source audit. |
| [glyphhanger](https://github.com/zachleat/glyphhanger), [Font Splitter](https://github.com/VdustR/font-splitter), `pyftsubset`/`hb-subset`, FontPivot/DevTools subsetters | Subset fonts, compute used unicode ranges / CSS, produce WOFF/WOFF2. | Producers or coverage utilities; no relation-aware boundary test generation or browser verification of the resulting collection. |
| HarfBuzz subset-fidelity checks (e.g., `arabic-webfont-subset`) / Diffenator2 / Slice | Single-file A/B shaping or visual diffs. | Useful verification engines, but do not solve "which strings cross this CSS partition in a way that loses shaping relationships?" |

## What is honestly novel here (within the bounded review)

- Deriving candidate texts automatically from **both** GPOS/GSUB relations and CSS `unicode-range` boundaries of a specific partition.
- Verifying those candidates against the **generated subset WOFF2 collection** with HarfBuzz and headless Chromium, including repeat-noise measurement, standalone HTML reproductions, and a pre-registered local gate.
- Finding and documenting the Chrome grapheme-cluster fallback behavior for base+mark characters split across faces (Chrome uses a system fallback font for the whole cluster instead of composing two faces), and the HarfBuzz U+25CC dotted-circle fallback interaction when controls split marks across subsets.

No claim is made that no other tool exists, nor that the underlying font-subsetting failure modes are new: W3C PFE §2.8 and Google Fonts #10599 already document them. GlyphSeam's contribution is an automated, locally reproducible detector and benchmark for them.

## Status of findings relative to external projects

- **W3C PFE cross-subset kerning concept:** reproduced locally with a different font (Noto Sans) and pinned toolchain; not a claim about the W3C's original font corpus.
- **Google Fonts #10599:** cited as prior art only; `candidate; not maintainer-confirmed` by us, and its Material Symbols configuration is not reproduced in this repository.
- **All 30 benchmark regressions:** constructed deliberately in generated split collections from pinned Noto fonts; confirmed with HarfBuzz and headless Chromium. They are not reports of bugs on third-party live websites, and no upstream issue or PR is filed automatically.
