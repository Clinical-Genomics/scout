from cyvcf2 import VCF


def test_update_variant_rank_no_variants(real_populated_database):
    adapter = real_populated_database
    ## GIVEN a database without any variants
    assert sum(1 for _ in adapter.variant_collection.find()) == 0
    case_obj = {"_id": "test"}
    ## WHEN Trying to update variant rank for nen existing variants
    adapter.update_variant_rank(case_obj, variant_type="clinical", category="snv")
    ## THEN assert that the operation was succesfull
    assert True


def test_update_variant_rank(real_variant_database, case_obj):
    """Variants are ranked from the highest rank score, and keep the rest of their document."""
    adapter = real_variant_database
    query = {"case_id": case_obj["_id"], "category": "snv", "variant_type": "clinical"}
    ## GIVEN a case with variants without a variant rank
    adapter.variant_collection.update_many(query, {"$unset": {"variant_rank": 1}})
    before = {var["_id"]: var for var in adapter.variant_collection.find(query)}
    assert len(before) > 1

    ## WHEN updating the variant rank
    adapter.update_variant_rank(case_obj, variant_type="clinical", category="snv")

    ## THEN the ranks run from 1 without gaps, in descending rank score order
    ranked = list(adapter.variant_collection.find(query).sort("variant_rank", 1))
    assert [var["variant_rank"] for var in ranked] == list(range(1, len(before) + 1))
    scores = [var["rank_score"] for var in ranked]
    assert scores == sorted(scores, reverse=True)
    ## THEN nothing else on the variants has changed
    for var in ranked:
        var.pop("variant_rank")
        assert var == before[var["_id"]]


def test_load_variants_high_treshold(real_populated_database, case_obj):
    ## GIVEN a populated database and a case
    adapter = real_populated_database
    ## WHEN Trying to load variants where no one are above the rank score treshold
    variants = VCF(case_obj["vcf_files"]["vcf_sv"])
    nr_variants = sum(1 for _ in variants)
    variants = VCF(case_obj["vcf_files"]["vcf_sv"])
    rankscore_treshold = 1000000
    individual_positions = {"ADM1059A2": 0, "ADM1059A1": 1, "ADM1059A3": 2}
    ## THEN assert that no variants are inserted
    nr_inserted = adapter._load_variants(
        variants=variants,
        nr_variants=nr_variants,
        variant_type="clinical",
        case_obj=case_obj,
        individual_positions=individual_positions,
        rank_threshold=rankscore_treshold,
        institute_id="cut000",
    )
    assert nr_inserted == 0
