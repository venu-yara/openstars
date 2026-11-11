"""Command line: ``python -m openstars validate | explain <contract> | path <contract> --target 4``."""

from __future__ import annotations

import argparse
import sys
from collections import Counter
from pathlib import Path

from . import Engine, load, load_rules
from .validate import compare_measure_stars, compare_ratings
from .whatif import WhatIf


KNOWN_DIFFERENCES = """
## Known differences and why

**Summary and overall ratings** are recomputed from the published measure stars.

- `H5141` overall (ours 4.5, CMS 5.0): every calculation variant from the published
  measure stars tops out at a final score of about 4.39; 5 stars needs 4.75. CMS's input
  for this contract must differ from the public tables (e.g. a correction not reflected
  in them). Unexplained.
- `H5163:HD2`, `H8879:HD5`: a measure carries a 1-star data-integrity penalty ("CMS
  identified issues with this plan's data"). For five other contracts in the same
  situation CMS reports the domain as "Not enough data available", i.e. the penalized
  measure doesn't count toward the domain. For these two it does. The public data
  doesn't distinguish the cases; openstars follows the majority.
- `H4213:HD5` (PFFS): stars 5, 5, 3 average 4.33, which rounds to 4; CMS shows 3. Unexplained.

**Measure stars from published scores and cut points:**

- *Clustered, not disaster-affected:* all residual differences are the appeals measures
  (C30, C31), where CMS applies scaled star reductions for incomplete appeals data
  using non-public Part C Reporting Requirements data (Technical Notes pp. 7-8).
- *Disaster-affected contracts* (25%+ of enrollees in FEMA Individual Assistance areas)
  receive the better of the 2026 and 2027 star, so some stars come from last year's
  cut points (pp. 8-10).
- *CAHPS* stars combine percentile cut points with significance testing and reliability
  checks that need non-public standard errors (p. 11). The published "base group" cut
  points alone can't reproduce them.

**Taken as published rather than recomputed:** measure cut points (clustering with
random mean resampling) and the two improvement measures (C29, D04), which need
denominators and standard errors not in the public files.
"""


def _fmt(v: object) -> str:
    return f"{v:.1f}" if isinstance(v, float) else str(v)


def cmd_explain(ds, engine, cid: str) -> None:
    c = ds.contracts[cid]
    print(f"{c.id}  {c.marketing_name} / {c.name}")
    print(f"type: {engine.contract_type(c)} ({c.kind})   disaster %: {c.disaster_pct}   "
          f"CAI categories: {c.fac}\n")
    for key, res in engine.rate(c).items():
        label = {"C": "Part C summary", "D": "Part D summary", "overall": "Overall"}[key]
        match = "OK " if res.value == c.published.get(key) else "DIFF"
        print(f"{label:<15} ours {_fmt(res.value):<26} CMS {_fmt(c.published.get(key)):<26} {match}")
        if res.chosen:
            p = res.chosen
            print(f"   rated {res.rated} (min {res.required} of {res.required_of})  "
                  f"mean {p.mean:.6f}  variance {p.variance:.6f} ({p.mean_category} mean, "
                  f"{p.variance_category} variance)")
            print(f"   + reward {p.reward:.1f}  + CAI {p.cai:+.6f}  = {p.final:.6f} -> {p.rating}"
                  f"   [improvement measure {'used' if res.used[0] else 'held harmless'}"
                  f"{'' if res.used[1] else ', new measures excluded (disaster hold harmless)'}]")
    print("\nmeasure stars:")
    for mid, spec in engine.rules.measures.items():
        star = c.stars.get(mid)
        shown = "*" * star if star else c.status.get(mid, "")
        score = c.scores.get(mid)
        print(f"  {mid} w{spec.weight:g} {spec.name[:52]:<52} {shown:<6} "
              f"{'' if score is None else f'{score:g}'}")


def cmd_path(ds, engine, cid: str, target: float, include_cahps: bool) -> None:
    c = ds.contracts[cid]
    w = WhatIf(ds, engine, include_cahps=include_cahps)
    plan = w.path_to(c, target)
    rating = w.rating_key(c)
    print(f"{c.id} {rating} rating: {_fmt(plan.rating_before)} -> target {target}")
    if not plan.reached:
        print("no path found with the available measure levers")
        return
    if not plan.levers:
        print("already at or above target")
        return
    print(f"reaches {_fmt(plan.rating_after)} with {len(plan.levers)} measure improvements "
          f"(effort score {plan.effort:.2f}):")
    for lv in plan.levers:
        print(f"  {lv.measure} {lv.name[:55]:<55} {lv.current_star}->{lv.target_star} stars: "
              f"{lv.current_score:g} -> {lv.target_score:g}{' (approx., CAHPS)' if lv.approximate else ''}")
    risks = w.risks(c)
    if risks:
        print("\nat risk (within 10% of a cut point; losing the star lowers the rating):")
        for r in risks:
            print(f"  {r.measure} {r.name[:55]:<55} {r.star} stars, score {r.score:g}, "
                  f"margin {r.margin:g} -> rating would be {_fmt(r.rating_if_lost)}")


