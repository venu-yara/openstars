"""What-if analysis: which measure improvements move a contract to a target rating?

Each published cut point is a step a contract could climb. Raising a measure to level
L costs the score gap between the contract's current score and the L-star cut point,
normalized by that measure's 1->5 star span so that "3 points on a 0-100 HEDIS rate"
and "0.1 complaints per 1,000 members" are comparable.

Finding the true minimum is a knapsack-like problem made non-linear by the reward
factor (variance) and half-star rounding, so the search combines three passes, every
candidate re-scored through the full pipeline (weights, reward factor, CAI, hold
harmless):

1. greedy on the *continuous* pre-rounding score (it sees progress before a half-star
   boundary is crossed), taking the bump with the best gain per unit of effort, then
   pruning bumps the plan doesn't need;
2. local search: swap one bump for up to two cheaper ones while the target still holds;
3. exact branch-and-bound over subsets of the 12 cheapest single-star bumps, bounded
   by the best plan so far.

The cheapest result wins. It is a heuristic over the full space (multi-star bumps on
40+ measures); the README reports how it compares with exhaustive search.

Simplifications (stated in the UI and README): cut points, the improvement measures,
and CAI are held at their published values. In reality one contract's improvement
would shift cut points only marginally, but improvement-measure stars would change in
the following year.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field

from .data import Contract, Dataset
from .engine import Engine


@dataclass(frozen=True)
class Lever:
    measure: str
    name: str
    weight: float
    current_star: int
    current_score: float
    target_star: int
    target_score: float  # score needed at the cut point
    gap: float  # absolute score change needed
    effort: float  # gap normalized by the measure's 1->5 star span
    approximate: bool  # CAHPS: stars also depend on significance tests


@dataclass
class Plan:
    target: float
    reached: bool
    rating_before: float | str
    rating_after: float | str
    levers: list[Lever] = field(default_factory=list)
    effort: float = 0.0
    evaluated: int = 0


@dataclass(frozen=True)
class Risk:
    measure: str
    name: str
    star: int
    score: float
    margin: float  # how far the score is above the cut point it would fall below
    rating_if_lost: float | str


class WhatIf:
    def __init__(self, ds: Dataset, engine: Engine, include_cahps: bool = False) -> None:
        self.ds = ds
        self.engine = engine
        # CAHPS stars depend on significance tests, not just cut points; a score can
        # already clear the next cut point without earning the star. Off by default.
        self.include_cahps = include_cahps

    def rating_key(self, c: Contract) -> str:
        return {"MA-PD": "overall", "MA-Only": "C", "PDP": "D"}[c.kind]

    def _ladder(self, c: Contract, mid: str) -> list[Lever]:
        """All the levels this measure could be raised to, with their cost."""
        spec = self.engine.rules.measures[mid]
        star, score = c.stars.get(mid), c.scores.get(mid)
        cp = self.ds.cut_points(c, mid)
        if (star is None or score is None or cp is None or star >= 5 or spec.category == "improvement"
                or not self.engine.required(c, mid) or c.data_issue(mid)
                or (spec.cahps and not self.include_cahps)):
            return []
        bottom, top = cp.threshold_for(2), cp.threshold_for(5)
        span = abs(top[0] - bottom[0]) if bottom and top else 0.0
        out = []
        for level in range(star + 1, 6):
            th = cp.threshold_for(level)
            if th is None:
                continue
            value, inclusive = th
            target = value if inclusive else value + (0.01 if cp.higher_is_better else -0.01)
            gap = (target - score) if cp.higher_is_better else (score - target)
            # Score already past the cut point but star lower (CAHPS significance testing
            # or a disaster better-of star): charge one display unit, never zero.
            unit = 1.0 if span >= 5 else 0.01
            gap = max(gap, unit)
            out.append(Lever(mid, spec.name, spec.weight, star, score, level, target, gap,
                             gap / span if span else math.inf, spec.cahps))
        return out

    def levers(self, c: Contract) -> list[Lever]:
        """Every single one-star improvement available, with its effect on the rating."""
        return [lad[0] for mid in c.stars if (lad := self._ladder(c, mid))]

    def impact(self, c: Contract, lever: Lever) -> float | str:
        stars = dict(c.stars)
        stars[lever.measure] = lever.target_star
        return self.engine.summary(c, self.rating_key(c), stars).value

    def _evaluate(self, c: Contract, key: str, ladders: dict[str, list[Lever]],
                  levels: dict[str, int]) -> tuple[float | str, float]:
        stars = dict(c.stars)
        for mid, k in levels.items():
            if k:
                stars[mid] = ladders[mid][k - 1].target_star
        res = self.engine.summary(c, key, stars)
        chosen = res.chosen
        return res.value, (chosen.final if chosen else -math.inf)

    @staticmethod
    def _cost(ladders: dict[str, list[Lever]], levels: dict[str, int]) -> float:
        return sum(ladders[m][k - 1].effort for m, k in levels.items() if k)

    def path_to(self, c: Contract, target: float, max_bumps: int = 15) -> Plan:
        """Low-effort combination of measure improvements that reaches ``target`` stars."""
        key = self.rating_key(c)
        before, score = self._evaluate(c, key, {}, {})
        plan = Plan(target, False, before, before)
        if isinstance(before, str) or before >= target:
            plan.reached = not isinstance(before, str)
            return plan

        ladders = {mid: lad for mid in c.stars if (lad := self._ladder(c, mid))}
        levels = {mid: 0 for mid in ladders}
        value = before
        evaluated = 1
        for _ in range(max_bumps):
            best = None
            for mid, k in levels.items():
                if k >= len(ladders[mid]):
                    continue
                trial = {**levels, mid: k + 1}
                v, s = self._evaluate(c, key, ladders, trial)
                evaluated += 1
                step = ladders[mid][k].effort - (ladders[mid][k - 1].effort if k else 0.0)
                gain = s - score
                if isinstance(v, float) and v >= target:
                    gain += 10.0  # crossing the target beats any partial progress
                ratio = gain / max(step, 1e-3)
                if gain > 0 and (best is None or ratio > best[0]):
                    best = (ratio, mid, v, s)
            if best is None:
                break
            _, mid, value, score = best
            levels[mid] += 1
            if isinstance(value, float) and value >= target:
                break

        if not (isinstance(value, float) and value >= target):
            plan.evaluated = evaluated
            return plan

        # Prune: undo any bump (most expensive first) the target doesn't need.
        changed = True
        while changed:
            changed = False
            for mid in sorted((m for m in levels if levels[m]),
                              key=lambda m: -ladders[m][levels[m] - 1].effort):
                trial = {**levels, mid: levels[mid] - 1}
                v, _ = self._evaluate(c, key, ladders, trial)
                evaluated += 1
                if isinstance(v, float) and v >= target:
                    levels, changed = trial, True
                    break

        levels, n = self._improve(c, key, ladders, levels, target)
        evaluated += n
        exhaustive, n = self._exhaustive(c, key, ladders, target, self._cost(ladders, levels))
        evaluated += n
        if exhaustive is not None:
            levels = exhaustive

        value, _ = self._evaluate(c, key, ladders, levels)
        plan.reached, plan.rating_after = True, value
        plan.levers = [ladders[m][k - 1] for m, k in sorted(levels.items()) if k]
        plan.effort = self._cost(ladders, levels)
        plan.evaluated = evaluated
        return plan

    def _reaches(self, c, key, ladders, levels, target) -> bool:
        v, _ = self._evaluate(c, key, ladders, levels)
        return isinstance(v, float) and v >= target

    def _improve(self, c, key, ladders, levels, target, pool: int = 15):
        """Local search: drop one bump and add back at most two cheaper single-level
        bumps, while that lowers total effort and still reaches the target."""
        evaluated = 0
        improved = True
        while improved:
            improved = False
            cost = self._cost(ladders, levels)
            for drop in [m for m in levels if levels[m]]:
                base = {**levels, drop: levels[drop] - 1}
                adds = sorted((m for m in ladders if base[m] < len(ladders[m])),
                              key=lambda m: ladders[m][base[m]].effort)[:pool]
                options = [(a,) for a in adds] + [(a, b) for i, a in enumerate(adds) for b in adds[i:]]
                best = None
                for combo in options:
                    trial = dict(base)
                    for m in combo:
                        if trial[m] < len(ladders[m]):
                            trial[m] += 1
                    new_cost = self._cost(ladders, trial)
                    if new_cost >= cost - 1e-9 or (best and new_cost >= best[0]):
                        continue
                    evaluated += 1
                    if self._reaches(c, key, ladders, trial, target):
                        best = (new_cost, trial)
                if best:
                    levels, improved = best[1], True
                    break
        return levels, evaluated

    def _exhaustive(self, c, key, ladders, target, bound: float, pool: int = 12):
        """Exact search over subsets of the ``pool`` cheapest single-star bumps, pruned
        by the best cost found so far. Returns a cheaper plan than ``bound`` or None."""
        singles = sorted(ladders, key=lambda m: ladders[m][0].effort)[:pool]
        best, best_levels, evaluated = bound - 1e-9, None, 0

        def search(i: int, chosen: list[str], cost: float) -> None:
            nonlocal best, best_levels, evaluated
            if cost >= best:
                return
            if chosen:
                levels = {m: (1 if m in chosen else 0) for m in ladders}
                evaluated += 1
                if self._reaches(c, key, ladders, levels, target):
                    best, best_levels = cost, levels
                    return  # adding more bumps only costs more
            for j in range(i, len(singles)):
                m = singles[j]
                search(j + 1, chosen + [m], cost + ladders[m][0].effort)

        search(0, [], 0.0)
        return best_levels, evaluated

    def risks(self, c: Contract, margin_fraction: float = 0.1) -> list[Risk]:
        """Measures sitting just above a cut point whose loss would lower the rating."""
        key = self.rating_key(c)
        base = self.engine.summary(c, key).value
        out = []
        for mid, star in c.stars.items():
            score, cp = c.scores.get(mid), self.ds.cut_points(c, mid)
            spec = self.engine.rules.measures[mid]
            if (star is None or star <= 1 or score is None or cp is None
                    or spec.category == "improvement" or not self.engine.required(c, mid)):
                continue
            th, top = cp.threshold_for(star), cp.threshold_for(5)
            low = cp.threshold_for(2)
            if th is None or top is None or low is None:
                continue
            span = abs(top[0] - low[0]) or 1.0
            margin = abs(score - th[0])
            if margin > margin_fraction * span:
                continue
            stars = dict(c.stars)
            stars[mid] = star - 1
            after = self.engine.summary(c, key, stars).value
            if isinstance(base, float) and isinstance(after, float) and after < base:
                out.append(Risk(mid, spec.name, star, score, margin, after))
        return sorted(out, key=lambda r: r.margin)
