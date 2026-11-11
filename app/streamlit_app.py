"""openstars dashboard: explain any contract's 2027 Star Ratings and plan a path to a target.

Run:  streamlit run app/streamlit_app.py
"""

from __future__ import annotations

import sys
from pathlib import Path

import pandas as pd
import streamlit as st

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from openstars import Engine, load, load_rules  # noqa: E402
from openstars.validate import compare_ratings  # noqa: E402
from openstars.whatif import WhatIf  # noqa: E402

st.set_page_config(page_title="openstars - Medicare Star Ratings explorer", layout="wide")


@st.cache_resource
def setup():
    rules = load_rules(2027)
    ds = load(rules)
    return rules, ds, Engine(rules)


@st.cache_data
def validation_summary():
    rules, ds, engine = setup()
    comps = compare_ratings(ds, engine)
    return {k: (v.matched, v.total) for k, v in comps.items()}


rules, ds, engine = setup()


def fmt(v) -> str:
    return f"{v:.1f} ★" if isinstance(v, float) else str(v)


# ------------------------------------------------------------------ sidebar
st.sidebar.title("openstars")
st.sidebar.caption("An open-source reproduction of the CMS Medicare Part C & D Star Ratings "
                   "(2027), validated against CMS's published results.")
contracts = sorted(ds.contracts.values(), key=lambda c: c.id)
labels = {c.id: f"{c.id} - {c.marketing_name} ({c.org_type})" for c in contracts}
default = next(i for i, c in enumerate(contracts) if c.published.get("overall") == 3.5)
cid = st.sidebar.selectbox("Contract", [c.id for c in contracts], index=default,
                           format_func=lambda x: labels[x])
c = ds.contracts[cid]
target = st.sidebar.select_slider("Target rating", [2.0, 2.5, 3.0, 3.5, 4.0, 4.5, 5.0], value=4.0)
include_cahps = st.sidebar.checkbox("Include CAHPS survey measures in plans (approximate)")
v = validation_summary()
st.sidebar.markdown("**Validation vs. CMS (all contracts)**")
for key, label in (("C", "Part C"), ("D", "Part D"), ("overall", "Overall"), ("domains", "Domains")):
    m, t = v[key]
    st.sidebar.markdown(f"- {label}: {m}/{t} ({100 * m / t:.1f}%)")
st.sidebar.caption("Not affiliated with CMS. Uses only public CMS data and the public "
                   "2027 Technical Notes. Educational tool, not an official calculation.")

# ------------------------------------------------------------------- header
st.title(f"{c.id} · {c.marketing_name}")
st.caption(f"{c.name} · {c.parent} · {engine.contract_type(c)} · rated as {c.kind}")

results = engine.rate(c)
cols = st.columns(3)
for col, key, label in zip(cols, ("C", "D", "overall"), ("Part C summary", "Part D summary", "Overall")):
    ours, cms = results[key].value, c.published.get(key)
    col.metric(label, fmt(ours), "matches CMS" if ours == cms else f"CMS: {fmt(cms)}",
               delta_color="off" if ours == cms else "inverse")

tab_calc, tab_path, tab_sandbox, tab_about = st.tabs(
    ["How it's calculated", f"Path to {target:g} stars", "What-if sandbox", "Method & validation"])

