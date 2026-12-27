# Changelog

## v0.1.0 — 2026-12-27

Initial public release: local, CPU-only webfont subset-boundary shaping detector with a pre-registered gate.

### Added

- **Core package (`glyphseam`)**:
  - Strict tinycss2 `@font-face` parsing and CSS `unicode-range` parsing/formatting/interval arithmetic (`css.py`).
  - `cmap` coverage diagnostics with interval arithmetic (`cmap.py`), FontTools loading and deterministic WOFF2/TTF handling (`fontio.py`), pinned font manifest/fetch/verify (`fonts.py`).
  - GPOS PairPos (format 1/2), MarkBasePos, MarkMarkPos and GSUB LigatureSubst extraction with Extension unwrapping and NFKC presentation-form mapping (`relations.py`).
  - Deterministic fontTools subsetting (`retain_gids`, all layout features, no timestamp rewrite, deterministic WOFF2) and compact partition ranges (`subsets.py`).
  - HarfBuzz full-vs-split shaping simulation across CSS fallback runs, visual RTL run ordering, glyph/advance/offset/cluster comparison (`shaping.py`, `collection.py`).
  - Candidate generation from relations + CSS boundaries, cross-subset-preserving minimization, witness reporting and relation-component analysis (`analysis.py`).
  - Benchmark suite: 30 deliberately broken configurations and 30 intact controls across Noto Sans, Noto Sans Arabic and Noto Sans Devanagari (`suite.py`).
  - Optional headless Chromium validation via pinned Playwright with DejaVu-only fontconfig, repeat-noise measurement, pixel diffs, CDP platform-font capture and embedded before/after screenshots (`browser.py`).
  - Standalone self-contained HTML reproduction pages (`repro.py`) and deterministic JSON/CSV/Markdown reports (`report.py`).
  - CLI: `fonts`, `parse-css`, `coverage`, `detect`, `list-configs`, `build`, `benchmark`, `repro-ids` (`cli.py`).
- **Pinned fonts and licenses**: Noto static TTFs from `notofonts/noto-fonts@ffebf8c1ee449e544955a7e813c54f9b73848eac` (OFL-1.1, `licenses/OFL-Noto.txt`), SHA-256 verified.
- **Gate**: `GATE.md` with S1–S4 success and K1–K3 kill criteria; `experiments/check_gate.py` emitting `reports/gate.json` with evidence hashes; offline tests mutating evidence to verify failure/kill paths.
- **Evidence** (`reports/`): `benchmark.json`, `benchmark.csv`, `summary.md`, `browser_validation.json`, `prior_art.json`, `gate.json`, `findings.md`, and 10 standalone HTML repros under `reports/repros/`.
- **Tests**: 66 passing — 54 offline, 10 live (pinned fonts + FontTools subsetting + HarfBuzz), 2 browser (Playwright Chromium + Pillow).
- **CI**: offline/unit, live, and browser jobs on `ubuntu-latest`.

### Gate result

- S1 W3C PFE cross-subset Cyrillic+period kerning reproduced: `Р.` +130 units / +9.359 px in Chromium; `Г.` +60 units.
- S2 Deliberately broken configurations detected: 30 / 30 (100%); probes confirmed 30 / 30.
- S3 Confirmed regressions: 30 deterministic HarfBuzz + Chromium regressions across 3 pinned font families.
- S4 False positives: 0 / 30 HarfBuzz controls, 0 / 12 browser controls (0.0%).
- K1–K3 not triggered; 42 / 42 browser cases deterministic with zero repeat pixel noise.
- `gate_passed = true`.

### Known limitations

- Constructed split collections from three Noto families (same project); not third-party live-site bugs.
- Candidate extraction covers PairPos/MarkBasePos/MarkMarkPos/LigatureSubst only; contextual/chaining rules, Arabic contextual joining, Devanagari i-matra reordering, cursive attachment, mark-to-ligature, variable fonts and legacy `kern` tables are out of scope.
- Browser validation uses constrained fontconfig (DejaVu fallback) and documents Chromium grapheme-cluster fallback behavior; no Firefox validation yet.
- No PyPI publication, npm wrapper, hosted service or automatic upstream filing in this release.
