"""Tests for variant handling"""

import logging

LOG = logging.getLogger(__name__)


def test_variant_update_field(real_variant_database):
    """Test the function that updates a value for a given key."""
    adapter = real_variant_database
    # GIVEN a variant in the database:
    variant_obj = adapter.variant_collection.find_one()
    # GIVEN a key not set in the variant
    A_KEY = "a_key"
    A_VALUE = "a_value"
    assert A_KEY not in variant_obj
    # WHEN setting the key using the "variant_update_field" function
    updated_variant_obj = adapter.variant_update_field(
        variant_id=variant_obj["_id"], field_name=A_KEY, field_value=A_VALUE
    )
    # THEN the returned variant document should contain the expected key/value
    assert updated_variant_obj[A_KEY] == A_VALUE


def test_variant(real_variant_database, variant_objs, case_obj):
    """Test querying a variant"""
    adapter = real_variant_database
    test_variant = list(variant_objs)[0]

    # try to collect the variant from database using its document_id:
    variant_a = adapter.variant(document_id=test_variant["_id"])
    assert variant_a

    # try to collect the variant from database using its document_id and case id:
    variant_b = adapter.variant(document_id=test_variant["variant_id"], case_id=case_obj["_id"])
    assert variant_b
    # it should be the same variant as before:
    assert variant_a == variant_b
    # try to collect the variant from database using its case id and simple_id:
    variant_c = adapter.variant(simple_id=test_variant["simple_id"], case_id=case_obj["_id"])
    assert variant_c
    # it should be the same as the other 2 variants:
    assert variant_c == variant_a


def test_variant_by_simple_id_and_variant_type(real_variant_database, case_obj):
    """A variant is found by simple id for the requested variant type only."""
    adapter = real_variant_database
    ## GIVEN a clinical variant in a case
    test_variant = adapter.variant_collection.find_one({"variant_type": "clinical"})

    ## WHEN searching by simple id for the clinical variant, the default
    found = adapter.variant(
        simple_id=test_variant["simple_id"], case_id=case_obj["_id"], with_gene_info=False
    )
    ## THEN the variant is returned as stored
    assert found == test_variant

    ## WHEN searching by simple id for a research variant that isn't loaded
    ## THEN nothing is returned
    assert (
        adapter.variant(
            simple_id=test_variant["simple_id"], case_id=case_obj["_id"], variant_type="research"
        )
        is None
    )


def test_variant_by_simple_id_not_parsable(real_variant_database, case_obj):
    """A simple id that can't be split into its parts is still searched as it is."""
    adapter = real_variant_database
    ## GIVEN a variant with a simple id without a position
    test_variant = adapter.variant_collection.find_one({"variant_type": "clinical"})
    adapter.variant_collection.update_one(
        {"_id": test_variant["_id"]}, {"$set": {"simple_id": "odd_id"}}
    )
    ## WHEN searching by that simple id
    found = adapter.variant(simple_id="odd_id", case_id=case_obj["_id"], with_gene_info=False)
    ## THEN the variant is found
    assert found["_id"] == test_variant["_id"]


def test_load_variants(real_populated_database, variant_objs, case_obj):
    """Test to load variants into a mongo database"""
    adapter = real_populated_database
    case_id = case_obj["_id"]
    # Make sure that there are no variants in the database
    # GIVEN a populated database without any variants
    res = adapter.variants(case_id=case_id, nr_of_variants=-1)
    assert sum(1 for _ in res) == 0

    # WHEN adding a number of variants
    index = 0
    for index, variant_obj in enumerate(variant_objs):
        adapter.load_variant(variant_obj)

    # THEN the same number of variants should have been loaded
    result = adapter.variants(case_id=case_id, nr_of_variants=-1)
    nr_variants = sum(1 for _ in result)
    LOG.info("Number of variants loaded:%s", nr_variants)
    assert nr_variants == index + 1


