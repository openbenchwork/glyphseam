# GlyphSeam benchmark summary

Generated deterministically by `experiments/run_experiments.py` from the pinned Noto fonts. Detection compares HarfBuzz shaping of the original full font with HarfBuzz shaping of simulated CSS `unicode-range` fallback runs over the generated WOFF2 subset collection. Browser validation is reported separately in [`browser_validation.json`](browser_validation.json) and [`findings.md`](findings.md).

## Headline

| Metric | Result |
|---|---|
| Deliberately broken configurations detected | **30 / 30** (100.0%) |
| Broken probes independently confirmed by direct shaping | 30 / 30 |
| Intact controls flagged (false positives) | **0 / 30** (0.0%) |
| Candidate sequences shaped across all 60 configurations | 3567 |
| Missed broken configurations | none |
| Flagged controls | none |

### W3C PFE reproduction (`broken-notosans-cyr-punct`)

Reference: W3C Progressive Font Enrichment Evaluation Report, section 2.8 (<https://www.w3.org/TR/PFE-evaluation/>), where Cyrillic text using a period from a separate Latin subset loses kerning.

| Text | Full advance (units) | Split advance (units) | Delta (units) | Delta @ 72 px | Glyph delta | Fields changed |
|---|---:|---:|---:|---:|---:|---|
| Р. (U+0420 U+002E) | 743 | 873 | +130 | +9.360 px | +0 | x_advance |
| Г. (U+0413 U+002E) | 732 | 792 | +60 | +4.320 px | +0 | x_advance |

## By font

| Font | Broken detected | Controls flagged |
|---|---:|---:|
| `noto-sans` | 12 / 12 | 0 / 10 |
| `noto-sans-arabic` | 9 / 9 | 0 / 10 |
| `noto-sans-devanagari` | 9 / 9 | 0 / 10 |

Witnesses by relation kind (all configs): kern 934, ligature 456, mark 1013.

## Deliberately broken configurations (30)

| Configuration | Font | Mechanisms | Probe | Probe check | Detector headline witness | Candidates / witnesses | Status |
|---|---|---|---|---|---|---|---|
| `broken-notosans-cyr-punct` | noto-sans | kern | Р. (U+0420 U+002E) | advance +130; fields x_advance | `kern` Р. (U+0420 U+002E) — advance +130; fields x_advance | 101 / 65 | detected |
| `broken-notosans-cyr-quotes` | noto-sans | kern | Г« (U+0413 U+00AB) | advance +60; fields x_advance | `kern` r‚ (U+0072 U+201A) — advance +160; fields x_advance | 181 / 145 | detected |
| `broken-notosans-cyr-hyphen` | noto-sans | kern | Г- (U+0413 U+002D) | advance +40; fields x_advance | `kern` Г- (U+0413 U+002D) — advance +40; fields x_advance | 181 / 145 | detected |
| `broken-notosans-cyr-case` | noto-sans | kern | То (U+0422 U+043E) | advance +70; fields x_advance | `kern` Р, (U+0420 U+002C) — advance +130; fields x_advance | 204 / 165 | detected |
| `broken-notosans-cyr-vowels` | noto-sans | kern | ГА (U+0413 U+0410) | advance +70; fields x_advance | `kern` Р, (U+0420 U+002C) — advance +130; fields x_advance | 224 / 180 | detected |
| `broken-notosans-latin-punct` | noto-sans | kern | P. (U+0050 U+002E) | advance +130; fields x_advance | `kern` P. (U+0050 U+002E) — advance +130; fields x_advance | 182 / 152 | detected |
| `broken-notosans-latin-quotes` | noto-sans | kern | A" (U+0041 U+0022) | advance +70; fields x_advance | `kern` A" (U+0041 U+0022) — advance +70; fields x_advance | 181 / 151 | detected |
| `broken-notosans-latin-hyphen` | noto-sans | kern | T- (U+0054 U+002D) | advance +40; fields x_advance | `kern` T- (U+0054 U+002D) — advance +40; fields x_advance | 149 / 119 | detected |
| `broken-notosans-latin-case` | noto-sans | kern | To (U+0054 U+006F) | advance +70; fields x_advance | `kern` To (U+0054 U+006F) — advance +70; fields x_advance | 184 / 151 | detected |
| `broken-notosans-f-ligatures` | noto-sans | ligature | fi (U+0066 U+0069) | glyphs +1; fields gid, x_advance, glyph_count | `ligature` fi (U+0066 U+0069) — glyphs +1; fields gid, x_advance, glyph_count | 64 / 46 | detected |
| `broken-notosans-latin-marks` | noto-sans | mark, ligature | q́ (U+0071 U+0301) | fields cluster, x_offset | `ligature` ư (U+0075 U+031B) — advance -56; glyphs +1; fields gid, x_advance, glyph_count | 181 / 135 | detected |
| `broken-notosans-greek-punct` | noto-sans | kern | Γ, (U+0393 U+002C) | advance +80; fields x_advance | `ligature` ὰ (U+03B1 U+0300) — glyphs +1; fields gid, glyph_count | 95 / 44 | detected |
| `broken-arabic-lam-alef` | noto-sans-arabic | ligature | لا (U+0644 U+0627) | advance +351; glyphs +1; fields gid, cluster, x_advance, glyph_count | `ligature` لا (U+0644 U+0627) — advance +351; glyphs +1; fields gid, cluster, x_advance, glyph_count | 39 / 29 | detected |
| `broken-arabic-lam-alef-forms` | noto-sans-arabic | ligature | لأ (U+0644 U+0623) | advance +348; glyphs +1; fields gid, cluster, x_advance, glyph_count | `ligature` لأ (U+0644 U+0623) — advance +348; glyphs +1; fields gid, cluster, x_advance, glyph_count | 63 / 53 | detected |
| `broken-arabic-marks` | noto-sans-arabic | mark, ligature | بَ (U+0628 U+064E) | fields cluster, x_offset, y_offset | `mark` ؈ؐ (U+0608 U+0610) — fields cluster, x_offset, y_offset | 34 / 20 | detected |
| `broken-arabic-shadda` | noto-sans-arabic | mark | بّ (U+0628 U+0651) | fields cluster, x_offset, y_offset | `mark` بّ (U+0628 U+0651) — fields cluster, x_offset, y_offset | 58 / 46 | detected |
| `broken-arabic-digit-kerning` | noto-sans-arabic | kern | ٨٧ (U+0668 U+0667) | advance +40; fields x_advance | `kern` ٨٧ (U+0668 U+0667) — advance +40; fields x_advance | 31 / 17 | detected |
| `broken-arabic-letters-vs-marks` | noto-sans-arabic | mark | بَ (U+0628 U+064E) | fields cluster, x_offset, y_offset | `mark` ؈ؐ (U+0608 U+0610) — fields cluster, x_offset, y_offset | 57 / 40 | detected |
| `broken-arabic-tanwin-vs-shadda` | noto-sans-arabic | ligature, mark | ًّ (U+064B U+0651) | glyphs +1; fields gid, glyph_count | `ligature` ًّ (U+064B U+0651) — glyphs +1; fields gid, glyph_count | 67 / 53 | detected |
| `broken-arabic-sukun` | noto-sans-arabic | mark | بْ (U+0628 U+0652) | fields cluster, x_offset, y_offset | `mark` بْ (U+0628 U+0652) — fields cluster, x_offset, y_offset | 53 / 41 | detected |
| `broken-arabic-lam-ya` | noto-sans-arabic | ligature | لى (U+0644 U+0649) | advance +459; glyphs +1; fields gid, cluster, x_advance, glyph_count | `ligature` لى (U+0644 U+0649) — advance +459; glyphs +1; fields gid, cluster, x_advance, glyph_count | 59 / 50 | detected |
| `broken-deva-virama` | noto-sans-devanagari | ligature | क्ष (U+0915 U+094D U+0937) | advance +628; glyphs +2; fields gid, x_advance, glyph_count | `ligature` ्ग (U+094D U+0917) — advance -510; glyphs -1; fields gid, x_advance, cluster, glyph_count | 72 / 47 | detected |
| `broken-deva-ka` | noto-sans-devanagari | ligature, mark | क्ष (U+0915 U+094D U+0937) | advance +1138; glyphs +3; fields gid, x_advance, glyph_count | `ligature` क़ (U+0915 U+093C) — advance +510; glyphs +2; fields gid, glyph_count | 37 / 22 | detected |
| `broken-deva-ra` | noto-sans-devanagari | ligature | क्र (U+0915 U+094D U+0930) | advance +409; glyphs +2; fields gid, glyph_count | `ligature` क्र (U+0915 U+094D U+0930) — advance +409; glyphs +2; fields gid, glyph_count | 61 / 45 | detected |
| `broken-deva-half-consonants` | noto-sans-devanagari | ligature | क्ष (U+0915 U+094D U+0937) | advance +1138; glyphs +3; fields gid, x_advance, glyph_count | `ligature` क़ (U+0915 U+093C) — advance +510; glyphs +2; fields gid, glyph_count | 172 / 124 | detected |
| `broken-deva-consonants-vs-marks` | noto-sans-devanagari | mark, ligature | कु (U+0915 U+0941) | fields cluster, x_offset | `ligature` ्ग (U+094D U+0917) — advance -510; glyphs -1; fields gid, x_advance, cluster, glyph_count | 141 / 101 | detected |
| `broken-deva-vowel-signs` | noto-sans-devanagari | mark | कु (U+0915 U+0941) | fields cluster, x_offset | `ligature` रू (U+0930 U+0942) — advance -378; glyphs +1; fields gid, x_advance, glyph_count | 79 / 61 | detected |
| `broken-deva-nukta` | noto-sans-devanagari | ligature, mark | क़ (U+0915 U+093C) | glyphs +1; fields gid, glyph_count | `mark` क़ (U+0915 U+093C) — glyphs +1; fields gid, glyph_count | 69 / 49 | detected |
| `broken-deva-anusvara` | noto-sans-devanagari | mark | कं (U+0915 U+0902) | fields cluster, x_offset | `mark` कं (U+0915 U+0902) — fields cluster, x_offset | 53 / 40 | detected |
| `broken-deva-ka-virama` | noto-sans-devanagari | ligature, mark | क्ष (U+0915 U+094D U+0937) | advance +628; glyphs +2; fields gid, x_advance, glyph_count | `ligature` क़ (U+0915 U+093C) — advance +510; glyphs +2; fields gid, glyph_count | 96 / 67 | detected |

## Intact controls (30)

| Configuration | Font | Description | Subsets | Candidates | Witnesses | Flagged |
|---|---|---|---:|---:|---:|---|
| `control-notosans-single-original` | noto-sans | One @font-face pointing at the unmodified original font | 0 | 15 | 0 | no |
| `control-notosans-single-subset-all` | noto-sans | All cmap characters in one fontTools subset (no CSS split) | 1 | 15 | 0 | no |
| `control-notosans-safe-main-isolated` | noto-sans | Multi-character relation components kept together; relation-free singletons in a second subset | 2 | 15 | 0 | no |
| `control-notosans-safe-ascii-isolated` | noto-sans | Relation-free ASCII singletons separated from the rest | 2 | 15 | 0 | no |
| `control-notosans-safe-nonascii-isolated` | noto-sans | Relation-free non-ASCII singletons separated from the rest | 2 | 15 | 0 | no |
| `control-notosans-safe-components` | noto-sans | Largest relation component, smaller relation components and singletons in three subsets | 3 | 21 | 0 | no |
| `control-notosans-shadowed-duplicate` | noto-sans | Two identical full-cmap subset faces; the second is shadowed by the first | 2 | 15 | 0 | no |
| `control-notosans-unreachable-extra` | noto-sans | Full subset plus an unreachable empty face advertising only Private Use Area codepoints | 2 | 15 | 0 | no |
| `control-notosans-empty-first-face` | noto-sans | An empty face advertising Private Use Area ranges precedes the full subset; it never matches | 2 | 15 | 0 | no |
| `control-notosans-no-unicode-range` | noto-sans | Two faces without unicode-range descriptors (default full range); first face wins | 2 | 15 | 0 | no |
| `control-arabic-single-original` | noto-sans-arabic | One @font-face pointing at the unmodified original font | 0 | 11 | 0 | no |
| `control-arabic-single-subset-all` | noto-sans-arabic | All cmap characters in one fontTools subset (no CSS split) | 1 | 11 | 0 | no |
| `control-arabic-safe-main-isolated` | noto-sans-arabic | Multi-character relation components kept together; relation-free singletons in a second subset | 2 | 11 | 0 | no |
| `control-arabic-safe-ascii-isolated` | noto-sans-arabic | Relation-free ASCII singletons separated from the rest | 2 | 11 | 0 | no |
| `control-arabic-safe-nonascii-isolated` | noto-sans-arabic | Relation-free non-ASCII singletons separated from the rest | 2 | 11 | 0 | no |
| `control-arabic-safe-components` | noto-sans-arabic | Largest relation component, smaller relation components and singletons in three subsets | 3 | 14 | 0 | no |
| `control-arabic-shadowed-duplicate` | noto-sans-arabic | Two identical full-cmap subset faces; the second is shadowed by the first | 2 | 11 | 0 | no |
| `control-arabic-unreachable-extra` | noto-sans-arabic | Full subset plus an unreachable empty face advertising only Private Use Area codepoints | 2 | 11 | 0 | no |
| `control-arabic-empty-first-face` | noto-sans-arabic | An empty face advertising Private Use Area ranges precedes the full subset; it never matches | 2 | 11 | 0 | no |
| `control-arabic-no-unicode-range` | noto-sans-arabic | Two faces without unicode-range descriptors (default full range); first face wins | 2 | 11 | 0 | no |
| `control-deva-single-original` | noto-sans-devanagari | One @font-face pointing at the unmodified original font | 0 | 13 | 0 | no |
| `control-deva-single-subset-all` | noto-sans-devanagari | All cmap characters in one fontTools subset (no CSS split) | 1 | 13 | 0 | no |
| `control-deva-safe-main-isolated` | noto-sans-devanagari | Multi-character relation components kept together; relation-free singletons in a second subset | 2 | 13 | 0 | no |
| `control-deva-safe-ascii-isolated` | noto-sans-devanagari | Relation-free ASCII singletons separated from the rest | 2 | 13 | 0 | no |
| `control-deva-safe-nonascii-isolated` | noto-sans-devanagari | Relation-free non-ASCII singletons separated from the rest | 2 | 13 | 0 | no |
| `control-deva-safe-components` | noto-sans-devanagari | Sole relation component (with marks and dotted circle) plus ASCII/non-ASCII singleton subsets | 3 | 13 | 0 | no |
| `control-deva-shadowed-duplicate` | noto-sans-devanagari | Two identical full-cmap subset faces; the second is shadowed by the first | 2 | 13 | 0 | no |
| `control-deva-unreachable-extra` | noto-sans-devanagari | Full subset plus an unreachable empty face advertising only Private Use Area codepoints | 2 | 13 | 0 | no |
| `control-deva-empty-first-face` | noto-sans-devanagari | An empty face advertising Private Use Area ranges precedes the full subset; it never matches | 2 | 13 | 0 | no |
| `control-deva-no-unicode-range` | noto-sans-devanagari | Two faces without unicode-range descriptors (default full range); first face wins | 2 | 13 | 0 | no |

## Pinned fonts

| Key | File | SHA-256 | Bytes | License | Source |
|---|---|---|---:|---|---|
| `noto-sans` | `NotoSans-Regular.ttf` | `b85c38ecea8a7cfb39c24e395a4007474fa5a4fc864f6ee33309eb4948d232d5` | 569208 | OFL-1.1 | [noto-fonts @ ffebf8c1ee44](https://raw.githubusercontent.com/notofonts/noto-fonts/ffebf8c1ee449e544955a7e813c54f9b73848eac/hinted/ttf/NotoSans/NotoSans-Regular.ttf) |
| `noto-sans-arabic` | `NotoSansArabic-Regular.ttf` | `ceea25b464a656dc3b26849bab9356740401af62aedf1bfa8b7f0d9b75925b1b` | 240456 | OFL-1.1 | [noto-fonts @ ffebf8c1ee44](https://raw.githubusercontent.com/notofonts/noto-fonts/ffebf8c1ee449e544955a7e813c54f9b73848eac/hinted/ttf/NotoSansArabic/NotoSansArabic-Regular.ttf) |
| `noto-sans-devanagari` | `NotoSansDevanagari-Regular.ttf` | `385e78e6359a9d88a0f243d53b1209d7548361ba2194e2b9ec779bcaa7e8949d` | 219212 | OFL-1.1 | [noto-fonts @ ffebf8c1ee44](https://raw.githubusercontent.com/notofonts/noto-fonts/ffebf8c1ee449e544955a7e813c54f9b73848eac/hinted/ttf/NotoSansDevanagari/NotoSansDevanagari-Regular.ttf) |

## Artifacts

- `benchmark.json`: full machine-readable results, subset artifact hashes and headline witness glyph records.
- `benchmark.csv`: one row per configuration.
- `browser_validation.json`: Chromium width/bbox/pixel validation for all 30 broken probes and 12 selected controls.
- `repros/*.html`: standalone HTML reproductions with embedded WOFF2 fonts and Chromium before/after screenshots.
- `findings.md`: narrative findings, prior art and limitations (hand-written, numbers kept in sync with these artifacts).

## Reproduction parameters

`max_per_group=20`, `max_per_kind=320`, `include_within=True`, `minimize=True`; candidate sources: GPOS PairPos, GPOS MarkBasePos, GPOS MarkMarkPos, GSUB LigatureSubst.
