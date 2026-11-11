"""Unit tests for the rating rules, using synthetic contracts so each rule is isolated."""

import pytest

from openstars import Contract, Engine, load_rules, round_half_star
from openstars.cutpoints import parse_cut_points, parse_interval
from openstars.engine import NOT_ENOUGH, TOO_NEW

RULES = load_rules(2027)


def contract(stars: dict[str, int | None], org="Local CCP", snp=False, **kw) -> Contract:
    """A CCP w/o SNP contract; measures not in ``stars`` are 'not required'."""
    c = Contract("HTEST", org, "Test", "Test", "Test", snp=snp, **kw)
    c.disaster_pct = kw.get("disaster_pct", {2024: 0, 2025: 0})
    for mid in RULES.measures:
        if mid in stars:
            c.stars[mid] = stars[mid]
            if stars[mid] is None:
                c.status[mid] = "Not enough data available"
        else:
            c.stars[mid] = None
            c.status[mid] = "Plan not required to report measure"
    return c


def all_required(star: int, part: str | None = None, typ="CCP w/o SNP") -> dict[str, int]:
    return {m: star for m, types in RULES.reporting.items()
            if typ in types and (part is None or m.startswith(part))}


# ------------------------------------------------------------------ rounding


@pytest.mark.parametrize("raw, expected", [
    (3.249999, 3.0), (3.25, 3.5), (3.749999, 3.5), (3.75, 4.0), (4.75, 5.0), (5.4, 5.0),
    (3.7499996, 4.0),  # six-decimal precision: rounds to 3.750000 first
])
def test_half_star_rounding_table_22(raw, expected):
    assert round_half_star(raw) == expected


# ---------------------------------------------------------------- cut points


def test_cut_point_parsing_higher_is_better():
    cp = parse_cut_points(["< 63 %", ">= 63 % to < 70 %", ">= 70 % to < 77 %", ">= 77 % to < 83 %", ">= 83 %"])
    assert cp.higher_is_better
    assert [cp.star(s) for s in (62.99, 63, 69.99, 70, 82.99, 83, 100)] == [1, 2, 2, 3, 4, 5, 5]
    assert cp.threshold_for(4) == (77.0, True)


def test_cut_point_parsing_lower_is_better():
    cp = parse_cut_points(["> 1.29", "> 0.66 to <= 1.29", "> 0.33 to <= 0.66", "> 0.15 to <= 0.33", "<= 0.15"])
    assert not cp.higher_is_better
    assert [cp.star(s) for s in (1.3, 1.29, 0.66, 0.34, 0.15, 0.0)] == [1, 2, 3, 3, 5, 5]
    assert cp.threshold_for(5) == (0.15, True)


def test_cut_point_exact_value_and_negative_numbers():
    assert parse_interval("100%").contains(100) and not parse_interval("100%").contains(99.9)
    cp = parse_cut_points(["< -0.184029", ">= -0.184029 to < 0", ">= 0 to < 0.161052",
                           ">= 0.161052 to < 0.336992", ">= 0.336992"])
    assert cp.star(-0.2) == 1 and cp.star(0) == 3 and cp.star(0.4) == 5


# ------------------------------------------------------------- summary rules


def test_weighted_mean_uses_attachment_g_weights():
    stars = all_required(3)
    stars["C12"] = 5  # weight 3 (intermediate outcome)
    res = Engine(RULES).summary(contract(stars), "C")
    p = res.passes[(True, True)]
    weights = {m: RULES.measures[m].weight for m in stars if m.startswith("C")}
    expected = (3 * sum(weights.values()) + 2 * 3) / sum(weights.values())
    assert p.mean == pytest.approx(expected)


def test_weighted_variance_attachment_h():
    stars = {m: 3 for m in all_required(3, "C")}
    stars.update({"C01": 5, "C04": 1})
    c = contract({**stars, **all_required(3, "D")})
    p = Engine(RULES).summary(c, "C").passes[(True, True)]
    used = p.measures
    W = sum(w for _, w in used.values())
    n = len(used)
    mean = sum(s * w for s, w in used.values()) / W
    var = n * sum(w * (s - mean) ** 2 for s, w in used.values()) / ((n - 1) * W)
    assert p.variance == pytest.approx(var)


def test_reward_factor_high_mean_low_variance():
    c = contract(all_required(5))  # all fives: max mean, zero variance
    p = Engine(RULES).summary(c, "C").chosen
    assert (p.mean_category, p.variance_category, p.reward) == ("high", "low", 0.4)
    assert p.rating == 5.0


