"""Optional real-browser validation with pinned Playwright Chromium.

One headless Chromium instance is started at a time with software rendering,
a fixed device scale factor and a DejaVu-only fontconfig.  Restricting
fontconfig matters: when a base character and its combining mark fall in
different ``unicode-range`` faces, Chromium falls back to a *system* font for
the whole cluster.  A host that happens to have the same Noto family
installed can then mask the regression pixel-for-pixel; a controlled fallback
(DejaVu) makes the font substitution visible and reproducible.

Every measurement is repeated (default 3x) and the report records width,
bounding-box and pixel repeat noise.  A browser-visible difference is only
claimed when it is stable across repeats with zero pixel noise.
"""

from __future__ import annotations

import base64
import hashlib
import html
import io
import os
import shutil
import subprocess
from dataclasses import dataclass, field
from pathlib import Path

from .analysis import shape_and_compare
from .fontio import LoadedFont, to_woff2_bytes
from .fonts import runtime_dir

FONT_SIZE_PX = 72
CANVAS_WIDTH = 520
CANVAS_HEIGHT = 150
SAMPLE_LEFT = 40
SAMPLE_TOP = 30
BROWSER_ARGS = [
    "--no-sandbox",
    "--disable-gpu",
    "--disable-lcd-text",
    "--font-render-hinting=none",
    "--force-color-profile=srgb",
    "--disable-dev-shm-usage",
    "--disable-extensions",
    "--no-first-run",
    "--hide-scrollbars",
]


class BrowserSetupError(RuntimeError):
    """Raised when Chromium or its fallback font environment is unavailable."""


@dataclass
class BrowserCase:
    case_id: str
    config_id: str
    kind: str  # "broken" | "control"
    text: str
    built: object  # subsets.BuiltCollection
    full_font: LoadedFont
    probe: bool = True
    screenshots: dict | None = field(default=None, repr=False)


def data_url_woff2(data: bytes) -> str:
    return "data:font/woff2;base64," + base64.b64encode(data).decode("ascii")


def _find_dejavu_dir() -> Path | None:
    env = os.environ.get("GLYPHSEAM_DEJAVU_DIR")
    candidates = [Path(env)] if env else []
    candidates += [
        Path("/usr/share/fonts/truetype/dejavu"),
        Path("/usr/share/fonts/dejavu"),
        Path("/usr/share/fonts/TTF"),
    ]
    for candidate in candidates:
        if candidate.is_dir() and any(candidate.glob("DejaVuSans*.ttf")):
            return candidate
    if shutil.which("fc-match"):
        try:
            out = subprocess.check_output(
                ["fc-match", "-f", "%{file}", "DejaVu Sans"], text=True, timeout=10
            ).strip()
        except (subprocess.SubprocessError, OSError):
            out = ""
        if out and "ejaVu" in out:
            path = Path(out).parent
            if path.is_dir() and any(path.glob("DejaVuSans*.ttf")):
                return path
    return None


def prepare_fontconfig(work_dir: Path | None = None) -> tuple[Path, str]:
    """Write a fontconfig file exposing only DejaVu fallback fonts."""
    base = work_dir or (runtime_dir() / "fontconfig")
    dejavu = _find_dejavu_dir()
    if dejavu is None:
        raise BrowserSetupError(
            "DejaVu fonts are required for deterministic browser fallback validation; install fonts-dejavu-core"
        )
    base.mkdir(parents=True, exist_ok=True)
    cache = base / "cache"
    cache.mkdir(parents=True, exist_ok=True)
    conf = base / "fonts.conf"
    conf.write_text(
        '<?xml version="1.0"?>\n'
        '<!DOCTYPE fontconfig SYSTEM "urn:fontconfig:fonts.dtd">\n'
        "<fontconfig>\n"
        f"  <dir>{html.escape(str(dejavu))}</dir>\n"
        f"  <cachedir>{html.escape(str(cache))}</cachedir>\n"
        "</fontconfig>\n",
        encoding="utf-8",
    )
    return conf, "dejavu-only"


