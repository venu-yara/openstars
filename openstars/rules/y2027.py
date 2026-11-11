"""2027 Medicare Part C & D Star Ratings rules.

Every constant below is transcribed from the public CMS document
"Medicare 2027 Part C & D Star Ratings Technical Notes" (last updated 11/04/2026),
https://www.cms.gov/medicare/health-drug-plans/part-c-d-performance-data
Page numbers refer to the document's own footer numbering.
"""

from __future__ import annotations

from . import Measure, YearRules

# Attachment G (pp. 136-137): weights and weighting categories.
# Domains follow the column grouping of the CMS data tables (Table 5, p. 12).
_C = [
    ("C01", "Breast Cancer Screening", "process", 1, "HD1"),
    ("C02", "Colorectal Cancer Screening", "process", 1, "HD1"),
    ("C03", "Annual Flu Vaccine", "process", 1, "HD1"),
    ("C04", "Improving or Maintaining Physical Health", "outcome", 3, "HD1"),
    ("C05", "Improving or Maintaining Mental Health", "outcome", 3, "HD1"),
    ("C06", "Monitoring Physical Activity", "process", 1, "HD1"),
    ("C07", "Special Needs Plan (SNP) Care Management", "process", 1, "HD2"),
    ("C08", "Care for Older Adults - Medication Review", "process", 1, "HD2"),
    ("C09", "Care for Older Adults - Functional Status Assessment", "process", 1, "HD2"),
    ("C10", "Osteoporosis Management in Women who had a Fracture", "process", 1, "HD2"),
    ("C11", "Diabetes Care - Eye Exam", "process", 1, "HD2"),
    ("C12", "Diabetes Care - Blood Sugar Controlled", "intermediate outcome", 3, "HD2"),
    ("C13", "Kidney Health Evaluation for Patients with Diabetes", "process", 1, "HD2"),
    ("C14", "Controlling Blood Pressure", "intermediate outcome", 3, "HD2"),
    ("C15", "Reducing the Risk of Falling", "process", 1, "HD2"),
    ("C16", "Improving Bladder Control", "process", 1, "HD2"),
    ("C17", "Plan All-Cause Readmissions", "outcome", 3, "HD2"),
    ("C18", "Statin Therapy for Patients with Cardiovascular Disease", "process", 1, "HD2"),
    ("C19", "Transitions of Care", "process", 1, "HD2"),
    ("C20", "Follow-up after ED Visit for People with Multiple High-Risk Chronic Conditions", "process", 1, "HD2"),
    ("C21", "Getting Needed Care", "patient experience", 2, "HD3"),
    ("C22", "Getting Appointments and Care Quickly", "patient experience", 2, "HD3"),
    ("C23", "Customer Service", "patient experience", 2, "HD3"),
    ("C24", "Rating of Health Care Quality", "patient experience", 2, "HD3"),
    ("C25", "Rating of Health Plan", "patient experience", 2, "HD3"),
    ("C26", "Care Coordination", "patient experience", 2, "HD3"),
    ("C27", "Complaints about the Health Plan", "patient experience", 2, "HD4"),
    ("C28", "Members Choosing to Leave the Plan", "patient experience", 2, "HD4"),
    ("C29", "Health Plan Quality Improvement", "improvement", 5, "HD4"),
    ("C30", "Plan Makes Timely Decisions about Appeals", "access", 2, "HD5"),
    ("C31", "Reviewing Appeals Decisions", "access", 2, "HD5"),
    ("C32", "Call Center - Foreign Language Interpreter and TTY Availability", "access", 2, "HD5"),
]
_D = [
    ("D01", "Call Center - Foreign Language Interpreter and TTY Availability", "access", 2, "DD1"),
    ("D02", "Complaints about the Drug Plan", "patient experience", 2, "DD2"),
    ("D03", "Members Choosing to Leave the Plan", "patient experience", 2, "DD2"),
    ("D04", "Drug Plan Quality Improvement", "improvement", 5, "DD2"),
    ("D05", "Rating of Drug Plan", "patient experience", 2, "DD3"),
    ("D06", "Getting Needed Prescription Drugs", "patient experience", 2, "DD3"),
    ("D07", "MPF Price Accuracy", "process", 1, "DD4"),
    ("D08", "Medication Adherence for Diabetes Medications", "intermediate outcome", 3, "DD4"),
    ("D09", "Medication Adherence for Hypertension (RAS antagonists)", "intermediate outcome", 3, "DD4"),
    ("D10", "Medication Adherence for Cholesterol (Statins)", "intermediate outcome", 3, "DD4"),
    ("D11", "Statin Use in Persons with Diabetes (SUPD)", "process", 1, "DD4"),
    ("D12", "Concurrent Use of Opioids and Benzodiazepines (COB)", "process", 1, "DD4"),
    ("D13", "Polypharmacy: Use of Multiple Anticholinergic Medications in Older Adults", "process", 1, "DD4"),
]

# CAHPS survey measures (incl. the survey-based Annual Flu Vaccine, which has "Base
# Group Cut Points") use relative distribution + significance testing rather than
# clustering (p. 11), so published cut points alone don't determine their stars.
_CAHPS = {"C03", "C21", "C22", "C23", "C24", "C25", "C26", "D05", "D06"}

