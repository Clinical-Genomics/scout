# -*- coding: utf-8 -*-
"""ACMG/ClinGen technical standards for constitutional copy number variants (Riggs et al. 2020).

The scoring rubrics for copy number loss and gain follow the tables of Riggs et al. 2020
(https://doi.org/10.1038/s41436-019-0686-8) as implemented by the ClinGen CNV Pathogenicity
Calculator (https://cnvcalc.clinicalgenome.org/cnvcalc/). Each criterion has suggested points
and the range of points a user may assign. Where the rubric gives a per-case or per-study score
with a maximum total, the range spans the maximum total.

The resulting classification uses the same terms as the ACMG SNV classification, and is stored
on the variant as its `acmg_classification`.
"""

from typing import Dict, List, Optional

CNV_LOSS = "cnv_loss"
CNV_GAIN = "cnv_gain"

CNV_ACMG_TYPES = {
    CNV_LOSS: {"label": "Copy number loss", "short": "CNV loss"},
    CNV_GAIN: {"label": "Copy number gain", "short": "CNV gain"},
}

# Default rubric for an SV sub category, taken from the lowercased SVTYPE (or ALT) of the caller.
# Callers name duplications differently: "dup" is the common case, "tdup" a tandem duplication,
# and TIDDIT reports "DUP:TANDEM" and "DUP:INV" (inverted duplication). All of these are copy
# number gains. Other sub categories, such as "cnv", fall back to the loss rubric, and the user
# can switch rubric on the form.
CNV_ACMG_SUB_CATEGORY_TYPE = {
    "del": CNV_LOSS,
    "dup": CNV_GAIN,
    "tdup": CNV_GAIN,
    "dup:tandem": CNV_GAIN,
    "dup:inv": CNV_GAIN,
}

# Riggs et al. 2020, Table 1. Points are rounded to two decimals before classification.
CNV_ACMG_PATHOGENIC_MIN = 0.99
CNV_ACMG_LIKELY_PATHOGENIC_MIN = 0.90
CNV_ACMG_LIKELY_BENIGN_MAX = -0.90
CNV_ACMG_BENIGN_MAX = -0.99

CNV_ACMG_REFERENCE = "https://doi.org/10.1038/s41436-019-0686-8"
CNV_CALC_URL = "https://cnvcalc.clinicalgenome.org/cnvcalc/"


def _criterion(
    description: str,
    points: float,
    min_points: Optional[float] = None,
    max_points: Optional[float] = None,
    suggestion: Optional[str] = None,
    documentation: Optional[str] = None,
) -> dict:
    """Describe one CNV criterion.

    Args:
        description: The criterion text from the scoring rubric.
        points: Suggested (default) points.
        min_points: Lowest points a user may assign. Defaults to the suggested points.
        max_points: Highest points a user may assign. Defaults to the suggested points.
        suggestion: Free text on suggested points, when it differs from a single number.
        documentation: Additional guidance shown when the criterion is selected.

    Returns:
        dict: criterion description with points range.
    """
    min_points = points if min_points is None else min_points
    max_points = points if max_points is None else max_points
    return {
        "description": description,
        "points": points,
        "min": min_points,
        "max": max_points,
        "suggestion": suggestion,
        "documentation": documentation,
    }


PVS1_DOCUMENTATION = (
    "See the ClinGen SVI working group PVS1 specifications. "
    "PVS1 = 0.90 (range 0.45 to 0.90), PVS1_Strong = 0.45 (range 0.30 to 0.90)"
)

SECTION_1_TITLE = "Section 1: Initial assessment of genomic content"
SECTION_3_TITLE = "Section 3: Evaluation of gene number"
SECTION_4_TITLE = (
    "Section 4: Detailed evaluation of genomic content using published literature, "
    "public databases, and/or internal lab data"
)
SECTION_5_TITLE = "Section 5: Evaluation of inheritance pattern/family history for the patient"


