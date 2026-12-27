"""Standalone HTML reproduction pages with embedded WOFF2 fonts and metrics."""

from __future__ import annotations

import base64
import html
from dataclasses import dataclass

from .analysis import shape_and_compare
from .fontio import LoadedFont, to_woff2_bytes
from .subsets import BuiltCollection

SUBSET_COLORS = ("#1d4ed8", "#b45309", "#15803d", "#9d174d", "#4b5563")


def _data_url(data: bytes) -> str:
    return "data:font/woff2;base64," + base64.b64encode(data).decode("ascii")


def _fmt_codepoint(char: str) -> str:
    return f"U+{ord(char):04X}"


@dataclass
class ReproSpec:
    case_id: str
    config_id: str
    title: str
    description: str
    text: str
    built: BuiltCollection
    full_font: LoadedFont
    kind: str = "broken"


def subset_labels(built: BuiltCollection) -> list[str]:
    if built.spec.use_original or not built.artifacts:
        return ["original"]
    return [subset.name for subset in built.spec.subsets]


def build_repro_html(
    repro: ReproSpec,
    *,
    baseline_woff2: bytes | None = None,
    browser_row: dict | None = None,
    screenshots: dict | None = None,
    embedded_pngs: dict[str, str] | None = None,
) -> str:
    """Render a self-contained HTML page for one sequence and split collection.

    ``embedded_pngs`` optionally maps data-URL keys to base64 PNG strings, for
    example ``{"baseline": "...", "split": "..."}`` captured by Chromium.
    """
    built = repro.built
    full = repro.full_font
    font_key = built.spec.font_key
    baseline = baseline_woff2 if baseline_woff2 is not None else to_woff2_bytes(full.sfnt)
    full_family = "GlyphSeamFull"
    split_family = "GlyphSeamSplit"
    labels = subset_labels(built)
    style_rules: list[str] = [
        f'@font-face {{ font-family: "{full_family}"; src: url("{_data_url(baseline)}") format("woff2"); }}'
    ]
    human_css: list[str] = []
    if built.spec.use_original or not built.artifacts:
        style_rules.append(
            f'@font-face {{ font-family: "{split_family}"; src: url("{_data_url(baseline)}") format("woff2"); }}'
        )
        human_css.append(
            f'@font-face {{\n  font-family: "{split_family}";\n  src: url("original-full-font.woff2") format("woff2");\n}}'
        )
    else:
        for face, artifact, label in zip(built.faces, built.artifacts, labels):
            style_rules.append(
                f'@font-face {{ font-family: "{split_family}"; src: url("{_data_url(artifact.woff2_path.read_bytes())}") format("woff2"); unicode-range: {face.ranges_text}; }}'
            )
            human_css.append(
                f'@font-face {{\n  font-family: "{split_family}";\n  src: url("{label}.woff2") format("woff2");\n  unicode-range: {face.ranges_text};\n}}'
            )
    full_result, split_result, diff = shape_and_compare(full, built.collection, repro.text)
    face_indices = built.collection.face_indices(repro.text)

    # Character -> subset legend.
    legend_rows = []
    for index, char in enumerate(repro.text):
        face_index = face_indices[index]
        label = "uncovered" if face_index is None else labels[face_index]
        color = SUBSET_COLORS[(face_index or 0) % len(SUBSET_COLORS)]
        ranges = "none" if face_index is None else built.faces[face_index].ranges_text
        legend_rows.append(
            "<tr>"
            f"<td class='mono'>{index}</td>"
            f"<td class='mono'>{html.escape(repr(char))} {_fmt_codepoint(char)}</td>"
            f"<td><span class='badge' style='background:{color}'>{html.escape(label)}</span></td>"
            f"<td class='mono small'>{html.escape(ranges)}</td>"
            "</tr>"
        )

    subset_rows = []
    if built.spec.use_original or not built.artifacts:
        subset_rows.append(
            "<tr><td>original</td><td class='mono small'>U+0000-10FFFF (no split)</td><td>0</td><td>n/a</td><td>n/a</td></tr>"
        )
    else:
        for subset, artifact in zip(built.spec.subsets, built.artifacts):
            subset_rows.append(
                "<tr>"
                f"<td>{html.escape(subset.name)}</td>"
                f"<td class='mono small'>{html.escape(built.faces[built.spec.subsets.index(subset)].ranges_text)}</td>"
                f"<td>{artifact.cmap_codepoints}</td>"
                f"<td>{artifact.woff2_size}</td>"
                f"<td class='mono small'>{artifact.woff2_sha256[:16]}…</td>"
                "</tr>"
            )

    def glyph_rows(result) -> str:
        rows = []
        for glyph in result.glyphs:
            name = full.glyph_name(glyph.gid) if glyph.gid >= 0 else "(uncovered)"
            rows.append(
                "<tr>"
                f"<td class='mono'>{glyph.gid}</td>"
                f"<td class='mono'>{html.escape(name)}</td>"
                f"<td>{glyph.cluster}</td>"
                f"<td>{glyph.x_advance}</td>"
                f"<td>{glyph.y_advance}</td>"
                f"<td>{glyph.x_offset}</td>"
                f"<td>{glyph.y_offset}</td>"
                "</tr>"
            )
        return "".join(rows)

    glyph_table = (
        "<div class='grid2'>"
        "<div><h3>Full font shaping</h3><table><thead><tr><th>gid</th><th>glyph</th><th>cluster</th><th>x_adv</th><th>y_adv</th><th>x_off</th><th>y_off</th></tr></thead>"
        f"<tbody>{glyph_rows(full_result)}</tbody></table>"
        f"<p class='small'>advance = <b>{full_result.advance}</b> font units; direction = {html.escape(full_result.direction)}; script = {html.escape(full_result.script)}</p></div>"
        "<div><h3>Split collection shaping (HarfBuzz fallback runs)</h3><table><thead><tr><th>gid</th><th>glyph</th><th>cluster</th><th>x_adv</th><th>y_adv</th><th>x_off</th><th>y_off</th></tr></thead>"
        f"<tbody>{glyph_rows(split_result)}</tbody></table>"
        f"<p class='small'>advance = <b>{split_result.advance}</b> font units; runs = {html.escape(', '.join((labels[run.face_index] if run.face_index is not None else 'uncovered') for run in split_result.runs))}</p></div>"
        "</div>"
    )

    if diff is None:
        diff_text = "No shaping difference between the full font and the split collection."
    else:
        diff_text = (
            f"Advance delta: <b>{diff.advance_delta:+d}</b> font units "
            f"({full_result.advance} → {split_result.advance}); "
            f"glyph count delta: <b>{diff.glyph_count_delta:+d}</b>; "
            f"changed fields: <b>{html.escape(', '.join(diff.fields_changed))}</b>."
        )

    browser_html = ""
    if browser_row is not None:
        pixel = browser_row["pixel_diff_runs"][0]
        browser_html = (
            "<h2>Chromium validation (headless, software rendering)</h2>"
            f"<p>Browser-visible difference: <b>{browser_row['browser_visible_difference']}</b>; "
            f"width delta: <b>{browser_row['width_delta_px']:+.4f}px</b>; "
            f"pixel diff: <b>{pixel.get('pixels_any')}</b> px any / <b>{pixel.get('pixels_gt8')}</b> px &gt; 8 levels; "
            f"repeat pixel noise: <b>{browser_row['noise']['pixel_noise_max']}</b> px; "
            f"deterministic: <b>{browser_row['deterministic']}</b>.</p>"
            f"<pre class='small'>{html.escape(browser_row_line(browser_row))}</pre>"
        )
    if screenshots:
        left = screenshots.get("baseline")
        right = screenshots.get("split")
        if left and right:
            browser_html += (
                "<div class='grid2'>"
                f"<figure><img alt='Chromium baseline screenshot' src='{left}'><figcaption>Chromium baseline (full font)</figcaption></figure>"
                f"<figure><img alt='Chromium split screenshot' src='{right}'><figcaption>Chromium split collection</figcaption></figure>"
                "</div>"
            )

    title = html.escape(repro.title)
    description = html.escape(repro.description)
    text_attr = html.escape(repro.text)
    return f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>GlyphSeam repro — {title}</title>
