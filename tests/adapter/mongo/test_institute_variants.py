"""Tests for the queries behind the institute causatives and verified variants pages."""

import datetime

import pytest

from scout.adapter.mongo.institute_variants import quality_query


def _set_event_dates(adapter, variant: dict, date: datetime.datetime):
    """Backdate the events of a variant. Events are always created with the current time."""
    adapter.event_collection.update_many(
        {"variant_id": variant["variant_id"]}, {"$set": {"created_at": date}}
    )


def test_quality_query_no_thresholds():
    """Test that no quality clause is built without quality filters."""
    assert quality_query({"quality_selector": "fail"}) is None


@pytest.mark.parametrize("adapter_fixture", ["adapter", "real_adapter"])
def test_quality_query_pass_and_fail(request, adapter_fixture, variant_obj):
    """Test selecting variants passing all, or failing any, quality threshold."""
    adapter = request.getfixturevalue(adapter_fixture)

    # GIVEN variants with good quality, low QUAL, a low GQ carrier and no quality values
    no_quality = {
        key: value for key, value in variant_obj.items() if key not in ["quality", "filters"]
    }
    adapter.variant_collection.insert_many(
        [
            dict(
                variant_obj,
                _id="good",
                quality=100.0,
                filters=["PASS"],
                samples=[{"genotype_call": "0/1", "genotype_quality": 99, "read_depth": 30}],
            ),
            dict(
                variant_obj,
                _id="low_qual",
                quality=5.0,
                filters=["PASS"],
                samples=[{"genotype_call": "0/1", "genotype_quality": 99, "read_depth": 30}],
            ),
            dict(
                variant_obj,
                _id="low_gq",
                quality=100.0,
                filters=["PASS"],
                samples=[
                    {"genotype_call": "0/1", "genotype_quality": 10, "read_depth": 30},
                    {"genotype_call": "0/0", "genotype_quality": 99, "read_depth": 30},
                ],
            ),
            dict(
                variant_obj,
                _id="low_gq_non_carrier",
                quality=100.0,
                filters=["PASS"],
                samples=[
                    {"genotype_call": "1/1", "genotype_quality": 99, "read_depth": 30},
                    {"genotype_call": "0/0", "genotype_quality": 3, "read_depth": 2},
                ],
            ),
            dict(
                variant_obj,
                _id="filtered",
                quality=100.0,
                filters=["LowQual"],
                samples=[{"genotype_call": "0/1"}],
            ),
            dict(
                no_quality,
                _id="missing",
                samples=[{"genotype_call": "0/1", "genotype_quality": -1}],
            ),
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


def test_institute_variants_query(adapter, variant_obj):
    """Test building a query from the institute variants page filters."""

    # GIVEN a gene and variants with different scores, genes and callers
    adapter.hgnc_collection.insert_one({"hgnc_id": 17284, "hgnc_symbol": "POT1", "build": "37"})
    adapter.variant_collection.insert_many(
        [
            dict(variant_obj, _id="hit", cadd_score=30.0, gatk="Pass", hgnc_ids=[17284]),
            dict(variant_obj, _id="low_cadd", cadd_score=5.0, gatk="Pass", hgnc_ids=[17284]),
            dict(
                variant_obj, _id="filtered_call", cadd_score=30.0, gatk="Filtered", hgnc_ids=[17284]
            ),
            dict(variant_obj, _id="other_gene", cadd_score=30.0, gatk="Pass", hgnc_ids=[11592]),
            dict(variant_obj, _id="not_listed", cadd_score=30.0, gatk="Pass", hgnc_ids=[17284]),
        ]
    )

    # WHEN querying among some of them, by score, gene symbol and caller
    query = adapter.institute_variants_query(
        ["hit", "low_cadd", "filtered_call", "other_gene"],
        {"cadd_score": 20.0, "hgnc_symbols": ["POT1"], "callers": ["gatk"]},
    )

    # THEN only the variant matching all filters is returned
    assert [var["_id"] for var in adapter.variant_collection.find(query)] == ["hit"]


def test_institute_variants_query_spliceai(adapter, variant_obj):
    """Test the SpliceAI filter, shared with the variants pages, on the institute variants pages."""

    # GIVEN variants with different SpliceAI scores
    adapter.variant_collection.insert_many(
        [
            dict(variant_obj, _id="splicing", genes=[{"hgnc_id": 17284, "spliceai_score": 0.8}]),
            dict(variant_obj, _id="weak", genes=[{"hgnc_id": 17284, "spliceai_score": 0.1}]),
            dict(variant_obj, _id="zero", genes=[{"hgnc_id": 17284, "spliceai_score": 0.0}]),
            dict(variant_obj, _id="no_score", genes=[{"hgnc_id": 17284}]),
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


def test_institute_causative_records(adapter, institute_obj, case_obj, user_obj, variant_obj):
    """Test collecting causatives with the date and user that last marked them."""

    # GIVEN a case and three of its variants
    adapter.case_collection.insert_one(case_obj)
    causative, partial, unmarked = [
        dict(variant_obj, _id=name, variant_id=name)
        for name in ["causative", "partial", "unmarked"]
    ]
    adapter.variant_collection.insert_many([causative, partial, unmarked])
    marking = {"institute": institute_obj, "case": case_obj, "user": user_obj, "link": "link"}

    # GIVEN one variant marked causative twice, by different users
    first = datetime.datetime(2025, 1, 1)
    adapter.mark_causative(variant=causative, **marking)
    _set_event_dates(adapter, causative, first)
    latest_user = dict(user_obj, _id="latest@doe.com", name="Latest User")
    adapter.mark_causative(variant=causative, **dict(marking, user=latest_user))

    # GIVEN one variant marked partial causative, and one marked causative and then unmarked
    adapter.mark_partial_causative(variant=partial, disease_terms=[], hpo_terms=[], **marking)
    adapter.mark_causative(variant=unmarked, **marking)
    adapter.unmark_causative(variant=unmarked, **marking)

    # WHEN collecting the causative records for the institute
    records = adapter.institute_causative_records([institute_obj["_id"]])

    # THEN only the variants still marked in the case are returned
    assert set(records) == {"causative", "partial"}
    assert records["partial"]["partial"] is True
    assert records["causative"]["partial"] is False

    # THEN the latest marking event is attached
    assert records["causative"]["event"]["date"] > first
    assert records["causative"]["event"]["user_name"] == "Latest User"

    # THEN nothing is returned for other institutes
    assert adapter.institute_causative_records(["other_institute"]) == {}


def test_institute_verified_records(adapter, institute_obj, case_obj, user_obj, variant_obj):
    """Test collecting variants with a verification status."""

    # GIVEN a variant in a case, and the same variant verified in another case
    adapter.case_collection.insert_one(case_obj)
    verified = dict(variant_obj, _id="verified")
    other_case = dict(
        variant_obj, _id="other_case_copy", case_id="other_case", validation="True positive"
    )
    adapter.variant_collection.insert_many([verified, other_case])

    # GIVEN the variant is verified in the first case
    adapter.validate(
        institute=institute_obj,
        case=case_obj,
        user=user_obj,
        link="link",
        variant=verified,
        validate_type="True positive",
    )

    # WHEN collecting the verified records for the institute
    records = adapter.institute_verified_records([institute_obj["_id"]])

    # THEN only the variant of the validated case is returned, with its event
    assert list(records) == ["verified"]
    assert records["verified"]["event"]["user_name"] == user_obj["name"]


def test_institute_causatives_within_days_and_build(
    adapter, institute_obj, case_obj, user_obj, variant_obj
):
    """Test the causatives used by the CLI export, filtered on marking date and build."""

    # GIVEN a GRCh37 case with a causative marked long ago and one marked now
    adapter.case_collection.insert_one(case_obj)
    old, recent = [dict(variant_obj, _id=name, variant_id=name) for name in ["old", "recent"]]
    adapter.variant_collection.insert_many([old, recent])
    for variant in [old, recent]:
        adapter.mark_causative(
            institute=institute_obj, case=case_obj, user=user_obj, link="link", variant=variant
        )
    _set_event_dates(adapter, old, datetime.datetime.now() - datetime.timedelta(days=100))

    # WHEN asking for causatives marked within the last week
    recent_causatives = list(adapter.institute_causatives(institute_obj, within_days=7))
    # THEN only the recently marked one is returned, with its case
    assert [var["_id"] for var in recent_causatives] == ["recent"]
    assert recent_causatives[0]["case_obj"]["_id"] == case_obj["_id"]

    # WHEN asking for causatives in GRCh38 cases
    # THEN none are returned
    assert list(adapter.institute_causatives(institute_obj, build="38")) == []

    # WHEN fetching causatives for the CLI export
    causatives = adapter.get_causatives(institute_id=institute_obj["_id"], category=["snv"])
    # THEN both are returned, with the full case
    assert {var["_id"] for var in causatives} == {"old", "recent"}
    assert all(var["case_obj"]["_id"] == case_obj["_id"] for var in causatives)


def test_verified(adapter, institute_obj, case_obj, user_obj, variant_obj):
    """Test listing true and false positives for an institute, as used by the CLI export."""

    # GIVEN variants verified as true positive, and one still under verification
    adapter.case_collection.insert_one(case_obj)
    true_pos, ongoing = [
        dict(variant_obj, _id=name, variant_id=name) for name in ["true_pos", "ongoing"]
    ]
    adapter.variant_collection.insert_many([true_pos, ongoing])
    for variant, status in [(true_pos, "True positive"), (ongoing, "Under verification")]:
        adapter.validate(
            institute=institute_obj,
            case=case_obj,
            user=user_obj,
            link="link",
            variant=variant,
            validate_type=status,
        )

    # WHEN listing verified variants
    verified = adapter.verified(institute_id=institute_obj["_id"])

    # THEN only the variant with a final verification status is returned, with its case
    assert [var["_id"] for var in verified] == ["true_pos"]
    assert verified[0]["case_obj"]["display_name"] == case_obj["display_name"]


def test_institutes_panel_display_names(adapter, institute_obj):
    """Test getting the display names of the latest visible panel versions of institutes."""
    institute_id = institute_obj["_id"]

    # GIVEN two versions of a panel, a hidden panel and a panel of another institute
    adapter.panel_collection.insert_many(
        [
            {
                "panel_name": "123",
                "display_name": "Old name",
                "version": 1.0,
                "institute": institute_id,
            },
            {
                "panel_name": "123",
                "display_name": "Ciliopathy",
                "version": 2.0,
                "institute": institute_id,
            },
            {
                "panel_name": "hid",
                "display_name": "Hidden",
                "version": 1.0,
                "institute": institute_id,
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
    assert adapter.institutes_panel_display_names([institute_id]) == {"123": "Ciliopathy"}