def _prepare_runtime_env(conf: Path) -> dict[str, str]:
    env = dict(os.environ)
    env["FONTCONFIG_FILE"] = str(conf)
    root = runtime_dir()
    tmp = root / "tmp"
    tmp.mkdir(parents=True, exist_ok=True)
    env.setdefault("TMPDIR", str(tmp))
    browsers = root / "ms-playwright"
    if "PLAYWRIGHT_BROWSERS_PATH" not in env and browsers.is_dir():
        env["PLAYWRIGHT_BROWSERS_PATH"] = str(browsers)
    os.environ.setdefault("PLAYWRIGHT_BROWSERS_PATH", env.get("PLAYWRIGHT_BROWSERS_PATH", ""))
    return env


def _pixel_diff(png_a: bytes, png_b: bytes) -> dict:
    from PIL import Image, ImageChops

    image_a = Image.open(io.BytesIO(png_a)).convert("RGB")
    image_b = Image.open(io.BytesIO(png_b)).convert("RGB")
    if image_a.size != image_b.size:
        return {
            "size_mismatch": [list(image_a.size), list(image_b.size)],
            "pixels_any": None,
            "pixels_gt8": None,
            "max_diff": None,
            "fraction_any": None,
            "bbox": None,
        }
    diff = ImageChops.difference(image_a, image_b)
    r, g, b = diff.split()
    strongest = ImageChops.lighter(ImageChops.lighter(r, g), b)
    histogram = strongest.histogram()
    total = image_a.size[0] * image_a.size[1]
    pixels_any = sum(histogram[1:])
    pixels_gt8 = sum(histogram[9:])
    max_diff = max((value for value, count in enumerate(histogram) if count), default=0)
    bbox = strongest.getbbox()
    return {
        "pixels_any": int(pixels_any),
        "pixels_gt8": int(pixels_gt8),
        "max_diff": int(max_diff),
        "fraction_any": round(pixels_any / total, 6),
        "bbox": list(bbox) if bbox else None,
    }


def _case_css_and_html(
    index: int,
    case: BrowserCase,
    baseline_woff2: dict[str, bytes],
) -> tuple[str, str]:
    family_full = f"GlyphSeamFull{index}"
    family_split = f"GlyphSeamSplit{index}"
    built = case.built
    font_key = built.spec.font_key
    styles: list[str] = [
        f'@font-face {{ font-family: "{family_full}"; src: url("{data_url_woff2(baseline_woff2[font_key])}") format("woff2"); }}'
    ]
    if built.spec.use_original or not built.artifacts:
        styles.append(
            f'@font-face {{ font-family: "{family_split}"; src: url("{data_url_woff2(baseline_woff2[font_key])}") format("woff2"); }}'
        )
    else:
        for face, artifact in zip(built.faces, built.artifacts):
            styles.append(
                f'@font-face {{ font-family: "{family_split}"; src: url("{data_url_woff2(artifact.woff2_path.read_bytes())}") format("woff2"); unicode-range: {face.ranges_text}; }}'
            )
    styles.append(
        f"""
.gs-canvas {{ position: relative; width: {CANVAS_WIDTH}px; height: {CANVAS_HEIGHT}px; background: #ffffff; overflow: hidden; }}
.gs-sample {{ position: absolute; left: {SAMPLE_LEFT}px; top: {SAMPLE_TOP}px; font-size: {FONT_SIZE_PX}px; line-height: 1.4; white-space: nowrap; color: #000000; font-weight: 400; font-style: normal; font-kerning: normal; font-variant-ligatures: normal; }}
"""
    )
    text_html = html.escape(case.text)
    markup = (
        f'<div class="gs-canvas" id="c"><span class="gs-sample" id="b" style="font-family:\'{family_full}\'">{text_html}</span></div>'
        f'<div class="gs-canvas" id="d"><span class="gs-sample" id="s" style="font-family:\'{family_split}\'">{text_html}</span></div>'
    )
    document = (
        "<!doctype html><html><head><meta charset='utf-8'><style>"
        + "\n".join(styles)
        + "body { margin: 0; background: #fff; }</style></head><body>"
        + markup
        + "</body></html>"
    )
    return document, family_full + "|" + family_split