# --------------------------------------------------------------- calculation
with tab_calc:
    key = {"MA-PD": "overall", "MA-Only": "C", "PDP": "D"}[c.kind]
    res = results[key]
    if res.chosen:
        p = res.chosen
        st.subheader("Calculation")
        steps = pd.DataFrame([
            ("Weighted mean of measure stars", f"{p.mean:.6f}",
             f"{len(p.measures)} measures; Attachment G weights"),
            ("Weighted variance", f"{p.variance:.6f}", f"{p.variance_category} variance band"),
            ("+ Reward factor", f"{p.reward:+.1f}", f"{p.mean_category} mean & {p.variance_category} variance"),
            ("+ Categorical Adjustment Index", f"{p.cai:+.6f}", "by LIS/dual & disability mix"),
            ("= Final score", f"{p.final:.6f}", ""),
            ("Rounded to half star", fmt(p.rating),
             ("improvement measure included" if res.used[0] else "improvement measure held harmless")
             + ("" if res.used[1] else "; new measures excluded (disaster hold harmless)")),
        ], columns=["Step", "Value", "Note"])
        st.dataframe(steps, hide_index=True, width="stretch")
        nxt = {x / 2 for x in range(2, 11)}
        up = min((x for x in nxt if x > p.rating), default=None)
        if up:
            st.info(f"Final score {p.final:.4f}; reaching **{up:g} stars** needs ≥ {up - 0.25:.2f} "
                    f"(+{up - 0.25 - p.final:.4f}).")
    else:
        st.warning(f"No {key} rating: {res.value}")

    st.subheader("Measures")
    rows = []
    for mid, spec in rules.measures.items():
        star = c.stars.get(mid)
        cp = ds.cut_points(c, mid)
        nxt = cp.threshold_for(star + 1) if (cp and star and star < 5) else None
        rows.append({
            "ID": mid, "Measure": spec.name, "Domain": spec.domain, "Weight": spec.weight,
            "Score": c.scores.get(mid), "Stars": star if star else None,
            "Status": "" if star else c.status.get(mid, ""),
            "Next star at": None if nxt is None else nxt[0],
            "Method": "CAHPS" if spec.cahps else ("improvement" if spec.category == "improvement" else "cut points"),
        })
    st.dataframe(pd.DataFrame(rows), hide_index=True, width="stretch", height=560,
                 column_config={"Stars": st.column_config.ProgressColumn(min_value=0, max_value=5, format="%d")})

# ---------------------------------------------------------------- path to N
with tab_path:
    w = WhatIf(ds, engine, include_cahps=include_cahps)
    with st.spinner("Searching measure improvements..."):
        plan = w.path_to(c, target)
    if isinstance(plan.rating_before, str):
        st.warning(f"No rating to improve: {plan.rating_before}")
    elif not plan.levers and plan.reached:
        st.success(f"Already at {fmt(plan.rating_before)}, at or above the target.")
    elif not plan.reached:
        st.error("No combination of available measure improvements reaches the target.")
    else:
        st.success(f"{fmt(plan.rating_before)} → **{fmt(plan.rating_after)}** with "
                   f"{len(plan.levers)} measure improvements.")
        st.dataframe(pd.DataFrame([{
            "ID": lv.measure, "Measure": lv.name, "Weight": lv.weight,
            "Stars": f"{lv.current_star} → {lv.target_star}",
            "Score now": lv.current_score, "Score needed": lv.target_score, "Change": round(lv.gap, 4),
            "Note": "approximate (CAHPS)" if lv.approximate else "",
        } for lv in plan.levers]), hide_index=True, width="stretch")
        st.caption("Plans minimize total score change, normalized by each measure's 1→5 star span. "
                   "Cut points, CAI, and improvement measures are held at published values.")
    risks = w.risks(c)
    st.subheader("At risk")
    if risks:
        st.dataframe(pd.DataFrame([{
            "ID": r.measure, "Measure": r.name, "Stars": r.star, "Score": r.score,
            "Margin above cut point": round(r.margin, 4), "Rating if star lost": fmt(r.rating_if_lost),
        } for r in risks]), hide_index=True, width="stretch")
    else:
        st.write("No measure within 10% of its cut point would lower the rating if lost.")

# ----------------------------------------------------------------- sandbox
with tab_sandbox:
    st.write("Change any measure's stars and see every rating recomputed through the full pipeline.")
    editable = pd.DataFrame([{"ID": m, "Measure": rules.measures[m].name,
                              "Weight": rules.measures[m].weight, "Stars": c.stars[m]}
                             for m in rules.measures if c.stars.get(m) is not None])
    edited = st.data_editor(editable, hide_index=True, width="stretch", height=520,
                            disabled=["ID", "Measure", "Weight"],
                            column_config={"Stars": st.column_config.NumberColumn(min_value=1, max_value=5, step=1)},
                            key=f"sandbox-{cid}")
    stars = dict(c.stars)
    stars.update({r.ID: int(r.Stars) for r in edited.itertuples()})
    new = engine.rate(c, stars)
    cols = st.columns(3)
    for col, key, label in zip(cols, ("C", "D", "overall"), ("Part C", "Part D", "Overall")):
        before, after = results[key].value, new[key].value
        delta = (after - before) if isinstance(after, float) and isinstance(before, float) else None
        col.metric(label, fmt(after), None if not delta else f"{delta:+.1f}")

# ------------------------------------------------------------------- about
with tab_about:
    st.markdown(Path(__file__).resolve().parents[1].joinpath("VALIDATION.md").read_text(encoding="utf-8"))