def test_load_sv_variants(real_populated_database, sv_variant_objs, case_obj):
    """Test to load variants into a mongo database"""
    adapter = real_populated_database
    case_id = case_obj["_id"]

    # GIVEN a populated database without any sv variants
    res = adapter.variants(case_id=case_id, nr_of_variants=-1)
    assert sum(1 for _ in res) == 0

    # WHEN adding a number of sv variants
    index = 0
    for index, variant_obj in enumerate(sv_variant_objs):
        adapter.load_variant(variant_obj)

    # THEN the same number of SV variants should have been loaded
    result = adapter.variants(case_id=case_id, nr_of_variants=-1, category="sv")
    assert sum(1 for _ in result) == index + 1


def test_load_all_variants(real_populated_database, case_obj):
    adapter = real_populated_database
    case_id = case_obj["_id"]

    ## GIVEN a populated database without any variants
    res = adapter.variants(case_id=case_id, nr_of_variants=-1)
    assert sum(1 for _ in res) == 0

    ## WHEN loading all variants into the database
    nr_loaded = adapter.load_variants(
        case_obj=case_obj,
        variant_type="clinical",
        category="snv",
        rank_threshold=None,
        chrom=None,
        start=None,
        end=None,
        gene_obj=None,
    )

    # THEN the same number of SV variants should have been loaded
    result = adapter.variants(case_id=case_id, nr_of_variants=-1, category="snv")

    assert nr_loaded == sum(1 for _ in result)


def test_load_whole_gene(real_populated_database, variant_objs, case_obj):
    adapter = real_populated_database
    case_id = case_obj["_id"]

    res = adapter.variants(case_id=case_id, nr_of_variants=-1)
    assert sum(1 for _ in res) == 0

    nr_loaded = adapter.load_variants(
        case_obj=case_obj,
        variant_type="clinical",
        category="snv",
        rank_threshold=None,
        chrom=None,
        start=None,
        end=None,
        gene_obj=None,
    )

    ## GIVEN a populated database with variants in a certain gene
    hgnc_id = 3233
    gene_obj = adapter.hgnc_gene(hgnc_id)
    assert gene_obj
    res = adapter.variant_collection.find({"hgnc_ids": hgnc_id})
    nr_variants_in_gene = sum(1 for _ in res)

    ## WHEN loading all variants for that gene
    nr_loaded = adapter.load_variants(
        case_obj=case_obj,
        variant_type="clinical",
        category="snv",
        rank_threshold=None,
        chrom=None,
        start=None,
        end=None,
        gene_obj=gene_obj,
    )

    res = adapter.variant_collection.find({"hgnc_ids": hgnc_id})
    new_nr_variants_in_gene = sum(1 for _ in res)

    ## Then assert that the other variants where loaded
    assert new_nr_variants_in_gene > nr_variants_in_gene


def test_load_coordinates(real_populated_database, variant_objs, case_obj):
    adapter = real_populated_database
    case_id = case_obj["_id"]

    res = adapter.variants(case_id=case_id, nr_of_variants=-1)
    assert sum(1 for _ in res) == 0

    nr_loaded = adapter.load_variants(
        case_obj=case_obj,
        variant_type="clinical",
        category="snv",
        rank_threshold=None,
        chrom=None,
        start=None,
        end=None,
        gene_obj=None,
    )

    ## GIVEN a populated database with variants in a certain gene
    hgnc_id = 3233
    gene_obj = adapter.hgnc_gene(hgnc_id)
    assert gene_obj
    res = adapter.variant_collection.find({"hgnc_ids": hgnc_id})
    nr_variants_in_gene = sum(1 for _ in res)

    ## WHEN loading all variants for that gene
    nr_loaded = adapter.load_variants(
        case_obj=case_obj,
        variant_type="clinical",
        category="snv",
        rank_threshold=None,
        chrom=gene_obj["chromosome"],
        start=gene_obj["start"],
        end=gene_obj["end"],
        gene_obj=None,
    )

    res = adapter.variant_collection.find({"hgnc_ids": hgnc_id})
    new_nr_variants_in_gene = sum(1 for _ in res)

    ## Then assert that the other variants where loaded
    assert new_nr_variants_in_gene > nr_variants_in_gene