def _measure_in_page(page, families: str, text: str, repeats: int) -> dict:
    family_full, family_split = families.split("|")
    return page.evaluate(
        """async ({familyFull, familySplit, text, repeats}) => {
            const out = {errors: [], faces: []};
            for (const fam of [familyFull, familySplit]) {
                try { await document.fonts.load(`72px "${fam}"`, text); }
                catch (e) { out.errors.push(fam + ': ' + String(e)); }
            }
            await document.fonts.ready;
            const wanted = new Set(['"' + familyFull + '"', familyFull, '"' + familySplit + '"', familySplit]);
            for (const face of document.fonts) {
                if (wanted.has(face.family)) {
                    out.faces.push({family: face.family, status: face.status, unicodeRange: face.unicodeRange});
                }
            }
            function one(spanId, canvasId) {
                const el = document.getElementById(spanId);
                const canvas = document.getElementById(canvasId);
                const r = el.getBoundingClientRect();
                const cr = canvas.getBoundingClientRect();
                const rg = document.createRange();
                rg.selectNodeContents(el);
                const rr = rg.getBoundingClientRect();
                return {
                    elementWidth: r.width, elementHeight: r.height,
                    rangeWidth: rr.width, rangeHeight: rr.height,
                    rangeLeft: rr.left - cr.left, rangeTop: rr.top - cr.top,
                    rangeRight: rr.right - cr.left, rangeBottom: rr.bottom - cr.top,
                };
            }
            out.baseline = []; out.split = [];
            for (let i = 0; i < repeats; i++) {
                out.baseline.push(one('b', 'c'));
                out.split.push(one('s', 'd'));
            }
            out.check = {
                baseline: document.fonts.check(`72px "${familyFull}"`, text),
                split: document.fonts.check(`72px "${familySplit}"`, text),
            };
            return out;
        }""",
        {"familyFull": family_full, "familySplit": family_split, "text": text, "repeats": repeats},
    )


def _platform_fonts(page, client, selector: str) -> list[dict]:
    doc = client.send("DOM.getDocument")
    node = client.send("DOM.querySelector", {"nodeId": doc["root"]["nodeId"], "selector": selector})
    if not node.get("nodeId"):
        return []
    result = client.send("CSS.getPlatformFontsForNode", {"nodeId": node["nodeId"]})
    return [
        {
            "family": item.get("familyName"),
            "postscript": item.get("postScriptName"),
            "custom": bool(item.get("isCustomFont")),
            "glyphs": item.get("glyphCount"),
        }
        for item in result.get("fonts", [])
    ]


def _mode(values: list) -> float | None:
    if not values:
        return None
    return values[0]


