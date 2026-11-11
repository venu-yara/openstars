"""Compute domain, Part C/Part D summary, and overall Star Ratings from measure stars.

The pipeline for each summary/overall rating follows the 2027 Technical Notes
(pp. 12-25) and mirrors the fields of CMS's HPMS rating pages (Tables S-20..S-22):

    weighted mean of measure stars        "Calculated Summary Mean"
    weighted variance                     "Calculated Variance"
    + reward factor (mean & variance)     "Interim Summary"
    + CAI for the contract's category     "Final Summary"
    improvement-measure hold harmless     "Improvement Measure Usage"
    new-measure hold harmless (disaster)  "New Measure Usage"
    round to the nearest half star        "2027 ... Rating"
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field

from .data import Contract
from .rules import YearRules

NOT_APPLICABLE = "Not Applicable"
NOT_ENOUGH = "Not enough data available"
TOO_NEW = "Plan too new to be measured"


def round_half_star(x: float) -> float:
    """Table 22 (p. 24): [3.25, 3.75) -> 3.5, [3.75, 4.25) -> 4.0, ... capped at 5."""
    x = round(x, 6)  # CMS computes with six decimal places of precision (p. 24)
    return min(5.0, max(0.0, math.floor(x * 2 + 0.5) / 2))


def round_half_up(x: float) -> int:
    return math.floor(round(x, 6) + 0.5)


@dataclass
class Pass:
    """One calculation pass (with/without improvement, with/without new measures)."""

    include_improvement: bool
    include_new: bool
    measures: dict[str, tuple[int, float]]  # measure -> (star, weight)
    mean: float
    variance: float
    variance_category: str
    mean_category: str
    reward: float
    cai: float
    final: float
    rating: float


@dataclass
class RatingResult:
    rating: str  # "C", "D", or "overall"
    value: float | str  # half-star rating or CMS status text
    required: int = 0  # minimum number of rated measures
    required_of: int = 0  # out of this many required measures
    rated: int = 0
    passes: dict[tuple[bool, bool], Pass] = field(default_factory=dict)
    used: tuple[bool, bool] | None = None  # (improvement used, new measures used)

    @property
    def chosen(self) -> Pass | None:
        return self.passes.get(self.used) if self.used else None


class Engine:
    def __init__(self, rules: YearRules, disaster_year: int | None = None) -> None:
        self.rules = rules
        # Disasters that began in the measurement year (2025 for the 2027 ratings).
        self.disaster_year = disaster_year or rules.year - 2

    # --------------------------------------------------------------- helpers

    def _measure_set(self, rating: str) -> list[str]:
        if rating == "overall":
            return self.rules.overall_measures()
        return self.rules.part_measures(rating)

    def _variant_key(self, c: Contract, rating: str) -> str:
        if rating == "D":
            return "D_PDP" if c.kind == "PDP" else "D_MAPD"
        return rating

    def _weight(self, c: Contract, mid: str) -> float:
        if c.puerto_rico_only and mid in self.rules.puerto_rico_zero_weight:
            return 0.0
        return self.rules.measures[mid].weight

    def disaster_affected(self, c: Contract) -> bool:
        return c.disaster_pct.get(self.disaster_year, 0) >= self.rules.disaster_threshold_pct

    def contract_type(self, c: Contract) -> str:
        """The reporting-requirements column that applies to this contract.

        CMS doesn't publish an "I-SNP only" flag. Those contracts don't field the CAHPS
        survey, and the data tables show "No data available" for every Part C CAHPS
        measure -- the signal used here.
        """
        ot = c.org_type
        if "PDP" in ot:
            return "PDP"
        for t in ("1876 Cost", "MSA", "PFFS"):
            if t in ot:
                return t
        if not c.snp:
            return "CCP w/o SNP"
        cahps_c = [m for m, spec in self.rules.measures.items() if spec.cahps and spec.part == "C"]
        if all(c.status.get(m) == "No data available" for m in cahps_c):
            return "CCP with only I-SNP"
        return "CCP with SNP"

    def required(self, c: Contract, mid: str) -> bool:
        return c.required(mid) and self.contract_type(c) in self.rules.reporting[mid]

    # ---------------------------------------------------------- domain stars

    def domain_stars(self, c: Contract) -> dict[str, float | str]:
        """Unweighted mean of a domain's measure stars, rounded to an integer (p. 11).
        Minimum rated: ceil(n/2) if n is odd, n/2 + 1 if even (n = required measures)."""
        out: dict[str, float | str] = {}
        for dom, mids in self.rules.domains.items():
            required = [m for m in mids if self.required(c, m)]
            if not required:
                out[dom] = "Plan not required to report measure"
                continue
            n = len(required)
            minimum = n // 2 + 1 if n % 2 == 0 else math.ceil(n / 2)
            # Data-integrity 1-star penalties count in summary ratings but not in domain
            # averages (inferred from the published tables; see VALIDATION.md).
            stars = [c.stars[m] for m in required
                     if c.stars.get(m) is not None and not c.data_issue(m)]
            if len(stars) < minimum:
                out[dom] = NOT_ENOUGH
            else:
                out[dom] = float(round_half_up(sum(stars) / len(stars)))
        return out

    # ------------------------------------------------- summary / overall ratings

    def _pass(self, c: Contract, rating: str, mids: list[str], imp: bool, new: bool,
              stars: dict[str, int | None]) -> Pass:
        rules = self.rules
        improvement = set(rules.improvement.values())
        used: dict[str, tuple[int, float]] = {}
        for m in mids:
            s = stars.get(m)
            if s is None or not self.required(c, m):
                continue
            if not imp and m in improvement:
                continue
            if not new and m in rules.new_measures:
                continue
            w = self._weight(c, m)
            if w > 0:
                used[m] = (s, w)

        W = sum(w for _, w in used.values())
        n = len(used)
        mean = sum(s * w for s, w in used.values()) / W
        # Attachment H: s^2 = n * sum(w * (x - mean)^2) / ((n - 1) * sum(w))
        sumwx = sum(w * (s - mean) ** 2 for s, w in used.values())
        variance = n * sumwx / ((n - 1) * W) if n > 1 else 0.0

        key = self._variant_key(c, rating)
        p65, p85, v30, v70 = rules.reward_thresholds[(imp, new)][key]
        # Thresholds are published to 6 decimals and CMS computes at 6-decimal precision
        # (p. 24): a mean of 3.7619047... must count as reaching a threshold of 3.761905.
        m6, v6 = round(mean, 6), round(variance, 6)
        mean_cat = "high" if m6 >= p85 else "relatively high" if m6 >= p65 else "other"
        var_cat = "low" if v6 < v30 else "medium" if v6 < v70 else "high"
        reward = {("high", "low"): 0.4, ("high", "medium"): 0.3,
                  ("relatively high", "low"): 0.2, ("relatively high", "medium"): 0.1}.get(
            (mean_cat, var_cat), 0.0)

        fac = c.fac.get(key)
        cai = rules.cai_values[key].get(fac, 0.0) if fac is not None else 0.0
        final = mean + reward + cai
        return Pass(imp, new, used, mean, variance, var_cat, mean_cat, reward, cai, final,
                    round_half_star(final))

    def summary(self, c: Contract, rating: str, stars: dict[str, int | None] | None = None) -> RatingResult:
        """Part C ("C"), Part D ("D"), or overall MA-PD ("overall") rating.

        ``stars`` overrides the contract's measure stars (used by the what-if simulator).
        """
        rules = self.rules
        stars = c.stars if stars is None else stars
        kind = c.kind
        if (rating == "C" and kind == "PDP") or (rating == "D" and kind == "MA-Only") \
                or (rating == "overall" and kind != "MA-PD"):
            return RatingResult(rating, NOT_APPLICABLE)

        mids = self._measure_set(rating)
        improvement = set(rules.improvement.values())
        counted = [m for m in mids if m not in improvement and self.required(c, m)]
        n_required = len(counted)
        minimum = math.ceil(n_required / 2)  # Tables 6-7: odd -> round up, even -> n/2
        rated = sum(1 for m in counted if stars.get(m) is not None)
        result = RatingResult(rating, NOT_ENOUGH, minimum, n_required, rated)

        if rating == "overall":
            parts = [self.summary(c, "C", stars), self.summary(c, "D", stars)]
            if any(isinstance(p.value, str) for p in parts):
                result.value = TOO_NEW if any(p.value == TOO_NEW for p in parts) else NOT_ENOUGH
                return result
        if rated < minimum or rated == 0:
            missing = [c.status.get(m) for m in counted if stars.get(m) is None]
            too_new = missing.count(TOO_NEW)
            result.value = TOO_NEW if too_new > len(missing) - too_new else NOT_ENOUGH
            return result

        imp_measure_rated = any(stars.get(m) is not None for m in mids if m in improvement)
        new_rated = any(stars.get(m) is not None for m in mids if m in rules.new_measures)
        variants = [True, False] if (self.disaster_affected(c) and new_rated) else [True]
        # pp. 14-15: the improvement hold harmless applies to the contract's highest-level
        # rating only -- overall for MA-PD, Part C summary for MA-Only, Part D for PDP.
        top_level = {"MA-PD": "overall", "MA-Only": "C", "PDP": "D"}[kind] == rating

        best: tuple[bool, bool] | None = None
        for new in variants:
            with_imp = self._pass(c, rating, mids, True, new, stars)
            without = self._pass(c, rating, mids, False, new, stars)
            result.passes[(True, new)] = with_imp
            result.passes[(False, new)] = without
            held_harmless = (top_level and imp_measure_rated and without.rating >= 4
                             and with_imp.rating < without.rating)
            key = (not held_harmless, new)
            # pp. 8-9: disaster-affected contracts keep the better of with/without new measures.
            if best is None or result.passes[key].rating > result.passes[best].rating:
                best = key
        result.used = best
        result.value = result.passes[best].rating
        return result

    def rate(self, c: Contract, stars: dict[str, int | None] | None = None) -> dict[str, RatingResult]:
        return {r: self.summary(c, r, stars) for r in ("C", "D", "overall")}
