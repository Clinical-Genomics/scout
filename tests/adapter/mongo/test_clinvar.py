def test_clinvar_variant_submitter(adapter, institute_obj, case_obj, variant_obj, user_obj):
    """Test the function that returns the name of the user which added a specific variant to a submission."""

    # GIVEN an event created when a variant has been added to a ClinVar submission
    link = f"/{institute_obj['_id']}/{case_obj['display_name']}/{variant_obj['_id']}"
    adapter.create_event(
        institute=institute_obj,
        case=case_obj,
        user=user_obj,
        link=link,
        category="variant",
        verb="clinvar_add",
        variant=variant_obj,
        subject=variant_obj["display_name"],
    )
    assert adapter.event_collection.find_one({"verb": "clinvar_add"})

    # Then the clinvar_variant_submitter should return the name of the user which added the variant to the submission in the first place
    assert (
        adapter.clinvar_variant_submitter(
            institute_id=institute_obj["_id"],
            case_id=case_obj["_id"],
            variant_id=variant_obj["_id"],
        )
        == user_obj["name"]
    )


def test_case_ids_with_clinvar_variants(adapter, institute_obj, case_obj, user_obj):
    """Test the batched lookup of which cases have variants in a ClinVar submission, as shown on
    the caseS page."""

    other_case_id = "other_case"
    for subm_type, case_ids in [
        ("germline", [case_obj["_id"], other_case_id]),
        ("oncogenicity", ["onco_case"]),
    ]:
        # GIVEN an open submission with variants from some cases
        subm = adapter.get_open_clinvar_submission(
            institute_id=institute_obj["_id"], user_id=user_obj["_id"], type=subm_type
        )
        subm[f"{subm_type}Submission"] = [
            {"case_id": case_id, "variant_id": f"{case_id}_variant"} for case_id in case_ids
        ]
        adapter.clinvar_submission_collection.find_one_and_replace({"_id": subm["_id"]}, subm)
    # GIVEN a variant of another case in a deprecated ClinVar submission
    adapter.clinvar_collection.insert_one(
        {"_id": "legacy", "case_id": "legacy_case", "csv_type": "variant", "local_id": "v1"}
    )

    asked = [case_obj["_id"], "legacy_case", "onco_case", "case_without_submissions"]

    # WHEN asking which of some cases have germline ClinVar variants
    germline = adapter.case_ids_with_clinvar_variants(asked, type="germline")
    # THEN cases in both new and deprecated submissions are returned, but not cases that weren't asked
    assert germline == {case_obj["_id"], "legacy_case"}
    # THEN the answer agrees with the per-case lookup used on the case page
    for case_id in asked:
        assert bool(adapter.case_to_germline_clinvars(case_id)) == (case_id in germline)

    # WHEN asking about oncogenicity submissions
    onco = adapter.case_ids_with_clinvar_variants(asked, type="oncogenicity")
    # THEN only the case in the oncogenicity submission is returned
    assert onco == {"onco_case"}

    # WHEN asking about no cases
    # THEN no cases are returned
    assert adapter.case_ids_with_clinvar_variants([], type="germline") == set()
