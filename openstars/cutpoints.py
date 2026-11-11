"""Parse CMS's human-readable cut points ("< 63 %", ">= 63 % to < 70 %",
"> 11 % to <= 13 %") into intervals, and map a measure score to a star."""

from __future__ import annotations

import math
import re
from dataclasses import dataclass

_BOUND = re.compile(r"(>=|<=|>|<)\s*(-?\d+(?:\.\d+)?)")


@dataclass(frozen=True)
class Interval:
    lo: float = -math.inf
    lo_inclusive: bool = False
    hi: float = math.inf
    hi_inclusive: bool = False

    def contains(self, x: float) -> bool:
        above = x >= self.lo if self.lo_inclusive else x > self.lo
        below = x <= self.hi if self.hi_inclusive else x < self.hi
        return above and below


@dataclass(frozen=True)
class CutPoints:
    intervals: tuple[Interval, ...]  # index 0 -> 1 star ... index 4 -> 5 stars
    higher_is_better: bool

    def star(self, score: float) -> int | None:
        for i, iv in enumerate(self.intervals):
            if iv.contains(score):
                return i + 1
        return None

    def threshold_for(self, star: int) -> tuple[float, bool] | None:
        """(boundary value, inclusive) a score must reach for ``star`` stars."""
        iv = self.intervals[star - 1]
        if self.higher_is_better:
            return (iv.lo, iv.lo_inclusive) if iv.lo != -math.inf else None
        return (iv.hi, iv.hi_inclusive) if iv.hi != math.inf else None


def parse_interval(text: str) -> Interval:
    bounds = _BOUND.findall(text)
    if not bounds:
        exact = re.fullmatch(r"\s*(-?\d+(?:\.\d+)?)\s*%?\s*", text)
        if exact:  # e.g. "100%": five stars only for a perfect score
            v = float(exact.group(1))
            return Interval(v, True, v, True)
        raise ValueError(f"unparseable cut point: {text!r}")
    iv = Interval()
    for op, num in bounds:
        v = float(num)
        if op in (">", ">="):
            iv = Interval(v, op == ">=", iv.hi, iv.hi_inclusive)
        else:
            iv = Interval(iv.lo, iv.lo_inclusive, v, op == "<=")
    return iv


def parse_cut_points(cells: list[str]) -> CutPoints | None:
    cells = [c.strip() for c in cells]
    if len(cells) != 5 or not all(cells):
        return None
    intervals = tuple(parse_interval(c) for c in cells)
    # 1 star is the open-ended bottom (higher is better) or top (lower is better).
    higher_is_better = intervals[0].lo == -math.inf
    return CutPoints(intervals, higher_is_better)
