"""Year-specific Star Ratings rules. The methodology changes almost every year, so
everything year-dependent lives in one module per rating year."""

from __future__ import annotations

from dataclasses import dataclass, field


@dataclass(frozen=True)
class Measure:
    id: str
    name: str
    part: str  # "C" or "D"
    category: str  # process | outcome | intermediate outcome | patient experience | access | improvement
    weight: float
    domain: str
    cahps: bool = False


@dataclass(frozen=True)
class YearRules:
    year: int
    measures: dict[str, Measure]
    reporting: dict[str, frozenset[str]]  # measure -> contract types required to report it
    overall_duplicates: dict[str, str]
    improvement: dict[str, str]
    new_measures: frozenset[str]
    puerto_rico_zero_weight: frozenset[str]
    disaster_threshold_pct: int
    reward_thresholds: dict[tuple[bool, bool], dict[str, tuple[float, float, float, float]]]
    cai_values: dict[str, dict[int, float]]
    domains: dict[str, list[str]] = field(init=False)

    def __post_init__(self) -> None:
        doms: dict[str, list[str]] = {}
        for m in self.measures.values():
            doms.setdefault(m.domain, []).append(m.id)
        object.__setattr__(self, "domains", doms)

    def part_measures(self, part: str) -> list[str]:
        return [m for m, spec in self.measures.items() if spec.part == part]

    def overall_measures(self) -> list[str]:
        return [m for m in self.measures if m not in self.overall_duplicates]


def load(year: int) -> YearRules:
    if year == 2027:
        from .y2027 import RULES

        return RULES
    raise ValueError(f"no rules for Star Ratings year {year} (available: 2027)")
