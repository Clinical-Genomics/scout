# -*- coding: utf-8 -*-
"""Tests for the queries behind the institute causatives and verified variants pages."""

import datetime

import pytest

from scout.adapter.mongo.institute_variants import quality_query

INSTITUTE_ID = "cust000"


def _variant(variant_id: str, case_id: str = "case_1", **fields) -> dict:
    """Return a minimal variant document."""
    variant = {
        "_id": variant_id,
        "variant_id": f"simple_{variant_id}",
        "case_id": case_id,
        "institute": INSTITUTE_ID,
        "category": "snv",
        "variant_type": "clinical",
        "display_name": f"1_{variant_id}_A_C",
        "samples": [],
    }
    variant.update(fields)
    return variant


def _event(variant: dict, verb: str, created_at: datetime.datetime, user_name: str) -> dict:
    """Return a minimal variant event."""
    return {
        "institute": INSTITUTE_ID,
        "case": variant["case_id"],
        "category": "variant",
        "verb": verb,
        "variant_id": variant["variant_id"],
        "created_at": created_at,
        "user_name": user_name,
    }


def test_quality_query_no_thresholds():
    """Test that no quality clause is built without quality filters."""
    assert quality_query({"quality_selector": "fail"}) is None


@pytest.mark.parametrize("adapter_fixture", ["adapter", "real_adapter"])
def test_quality_query_pass_and_fail(request, adapter_fixture):
    """Test selecting variants passing all, or failing any, quality threshold."""
    adapter = request.getfixturevalue(adapter_fixture)

    # GIVEN variants with good quality, low QUAL, a low GQ carrier and no quality values
    adapter.variant_collection.insert_many(
        [
            _variant(
                "good",
                quality=100.0,
                filters=["PASS"],
                samples=[{"genotype_call": "0/1", "genotype_quality": 99, "read_depth": 30}],
            ),
            _variant(
                "low_qual",
                quality=5.0,
                filters=["PASS"],
                samples=[{"genotype_call": "0/1", "genotype_quality": 99, "read_depth": 30}],
            ),
            _variant(
                "low_gq",
                quality=100.0,
                filters=["PASS"],
                samples=[
                    {"genotype_call": "0/1", "genotype_quality": 10, "read_depth": 30},
                    {"genotype_call": "0/0", "genotype_quality": 99, "read_depth": 30},
                ],
            ),
            _variant(
                "low_gq_non_carrier",
                quality=100.0,
                filters=["PASS"],
                samples=[
                    {"genotype_call": "1/1", "genotype_quality": 99, "read_depth": 30},
                    {"genotype_call": "0/0", "genotype_quality": 3, "read_depth": 2},
                ],
            ),
            _variant(
                "filtered", quality=100.0, filters=["LowQual"], samples=[{"genotype_call": "0/1"}]
            ),
            _variant("missing", samples=[{"genotype_call": "0/1", "genotype_quality": -1}]),
        ]
    )
    thresholds = {"qual": 20, "gq": 20, "depth": 10, "filter_pass": True}

    # WHEN filtering for variants passing all thresholds
    passing = adapter.variant_collection.find(quality_query(thresholds))

    # THEN the variants with poor quality in a carrier sample are left out
    assert {var["_id"] for var in passing} == {"good", "low_gq_non_carrier", "missing"}

    # WHEN filtering for variants failing any threshold
    failing = adapter.variant_collection.find(
        quality_query(dict(thresholds, quality_selector="fail"))
    )

    # THEN only variants with a known value below a threshold are returned
    assert {var["_id"] for var in failing} == {"low_qual", "low_gq", "filtered"}


