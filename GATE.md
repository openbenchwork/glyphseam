# GlyphSeam gate

Pre-registered before any public GitHub repository or release was created
(no public `openbenchwork/glyphseam` repository existed at registration time).
Criteria are evaluated locally from real tool runs and checked-in evidence by
`experiments/check_gate.py`, which writes `reports/gate.json`. No criterion
depends on maintainer acceptance, upstream filing, stars, downloads or other
third-party adoption.

## Scope and honest interpretation

- Corpus: three static open-licensed Noto font files pinned by commit URL and
  SHA-256 (Noto Sans Regular, Noto Sans Arabic Regular, Noto Sans Devanagari
  Regular), covering Latin/Greek/Cyrillic, Arabic and Devanagari shaping.
- Configurations: 30 deliberately broken `@font-face`/`unicode-range` split
  collections and 30 intact controls. Subset WOFF2 fonts are generated with
  fontTools (`retain_gids=True`, all layout features kept); every cmap
  character of the original font remains available in exactly one subset.
- "Browser-visible" means measured in headless Chromium (Playwright pinned,
  software rendering, DejaVu-only fontconfig, repeated measurements with
  recorded width/bbox/pixel noise).
- "Confirmed regression" means a HarfBuzz full-vs-split shaping difference
  plus a deterministic Chromium difference for the configuration's probe
  sequence. Regressions are in generated split collections built from the
  three separately published Noto font families; they are **not** claimed as
  bugs found on third-party live websites. All three families come from the
  Noto project, so this shows coverage across three distinct published font
  configurations, not across three independent publishers.
- "Deployed example" in kill K2 is operationalized locally (no external site
  may be required): a generated collection served through real `@font-face`
  CSS with `unicode-range` and rendered in Chromium.

## Success criteria

### S1 — Reproduce the W3C PFE cross-subset kerning example

Using `broken-notosans-cyr-punct` (Noto Sans; Cyrillic subset `U+0400-052F`,
rest subset containing Latin and punctuation), HarfBuzz shaping of `Р.` must
show an advance delta of at least 100 font units and `Г.` at least 50 units,
both with changed field `x_advance`; Chromium on the `Р.` probe must show a
deterministic width delta of at least 5 px with zero repeat pixel noise.

- Evidence: `reports/benchmark.json` (`w3c_pfe_reproduction`),
  `reports/browser_validation.json` (`probe:broken-notosans-cyr-punct`).
- Reference: W3C Progressive Font Enrichment Evaluation Report, section 2.8,
  <https://www.w3.org/TR/PFE-evaluation/>.

### S2 — Detect at least 90% of 30 deliberately broken configurations

At least 27 of 30 broken configurations (≥ 0.90) must be detected by the
HarfBuzz candidate-generation + shaping-verification pipeline, with all 30
construction probes independently confirmed to shape differently and no
invalid probes.

- Evidence: `reports/benchmark.json` (`summary`).

### S3 — At least five confirmed regressions across at least three published font families

At least 5 distinct broken probe sequences must have both a HarfBuzz shaping
difference and a deterministic browser-visible Chromium difference (width,
layout bbox or pixel diff above repeat noise; zero pixel noise), spanning at
least 3 distinct pinned font families from the corpus.

- Evidence: `reports/browser_validation.json` (`cases`, `summary`) joined with
  `reports/benchmark.json` configuration font keys.

### S4 — False positives under 5% on intact controls

The flagged-control rate must be strictly below 0.05 (5%) for the HarfBuzz
benchmark controls (30 controls) and for the browser-validated controls
(12 controls, 4 per font).

- Evidence: `reports/benchmark.json` (`summary.controls_flagged`,
  `summary.controls_total`, `summary.false_positive_rate`) and
  `reports/browser_validation.json` (`summary.control_false_positives`,
  `summary.control_cases`).

## Kill criteria

### K1 — Browser rasterization noise prevents repeatable identification

Triggered if the browser validation has no cases, or repeat pixel noise
(`pixel_noise_max`) above 0, or fewer deterministic cases than total cases
(width/bbox/pixel metrics must repeat identically across repeats).

- Evidence: `reports/browser_validation.json` (`summary.cases`,
  `summary.deterministic_cases`, `summary.pixel_noise_max`).

### K2 — Fewer than two meaningful deployed examples from 50 configurations

Triggered if fewer than 50 configurations were evaluated in total, or fewer
than 2 deterministic browser-visible broken regressions were confirmed in
generated split collections.

- Evidence: `reports/benchmark.json` (`configs` length),
  `reports/browser_validation.json` (`cases`).

### K3 — An existing general-purpose tool already covers both capabilities

The wedge is (a) deriving boundary-sensitive character sequences from shaping
tables plus CSS boundaries and (b) verifying a deployed composite
`unicode-range` subset collection in real browsers. Triggered if any tool in
the checked-in bounded prior-art review (`reports/prior_art.json`) has both
`generates_boundary_sensitive_strings = true` and
`verifies_deployed_css_collections_in_browsers = true`.

- Evidence: `reports/prior_art.json` and `docs/prior-art.md`.
- Caveat: the prior-art review is bounded, not a systematic review; absence
  of a covering tool in the reviewed set is not proof that none exists.

## Commands

```bash
# Evaluate this gate from checked-in evidence and write reports/gate.json
uv run python experiments/check_gate.py

# Offline + live + browser tests (live/browser need fetched fonts + Playwright Chromium)
uv run pytest -q

# Regenerate reports deterministically (add --with-browser for Chromium evidence)
uv run python experiments/run_experiments.py --with-browser --output-dir reports
```

Gate passes only when `all_success_passed` is true, no kill criterion is
triggered, and therefore `gate_passed` is true in `reports/gate.json`.

## Distribution and adoption (post-release only)

PyPI CLI publication, npm wrapper, GitHub integration for webfont build
pipelines, downloadable HTML demonstrations and upstream regression fixtures
are post-release distribution ideas, not gate criteria. No upstream
issue/PR is filed automatically.
