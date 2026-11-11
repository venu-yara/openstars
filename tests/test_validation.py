"""Regression tests against the official CMS 2027 Star Ratings data tables.

These pin the headline accuracy numbers: if a refactor changes how any contract is
rated, these fail and say which contracts moved.
"""

import pytest

from openstars import Engine, load, load_rules
from openstars.validate import compare_measure_stars, compare_ratings

KNOWN_UNEXPLAINED = {
    "overall": {"H5141"},  # see VALIDATION.md
    "domains": {"H4213:HD5", "H5163:HD2", "H8879:HD5"},
}


@pytest.fixture(scope="module")
def comps():
    rules = load_rules(2027)
    return compare_ratings(load(rules), Engine(rules))


def test_dataset_is_complete():
    ds = load(load_rules(2027))
    assert len(ds.contracts) == 735
    assert len(ds.cut_points_c) == 32 and len(ds.cut_points_d["MA-PD"]) == 13


@pytest.mark.parametrize("rating", ["C", "D", "overall", "domains"])
def test_ratings_match_cms(comps, rating):
    mismatched = {cid for cid, _, _ in comps[rating].mismatches}
    unexpected = mismatched - KNOWN_UNEXPLAINED.get(rating, set())
    assert not unexpected, f"new mismatches: {sorted(unexpected)}"


def test_part_c_and_d_summaries_are_exact(comps):
    assert comps["C"].matched == comps["C"].total == 735
    assert comps["D"].matched == comps["D"].total == 735


def test_clustered_measure_stars_follow_published_cut_points():
    rules = load_rules(2027)
    ds = load(rules)
    hits = total = 0
    for c in ds.contracts.values():
        if max(c.disaster_pct.values()) >= 25:
            continue  # disaster policy: better of two years' stars
        for mid, star in c.stars.items():
            spec, score, cp = rules.measures[mid], c.scores.get(mid), ds.cut_points(c, mid)
            if spec.cahps or star is None or score is None or cp is None:
                continue
            total += 1
            hits += cp.star(score) == star
    assert total > 13_000
    assert hits / total > 0.999


def test_measure_level_overall_rate():
    overall, _ = compare_measure_stars(load(load_rules(2027)))
    assert overall.rate > 0.96
