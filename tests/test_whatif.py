import itertools

import pytest

from openstars import Engine, load, load_rules
from openstars.whatif import WhatIf


@pytest.fixture(scope="module")
def env():
    rules = load_rules(2027)
    ds = load(rules)
    engine = Engine(rules)
    return ds, engine, WhatIf(ds, engine)


def _sample(ds, rating=3.5, n=6):
    return [c for c in ds.contracts.values() if c.published.get("overall") == rating][:n]


def test_plans_actually_reach_the_target(env):
    ds, engine, w = env
    for c in _sample(ds):
        plan = w.path_to(c, 4.0)
        assert plan.reached
        stars = dict(c.stars)
        for lv in plan.levers:
            stars[lv.measure] = lv.target_star
        assert engine.summary(c, "overall", stars).value >= 4.0


def test_plans_are_minimal(env):
    """Undoing any single improvement in the plan must drop below the target."""
    ds, engine, w = env
    for c in _sample(ds, n=4):
        plan = w.path_to(c, 4.0)
        for skip in plan.levers:
            stars = dict(c.stars)
            for lv in plan.levers:
                stars[lv.measure] = lv.target_star if lv is not skip else lv.target_star - 1
            assert engine.summary(c, "overall", stars).value < 4.0, f"{c.id}: {skip.measure} unneeded"


def test_plan_matches_exhaustive_search_on_small_lever_sets(env):
    ds, engine, w = env
    c = _sample(ds, n=1)[0]
    plan = w.path_to(c, 4.0)
    levers = sorted(w.levers(c), key=lambda lv: lv.effort)[:10]
    best = None
    for k in range(1, len(levers) + 1):
        for combo in itertools.combinations(levers, k):
            cost = sum(lv.effort for lv in combo)
            if best is not None and cost >= best:
                continue
            stars = dict(c.stars)
            for lv in combo:
                stars[lv.measure] = lv.target_star
            if engine.summary(c, "overall", stars).value >= 4.0:
                best = cost
    assert best is None or plan.effort <= best + 1e-9


def test_levers_report_correct_gaps(env):
    ds, _, w = env
    c = _sample(ds, n=1)[0]
    for lv in w.levers(c):
        cp = ds.cut_points(c, lv.measure)
        assert cp.star(lv.target_score) == lv.target_star
        assert lv.gap > 0 and not lv.approximate  # CAHPS excluded by default


def test_already_at_target_needs_nothing(env):
    ds, _, w = env
    c = next(c for c in ds.contracts.values() if c.published.get("overall") == 4.5)
    plan = w.path_to(c, 4.0)
    assert plan.reached and plan.levers == []


def test_risks_are_real(env):
    ds, engine, w = env
    for c in _sample(ds, rating=4.0, n=8):
        base = engine.summary(c, "overall").value
        for r in w.risks(c):
            stars = dict(c.stars)
            stars[r.measure] = r.star - 1
            assert engine.summary(c, "overall", stars).value < base
