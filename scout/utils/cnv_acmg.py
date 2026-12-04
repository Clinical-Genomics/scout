# coding=UTF-8
"""Point based classification of copy number variants (Riggs et al. 2020)."""

from typing import Dict, Iterable, List, Optional, Tuple

from scout.constants.cnv_acmg import (
    CNV_ACMG_BENIGN_MAX,
    CNV_ACMG_CRITERIA,
    CNV_ACMG_EXCLUSIVE_GROUPS,
    CNV_ACMG_GENE_NUMBER_CRITERIA,
    CNV_ACMG_LIKELY_BENIGN_MAX,
    CNV_ACMG_LIKELY_PATHOGENIC_MIN,
    CNV_ACMG_PATHOGENIC_MIN,
    CNV_ACMG_SUB_CATEGORY_TYPE,
    CNV_ACMG_TYPES,
    CNV_LOSS,
)


def is_cnv_classification_type(classification_type: Optional[str]) -> bool:
    """Return True if an evaluation classification type is one of the CNV rubrics."""
    return classification_type in CNV_ACMG_TYPES


def known_cnv_classification_type(value: Optional[str]) -> Optional[str]:
    """Return the known CNV classification type equal to a user given value, or None.

    The returned string is the constant, never the user given value.
    """
    return next((cnv_type for cnv_type in CNV_ACMG_TYPES if cnv_type == value), None)


def get_cnv_acmg_type(variant_obj: dict, requested_type: Optional[str] = None) -> str:
    """Return the CNV rubric to use for a variant.

    An explicitly requested, valid type wins. Otherwise the variant sub category decides,
    defaulting to copy number loss.
    """
    if is_cnv_classification_type(requested_type):
        return requested_type
    return CNV_ACMG_SUB_CATEGORY_TYPE.get(variant_obj.get("sub_category"), CNV_LOSS)


def get_cnv_criteria_flat(classification_type: str) -> Dict[str, dict]:
    """Return all criteria of a CNV rubric keyed by criterion code."""
    criteria = {}
    for section in CNV_ACMG_CRITERIA[classification_type].values():
        criteria.update(section["criteria"])
    return criteria


def parse_cnv_criterion(criterion: str) -> Tuple[str, Optional[float]]:
    """Parse a criterion string in the format 'code' or 'code:points'.

    Returns:
        A tuple of the criterion code and the points, None if no points were given.
    """
    code, _, points = criterion.partition(":")
    code = code.strip()
    try:
        return code, float(points) if points.strip() else None
    except ValueError:
        return code, None


def get_cnv_criterion_points(
    classification_type: str, code: str, points: Optional[float] = None
) -> Optional[float]:
    """Return the points of one criterion, limited to its allowed range.

    Suggested points are used when none are given. Unknown criteria give None.
    """
    criterion = get_cnv_criteria_flat(classification_type).get(code)
    if criterion is None:
        return None
    if points is None:
        points = criterion["points"]
    return round(min(max(points, criterion["min"]), criterion["max"]), 2)


def get_cnv_acmg_points(classification_type: str, criteria: Dict[str, Optional[float]]) -> float:
    """Sum the points of a set of criteria.

    Args:
        classification_type: CNV_LOSS or CNV_GAIN
        criteria: criterion code -> points given by the user, or None for suggested points

    Returns:
        Total points, rounded to two decimals.
    """
    total = 0.0
    for code, points in criteria.items():
        criterion_points = get_cnv_criterion_points(classification_type, code, points)
        if criterion_points is not None:
            total += criterion_points
    return round(total, 2)


def get_cnv_acmg_classification(points: float) -> str:
    """Classify a CNV from its total points (Riggs et al. 2020).

    P >= 0.99, LP 0.90 to 0.98, VUS -0.89 to 0.89, LB -0.90 to -0.98, B <= -0.99
    """
    points = round(points, 2)
    if points >= CNV_ACMG_PATHOGENIC_MIN:
        return "pathogenic"
    if points >= CNV_ACMG_LIKELY_PATHOGENIC_MIN:
        return "likely_pathogenic"
    if points <= CNV_ACMG_BENIGN_MAX:
        return "benign"
    if points <= CNV_ACMG_LIKELY_BENIGN_MAX:
        return "likely_benign"
    return "uncertain_significance"


def get_cnv_acmg(classification_type: str, criteria: Dict[str, Optional[float]]) -> Optional[str]:
    """Return the classification for a set of criteria, or None if there are no known criteria."""
    flat_criteria = get_cnv_criteria_flat(classification_type)
    if not any(code in flat_criteria for code in criteria):
        return None
    return get_cnv_acmg_classification(get_cnv_acmg_points(classification_type, criteria))


def get_cnv_acmg_conflicts(classification_type: str, codes: Iterable[str]) -> List[str]:
    """Return warnings for criteria that should not be combined."""
    codes = set(codes)
    conflicts = []
    for group in CNV_ACMG_EXCLUSIVE_GROUPS[classification_type]:
        used = [code for code in group if code in codes]
        if len(used) > 1:
            conflicts.append(f"{', '.join(used)} should not be combined: use only one of them.")
    return conflicts


def get_cnv_evaluation_criteria(evaluation_obj: dict) -> Dict[str, Optional[float]]:
    """Return criterion code -> points from a stored CNV evaluation."""
    return {
        criterion["term"]: criterion.get("points")
        for criterion in evaluation_obj.get("criteria", [])
    }


def get_cnv_evaluation_summary(evaluation_obj: dict) -> dict:
    """Return points and rubric labels for displaying a stored CNV evaluation."""
    classification_type = evaluation_obj["classification_type"]
    return {
        "classification_type": classification_type,
        "label": CNV_ACMG_TYPES[classification_type]["label"],
        "short": CNV_ACMG_TYPES[classification_type]["short"],
        "points": get_cnv_acmg_points(
            classification_type, get_cnv_evaluation_criteria(evaluation_obj)
        ),
    }


def get_gene_number_criterion(classification_type: str, nr_genes: int) -> str:
    """Return the section 3 criterion matching a number of genes."""
    for code, min_genes in CNV_ACMG_GENE_NUMBER_CRITERIA[classification_type]:
        if nr_genes >= min_genes:
            return code
    return CNV_ACMG_GENE_NUMBER_CRITERIA[classification_type][-1][0]