def cmd_validate(ds, engine, out: Path | None) -> int:
    comps = compare_ratings(ds, engine)
    measure_all, by_measure = compare_measure_stars(ds)
    lines = [f"# Validation against CMS {ds.year} Star Ratings", ""]
    lines.append("Every contract in the official CMS data tables, recomputed from its published "
                 "measure stars and compared with CMS's published ratings.\n")
    lines.append("| Rating | Contracts | Match | Rate |")
    lines.append("|---|---:|---:|---:|")
    names = {"C": "Part C summary", "D": "Part D summary", "overall": "Overall (MA-PD)",
             "domains": "Domain stars"}
    for k, cmp in comps.items():
        lines.append(f"| {names[k]} | {cmp.total} | {cmp.matched} | {100 * cmp.rate:.2f}% |")
    lines.append("")
    for k, cmp in comps.items():
        if cmp.mismatches:
            lines.append(f"**{names[k]} mismatches:** " + ", ".join(
                f"`{cid}` ours {_fmt(o)} vs CMS {_fmt(p)}" for cid, o, p in cmp.mismatches))
            lines.append("")

    # Measure stars from published scores + published cut points, by method.
    groups: Counter = Counter()
    for c in ds.contracts.values():
        affected = max(c.disaster_pct.values(), default=0) >= engine.rules.disaster_threshold_pct
        for mid, star in c.stars.items():
            score, cp = c.scores.get(mid), ds.cut_points(c, mid)
            if star is None or score is None or cp is None:
                continue
            method = "CAHPS" if engine.rules.measures[mid].cahps else "clustered"
            g = (method, "disaster-affected" if affected else "not affected")
            groups[g + ("n",)] += 1
            groups[g + ("ok",)] += cp.star(score) == star
    lines += ["## Measure stars from published scores and cut points", "",
              "| Method | Contracts | Measure scores | Star matches | Rate |", "|---|---|---:|---:|---:|"]
    for method in ("clustered", "CAHPS"):
        for aff in ("not affected", "disaster-affected"):
            n, ok = groups[(method, aff, "n")], groups[(method, aff, "ok")]
            if n:
                lines.append(f"| {method} | {aff} | {n} | {ok} | {100 * ok / n:.2f}% |")
    lines.append(f"\nAll measures: {measure_all.matched}/{measure_all.total} "
                 f"({100 * measure_all.rate:.2f}%).")
    lines.append(KNOWN_DIFFERENCES)
    report = "\n".join(lines) + "\n"
    print(report)
    if out:
        out.write_text(report, encoding="utf-8")
    ok = all(cmp.rate >= 0.99 for cmp in comps.values())
    return 0 if ok else 1


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="openstars")
    p.add_argument("--year", type=int, default=2027)
    sub = p.add_subparsers(dest="cmd", required=True)
    v = sub.add_parser("validate", help="recompute all contracts and compare with CMS")
    v.add_argument("--out", type=Path, help="write the markdown report here")
    e = sub.add_parser("explain", help="show every step of a contract's ratings")
    e.add_argument("contract")
    pa = sub.add_parser("path", help="cheapest measure improvements to reach a target rating")
    pa.add_argument("contract")
    pa.add_argument("--target", type=float, default=4.0)
    pa.add_argument("--include-cahps", action="store_true")
    args = p.parse_args(argv)

    rules = load_rules(args.year)
    ds = load(rules)
    engine = Engine(rules)
    if args.cmd == "validate":
        return cmd_validate(ds, engine, args.out)
    cid = args.contract.upper()
    if cid not in ds.contracts:
        print(f"unknown contract {cid}", file=sys.stderr)
        return 2
    if args.cmd == "explain":
        cmd_explain(ds, engine, cid)
    else:
        cmd_path(ds, engine, cid, args.target, args.include_cahps)
    return 0


if __name__ == "__main__":
    sys.exit(main())