def test_institute_variants_query(adapter):
    """Test building a query from the institute variants page filters."""

    # GIVEN a gene and variants with different scores, genes and callers
    adapter.hgnc_collection.insert_one({"hgnc_id": 17284, "hgnc_symbol": "POT1", "build": "37"})
    adapter.variant_collection.insert_many(
        [
            _variant("hit", cadd_score=30.0, gatk="Pass", hgnc_ids=[17284]),
            _variant("low_cadd", cadd_score=5.0, gatk="Pass", hgnc_ids=[17284]),
            _variant("filtered_call", cadd_score=30.0, gatk="Filtered", hgnc_ids=[17284]),
            _variant("other_gene", cadd_score=30.0, gatk="Pass", hgnc_ids=[11592]),
            _variant("not_listed", cadd_score=30.0, gatk="Pass", hgnc_ids=[17284]),
        ]
    )

    # WHEN querying among some of them, by score, gene symbol and caller
    query = adapter.institute_variants_query(
        ["hit", "low_cadd", "filtered_call", "other_gene"],
        {"cadd_score": 20.0, "hgnc_symbols": ["POT1"], "callers": ["gatk"]},
    )

    # THEN only the variant matching all filters is returned
    assert [var["_id"] for var in adapter.variant_collection.find(query)] == ["hit"]


def test_institute_causative_records(adapter, case_obj):
    """Test collecting causatives with the date and user that last marked them."""

    # GIVEN a case with one causative and one partial causative
    causative = _variant("causative", case_id=case_obj["_id"])
    partial = _variant("partial", case_id=case_obj["_id"])
    unmarked = _variant("unmarked", case_id=case_obj["_id"])
    adapter.variant_collection.insert_many([causative, partial, unmarked])
    case_obj["owner"] = INSTITUTE_ID
    case_obj["causatives"] = ["causative"]
    case_obj["partial_causatives"] = {"partial": {}}
    adapter.case_collection.insert_one(case_obj)

    # GIVEN events marking them, the causative twice, and one for a since unmarked variant
    first = datetime.datetime(2025, 1, 1)
    latest = datetime.datetime(2026, 6, 1)
    adapter.event_collection.insert_many(
        [
            _event(causative, "mark_causative", first, "First User"),
            _event(causative, "mark_causative", latest, "Latest User"),
            _event(partial, "mark_partial_causative", first, "First User"),
            _event(unmarked, "mark_causative", first, "First User"),
        ]
    )

    # WHEN collecting the causative records for the institute
    records = adapter.institute_causative_records([INSTITUTE_ID])

    # THEN only the variants still marked in the case are returned
    assert set(records) == {"causative", "partial"}
    assert records["partial"]["partial"] is True
    assert records["causative"]["partial"] is False

    # THEN the latest marking event is attached
    assert records["causative"]["event"]["date"] == latest
    assert records["causative"]["event"]["user_name"] == "Latest User"

    # THEN nothing is returned for other institutes
    assert adapter.institute_causative_records(["other_institute"]) == {}


def test_institute_verified_records(adapter, case_obj):
    """Test collecting variants with a verification status."""

    # GIVEN a case with a verified variant, and the same variant in another case
    verified = _variant("verified", case_id=case_obj["_id"], validation="True positive")
    other_case = _variant("other_case_copy", case_id="other_case", validation="True positive")
    other_case["variant_id"] = verified["variant_id"]
    adapter.variant_collection.insert_many([verified, other_case])
    adapter.case_collection.insert_one(case_obj)

    # GIVEN a validation event for the variant in the first case only
    adapter.event_collection.insert_one(
        _event(verified, "validate", datetime.datetime(2026, 1, 1), "Verifying User")
    )

    # WHEN collecting the verified records for the institute
    records = adapter.institute_verified_records([INSTITUTE_ID])

    # THEN only the variant of the validated case is returned, with its event
    assert list(records) == ["verified"]
    assert records["verified"]["event"]["user_name"] == "Verifying User"