def _section_1(intragenic_section: str) -> dict:
    """Section 1 is shared between losses and gains."""
    return {
        "title": SECTION_1_TITLE,
        "note": f"For intragenic variants, use section {intragenic_section}.",
        "criteria": {
            "1A": _criterion(
                "Contains protein-coding or other known functionally important elements", 0
            ),
            "1B": _criterion(
                "Does NOT contain protein-coding or any known functionally important elements",
                -0.60,
            ),
        },
    }


def _section_4(variant_kind: str, phenotype_cause: str) -> dict:
    """Section 4 has the same criteria and points for losses and gains.

    Only the criteria text differs: variant_kind describes the reported cases to compare with
    (a deleted gene or LOF variant for losses, a duplicated gene for gains), and phenotype_cause
    names what the reported phenotypes must be caused by for section 4 to apply.
    """
    return {
        "title": SECTION_4_TITLE,
        "note": (
            "Skip to section 5 if there are no reports associating the CNV or any genes within "
            f"it with human phenotypes caused by {phenotype_cause}."
        ),
        "criteria": {
            "4A": _criterion(
                f"Reported proband with {variant_kind} and a phenotype that is highly specific "
                "and relatively unique to the gene or genomic region (<em>de novo</em>)",
                0.45,
                0,
                0.90,
                suggestion="Confirmed <em>de novo</em> 0.45, assumed <em>de novo</em> 0.30 points each (0.15 to "
                "0.45 each). Max 0.90 in total.",
            ),
            "4B": _criterion(
                f"Reported proband with {variant_kind} and a phenotype consistent with the gene/"
                "genomic region, highly specific but not necessarily unique to it (<em>de novo</em>)",
                0.30,
                0,
                0.90,
                suggestion="Confirmed <em>de novo</em> 0.30, assumed <em>de novo</em> 0.15 points each (0 to 0.45 "
                "each). Max 0.90 in total.",
            ),
            "4C": _criterion(
                f"Reported proband with {variant_kind} and a phenotype consistent with the gene/"
                "genomic region, but not highly specific and/or with high genetic heterogeneity "
                "(<em>de novo</em>)",
                0.15,
                0,
                0.90,
                suggestion="Confirmed <em>de novo</em> 0.15, assumed <em>de novo</em> 0.10 points each (0 to 0.30 "
                "each). Max 0.90 in total.",
            ),
            "4D": _criterion(
                f"Reported proband with {variant_kind} and a phenotype NOT consistent with what "
                "is expected for the gene/genomic region or not consistent in general",
                0,
                -0.30,
                0,
                suggestion="0 points each (0 to -0.30). Max -0.30 in total.",
            ),
            "4E": _criterion(
                "Reported proband has a highly specific phenotype consistent with the gene/genomic "
                "region, but the inheritance of the variant is unknown",
                0.10,
                0,
                0.30,
                suggestion="0.10 points each (0 to 0.15 each). Max 0.30 in total.",
            ),
            "4F": _criterion(
                "Segregation among similarly affected family members: 3-4 observed segregations",
                0.15,
                0,
                0.15,
            ),
            "4G": _criterion(
                "Segregation among similarly affected family members: 5-6 observed segregations",
                0.30,
                0,
                0.30,
            ),
            "4H": _criterion(
                "Segregation among similarly affected family members: 7 or more observed "
                "segregations",
                0.45,
                0,
                0.45,
            ),
            "4I": _criterion(
                "Variant is NOT found in another individual in the proband's family AFFECTED with "
                "a consistent, specific, well-defined phenotype (no known phenocopies)",
                -0.45,
                -0.90,
                0,
                suggestion="-0.45 points per family (0 to -0.45 each). Max -0.90 in total.",
            ),
            "4J": _criterion(
                "Variant IS found in another individual in the proband's family UNAFFECTED with "
                "the specific, well-defined phenotype observed in the proband",
                -0.30,
                -0.90,
                0,
                suggestion="-0.30 points per family (0 to -0.30 each). Max -0.90 in total.",
            ),
            "4K": _criterion(
                "Variant IS found in another individual in the proband's family UNAFFECTED with "
                "the non-specific phenotype observed in the proband",
                -0.15,
                -0.30,
                0,
                suggestion="-0.15 points per family (0 to -0.15 each). Max -0.30 in total.",
            ),
            "4L": _criterion(
                "Statistically significant increase amongst observations in cases (with a "
                "consistent, specific, well-defined phenotype) compared to controls",
                0.45,
                0,
                0.45,
                suggestion="0.45 per study (0 to 0.45 per study). Max 0.45 in total.",
            ),
            "4M": _criterion(
                "Statistically significant increase amongst observations in cases (with a "
                "consistent, non-specific phenotype or unknown phenotype) compared to controls",
                0.30,
                0,
                0.45,
                suggestion="0.30 per study (0 to 0.30 per study). Max 0.45 in total.",
            ),
            "4N": _criterion(
                "No statistically significant difference between observations in cases and "
                "controls",
                -0.90,
                -0.90,
                0,
                suggestion="-0.90 per study (0 to -0.90 per study). Max -0.90 in total.",
            ),
            "4O": _criterion(
                "Overlap with common population variation",
                -1.00,
                -1.00,
                0,
            ),
        },
    }


