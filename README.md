# openstars
[![ci](https://github.com/venu-yara/openstars/actions/workflows/ci.yml/badge.svg)](https://github.com/venu-yara/openstars/actions/workflows/ci.yml)

**An open-source reproduction of the CMS Medicare Advantage & Part D Star Ratings, validated
against CMS's published 2027 results for every rated contract, plus a planner that finds the
measure improvements needed to reach a target rating.**

Star Ratings decide which Medicare Advantage plans get quality bonus payments (4+ stars), so
plans watch them closely. The methodology is public, but it is spread across a 233-page
Technical Notes PDF full of special cases. openstars turns that document into tested code,
checks it against all 735 contracts CMS rated for 2027, and explains each result step by step.

| Recomputed from published measure stars | Contracts | Match CMS |
|---|---:|---:|
| Part C summary rating | 735 | **735 (100%)** |
| Part D summary rating | 735 | **735 (100%)** |
| Overall rating | 735 | **734 (99.9%)** |
| Domain ratings | 4,602 | **4,599 (99.9%)** |
| Measure stars from scores + cut points (clustered measures) | 13,653 | **13,645 (99.94%)** |

Every remaining difference is listed and explained in [VALIDATION.md](VALIDATION.md).
`python -m openstars validate` regenerates it, and CI fails if accuracy regresses.

## Quickstart

```bash
pip install -e ".[app,dev]"
python -m openstars validate                  # recompute all 735 contracts vs. CMS
python -m openstars explain H0174             # every step of one contract's ratings
python -m openstars path H0174 --target 4     # cheapest path to 4 stars
streamlit run app/streamlit_app.py            # interactive explorer
pytest                                        # 37 tests, ~15 s
```

```
$ python -m openstars explain H0174
Overall         ours 3.5    CMS 3.5    OK
   rated 38 (min 21 of 41)  mean 3.328767  variance 1.013131 (other mean, low variance)
   + reward 0.0  + CAI +0.042618  = 3.371385 -> 3.5   [improvement measure used]

$ python -m openstars path H0174 --target 4
H0174 overall rating: 3.5 -> target 4.0
reaches 4.0 with 5 measure improvements (effort score 0.76):
  C12 Diabetes Care - Blood Sugar Controlled                  3->5 stars: 87 -> 92
  C14 Controlling Blood Pressure                              3->4 stars: 80 -> 84
  C17 Plan All-Cause Readmissions                             3->4 stars: 11 -> 10
  C20 Follow-up after ED Visit for People with Multiple High- 1->2 stars: 53 -> 55
  D09 Medication Adherence for Hypertension (RAS antagonists) 2->3 stars: 87 -> 88
```

The Streamlit app shows the same calculation for any contract. It has a "path to N stars"
planner, an "at risk" list (measures sitting just above a cut point whose loss would lower
the rating), and a sandbox where you edit any measure's stars and watch every rating
recompute.

## How a Star Rating is computed

```
 measure score ──cut points──► measure stars (1-5) for up to 45 measures
                                   │
        ┌──────────────────────────┴───────────────────────────┐
        ▼                                                      ▼
 domain rating = unweighted mean,              summary / overall rating, run 2-4 times:
 rounded to an integer                         ┌ weighted mean   (process 1, patient
                                               │                  experience & access 2,
                                               │                  outcomes 3, improvement 5)
                                               ├ weighted variance
                                               ├ + reward factor (high mean & low variance:
                                               │                  up to +0.4)
                                               ├ + CAI           (adjusts for dual-eligible /
                                               │                  disabled enrollment mix)
                                               ├ improvement-measure hold harmless
                                               ├ new-measure hold harmless (disaster areas)
                                               └ round to the nearest half star
```

Rules are transcribed into [openstars/rules/y2027.py](openstars/rules/y2027.py) with the page
reference for every table. The pipeline is in [openstars/engine.py](openstars/engine.py),
and each step corresponds to a field on CMS's own HPMS rating pages.

## What validating against real data taught me

Matching the first draft against CMS's results gave 85%. Each remaining gap traced back to a
rule that is easy to misread in the Technical Notes:

1. **The improvement-measure hold harmless applies only to the contract's highest rating.**
   For an MA-PD contract, the Part C and D summaries *always* include the improvement
   measure, and only the overall rating is protected. Applying it to the summaries broke
   about 100 contracts.
2. **Contracts that offer only I-SNPs (institutional special needs plans) have their own
   required-measure list** (17 Part C measures instead of 28–31). CMS doesn't publish an
   I-SNP flag. These contracts are the ones with "No data available" on every Part C CAHPS
   survey measure, because they don't run the survey. Parsing each measure's
   reporting-requirements table and detecting this type fixed the rest of the "Not enough
   data" mismatches.
3. **Six-decimal precision matters.** A contract with a mean of 3.7619047… sits exactly
   on a reward-factor threshold that CMS publishes as 3.761905. Comparing at full float
   precision cost that contract a reward factor and half a star.
4. **The disaster "new measure" hold harmless names three measures, not four.** The
   respecified Colorectal Cancer Screening measure also gets a first-year weight of 1, but
   including it in the hold harmless gives the wrong rating for a disaster-affected contract.
5. **Data-integrity penalties count in summary ratings but not in domain averages**, at
   least in most cases. See VALIDATION.md for the two exceptions the public data can't explain.

## The path-to-target planner

Each published cut point is a step a contract could climb. Raising a measure costs the score
change needed, normalized by that measure's 1→5 star range, so that "3 points on a HEDIS
rate" and "0.1 complaints per 1,000 members" are comparable. Every candidate plan is scored
through the full pipeline, including reward-factor and rounding effects.

The search combines three methods and keeps the cheapest plan:
- a greedy pass on the continuous pre-rounding score
- local search that swaps one improvement for up to two cheaper ones
- exact branch-and-bound over the 12 cheapest single-star improvements

How well it works:
- **All 164 contracts rated 3.5 overall** get a plan to 4 stars, in about 0.7 s each.
- **Against an exhaustive search over each contract's 14 cheapest improvements**, on a
  sample of 28 contracts:
  - 21 plans cost the same
  - 6 are cheaper, because they use multi-star jumps the exhaustive search doesn't consider
  - 1 is 9% more expensive

The planner holds cut points, the CAI and the improvement measures at their published
values. CAHPS survey measures are excluded by default, because their stars also depend on
significance testing.

## Scope and limitations

- **Taken as published, not recomputed:** the measure cut points and the two improvement
  measures (C29, D04).
  - CMS derives cut points by hierarchical clustering with random "mean resampling", Tukey
    outlier removal and year-over-year guardrails.
  - The improvement measures need denominators and standard errors that aren't in the
    public files.
  - Reimplementing the cut-point clustering is the natural next step.
- **CAHPS measure stars** use significance tests on non-public standard errors. openstars
  uses their published stars and treats their cut points as approximate.
- **One rating year (2027).** Everything year-specific is isolated in `openstars/rules/`,
  and `scripts/fetch_cms_data.py` downloads a new year's tables.
- **Not an official calculation.** This is an independent educational project, not
  affiliated with CMS or any health plan. It uses only public CMS documents and data.

## Repository layout

```
openstars/rules/y2027.py   weights, domains, reporting requirements, reward & CAI tables (with page refs)
openstars/data.py          loader for CMS's multi-header data-table CSVs
openstars/cutpoints.py     parser for cut points like ">= 63 % to < 70 %" and "> 0.66 to <= 1.29"
openstars/engine.py        domain, summary and overall rating pipeline
openstars/whatif.py        path-to-target planner and at-risk measures
openstars/validate.py      comparison against CMS's published ratings
app/streamlit_app.py       interactive explorer
data/cms/2027/             official CMS 2027 Star Ratings data tables (public domain)
tests/                     rule unit tests, CMS regression tests, planner tests
```

## Data

The `data/cms/2027` files are CMS's "2027 Star Ratings Data Tables (Oct 8 2026)" from
[cms.gov](https://www.cms.gov/medicare/health-drug-plans/part-c-d-performance-data). They
are US government works in the public domain. `python scripts/fetch_cms_data.py 2027`
re-downloads them, and the files are byte-identical. The methodology source is the
*Medicare 2027 Part C & D Star Ratings Technical Notes*, available from the same page.
