# Validation against CMS 2027 Star Ratings

Every contract in the official CMS data tables, recomputed from its published measure stars and compared with CMS's published ratings.

| Rating | Contracts | Match | Rate |
|---|---:|---:|---:|
| Part C summary | 735 | 735 | 100.00% |
| Part D summary | 735 | 735 | 100.00% |
| Overall (MA-PD) | 735 | 734 | 99.86% |
| Domain stars | 4602 | 4599 | 99.93% |

**Overall (MA-PD) mismatches:** `H5141` ours 4.5 vs CMS 5.0

**Domain stars mismatches:** `H4213:HD5` ours 4.0 vs CMS 3.0, `H5163:HD2` ours Not enough data available vs CMS 2.0, `H8879:HD5` ours Not enough data available vs CMS 2.0

## Measure stars from published scores and cut points

| Method | Contracts | Measure scores | Star matches | Rate |
|---|---|---:|---:|---:|
| clustered | not affected | 13653 | 13645 | 99.94% |
| clustered | disaster-affected | 3083 | 2956 | 95.88% |
| CAHPS | not affected | 3290 | 2893 | 87.93% |
| CAHPS | disaster-affected | 722 | 614 | 85.04% |

All measures: 20108/20748 (96.92%).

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