def _section_5(variant_kind: str, five_h_points: float) -> dict:
    """Section 5 has the same criteria for losses and gains.

    The criteria text names the variant kind ("copy number loss" or "copy number gain"), and
    criterion 5H (no informative inheritance, but a highly specific phenotype) suggests
    different default points for losses and gains.
    """
    return {
        "title": SECTION_5_TITLE,
        "note": None,
        "criteria": {
            "5A": _criterion(
                f"Observed {variant_kind} is <em>de novo</em>",
                0,
                0,
                0.45,
                suggestion="Use the <em>de novo</em> scoring categories of section 4 (4A-4D). Max 0.45.",
            ),
            "5B": _criterion(
                "Patient with specific, well-defined phenotype and no family history. CNV is "
                "inherited from an apparently unaffected parent",
                -0.30,
                -0.45,
                0,
            ),
            "5C": _criterion(
                "Patient with non-specific phenotype and no family history. CNV is inherited from "
                "an apparently unaffected parent",
                -0.15,
                -0.30,
                0,
            ),
            "5D": _criterion(
                "CNV segregates with a consistent phenotype observed in the patient's family",
                0,
                0,
                0.45,
                suggestion="Use the segregation scoring categories of section 4 (4F-4H). Max 0.45.",
            ),
            "5E": _criterion(
                "Non-segregation in the patient's family",
                0,
                -0.45,
                0,
                suggestion="Use the non-segregation scoring categories of section 4 (4I-4K). "
                "Max -0.45.",
            ),
            "5F": _criterion("Inheritance information is unavailable or uninformative", 0),
            "5G": _criterion(
                "Inheritance information is unavailable or uninformative. The patient phenotype "
                "is non-specific, but is consistent with what has been described in similar cases",
                0.10,
                0,
                0.15,
            ),
            "5H": _criterion(
                "Inheritance information is unavailable or uninformative. The patient phenotype "
                "is highly specific and consistent with what has been described in similar cases",
                five_h_points,
                0,
                0.30,
            ),
        },
    }


