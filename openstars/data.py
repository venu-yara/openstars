"""Load the public CMS Star Ratings data tables into plain Python objects.

The CSVs are CMS's "Star Ratings Data Table" exports: a title row, one or more
header rows, then one row per contract, with status text (e.g. "Plan too new to be
measured") in place of numbers where a value doesn't exist.
"""

from __future__ import annotations

import csv
import re
from dataclasses import dataclass, field
from pathlib import Path

from .cutpoints import CutPoints, parse_cut_points
from .rules import YearRules

DATA_DIR = Path(__file__).resolve().parents[1] / "data" / "cms"

NOT_REQUIRED = {"Plan not required to report measure", "Benefit not offered by plan"}
_NUM = re.compile(r"^-?\d+(\.\d+)?%?$")


def _read(path: Path) -> list[list[str]]:
    # CMS exports are Windows-1252; a few cells contain stray bytes, so replace them.
    with open(path, encoding="cp1252", errors="replace", newline="") as f:
        return [[c.strip() for c in row] for row in csv.reader(f)]


def parse_number(text: str) -> float | None:
    t = text.replace(" ", "")
    return float(t.rstrip("%")) if _NUM.match(t) else None


def parse_rating(text: str) -> float | str:
    """A published rating: a number of stars, or CMS's status text."""
    n = parse_number(text)
    return n if n is not None else text


@dataclass
class Contract:
    id: str
    org_type: str
    name: str
    marketing_name: str
    parent: str
    snp: bool = False
    puerto_rico_only: bool = False
    disaster_pct: dict[int, int] = field(default_factory=dict)  # year -> % enrollment affected
    fac: dict[str, int | None] = field(default_factory=dict)  # rating -> CAI final adjustment category
    stars: dict[str, int | None] = field(default_factory=dict)  # measure -> published star
    status: dict[str, str] = field(default_factory=dict)  # measure -> status text when no star
    scores: dict[str, float | None] = field(default_factory=dict)  # measure -> published score
    score_status: dict[str, str] = field(default_factory=dict)  # measure -> status text when no score
    published: dict[str, float | str] = field(default_factory=dict)  # C / D / overall -> rating
    published_domains: dict[str, float | str] = field(default_factory=dict)

    @property
    def is_pdp(self) -> bool:
        return "PDP" in self.org_type

    def required(self, mid: str) -> bool:
        return self.status.get(mid) not in NOT_REQUIRED

    def data_issue(self, mid: str) -> bool:
        """CMS flagged this measure's data; the star is a 1-star data-integrity penalty."""
        return self.score_status.get(mid, "").startswith("CMS identified issues")

    @property
    def kind(self) -> str:
        """MA-PD, MA-Only, or PDP -- determines which ratings exist."""
        if self.is_pdp:
            return "PDP"
        has_d = any(self.required(m) for m in self.stars if m.startswith("D"))
        return "MA-PD" if has_d else "MA-Only"


@dataclass
class Dataset:
    year: int
    contracts: dict[str, Contract]
    cut_points_c: dict[str, CutPoints]
    cut_points_d: dict[str, dict[str, CutPoints]]  # "MA-PD"/"PDP" -> measure -> cut points

    def cut_points(self, contract: Contract, mid: str) -> CutPoints | None:
        if mid.startswith("C"):
            return self.cut_points_c.get(mid)
        return self.cut_points_d["PDP" if contract.is_pdp else "MA-PD"].get(mid)


def _measure_columns(header: list[str], rules: YearRules, start: int) -> list[str]:
    ids = [h.split(":")[0].strip() for h in header[start:] if h.strip()]
    expected = list(rules.measures)
    if ids[: len(expected)] != expected:
        raise ValueError(f"unexpected measure columns {ids}; expected {expected}")
    return expected


def load(rules: YearRules, data_dir: Path | None = None) -> Dataset:
    d = (data_dir or DATA_DIR) / str(rules.year)

    # Measure stars: title, domain header, measure header, date header, then rows.
    rows = _read(d / "measure_stars.csv")
    mids = _measure_columns(rows[2], rules, 5)
    contracts: dict[str, Contract] = {}
    for r in rows[4:]:
        if not r or not r[0]:
            continue
        c = Contract(r[0], r[1], r[2], r[3], r[4])
        for mid, cell in zip(mids, r[5:]):
            n = parse_number(cell)
            c.stars[mid] = int(n) if n is not None else None
            if n is None:
                c.status[mid] = cell
        contracts[c.id] = c

    rows = _read(d / "measure_data.csv")
    _measure_columns(rows[2], rules, 5)
    for r in rows[4:]:
        if r and r[0] in contracts:
            c = contracts[r[0]]
            for mid, cell in zip(mids, r[5:]):
                c.scores[mid] = parse_number(cell)
                if c.scores[mid] is None:
                    c.score_status[mid] = cell

    rows = _read(d / "summary_ratings.csv")
    hdr = rows[1]
    col = {h: i for i, h in enumerate(hdr)}
    y = rules.year
    for r in rows[2:]:
        if r and r[0] in contracts:
            c = contracts[r[0]]
            c.snp = r[col["SNP"]] == "Yes"
            for dy in (y - 3, y - 2):
                n = parse_number(r[col[f"{dy} Disaster %"]])
                c.disaster_pct[dy] = int(n) if n is not None else 0
            c.published["C"] = parse_rating(r[col[f"{y} Part C Summary"]])
            c.published["D"] = parse_rating(r[col[f"{y} Part D Summary"]])
            c.published["overall"] = parse_rating(r[col[f"{y} Overall"]])

    rows = _read(d / "cai.csv")
    col = {h: i for i, h in enumerate(rows[1])}
    for r in rows[2:]:
        if r and r[0] in contracts:
            c = contracts[r[0]]
            c.puerto_rico_only = r[col["Puerto Rico Only"]] == "Yes"
            for key, label in (("C", "Part C FAC"), ("D_MAPD", "Part D MA-PD FAC"),
                               ("D_PDP", "Part D PDP FAC"), ("overall", "Overall FAC")):
                n = parse_number(r[col[label]])
                c.fac[key] = int(n) if n is not None else None

    rows = _read(d / "domain_stars.csv")
    dom_ids = [h.split(":")[0].strip() for h in rows[1][5:] if h.strip()]
    for r in rows[2:]:
        if r and r[0] in contracts:
            contracts[r[0]].published_domains = {
                dom: parse_rating(cell) for dom, cell in zip(dom_ids, r[5:])}

    # Cut points. Part C: title, domain header, measure header, dates, then 1-5 star rows.
    rows = _read(d / "part_c_cut_points.csv")
    c_ids = [h.split(":")[0].strip() for h in rows[2][1:] if h.strip()]
    star_rows = [r for r in rows[4:] if r and r[0].endswith("star")]
    cut_c = {mid: parse_cut_points([sr[1 + i] for sr in star_rows]) for i, mid in enumerate(c_ids)}

    rows = _read(d / "part_d_cut_points.csv")
    d_ids = [h.split(":")[0].strip() for h in rows[2][2:] if h.strip()]
    cut_d: dict[str, dict[str, CutPoints]] = {}
    for org in ("MA-PD", "PDP"):
        star_rows = [r for r in rows[4:] if r and r[0] == org]
        cut_d[org] = {mid: parse_cut_points([sr[2 + i] for sr in star_rows]) for i, mid in enumerate(d_ids)}

    return Dataset(rules.year, contracts, cut_c, cut_d)