def run_browser_validation(
    cases: list[BrowserCase],
    *,
    repeats: int = 3,
    font_size_px: int = FONT_SIZE_PX,
    capture_screenshots: bool = True,
    stop_on_error: bool = True,
) -> dict:
    """Validate cases in real headless Chromium and return a JSON-ready report."""
    if not cases:
        return {"browser": {}, "cases": [], "summary": {"cases": 0}}
    if font_size_px != FONT_SIZE_PX:
        raise ValueError(f"browser harness is pinned to {FONT_SIZE_PX}px")
    try:
        from playwright.sync_api import Error as PlaywrightError
        from playwright.sync_api import sync_playwright
    except ImportError as exc:  # pragma: no cover - optional dependency
        raise BrowserSetupError("playwright is not installed; run `uv sync --extra browser`") from exc

    conf, fontconfig_mode = prepare_fontconfig()
    env = _prepare_runtime_env(conf)
    os.environ["FONTCONFIG_FILE"] = str(conf)

    baseline_woff2: dict[str, bytes] = {}
    for case in cases:
        key = case.built.spec.font_key
        if key not in baseline_woff2:
            baseline_woff2[key] = to_woff2_bytes(case.full_font.sfnt)

    results: list[dict] = []
    browser_version = None
    shot_dir = runtime_dir() / "browser"
    with sync_playwright() as playwright:
        try:
            browser = playwright.chromium.launch(headless=True, args=BROWSER_ARGS, env=env)
        except PlaywrightError as exc:
            raise BrowserSetupError(f"could not launch Chromium: {exc}") from exc
        browser_version = browser.version
        try:
            page = browser.new_page(viewport={"width": 640, "height": 420}, device_scale_factor=1)
            client = page.context.new_cdp_session(page)
            client.send("DOM.enable")
            client.send("CSS.enable")
            for index, case in enumerate(cases):
                document, families = _case_css_and_html(index, case, baseline_woff2)
                page.set_content(document, wait_until="load")
                measured = _measure_in_page(page, families, case.text, repeats)
                page.wait_for_timeout(40)
                baseline_shots = [page.locator("#c").screenshot(type="png") for _ in range(repeats)]
                split_shots = [page.locator("#d").screenshot(type="png") for _ in range(repeats)]
                cdp_baseline = _platform_fonts(page, client, "#b")
                cdp_split = _platform_fonts(page, client, "#s")

                base_widths = [round(row["rangeWidth"], 6) for row in measured["baseline"]]
                split_widths = [round(row["rangeWidth"], 6) for row in measured["split"]]
                base_el_widths = [round(row["elementWidth"], 6) for row in measured["baseline"]]
                split_el_widths = [round(row["elementWidth"], 6) for row in measured["split"]]
                base_boxes = [
                    {k: round(v, 6) for k, v in row.items() if k not in ("elementWidth",)}
                    for row in measured["baseline"]
                ]
                split_boxes = [
                    {k: round(v, 6) for k, v in row.items() if k not in ("elementWidth",)}
                    for row in measured["split"]
                ]
                base_noise = [_pixel_diff(baseline_shots[0], shot) for shot in baseline_shots[1:]]
                split_noise = [_pixel_diff(split_shots[0], shot) for shot in split_shots[1:]]
                repeat_diffs = [_pixel_diff(baseline_shots[r], split_shots[r]) for r in range(repeats)]

                width_delta = round(split_widths[0] - base_widths[0], 6)
                element_width_delta = round(split_el_widths[0] - base_el_widths[0], 6)
                bbox_delta = {
                    key: round(split_boxes[0][key] - base_boxes[0][key], 6)
                    for key in ("rangeWidth", "rangeHeight", "rangeLeft", "rangeTop", "rangeRight", "rangeBottom")
                }
                pixel_noise_max = max(
                    [int(item.get("pixels_any") or 0) for item in base_noise + split_noise] or [0]
                )
                pixel_counts = [int(item.get("pixels_any") or 0) for item in repeat_diffs]
                pixel_max_diffs = [int(item.get("max_diff") or 0) for item in repeat_diffs]
                widths_repeatable = len(set(base_widths)) == 1 and len(set(split_widths)) == 1
                bboxes_repeatable = all(box == base_boxes[0] for box in base_boxes) and all(
                    box == split_boxes[0] for box in split_boxes
                )
                pixels_repeatable = all(item == repeat_diffs[0] for item in repeat_diffs)
                width_changed = abs(width_delta) > 0.01 or abs(element_width_delta) > 0.01
                bbox_changed = any(abs(value) > 0.01 for value in bbox_delta.values())
                pixels_changed = min(pixel_counts) > pixel_noise_max and min(pixel_max_diffs) > 0
                deterministic = widths_repeatable and bboxes_repeatable and pixels_repeatable and pixel_noise_max == 0
                visible = width_changed or bbox_changed or pixels_changed

                full_result, split_result, hb_diff = shape_and_compare(case.full_font, case.built.collection, case.text)
                hb_info = None
                if hb_diff is not None:
                    hb_info = {
                        "advance_delta": hb_diff.advance_delta,
                        "glyph_count_delta": hb_diff.glyph_count_delta,
                        "fields_changed": list(hb_diff.fields_changed),
                        "advance_full": full_result.advance,
                        "advance_split": split_result.advance,
                    }
                screenshots_meta = None
                if capture_screenshots:
                    shot_dir.mkdir(parents=True, exist_ok=True)
                    safe = "".join(ch if ch.isalnum() or ch in "-_" else "_" for ch in case.case_id)
                    base_path = shot_dir / f"{safe}-baseline.png"
                    split_path = shot_dir / f"{safe}-split.png"
                    base_path.write_bytes(baseline_shots[0])
                    split_path.write_bytes(split_shots[0])
                    screenshots_meta = {
                        "baseline_png_sha256": hashlib.sha256(baseline_shots[0]).hexdigest(),
                        "split_png_sha256": hashlib.sha256(split_shots[0]).hexdigest(),
                        "baseline_png_bytes": len(baseline_shots[0]),
                        "split_png_bytes": len(split_shots[0]),
                    }
                    case.screenshots = {"baseline": baseline_shots[0], "split": split_shots[0]}
                result = {
                    "case_id": case.case_id,
                    "config_id": case.config_id,
                    "kind": case.kind,
                    "text": case.text,
                    "codepoints": [f"U+{ord(ch):04X}" for ch in case.text],
                    "baseline": {
                        "range_width_px_runs": base_widths,
                        "element_width_px_runs": base_el_widths,
                        "range_bbox_px_runs": base_boxes,
                        "faces": [face for face in measured["faces"] if face["family"].strip('"') == families.split("|")[0]],
                        "cdp_platform_fonts": cdp_baseline,
                    },
                    "split": {
                        "range_width_px_runs": split_widths,
                        "element_width_px_runs": split_el_widths,
                        "range_bbox_px_runs": split_boxes,
                        "faces": [face for face in measured["faces"] if face["family"].strip('"') == families.split("|")[1]],
                        "cdp_platform_fonts": cdp_split,
                    },
                    "font_checks": measured["check"],
                    "font_load_errors": measured["errors"],
                    "width_delta_px": width_delta,
                    "element_width_delta_px": element_width_delta,
                    "bbox_delta_px": bbox_delta,
                    "pixel_diff_runs": repeat_diffs,
                    "pixel_noise_runs": {"baseline": base_noise, "split": split_noise},
                    "noise": {
                        "pixel_noise_max": pixel_noise_max,
                        "widths_repeatable": widths_repeatable,
                        "bboxes_repeatable": bboxes_repeatable,
                        "pixels_repeatable": pixels_repeatable,
                    },
                    "deterministic": deterministic,
                    "width_changed": width_changed,
                    "bbox_changed": bbox_changed,
                    "pixels_changed": pixels_changed,
                    "browser_visible_difference": visible,
                    "harfbuzz": hb_info,
                    "screenshots": screenshots_meta,
                }
                results.append(result)
                if stop_on_error and not deterministic:
                    raise BrowserSetupError(f"non-deterministic browser measurement for {case.case_id}: {result['noise']}")
            page.close()
        finally:
            browser.close()

    broken = [row for row in results if row["kind"] == "broken"]
    controls = [row for row in results if row["kind"] == "control"]
    summary = {
        "cases": len(results),
        "broken_cases": len(broken),
        "broken_browser_visible": sum(1 for row in broken if row["browser_visible_difference"]),
        "broken_width_changed": sum(1 for row in broken if row["width_changed"]),
        "broken_pixels_changed": sum(1 for row in broken if row["pixels_changed"]),
        "control_cases": len(controls),
        "control_false_positives": sum(1 for row in controls if row["browser_visible_difference"]),
        "deterministic_cases": sum(1 for row in results if row["deterministic"]),
        "pixel_noise_max": max([row["noise"]["pixel_noise_max"] for row in results] or [0]),
    }
    report = {
        "browser": {
            "engine": "chromium",
            "version": browser_version,
            "playwright": _playwright_version(),
            "headless": True,
            "args": BROWSER_ARGS,
            "fontconfig": fontconfig_mode,
            "device_scale_factor": 1,
            "font_size_px": FONT_SIZE_PX,
            "viewport_px": {"width": 640, "height": 420},
            "canvas_px": {"width": CANVAS_WIDTH, "height": CANVAS_HEIGHT},
            "repeats": repeats,
            "rendering": "software (--disable-gpu)",
            "visibility_rule": "width, layout bbox, or pixel diff (> repeat noise) stable across all repeats",
            "scope": "probe sequences for all 30 broken configurations and 12 selected intact controls (4 per font)",
        },
        "summary": summary,
        "cases": results,
    }
    return report


def _playwright_version() -> str:
    try:
        from importlib.metadata import version

        return version("playwright")
    except Exception:  # pragma: no cover
        return "unknown"
