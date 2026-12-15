"""Tests for the CNV classification (Riggs et al. 2020)."""

import pytest

from scout.constants.cnv_acmg import (
    CNV_ACMG_CRITERIA,
    CNV_ACMG_EXCLUSIVE_GROUPS,
    CNV_ACMG_TYPES,
    CNV_GAIN,
    CNV_LOSS,
)
from scout.utils.cnv_acmg import (
    get_cnv_acmg,
    get_cnv_acmg_classification,
    get_cnv_acmg_conflicts,
    get_cnv_acmg_points,
    get_cnv_acmg_type,
    get_cnv_criteria_flat,
    get_cnv_criterion_points,
    get_cnv_evaluation_summary,
    get_gene_number_criterion,
    is_cnv_classification_type,
    known_cnv_classification_type,
    parse_cnv_criterion,
)


@pytest.mark.parametrize("classification_type", list(CNV_ACMG_TYPES))
def test_criteria_points_within_range(classification_type):
    """Suggested points must lie within the allowed range of each criterion."""
    for code, criterion in get_cnv_criteria_flat(classification_type).items():
        assert criterion["min"] <= criterion["points"] <= criterion["max"], code


@pytest.mark.parametrize("classification_type", list(CNV_ACMG_TYPES))
def test_exclusive_groups_use_known_criteria(classification_type):
    """All criteria in the exclusive groups must exist in the rubric."""
    known = get_cnv_criteria_flat(classification_type)
    for group in CNV_ACMG_EXCLUSIVE_GROUPS[classification_type]:
        assert set(group) <= set(known)


def test_rubrics_have_five_sections():
    for criteria in CNV_ACMG_CRITERIA.values():
        assert list(criteria) == ["1", "2", "3", "4", "5"]


@pytest.mark.parametrize(
    "points, classification",
    [
        (1.5, "pathogenic"),
        (0.99, "pathogenic"),
        (0.98, "likely_pathogenic"),
        (0.90, "likely_pathogenic"),
        (0.89, "uncertain_significance"),
        (0, "uncertain_significance"),
        (-0.89, "uncertain_significance"),
        (-0.90, "likely_benign"),
        (-0.98, "likely_benign"),
        (-0.99, "benign"),
        (-2, "benign"),
        # Float sums are rounded to two decimals before classification
        (0.45 + 0.30 + 0.15 + 0.09, "pathogenic"),
    ],
)
def test_get_cnv_acmg_classification(points, classification):
    assert get_cnv_acmg_classification(points) == classification


def test_get_cnv_acmg_suggested_points():
    # GIVEN a deletion completely overlapping an established HI region, with few genes
    criteria = {"1A": None, "2A": None, "3A": None}
    # THEN suggested points are used, and the CNV is pathogenic
    assert get_cnv_acmg_points(CNV_LOSS, criteria) == 1.0
    assert get_cnv_acmg(CNV_LOSS, criteria) == "pathogenic"


def test_get_cnv_acmg_given_points():
    # GIVEN a large deletion with fewer points than suggested for its gene number
    assert get_cnv_acmg(CNV_LOSS, {"1A": None, "3C": None}) == "likely_pathogenic"
    # THEN the given points are used
    assert get_cnv_acmg(CNV_LOSS, {"1A": None, "3C": 0.5}) == "uncertain_significance"


def test_get_cnv_criterion_points_limited_to_range():
    # 2C-1 may be given 0.45 to 1.00 points
    assert get_cnv_criterion_points(CNV_LOSS, "2C-1", 5) == 1.0
    assert get_cnv_criterion_points(CNV_LOSS, "2C-1", 0) == 0.45
    # Fixed points can not be changed
    assert get_cnv_criterion_points(CNV_LOSS, "1B", 1) == -0.60
    # Unknown criteria give no points
    assert get_cnv_criterion_points(CNV_LOSS, "PVS1") is None


def test_get_cnv_acmg_benign():
    # GIVEN a gain identical to an established benign gain
    assert get_cnv_acmg(CNV_GAIN, {"2C": None}) == "benign"
    # GIVEN a gain with no functional content, inherited from an unaffected parent
    assert get_cnv_acmg(CNV_GAIN, {"1B": None, "5B": None}) == "likely_benign"