def test_variant_without_gene_info(adapter, variant_obj, mocker):
    """Test fetching a variant without adding HGNC gene information"""

    # GIVEN a variant in the database
    adapter.variant_collection.insert_one(variant_obj)
    add_gene_info = mocker.spy(adapter, "add_gene_info")

    # WHEN fetching it without gene information
    result = adapter.variant(document_id=variant_obj["_id"], with_gene_info=False)

    # THEN the variant is returned as stored, without adding gene information
    assert result["_id"] == variant_obj["_id"]
    assert result.get("genes") == variant_obj.get("genes")
    add_gene_info.assert_not_called()

    # WHEN fetching it with gene information, the default
    adapter.variant(document_id=variant_obj["_id"])

    # THEN gene information is added
    add_gene_info.assert_called_once()


def test_variants_in_cases(adapter, variant_obj):
    """Test fetching variants by variant_id from several cases in one query"""

    # GIVEN the same variant in two cases, and a different variant in one of them
    adapter.variant_collection.insert_many(
        [
            dict(variant_obj, _id="var_a", case_id="case_a", variant_id="vid", manual_rank=3),
            dict(variant_obj, _id="var_b", case_id="case_b", variant_id="vid"),
            dict(variant_obj, _id="var_c", case_id="case_b", variant_id="other_vid"),
        ]
    )

    # WHEN fetching the variant from both cases with a projection
    variants = adapter.variants_in_cases(
        variant_ids=["vid"], case_ids=["case_a", "case_b"], projection={"manual_rank": 1}
    )

    # THEN both are returned keyed on case and variant_id, with only the projected fields
    assert set(variants) == {("case_a", "vid"), ("case_b", "vid")}
    assert variants[("case_a", "vid")] == {
        "_id": "var_a",
        "case_id": "case_a",
        "variant_id": "vid",
        "manual_rank": 3,
    }
    assert "manual_rank" not in variants[("case_b", "vid")]

    # THEN no cases give no variants
    assert adapter.variants_in_cases(variant_ids=["vid"], case_ids=[]) == {}


def test_variant_non_existing(adapter):
    """Test to get a variant when it does not exist"""
    # GIVEN a adapter and the id of a non existing variant
    document_id = "nonexisting"

    # WHEN fetching the non existing variant
    res = adapter.variant(document_id=document_id)

    # THEN that the variant return is None
    assert res is None


def test_case_variants_count(real_populated_database, case_obj, institute_obj, variant_objs):
    """Test the functions that counts the variants by category for a case"""

    # GIVEN a database
    adapter = real_populated_database
    case_id = case_obj["_id"]
    institute_id = institute_obj["_id"]

    # Containing clinical variants
    nr_clinical = adapter.load_variants(
        case_obj=case_obj, variant_type="clinical", category="snv", rank_threshold=None
    )
    assert nr_clinical > 0

    # And research variants
    nr_research = adapter.load_variants(
        case_obj=case_obj, variant_type="research", category="sv", rank_threshold=None
    )
    assert nr_research > 0

    # WHEN the function that counts the variants by category is called
    vars_by_type = adapter.case_variants_count(case_id, institute_id)

    # THEN it should return the expected result
    assert vars_by_type["clinical"]["snv"] == nr_clinical
    assert vars_by_type["research"]["sv"] == nr_research


def test_variants_update_field(real_variant_database):
    """Test setting a field on several variants in one write."""
    adapter = real_variant_database
    # GIVEN two variants in the database
    variant_ids = [variant["_id"] for variant in adapter.variant_collection.find().limit(2)]
    assert len(variant_ids) == 2

    # WHEN setting a field with a different value on each
    nr_updated = adapter.variants_update_field(
        {variant_ids[0]: "a_value", variant_ids[1]: "another_value"}, "a_key"
    )

    # THEN both variants are updated with their own value
    assert nr_updated == 2
    assert adapter.variant(document_id=variant_ids[0])["a_key"] == "a_value"
    assert adapter.variant(document_id=variant_ids[1])["a_key"] == "another_value"

    # AND nothing is written for no variants
    assert adapter.variants_update_field({}, "a_key") == 0
