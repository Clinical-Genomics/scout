"""
test_index_handling.py

Tests how the index part of the adapter behaves
"""


def test_indexes_empty(adapter):
    ## GIVEN a adapter just initialized
    i = 0
    ## WHEN looping over the indexes
    for i, index_name in enumerate(adapter.indexes()):
        assert index_name
    ## THEN assert there where no indexes
    assert i == 0


def test_load_indexes(real_adapter):
    adapter = real_adapter
    ## GIVEN a adapter just initialized
    i = 0
    ## WHEN creating the indexes
    adapter.load_indexes()

    for i, index_name in enumerate(adapter.indexes()):
        assert index_name
    ## THEN assert there where indexes created
    assert i > 0


def test_load_indexes_twice(real_adapter):
    adapter = real_adapter
    ## GIVEN a adapter just initialized
    i = 0
    ## WHEN creating the indexes twice
    adapter.load_indexes()
    adapter.load_indexes()

    for i, index_name in enumerate(adapter.indexes()):
        assert index_name
    ## THEN assert there where indexes created
    assert i > 0


def test_evaluation_lookups_use_index(real_adapter):
    """Previous ACMG and ClinGen-CGC-VIGG evaluations are looked up by variant on the variants
    list pages, once per row; the lookups should use an index rather than a collection scan."""
    adapter = real_adapter
    ## GIVEN a database with indexes
    adapter.load_indexes()

    for collection in [adapter.acmg_collection, adapter.ccv_collection]:
        for field in ["variant_id", "variant_specific"]:
            ## WHEN planning a lookup of the evaluations of a variant, newest first
            plan = (
                collection.find({field: "a_variant"})
                .sort([("created_at", -1)])
                .explain()["queryPlanner"]["winningPlan"]
            )
            ## THEN the lookup uses an index and needs no in-memory sort
            assert "IXSCAN" in str(plan)
            assert "SORT" not in str(plan).replace("SORT_KEY", "")


def test_case_clinvar_lookups_use_index(real_adapter):
    """The caseS page looks up the ClinVar submission variants of each case it shows; the lookups
    should use an index rather than a collection scan."""
    adapter = real_adapter
    ## GIVEN a database with indexes
    adapter.load_indexes()

    lookups = [
        (adapter.clinvar_collection, {"case_id": "a_case", "csv_type": "variant"}),
        (
            adapter.clinvar_submission_collection,
            {"type": "germline", "germlineSubmission.case_id": "a_case"},
        ),
        (
            adapter.clinvar_submission_collection,
            {"type": "oncogenicity", "oncogenicitySubmission.case_id": "a_case"},
        ),
    ]
    for collection, query in lookups:
        ## WHEN planning the lookup of the ClinVar variants of a case
        plan = collection.find(query).explain()["queryPlanner"]["winningPlan"]
        ## THEN the lookup uses an index
        assert "IXSCAN" in str(plan)
        assert "COLLSCAN" not in str(plan)
