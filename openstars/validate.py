"""Recompute every contract's ratings and compare them with CMS's published values."""

from __future__ import annotations

from collections import Counter, defaultdict
from dataclasses import dataclass, field

from .data import Dataset
from .engine import Engine


@dataclass
class Comparison:
    level: str
    total: int = 0
    matched: int = 0
    mismatches: list[tuple[str, object, object]] = field(default_factory=list)  # (contract, ours, cms)

    @property
    def rate(self) -> float:
        return self.matched / self.total if self.total else 1.0

    def add(self, contract: str, ours: object, cms: object) -> None:
        self.total += 1
        if ours == cms:
            self.matched += 1
        else:
            self.mismatches.append((contract, ours, cms))


def compare_ratings(ds: Dataset, engine: Engine) -> dict[str, Comparison]:
    out = {k: Comparison(k) for k in ("C", "D", "overall", "domains")}
    for c in ds.contracts.values():
        results = engine.rate(c)
        for key in ("C", "D", "overall"):
            out[key].add(c.id, results[key].value, c.published.get(key))
        for dom, value in engine.domain_stars(c).items():
            cms = c.published_domains.get(dom)
            if isinstance(cms, float) or isinstance(value, float):
                out["domains"].add(f"{c.id}:{dom}", value, cms)
    return out


def compare_measure_stars(ds: Dataset) -> tuple[Comparison, dict[str, Comparison]]:
    """Score -> star via published cut points, vs. published measure stars."""
    overall = Comparison("measure stars")
    by_measure: dict[str, Comparison] = defaultdict(lambda: Comparison("measure"))
    for c in ds.contracts.values():
        for mid, star in c.stars.items():
            score = c.scores.get(mid)
            cp = ds.cut_points(c, mid)
            if star is None or score is None or cp is None:
                continue
            ours = cp.star(score)
            overall.add(c.id, ours, star)
            by_measure[mid].level = mid
            by_measure[mid].add(c.id, ours, star)
    return overall, dict(by_measure)


def summarize(comps: dict[str, Comparison]) -> str:
    lines = []
    for k, cmp in comps.items():
        lines.append(f"{k:>9}: {cmp.matched}/{cmp.total} match ({100 * cmp.rate:.1f}%)")
        kinds = Counter((type(o).__name__, type(p).__name__) for _, o, p in cmp.mismatches)
        if cmp.mismatches:
            lines.append(f"           mismatch kinds: {dict(kinds)}")
    return "\n".join(lines)
