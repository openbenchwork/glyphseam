"""``cmap`` coverage helpers and advertised-versus-actual range diagnostics."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Iterable, Mapping

from .css import (
    Interval,
    format_unicode_range,
    normalize_ranges,
    ranges_count,
    ranges_from_codepoints,
    ranges_intersect,
    ranges_subtract,
)


@dataclass(frozen=True)
class CoverageReport:
    advertised_codepoints: int
    cmap_codepoints: int
    covered_cmap_codepoints: int
    missing_from_cmap: int
    cmap_outside_range: int
    advertised_ranges: tuple[Interval, ...]
    actual_covered_ranges: tuple[Interval, ...]

    def as_dict(self) -> dict:
        return {
            "advertised_codepoints": self.advertised_codepoints,
            "cmap_codepoints": self.cmap_codepoints,
            "covered_cmap_codepoints": self.covered_cmap_codepoints,
            "missing_from_cmap": self.missing_from_cmap,
            "cmap_outside_range": self.cmap_outside_range,
        }


def coverage_for_ranges(cmap: Mapping[int, str] | Iterable[int], advertised: Iterable[Interval]) -> CoverageReport:
    """Compare advertised CSS ranges with a font's actual cmap coverage."""
    cps = set(cmap) if isinstance(cmap, Mapping) else set(cmap)
    cmap_ranges = ranges_from_codepoints(cps)
    adv = normalize_ranges(advertised)
    covered_ranges = ranges_intersect(cmap_ranges, adv)
    covered = ranges_count(covered_ranges)
    cmap_total = len(cps)
    advertised_total = ranges_count(adv)
    return CoverageReport(
        advertised_codepoints=advertised_total,
        cmap_codepoints=cmap_total,
        covered_cmap_codepoints=covered,
        missing_from_cmap=advertised_total - covered,
        cmap_outside_range=cmap_total - covered,
        advertised_ranges=adv,
        actual_covered_ranges=covered_ranges,
    )


def missing_cmap_ranges(cmap: Mapping[int, str] | Iterable[int], advertised: Iterable[Interval]) -> tuple[Interval, ...]:
    """Advertised ranges with no glyph in the font (bounded by real cmap)."""
    cps = set(cmap) if isinstance(cmap, Mapping) else set(cmap)
    return ranges_subtract(advertised, ranges_from_codepoints(cps))


def brief_ranges(ranges: Iterable[Interval], max_ranges: int = 8) -> str:
    """Human-readable, length-bounded unicode-range rendering."""
    norm = normalize_ranges(ranges)
    if not norm:
        return "(none)"
    if len(norm) <= max_ranges:
        return format_unicode_range(norm)
    head = format_unicode_range(norm[:max_ranges])
    return f"{head}, ... (+{len(norm) - max_ranges} ranges)"


def cmap_summary(cmap: Mapping[int, str]) -> dict:
    """Small summary suitable for reports."""
    cps = sorted(cmap)
    return {
        "codepoints": len(cps),
        "min": f"U+{cps[0]:04X}" if cps else None,
        "max": f"U+{cps[-1]:04X}" if cps else None,
        "ranges": len(ranges_from_codepoints(cps)),
        "brief": brief_ranges(ranges_from_codepoints(cps)),
    }