def test_institute_causatives_within_days_and_build(adapter, case_obj):
    """Test the causatives used by the CLI export, filtered on marking date and build."""

    # GIVEN a GRCh37 case with a causative marked long ago and one marked recently
    old = _variant("old", case_id=case_obj["_id"])
    recent = _variant("recent", case_id=case_obj["_id"])
    adapter.variant_collection.insert_many([old, recent])
    case_obj["genome_build"] = "37"
    case_obj["causatives"] = ["old", "recent"]
    adapter.case_collection.insert_one(case_obj)
    now = datetime.datetime.now()
    adapter.event_collection.insert_many(
        [
            _event(old, "mark_causative", now - datetime.timedelta(days=100), "User"),
            _event(recent, "mark_causative", now - datetime.timedelta(days=2), "User"),
        ]
    )
    institute_obj = {"_id": INSTITUTE_ID}

    # WHEN asking for causatives marked within the last week
    recent_causatives = adapter.institute_causatives(institute_obj, within_days=7)
    # THEN only the recently marked one is returned, with its case
    recent_causatives = list(recent_causatives)
    assert [var["_id"] for var in recent_causatives] == ["recent"]
    assert recent_causatives[0]["case_obj"]["_id"] == case_obj["_id"]

    # WHEN asking for causatives in GRCh38 cases
    # THEN none are returned
    assert list(adapter.institute_causatives(institute_obj, build="38")) == []

    # WHEN fetching causatives for the CLI export
    causatives = adapter.get_causatives(institute_id=INSTITUTE_ID, category=["snv"])
    # THEN both are returned, with the full case
    assert {var["_id"] for var in causatives} == {"old", "recent"}
    assert all(var["case_obj"]["_id"] == case_obj["_id"] for var in causatives)


def test_verified(adapter, case_obj):
    """Test listing true and false positives for an institute, as used by the CLI export."""

    # GIVEN variants verified as true positive, and one still under verification
    true_pos = _variant("true_pos", case_id=case_obj["_id"], validation="True positive")
    ongoing = _variant("ongoing", case_id=case_obj["_id"], validation="Under verification")
    adapter.variant_collection.insert_many([true_pos, ongoing])
    adapter.case_collection.insert_one(case_obj)
    for variant in [true_pos, ongoing]:
        adapter.event_collection.insert_one(
            _event(variant, "validate", datetime.datetime(2026, 1, 1), "User")
        )

    # WHEN listing verified variants
    verified = adapter.verified(institute_id=INSTITUTE_ID)

    # THEN only the variant with a final verification status is returned, with its case
    assert [var["_id"] for var in verified] == ["true_pos"]
    assert verified[0]["case_obj"]["display_name"] == case_obj["display_name"]


def test_institutes_panel_display_names(adapter):
    """Test getting the display names of the latest visible panel versions of institutes."""

    # GIVEN two versions of a panel, a hidden panel and a panel of another institute
    adapter.panel_collection.insert_many(
        [
            {
                "panel_name": "123",
                "display_name": "Old name",
                "version": 1.0,
                "institute": INSTITUTE_ID,
            },
            {
                "panel_name": "123",
                "display_name": "Ciliopathy",
                "version": 2.0,
                "institute": INSTITUTE_ID,
            },
            {
                "panel_name": "hid",
                "display_name": "Hidden",
                "version": 1.0,
                "institute": INSTITUTE_ID,
                "hidden": True,
            },
            {
                "panel_name": "other",
                "display_name": "Other",
                "version": 1.0,
                "institute": "cust999",
            },
        ]
    )

    # WHEN asking for the panel display names of the institute
    # THEN only the visible panel is returned, with the name of its latest version
    assert adapter.institutes_panel_display_names([INSTITUTE_ID]) == {"123": "Ciliopathy"}


def test_institute_variants_query_spliceai(adapter):
    """Test the SpliceAI filter, shared with the variants pages, on the institute variants pages."""

    # GIVEN variants with different SpliceAI scores
    adapter.variant_collection.insert_many(
        [
            _variant("splicing", genes=[{"hgnc_id": 17284, "spliceai_score": 0.8}]),
            _variant("weak", genes=[{"hgnc_id": 17284, "spliceai_score": 0.1}]),
            _variant("zero", genes=[{"hgnc_id": 17284, "spliceai_score": 0.0}]),
            _variant("no_score", genes=[{"hgnc_id": 17284}]),
        ]
    )
    variant_ids = ["splicing", "weak", "zero", "no_score"]

    # WHEN filtering on a SpliceAI score above 0.5
    query = adapter.institute_variants_query(variant_ids, {"spliceai_score": 0.5})
    # THEN only the variant above the threshold is returned
    assert [var["_id"] for var in adapter.variant_collection.find(query)] == ["splicing"]

    # WHEN filtering on a SpliceAI score above 0
    query = adapter.institute_variants_query(variant_ids, {"spliceai_score": 0})
    # THEN the threshold is applied, leaving out variants scored 0 or not scored
    assert {var["_id"] for var in adapter.variant_collection.find(query)} == {"splicing", "weak"}
