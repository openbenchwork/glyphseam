# AGENTS.md — glyphseam

## Project

GlyphSeam detects text that shapes or renders incorrectly when a webfont is
split across CSS `unicode-range` subsets: characters stay available while
kerning, mark attachment and ligatures crossing subset boundaries disappear.
Public repo: `openbenchwork/glyphseam` (Apache-2.0).

## Rules

- Work only in this repo; do not touch workspace-level files, sibling
  projects, OAMD, ops, orb, xrtm, or schema-witness.
- No services, timers, persistent ports, secrets, paid APIs, GPUs or remote
  font fetching. The only loopback-free network use is downloading the three
  pinned Noto font files and license from commit-pinned `raw.githubusercontent.com`
  URLs with SHA-256 verification; Playwright installs Chromium from its CDN.
- **Gate-first:** `GATE.md` pre-registers S1–S4 and K1–K3. Any release or push
  requires `reports/gate.json` to have `gate_passed = true` computed by
  `experiments/check_gate.py` from checked-in evidence. Never hardcode gate
  observations or weaken thresholds; if the gate fails, do not release.
- Do not edit generated numbers in `reports/*.json|csv|md` or `reports/repros/`
  by hand. Regenerate with `experiments/run_experiments.py`; `reports/findings.md`
  and `README.md` are hand-written and must stay consistent with generated evidence.
- Keep glyph IDs comparable: subset fonts must keep `retain_gids=True`, and
  `recalcTimestamp=False` must be used whenever saving/reloading fonts for
  WOFF2 (otherwise hashes become time-dependent via `head.modified`).
- Browser evidence depends on a DejaVu-only fontconfig: Chromium falls back to
  a system font for a whole grapheme cluster when base and combining mark are
  in different `unicode-range` faces. Do not "simplify" this to host fonts;
  hosts with Noto installed can mask real regressions pixel-for-pixel.
- Controls must keep extracted kerning/mark/ligature relations and (when the
  font has U+25CC) combining marks together with the dotted-circle component.
  Minimization of cross-subset candidates must keep trials cross-subset.
- Candidate extraction scope: GPOS PairPos (fmt 1/2), MarkBasePos, MarkMarkPos,
  GSUB LigatureSubst. Do not claim coverage of contextual/chaining lookups,
  Arabic contextual joining, Devanagari i-matra reordering, cursive attachment,
  variable fonts or legacy `kern` tables without implementing and testing them.
- Reports distinguish constructed split collections from third-party deployed
  bugs. W3C PFE §2.8 concept is reproduced; Google Fonts #10599 is prior art
  only (not reproduced); no automatic upstream issue/PR filing.
- Runtime artifacts, fonts, subset caches, browser installs and screenshots
  live under ignored `.runtime/`. Never commit binaries, caches or secrets.

## Pinned snapshot (2026-12-27)

- Fonts: `notofonts/noto-fonts@ffebf8c1ee449e544955a7e813c54f9b73848eac`,
  static regular TTFs (OFL-1.1): `NotoSans-Regular.ttf`,
  `NotoSansArabic-Regular.ttf`, `NotoSansDevanagari-Regular.ttf`; SHA-256s in
  `src/glyphseam/fonts.py`.
- Runtime: Python 3.12.13, fonttools 4.69.1, uharfbuzz 0.57.0, tinycss2 1.5.1,
  brotli 1.2.1, pytest 9.2.0, ruff 0.17.8, playwright 1.66.1, pillow 13.0.0;
  Chromium 161.0.8219.4.
- Gate: `gate_passed=true` (S1–S4 pass, K1–K3 not triggered). Benchmark: 30/30
  broken detected, 0/30 controls flagged, 3,567 candidates; Chromium 30/30
  broken probes visible, 0/12 controls, 42/42 deterministic, pixel noise 0.
- Tests: 66 passed (54 offline, 10 live, 2 browser). Reports are deterministic
  in this environment.

## Commands

```bash
uv sync --extra dev --extra browser
uv run glyphseam fonts fetch
uv run playwright install chromium --only-shell
uv run ruff check .
uv run pytest -q -m "not live and not browser"
uv run pytest -q -m live
uv run pytest -q -m browser
uv run pytest -q
uv run python experiments/run_experiments.py --with-browser --output-dir reports
uv run python experiments/check_gate.py
uv build
```

After changing code that affects detection, subsetting, witnesses or browser
harness: regenerate reports with `--with-browser` (or `--no-browser` for a
quick check) and run `check_gate.py`; update hand-written docs if numbers move.

## Gotchas

- `uharfbuzz` does not decode WOFF2; `fontio.load_font_bytes` decompresses with
  FontTools first. Tests load subsets from the WOFF2 artifacts on purpose.
- `tests/test_live.py::test_regenerated_reports_match_checked_in_live` compares
  regenerated benchmark JSON/CSV/summary with checked-in `reports/`; regenerate
  reports after detector/suite changes or it fails.
- Browser harness args/env: `PLAYWRIGHT_BROWSERS_PATH` defaults to
  `.runtime/ms-playwright` if present; `TMPDIR` defaults to `.runtime/tmp`;
  DejaVu fonts must exist (`fonts-dejavu-core` on Debian/Ubuntu).
- `experiments/check_gate.py` exits 1 on gate failure and 2 on missing/malformed
  evidence; `experiments/run_experiments.py` runs it automatically when
  `benchmark.json`, `browser_validation.json` and `prior_art.json` exist in the
  output directory.
- `reports/prior_art.json` is hand-maintained review evidence; typo edits there
  change its hash in `reports/gate.json` (rerun `check_gate.py`).