def test_get_cnv_acmg_without_known_criteria():
    assert get_cnv_acmg(CNV_LOSS, {}) is None
    assert get_cnv_acmg(CNV_LOSS, {"PVS1": None}) is None


def test_loss_and_gain_criteria_differ():
    # 2F is benign for a loss, but a range for a gain
    assert get_cnv_criterion_points(CNV_LOSS, "2F") == -1.0
    assert get_cnv_criterion_points(CNV_GAIN, "2F") == -0.90
    # 2I and 2L only exist for gains
    assert get_cnv_criterion_points(CNV_LOSS, "2I") is None
    assert get_cnv_criterion_points(CNV_GAIN, "2I") == 0.90


def test_get_cnv_acmg_conflicts():
    # GIVEN criteria that should not be combined
    conflicts = get_cnv_acmg_conflicts(CNV_LOSS, ["1B", "2A", "4I", "4J", "5F"])
    # THEN the 1B / section 2 conflict is reported, while 4I and 4J may be combined
    assert len(conflicts) == 1
    assert "1B, 2A" in conflicts[0]
    assert get_cnv_acmg_conflicts(CNV_GAIN, ["4I", "4K"])
    # 4L-4O are case-control / population observations that exclude each other
    assert get_cnv_acmg_conflicts(CNV_GAIN, ["4L", "4N"])
    assert get_cnv_acmg_conflicts(CNV_LOSS, ["4M", "4O"])
    assert get_cnv_acmg_conflicts(CNV_GAIN, ["1A", "2A", "3A", "4A", "5A"]) == []


@pytest.mark.parametrize(
    "criterion, expected",
    [
        ("2A", ("2A", None)),
        ("2C-1:0.5", ("2C-1", 0.5)),
        ("4D:-0.3", ("4D", -0.3)),
        ("3B:", ("3B", None)),
        ("3B:many", ("3B", None)),
    ],
)
def test_parse_cnv_criterion(criterion, expected):
    assert parse_cnv_criterion(criterion) == expected


@pytest.mark.parametrize(
    "sub_category, requested, expected",
    [
        ("del", None, CNV_LOSS),
        ("dup", None, CNV_GAIN),
        ("tdup", None, CNV_GAIN),
        ("dup:tandem", None, CNV_GAIN),
        ("dup:inv", None, CNV_GAIN),
        ("cnv", None, CNV_LOSS),
        ("del", CNV_GAIN, CNV_GAIN),
        ("dup", "not_a_type", CNV_GAIN),
    ],
)
def test_get_cnv_acmg_type(sub_category, requested, expected):
    assert get_cnv_acmg_type({"sub_category": sub_category}, requested) == expected


@pytest.mark.parametrize(
    "classification_type, nr_genes, expected",
    [
        (CNV_LOSS, 0, "3A"),
        (CNV_LOSS, 24, "3A"),
        (CNV_LOSS, 25, "3B"),
        (CNV_LOSS, 35, "3C"),
        (CNV_GAIN, 34, "3A"),
        (CNV_GAIN, 35, "3B"),
        (CNV_GAIN, 49, "3B"),
        (CNV_GAIN, 50, "3C"),
    ],
)
def test_get_gene_number_criterion(classification_type, nr_genes, expected):
    assert get_gene_number_criterion(classification_type, nr_genes) == expected


def test_is_cnv_classification_type():
    assert is_cnv_classification_type(CNV_LOSS)
    assert is_cnv_classification_type(CNV_GAIN)
    # SNV evaluations have no classification type
    assert not is_cnv_classification_type(None)


def test_get_cnv_evaluation_summary():
    evaluation_obj = {
        "classification_type": CNV_LOSS,
        "criteria": [{"term": "2A", "points": 1.0}, {"term": "5B", "points": -0.30}],
    }
    summary = get_cnv_evaluation_summary(evaluation_obj)
    assert summary["points"] == 0.70
    assert summary["short"] == "CNV loss"


def test_known_cnv_classification_type():
    # GIVEN a user given value equal to a known type
    value = "".join(["cnv_", "loss"])
    # THEN the known constant is returned, not the user given string
    assert known_cnv_classification_type(value) is CNV_LOSS
    # THEN unknown values give None
    assert known_cnv_classification_type("<script>") is None
    assert known_cnv_classification_type(None) is None
