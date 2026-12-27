"""Candidate generation, shaping verification, minimization and graph components."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Iterable

from .collection import FontCollection
from .fontio import LoadedFont
from .relations import MarkRule, RelationSet
from .shaping import ShapingDiff, ShapingResult, compare_shapings, shape_collection, shape_text

KIND_ORDER = {"kern": 0, "mark": 1, "ligature": 2}


@dataclass(frozen=True)
class Candidate:
    text: str
    kind: str
    mechanism: str
    face_indices: tuple[int | None, ...]
    cross_subset: bool
    evidence: dict

    def as_dict(self) -> dict:
        return {
            "text": self.text,
            "codepoints": [f"U+{ord(ch):04X}" for ch in self.text],
            "kind": self.kind,
            "mechanism": self.mechanism,
            "face_indices": list(self.face_indices),
            "cross_subset": self.cross_subset,
            "evidence": self.evidence,
        }


@dataclass
class DetectionResult:
    candidates_tested: int
    candidates_by_kind: dict[str, int]
    witnesses: list["Witness"] = field(default_factory=list)
    candidates: list[Candidate] = field(default_factory=list)

    @property
    def detected(self) -> bool:
        return bool(self.witnesses)

    def to_summary(self) -> dict:
        detections = sum(1 for w in self.witnesses if w.cross_subset)
        return {
            "candidates_tested": self.candidates_tested,
            "candidates_by_kind": self.candidates_by_kind,
            "witnesses": len(self.witnesses),
            "cross_subset_witnesses": detections,
            "detected": self.detected,
            "minimal_sequences": [w.minimal_text for w in self.witnesses[:12]],
        }


@dataclass
class Witness:
    original_text: str
    minimal_text: str
    kind: str
    mechanism: str
    evidence: dict
    face_indices: tuple[int | None, ...]
    face_ranges: tuple[str, ...]
    cross_subset: bool
    diff: ShapingDiff
    full: ShapingResult
    split: ShapingResult
    minimization_checks: int = 0

    def as_dict(self, names: LoadedFont | None = None) -> dict:
        return {
            "original_text": self.original_text,
            "minimal_text": self.minimal_text,
            "codepoints": [f"U+{ord(ch):04X}" for ch in self.minimal_text],
            "kind": self.kind,
            "mechanism": self.mechanism,
            "evidence": self.evidence,
            "face_indices": list(self.face_indices),
            "face_ranges": list(self.face_ranges),
            "cross_subset": self.cross_subset,
            "minimization_checks": self.minimization_checks,
            "diff": self.diff.summary(),
            "full": self.full.to_dict(names),
            "split": self.split.to_dict(names),
        }


def _bucket_key(candidate: Candidate) -> tuple:
    return (candidate.kind, candidate.face_indices)


def _make_candidate(collection: FontCollection, text: str, kind: str, mechanism: str, evidence: dict) -> Candidate:
    indices = collection.face_indices(text)
    cross = len(set(indices)) > 1
    return Candidate(
        text=text,
        kind=kind,
        mechanism=mechanism,
        face_indices=indices,
        cross_subset=cross,
        evidence=evidence,
    )


def _rank_candidate(candidate: Candidate) -> tuple:
    if candidate.kind == "kern":
        value = abs(int(candidate.evidence.get("value", 0)))
        return (0, -value, candidate.text)
    if candidate.kind == "ligature":
        return (0, -len(candidate.text), candidate.text)
    return (0, 0, candidate.text)


def generate_candidates(
    collection: FontCollection,
    relations: RelationSet,
    *,
    max_per_group: int = 20,
    max_within_per_group: int = 3,
    max_per_kind: int = 320,
    include_within: bool = True,
) -> list[Candidate]:
    """Derive candidate sequences from shaping relations and CSS boundaries.

    Every relation whose characters are assigned to different faces is a
    cross-subset candidate.  A small deterministic sample of within-subset
    relations is also included so subsetter-induced regressions inside a run
    can be observed.  Groups are keyed by ``(kind, per-character face index)``
    and truncated deterministically.
    """
    # kerning and ligatures are small enough to rank per boundary group.
    ranked: dict[tuple, list[Candidate]] = {}
    for rule in relations.kern.values():
        candidate = _make_candidate(
            collection,
            rule.text,
            "kern",
            f"GPOS PairPos lookup {rule.lookup}" + (f" [{','.join(rule.features)}]" if rule.features else ""),
            {"value": rule.value, "field": rule.field, "lookup": rule.lookup, "features": list(rule.features)},
        )
        if not include_within and not candidate.cross_subset:
            continue
        ranked.setdefault(_bucket_key(candidate), []).append(candidate)
    for rule in relations.ligatures.values():
        text = rule.text
        candidate = _make_candidate(
            collection,
            text,
            "ligature",
            f"GSUB LigatureSubst lookup {rule.lookup}" + (f" [{','.join(rule.features)}]" if rule.features else ""),
            {
                "ligature_glyph": rule.ligature_glyph,
                "components": list(rule.components),
                "lookup": rule.lookup,
                "features": list(rule.features),
            },
        )
        if not include_within and not candidate.cross_subset:
            continue
        ranked.setdefault(_bucket_key(candidate), []).append(candidate)

    selected: dict[tuple, list[Candidate]] = {}
    for key, bucket in ranked.items():
        bucket.sort(key=_rank_candidate)
        cap = max_per_group if any(c.cross_subset for c in bucket) else max_within_per_group
        selected[key] = bucket[:cap]

    # Marks can be numerous (thousands of base x mark pairs); walk lazily and
    # keep the first deterministic candidates per boundary group.  Once every
    # possible (anchor face, mark face) group is full, further pairs cannot
    # change the selection.
    mark_groups: dict[tuple, list[Candidate]] = {}
    full_groups: set[tuple] = set()
    face_slots: list[int | None] = [*range(len(collection.faces)), None]
    possible_groups = len(face_slots) ** 2
    for rule_kind, anchor, mark, rule in relations.iter_mark_pairs():
        text = anchor + mark
        indices = collection.face_indices(text)
        cross = len(set(indices)) > 1
        if not include_within and not cross:
            continue
        key = ("mark", indices)
        bucket = mark_groups.setdefault(key, [])
        cap = max_per_group if cross else max_within_per_group
        if len(bucket) >= cap:
            full_groups.add(key)
            if len(full_groups) >= possible_groups:
                break
            continue
        bucket.append(
            Candidate(
                text=text,
                kind="mark",
                mechanism=f"GPOS {'MarkBasePos' if rule.kind == 'mark-base' else 'MarkMarkPos'} lookup {rule.lookup}"
                + (f" [{','.join(rule.features)}]" if rule.features else ""),
                face_indices=indices,
                cross_subset=cross,
                evidence={"rule_kind": rule.kind, "lookup": rule.lookup, "features": list(rule.features)},
            )
        )
        if len(bucket) >= cap:
            full_groups.add(key)
            if len(full_groups) >= possible_groups:
                break

    for key, bucket in mark_groups.items():
        selected[key] = bucket

    candidates: list[Candidate] = []
    by_kind: dict[str, int] = {}
    ordered_keys = sorted(
        selected,
        key=lambda k: (
            KIND_ORDER.get(k[0], 9),
            any(c.cross_subset for c in selected[k]) is False,
            tuple(-1 if idx is None else idx for idx in k[1]),
        ),
    )
    for key in ordered_keys:
        kind = key[0]
        limit = max_per_kind
        if by_kind.get(kind, 0) >= limit:
            continue
        room = limit - by_kind.get(kind, 0)
        bucket = selected[key]
        for candidate in bucket[:room]:
            candidates.append(candidate)
            by_kind[kind] = by_kind.get(kind, 0) + 1
    return candidates


def shape_and_compare(full_font: LoadedFont, collection: FontCollection, text: str) -> tuple[ShapingResult, ShapingResult, ShapingDiff | None]:
    full = shape_text(full_font, text)
    split = shape_collection(collection, text)
    return full, split, compare_shapings(full, split)


def minimize_sequence(
    full_font: LoadedFont,
    collection: FontCollection,
    text: str,
    shape_cache: dict[str, tuple[ShapingResult, ShapingResult, ShapingDiff | None]] | None = None,
    *,
    require_cross_subset: bool = False,
) -> tuple[str, ShapingResult, ShapingResult, ShapingDiff, int]:
    """Greedily delete characters while the shaping difference persists.

    When ``require_cross_subset`` is true, a shorter trial is accepted only if it
    still spans at least two faces.  This keeps minimized witnesses tied to the
    CSS unicode-range boundary instead of collapsing to unrelated effects of a
    subset being incomplete (for example, a lone combining mark losing
    HarfBuzz's U+25CC dotted-circle fallback).
    """

    def evaluate(value: str):
        if shape_cache is not None and value in shape_cache:
            return shape_cache[value]
        result = shape_and_compare(full_font, collection, value)
        if shape_cache is not None:
            shape_cache[value] = result
        return result

    checks = 0
    current = text
    full, split, diff = evaluate(current)
    if diff is None:
        raise ValueError("cannot minimize a sequence that does not differ")
    changed = True
    while changed and len(current) > 1:
        changed = False
        for index in range(len(current)):
            trial = current[:index] + current[index + 1 :]
            if not trial:
                continue
            checks += 1
            t_full, t_split, t_diff = evaluate(trial)
            if t_diff is not None and (not require_cross_subset or collection.is_cross_subset(trial)):
                current = trial
                full, split, diff = t_full, t_split, t_diff
                changed = True
                break
    return current, full, split, diff, checks


def _face_ranges(collection: FontCollection, face_indices: Iterable[int | None]) -> tuple[str, ...]:
    out: list[str] = []
    for index in face_indices:
        if index is None:
            out.append("uncovered")
        else:
            out.append(collection.ranges_text(index))
    return tuple(out)


def detect(
    full_font: LoadedFont,
    collection: FontCollection,
    relations: RelationSet,
    *,
    max_per_group: int = 20,
    max_per_kind: int = 320,
    include_within: bool = True,
    minimize: bool = True,
) -> DetectionResult:
    """Generate candidates, verify them with HarfBuzz and minimize differences."""
    candidates = generate_candidates(
        collection,
        relations,
        max_per_group=max_per_group,
        max_per_kind=max_per_kind,
        include_within=include_within,
    )
    by_kind: dict[str, int] = {}
    for candidate in candidates:
        by_kind[candidate.kind] = by_kind.get(candidate.kind, 0) + 1
    shape_cache: dict[str, tuple[ShapingResult, ShapingResult, ShapingDiff | None]] = {}
    witnesses: list[Witness] = []
    seen: set[tuple[str, str]] = set()
    for candidate in candidates:
        if candidate.text in shape_cache:
            full, split, diff = shape_cache[candidate.text]
        else:
            full, split, diff = shape_and_compare(full_font, collection, candidate.text)
            shape_cache[candidate.text] = (full, split, diff)
        if diff is None:
            continue
        checks = 0
        minimal = candidate.text
        if minimize:
            minimal, full, split, diff, checks = minimize_sequence(
                full_font,
                collection,
                candidate.text,
                shape_cache,
                require_cross_subset=candidate.cross_subset,
            )
        key = (minimal, candidate.kind)
        if key in seen:
            continue
        seen.add(key)
        indices = collection.face_indices(minimal)
        witnesses.append(
            Witness(
                original_text=candidate.text,
                minimal_text=minimal,
                kind=candidate.kind,
                mechanism=candidate.mechanism,
                evidence=dict(candidate.evidence),
                face_indices=indices,
                face_ranges=_face_ranges(collection, indices),
                cross_subset=len(set(indices)) > 1,
                diff=diff,
                full=full,
                split=split,
                minimization_checks=checks,
            )
        )
    return DetectionResult(
        candidates_tested=len(candidates),
        candidates_by_kind=by_kind,
        witnesses=witnesses,
        candidates=candidates,
    )


class _DisjointSet:
    def __init__(self, items: Iterable[int]) -> None:
        self.parent = {item: item for item in items}

    def find(self, item: int) -> int:
        parent = self.parent
        root = item
        while parent[root] != root:
            root = parent[root]
        while parent[item] != root:
            parent[item], item = root, parent[item]
        return root

    def union(self, a: int, b: int) -> None:
        ra, rb = self.find(a), self.find(b)
        if ra != rb:
            if ra < rb:
                self.parent[rb] = ra
            else:
                self.parent[ra] = rb


def _union_mark_rule(dsu: _DisjointSet, rule: MarkRule) -> None:
    # anchors: [(char, classes)], marks_by_class: [(mark chars...)]
    anchors_by_class: dict[int, list[str]] = {}
    for anchor, classes in rule.anchors:
        for cls in classes:
            anchors_by_class.setdefault(cls, []).append(anchor)
    for cls, anchors in anchors_by_class.items():
        if not (0 <= cls < len(rule.marks_by_class)):
            continue
        marks = rule.marks_by_class[cls]
        if not marks:
            continue
        rep = ord(marks[0])
        for mark in marks[1:]:
            dsu.union(rep, ord(mark))
        for anchor in anchors:
            dsu.union(ord(anchor), rep)


def relation_components(relations: RelationSet, cmap: dict[int, str]) -> list[list[int]]:
    """Connected components of characters linked by extracted shaping relations.

    Vertices are all codepoints in ``cmap``.  Kerning pairs, ligature component
    tuples and mark attachment pairs are edges.  Splitting the font *between*
    components leaves every extracted relation inside a single subset.
    """
    dsu = _DisjointSet(cmap.keys())
    for left, right in relations.kern:
        dsu.union(ord(left), ord(right))
    for rule in relations.ligatures.values():
        if len(rule.components) < 2:
            continue
        first = ord(rule.components[0])
        for char in rule.components[1:]:
            dsu.union(first, ord(char))
    for rule in relations.mark_rules:
        _union_mark_rule(dsu, rule)
    groups: dict[int, list[int]] = {}
    for cp in sorted(cmap):
        groups.setdefault(dsu.find(cp), []).append(cp)
    components = list(groups.values())
    components.sort(key=lambda comp: (-len(comp), comp[0] if comp else 0))
    return components