# "Reporting Requirements" table of each measure (Measure Details, pp. 31-113): which
# contract types must report it. Column order of the CMS tables:
CONTRACT_TYPES = ("1876 Cost", "CCP w/o SNP", "CCP with SNP", "CCP with only I-SNP", "MSA", "PDP", "PFFS")
_REPORTING = """
C01 YYYYYNY  C02 YYYYYNY  C03 YYYNYNY  C04 YYYNYNY  C05 YYYNYNY  C06 YYYNYNY
C07 NNYYNNN  C08 NNYYNNN  C09 NNYYNNN  C10 YYYNYNY  C11 YYYYYNY  C12 YYYYYNY
C13 YYYYYNY  C14 YYYYYNY  C15 YYYNYNY  C16 YYYNYNY  C17 NYYYYNY  C18 NYYNYNY
C19 NYYYYNY  C20 YYYYYNY  C21 YYYNYNY  C22 YYYNYNY  C23 YYYNYNY  C24 YYYNYNY
C25 YYYNYNY  C26 YYYNYNY  C27 YYYYYNY  C28 YYYYYNY  C29 YYYYYNY  C30 YYYYYNY
C31 YYYYYNY  C32 NYYYNNY  D01 NYYYNYY  D02 YYYYNYY  D03 YYYYNYY  D04 YYYYNYY
D05 YYYNNYY  D06 YYYNNYY  D07 YYYYNYY  D08 YYYYNYY  D09 YYYYNYY  D10 YYYYNYY
D11 YYYYNYY  D12 YYYYNYY  D13 YYYYNYY
"""
REPORTING = {
    mid: frozenset(t for t, flag in zip(CONTRACT_TYPES, flags) if flag == "Y")
    for mid, flags in zip(_REPORTING.split()[::2], _REPORTING.split()[1::2])
}

MEASURES = {
    mid: Measure(mid, name, "C" if mid[0] == "C" else "D", cat, w, dom, mid in _CAHPS)
    for mid, name, cat, w, dom in _C + _D
}

RULES = YearRules(
    year=2027,
    measures=MEASURES,
    reporting=REPORTING,
    # p. 13: CTM and MCLP appear in both parts; only one instance counts in the overall rating.
    overall_duplicates={"D02": "C27", "D03": "C28"},
    improvement={"C": "C29", "D": "D04"},
    # p. 9: the disaster "new measure" hold harmless names exactly three measures. The
    # respecified Colorectal Cancer Screening (C02) also gets a first-year weight of 1
    # (p. 2) but is not part of this hold harmless -- confirmed against published ratings.
    new_measures=frozenset({"C09", "D12", "D13"}),
    # Attachment G footnote (p. 137): adherence weights are 0 for Puerto Rico-only contracts.
    puerto_rico_zero_weight=frozenset({"D08", "D09", "D10"}),
    # p. 8: disaster policy threshold, share of enrollment in FEMA Individual Assistance areas.
    disaster_threshold_pct=25,
    # Tables 8 & 9 (pp. 16-17): reward-factor thresholds, keyed by
    # (with improvement, with new measures) -> rating -> (mean p65, mean p85, var p30, var p70).
    reward_thresholds={
        (True, True): {
            "C": (3.611111, 3.914286, 1.025769, 1.386039),
            "D_MAPD": (3.642857, 4.000000, 0.885960, 1.419111),
            "D_PDP": (3.347826, 3.695652, 1.134216, 1.671918),
            "overall": (3.545455, 3.871795, 1.036449, 1.378508),
        },
        (True, False): {
            "C": (3.600000, 3.885714, 1.034453, 1.405464),
            "D_MAPD": (3.653846, 4.038462, 0.867308, 1.417824),
            "D_PDP": (3.333333, 3.761905, 1.093491, 1.731771),
            "overall": (3.550000, 3.866667, 1.033077, 1.385220),
        },
        (False, True): {
            "C": (3.632653, 3.938776, 1.057235, 1.432037),
            "D_MAPD": (3.695652, 4.047619, 0.838095, 1.363314),
            "D_PDP": (3.555556, 3.833333, 0.781250, 1.500000),
            "overall": (3.602941, 3.895522, 0.999552, 1.385046),
        },
        (False, False): {
            "C": (3.604167, 3.914894, 1.065394, 1.457601),
            "D_MAPD": (3.714286, 4.095238, 0.791131, 1.358726),
            "D_PDP": (3.523810, 3.904762, 0.730663, 1.602419),
            "overall": (3.600000, 3.896552, 1.011200, 1.387008),
        },
    },
    # Tables 12, 15, 18, 21 (pp. 19-23): CAI value per final adjustment category (FAC).
    cai_values={
        "overall": {1: -0.069659, 2: -0.036054, 3: -0.010250, 4: 0.008676,
                    5: 0.042618, 6: 0.075637, 7: 0.108248},
        "C": {1: -0.057651, 2: -0.026685, 3: -0.005963, 4: 0.009542,
              5: 0.042302, 6: 0.070808, 7: 0.111696},
        "D_MAPD": {1: -0.067625, 2: -0.023879, 3: 0.013562, 4: 0.039062,
                   5: 0.058514, 6: 0.094046},
        "D_PDP": {1: -0.271269, 2: -0.124909, 3: -0.106015, 4: 0.021465},
    },
)