def test_reward_factor_zero_for_average_contract():
    c = contract(all_required(3))
    p = Engine(RULES).summary(c, "overall").chosen
    assert p.reward == 0.0 and p.rating == 3.0


def test_cai_is_added_by_final_adjustment_category():
    c = contract(all_required(3))
    c.fac = {"C": 7, "D_MAPD": 6, "overall": 7}
    res = Engine(RULES).rate(c)
    assert res["C"].chosen.cai == pytest.approx(0.111696)
    assert res["D"].chosen.cai == pytest.approx(0.094046)
    assert res["overall"].chosen.final == pytest.approx(3 + 0.108248)


def test_minimum_rated_measures_tables_6_and_7():
    stars = {m: (3 if i < 13 else None) for i, m in enumerate(all_required(3, "C"))}
    stars.update(all_required(3, "D"))
    c = contract(stars)
    res = Engine(RULES).summary(c, "C")
    assert (res.required, res.required_of) == (14, 28)  # CCP w/o SNP: 14 of 28
    assert res.rated < 14 and res.value == NOT_ENOUGH
    assert Engine(RULES).summary(c, "overall").value == NOT_ENOUGH


def test_too_new_status():
    stars = {m: None for m in all_required(3)}
    c = contract(stars)
    for m in stars:
        c.status[m] = TOO_NEW
    assert Engine(RULES).summary(c, "overall").value == TOO_NEW


def test_improvement_hold_harmless_only_at_highest_level():
    stars = all_required(4)
    stars.update({"C29": 1, "D04": 1})  # weight-5 improvement measures drag ratings down
    c = contract(stars)
    res = Engine(RULES).rate(c)
    # MA-PD: overall is the highest level -> held harmless (improvement excluded)
    assert res["overall"].used == (False, True)
    assert res["overall"].value >= res["overall"].passes[(True, True)].rating
    # Part C and D summaries of an MA-PD always include the improvement measure
    assert res["C"].used == (True, True) and res["D"].used == (True, True)


def test_improvement_hold_harmless_needs_four_stars_without_it():
    stars = all_required(3)
    stars.update({"C29": 1, "D04": 1})
    res = Engine(RULES).summary(contract(stars), "overall")
    assert res.used == (True, True)  # below 4 stars: improvement measures count


def test_new_measure_hold_harmless_for_disaster_contracts():
    stars = all_required(4, typ="CCP with SNP")
    stars.update({"C09": 1, "D12": 1, "D13": 1})
    normal = contract(stars, snp=True)
    affected = contract(stars, snp=True, disaster_pct={2024: 0, 2025: 60})
    e = Engine(RULES)
    plain = e.summary(normal, "overall")
    assert plain.used[1] is True
    assert not any(not new for _, new in plain.passes), "unaffected: no without-new variant"

    res = e.summary(affected, "overall")
    assert {new for _, new in res.passes} == {True, False}, "affected: both variants computed"
    with_new = max(p.rating for (_, new), p in res.passes.items() if new)
    without_new = max(p.rating for (_, new), p in res.passes.items() if not new)
    assert res.value == max(with_new, without_new)
    assert res.used[1] is (with_new >= without_new)  # "without" only if strictly better


def test_puerto_rico_zeroes_adherence_weights():
    stars = all_required(3)
    stars.update({"D08": 1, "D09": 1, "D10": 1})
    pr = contract(stars, puerto_rico_only=True)
    p = Engine(RULES).summary(pr, "D").chosen
    assert not {"D08", "D09", "D10"} & set(p.measures)


def test_overall_counts_shared_measures_once():
    c = contract(all_required(3))
    p = Engine(RULES).summary(c, "overall").chosen
    assert "C27" in p.measures and "D02" not in p.measures and "D03" not in p.measures


def test_domain_minimums_odd_and_even():
    e = Engine(RULES)
    stars = all_required(4)
    # HD1 for CCP w/o SNP has 6 required measures -> needs 4 (even: n/2 + 1)
    for m in ("C01", "C02", "C03"):
        stars[m] = None
    assert e.domain_stars(contract(stars))["HD1"] == NOT_ENOUGH
    stars["C03"] = 2
    # 4 of 6 rated: unweighted mean(2, 4, 4, 4) = 3.5, rounded half-up to an integer
    assert e.domain_stars(contract(stars))["HD1"] == 4.0