<style>
{chr(10).join(style_rules)}
body {{ font-family: system-ui, -apple-system, "DejaVu Sans", sans-serif; margin: 32px auto; max-width: 980px; padding: 0 16px; color: #111827; line-height: 1.45; }}
h1 {{ font-size: 1.55rem; margin-bottom: 0.25rem; }}
h2 {{ font-size: 1.2rem; margin-top: 2rem; border-bottom: 1px solid #e5e7eb; padding-bottom: 0.2rem; }}
h3 {{ font-size: 1rem; }}
.mono {{ font-family: "DejaVu Sans Mono", ui-monospace, monospace; }}
.small {{ font-size: 0.85rem; }}
.muted {{ color: #4b5563; }}
.sample-card {{ border: 1px solid #d1d5db; border-radius: 10px; padding: 16px; margin: 12px 0; background: #fafafa; }}
.sample-full {{ font-family: "{full_family}", monospace; font-size: 96px; line-height: 1.5; white-space: nowrap; padding: 8px 24px; }}
.sample-split {{ font-family: "{split_family}", monospace; font-size: 96px; line-height: 1.5; white-space: nowrap; padding: 8px 24px; }}
.sample-label {{ font-size: 0.85rem; text-transform: uppercase; letter-spacing: 0.04em; color: #4b5563; }}
table {{ border-collapse: collapse; width: 100%; margin: 8px 0 16px; font-size: 0.9rem; }}
th, td {{ border: 1px solid #e5e7eb; padding: 4px 8px; vertical-align: top; text-align: left; }}
th {{ background: #f3f4f6; }}
.badge {{ display: inline-block; color: #fff; border-radius: 999px; padding: 1px 9px; font-size: 0.8rem; }}
.grid2 {{ display: grid; grid-template-columns: 1fr 1fr; gap: 16px; }}
.grid2 img {{ width: 100%; border: 1px solid #d1d5db; border-radius: 6px; background: #fff; }}
figure {{ margin: 0; }}
figcaption {{ font-size: 0.85rem; color: #4b5563; padding-top: 4px; }}
pre {{ background: #f3f4f6; border-radius: 8px; padding: 12px; overflow-x: auto; white-space: pre-wrap; word-break: break-word; }}
@media (max-width: 720px) {{ .grid2 {{ grid-template-columns: 1fr; }} }}
</style>
</head>
<body>
<h1>GlyphSeam reproduction: {title}</h1>
<p class="muted">{description}</p>
<table>
<tbody>
<tr><th>Case</th><td class="mono">{html.escape(repro.case_id)}</td></tr>
<tr><th>Configuration</th><td class="mono">{html.escape(repro.config_id)}</td></tr>
<tr><th>Font</th><td>{html.escape(font_key)} ({html.escape(full.source)})</td></tr>
<tr><th>Text</th><td><span class="mono">{html.escape(repr(repro.text))}</span> — {" ".join(_fmt_codepoint(ch) for ch in repro.text)}</td></tr>
<tr><th>HarfBuzz result</th><td>{diff_text}</td></tr>
</tbody>
</table>

<h2>Before / after</h2>
<div class="sample-card">
  <div class="sample-label">Baseline — one @font-face with the full font</div>
  <div class="sample-full" lang="und">{text_attr}</div>
</div>
<div class="sample-card">
  <div class="sample-label">Split — @font-face collection with unicode-range subsets</div>
  <div class="sample-split" lang="und">{text_attr}</div>
</div>
<p class="small muted">Text is rendered live by this standalone page using embedded WOFF2 data URLs. {browser_html and "Chromium screenshots below were captured by the validation harness (72 px, same fonts and text, DejaVu-only fallback fontconfig); the live sample above uses 96 px." or "Run <code>glyphseam benchmark --with-browser</code> / <code>experiments/run_experiments.py --with-browser</code> to capture Chromium screenshots."}</p>
{browser_html}

<h2>Character → subset assignment</h2>
<table>
<thead><tr><th>#</th><th>character</th><th>subset</th><th>unicode-range</th></tr></thead>
<tbody>{''.join(legend_rows)}</tbody>
</table>

<h2>Generated subset fonts</h2>
<table>
<thead><tr><th>subset</th><th>unicode-range</th><th>cmap codepoints</th><th>WOFF2 bytes</th><th>WOFF2 sha256</th></tr></thead>
<tbody>{''.join(subset_rows)}</tbody>
</table>
<details>
<summary>Readable CSS used by this page (font data elided)</summary>
<pre>{html.escape(chr(10).join(human_css))}</pre>
</details>

<h2>Shaping records</h2>
{glyph_table}

<hr>
<p class="small muted">Generated deterministically by GlyphSeam. This page embeds fonts as data URLs and needs no network access.</p>
</body>
</html>
"""


def browser_row_line(row: dict) -> str:
    parts = [
        f"case={row['case_id']}",
        f"text={row['text']!r}",
        f"width_full={row['baseline']['range_width_px_runs'][0]}px",
        f"width_split={row['split']['range_width_px_runs'][0]}px",
        f"delta={row['width_delta_px']:+.4f}px",
        f"pixels_any={[item.get('pixels_any') for item in row['pixel_diff_runs']]}",
        f"pixels_gt8={[item.get('pixels_gt8') for item in row['pixel_diff_runs']]}",
        f"noise={row['noise']['pixel_noise_max']}",
        f"deterministic={row['deterministic']}",
        f"visible={row['browser_visible_difference']}",
    ]
    return " ".join(parts)