CNV_LOSS_CRITERIA = {
    "1": _section_1(intragenic_section="2E"),
    "2": {
        "title": (
            "Section 2: Overlap with established/predicted haploinsufficient (HI) or "
            "established benign genes/genomic regions"
        ),
        "note": "Skip to section 3 if the copy number loss does not overlap these types of "
        "genes/regions.",
        "criteria": {
            "2A": _criterion("Complete overlap of an established HI gene/genomic region", 1.00),
            "2B": _criterion(
                "Partial overlap of an established HI genomic region. The observed CNV does NOT "
                "contain the known causative gene or critical region, OR it is unclear if they "
                "are affected, OR no specific causative gene or critical region has been "
                "established for this HI genomic region",
                0,
            ),
            "2C-1": _criterion(
                "Partial overlap with the 5' end of an established HI gene (3' end of the gene not "
                "involved), and coding sequence is involved",
                0.90,
                0.45,
                1.00,
            ),
            "2C-2": _criterion(
                "Partial overlap with the 5' end of an established HI gene (3' end of the gene not "
                "involved), and only the 5' UTR is involved",
                0,
                0,
                0.45,
            ),
            "2D-1": _criterion(
                "Partial overlap with the 3' end of an established HI gene (5' end of the gene not "
                "involved), and only the 3' untranslated region is involved",
                0,
            ),
            "2D-2": _criterion(
                "Partial overlap with the 3' end of an established HI gene (5' end of the gene not "
                "involved), and only the last exon is involved. Other established pathogenic "
                "variants have been reported in this exon",
                0.90,
                0.45,
                0.90,
            ),
            "2D-3": _criterion(
                "Partial overlap with the 3' end of an established HI gene (5' end of the gene not "
                "involved), and only the last exon is involved. No other established pathogenic "
                "variants have been reported in this exon",
                0.30,
                0,
                0.45,
            ),
            "2D-4": _criterion(
                "Partial overlap with the 3' end of an established HI gene (5' end of the gene not "
                "involved), and it includes other exons in addition to the last exon. "
                "Nonsense-mediated decay is expected to occur",
                0.90,
                0.45,
                1.00,
            ),
            "2E": _criterion(
                "Both breakpoints are within the same gene (gene-level sequence variant)",
                0.90,
                0,
                0.90,
                suggestion="PVS1 0.90, PVS1_Strong 0.45, PVS1_Moderate or PM4 0.30, "
                "PVS1_Supporting 0.15, N/A 0",
                documentation=PVS1_DOCUMENTATION
                + ", PVS1_Moderate or PM4 (in-frame indels) = 0.30 (range 0.15 to 0.45), "
                "PVS1_Supporting = 0.15 (range 0 to 0.30). N/A = no points, but continue "
                "evaluation.",
            ),
            "2F": _criterion("Completely contained within an established benign CNV region", -1.00),
            "2G": _criterion(
                "Overlaps an established benign CNV, but includes additional genomic material", 0
            ),
            "2H": _criterion(
                "Multiple HI predictors suggest that AT LEAST ONE gene in the interval is "
                "haploinsufficient (HI)",
                0.15,
            ),
        },
    },
    "3": {
        "title": SECTION_3_TITLE,
        "note": "Number of protein-coding RefSeq genes wholly or partially included in the copy "
        "number loss.",
        "criteria": {
            "3A": _criterion("0-24 genes", 0),
            "3B": _criterion("25-34 genes", 0.45, 0, 0.45),
            "3C": _criterion("35 or more genes", 0.90, 0, 0.90),
        },
    },
    "4": _section_4(
        variant_kind="a complete deletion of, or a loss of function (LOF) variant within, a gene "
        "encompassed by the observed copy number loss, OR an overlapping copy number loss similar "
        "in genomic content,",
        phenotype_cause="loss of function or copy number loss",
    ),
    "5": _section_5(variant_kind="copy number loss", five_h_points=0.30),
}

CNV_GAIN_CRITERIA = {
    "1": _section_1(intragenic_section="2I"),
    "2": {
        "title": (
            "Section 2: Overlap with established triplosensitive (TS), haploinsufficient (HI), "
            "or benign genes or genomic regions"
        ),
        "note": "Skip to section 3 if the copy number gain does not overlap these types of "
        "genes/regions.",
        "criteria": {
            "2A": _criterion(
                "Complete overlap; the TS gene or minimal critical region is fully contained "
                "within the observed copy number gain",
                1.00,
            ),
            "2B": _criterion(
                "Partial overlap of an established TS region. The observed CNV does NOT contain "
                "the known causative gene or critical region, OR it is unclear if they are "
                "affected, OR no specific causative gene or critical region has been established "
                "for this TS genomic region",
                0,
            ),
            "2C": _criterion(
                "Identical in gene content to the established benign copy number gain", -1.00
            ),
            "2D": _criterion(
                "Smaller than established benign copy number gain, breakpoint(s) does not "
                "interrupt protein-coding genes",
                -1.00,
            ),
            "2E": _criterion(
                "Smaller than established benign copy number gain, breakpoint(s) potentially "
                "interrupts protein-coding gene",
                0,
            ),
            "2F": _criterion(
                "Larger than known benign copy number gain, does not include additional "
                "protein-coding genes",
                -0.90,
                -1.00,
                0,
            ),
            "2G": _criterion(
                "Overlaps a benign copy number gain but includes additional genomic material", 0
            ),
            "2H": _criterion("HI gene fully contained within observed copy number gain", 0),
            "2I": _criterion(
                "Both breakpoints are within the same gene (gene-level sequence variant, possibly "
                "resulting in loss of function (LOF))",
                0.90,
                0,
                0.90,
                suggestion="PVS1 0.90, PVS1_Strong 0.45, N/A 0",
                documentation=PVS1_DOCUMENTATION + ". N/A = no points, but continue evaluation.",
            ),
            "2J": _criterion(
                "One breakpoint is within an established HI gene, patient's phenotype is either "
                "inconsistent with what is expected for LOF of that gene OR unknown",
                0,
            ),
            "2K": _criterion(
                "One breakpoint is within an established HI gene, patient's phenotype is highly "
                "specific and consistent with what is expected for LOF of that gene",
                0.45,
            ),
            "2L": _criterion(
                "One or both breakpoints are within gene(s) of no established clinical "
                "significance",
                0,
            ),
        },
    },
    "3": {
        "title": SECTION_3_TITLE,
        "note": "Number of protein-coding RefSeq genes wholly or partially included in the copy "
        "number gain.",
        "criteria": {
            "3A": _criterion("0-34 genes", 0),
            "3B": _criterion("35-49 genes", 0.45, 0, 0.45),
            "3C": _criterion("50 or more genes", 0.90, 0, 0.90),
        },
    },
    "4": _section_4(
        variant_kind="a complete duplication of one or more genes within the observed copy "
        "number gain, OR an overlapping copy number gain similar in genomic content,",
        phenotype_cause="triplosensitivity",
    ),
    "5": _section_5(variant_kind="copy number gain", five_h_points=0.15),
}

CNV_ACMG_CRITERIA = {CNV_LOSS: CNV_LOSS_CRITERIA, CNV_GAIN: CNV_GAIN_CRITERIA}

_SECTION_4_AND_5_GROUPS = [
    ["4A", "4B", "4C", "4D"],
    ["4F", "4G", "4H"],
    ["4I", "4K"],
    ["4J", "4K"],
    # The calculator only enforces 4L/4M, but its markup and labels mark all of 4L-4O as exclusive.
    # Scoring several case-control studies with differing results would need this group split.
    ["4L", "4M", "4N", "4O"],
    ["5A", "5B", "5C", "5D", "5E", "5F", "5G", "5H"],
]

# Criteria that may not be combined, as in the ClinGen CNV Pathogenicity Calculator.
# Section 2 criteria are mutually exclusive, and 1B excludes them all.
CNV_ACMG_EXCLUSIVE_GROUPS: Dict[str, List[List[str]]] = {
    CNV_LOSS: [
        ["1A", "1B"],
        ["1B"] + list(CNV_LOSS_CRITERIA["2"]["criteria"]),
        ["3A", "3B", "3C"],
    ]
    + _SECTION_4_AND_5_GROUPS,
    CNV_GAIN: [
        ["1A", "1B"],
        ["1B"] + list(CNV_GAIN_CRITERIA["2"]["criteria"]),
        ["3A", "3B", "3C"],
    ]
    + _SECTION_4_AND_5_GROUPS,
}

# Gene number thresholds for section 3: (criterion, minimum number of genes)
CNV_ACMG_GENE_NUMBER_CRITERIA = {
    CNV_LOSS: [("3C", 35), ("3B", 25), ("3A", 0)],
    CNV_GAIN: [("3C", 50), ("3B", 35), ("3A", 0)],
}

# ClinGen dosage sensitivity curations shown as hints on the CNV form: established (sufficient),
# emerging and benign (dosage sensitivity unlikely). Little or no evidence is left out.
CLINGEN_DOSAGE_HINT_PREFIXES = (
    "Sufficient Evidence",
    "Emerging Evidence",
    "Dosage Sensitivity Unlikely",
)
