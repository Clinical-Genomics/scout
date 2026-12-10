import datetime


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


def test_variants_clinvar_status(adapter):
    """Test finding the ClinVar submissions variants were added to."""

    # GIVEN a germline and an oncogenicity submission with a variant each
    adapter.clinvar_submission_collection.insert_many(
        [
            {
                "type": "germline",
                "status": "submitted",
                "created_at": datetime.datetime(2026, 1, 1),
                "germlineSubmission": [{"variant_id": "germline_var", "case_id": "case_1"}],
            },
            {
                "type": "oncogenicity",
                "status": "open",
                "created_at": datetime.datetime(2026, 2, 1),
                "oncogenicitySubmission": [{"variant_id": "onc_var", "case_id": "case_1"}],
            },
        ]
    )

    # WHEN asking for the ClinVar status of these and another variant
    statuses = adapter.variants_clinvar_status(["germline_var", "onc_var", "not_submitted"])

    # THEN the submitted variants are returned with their submission type and status
    assert statuses["germline_var"]["type"] == "germline"
    assert statuses["germline_var"]["status"] == "submitted"
    assert statuses["onc_var"]["type"] == "oncogenicity"
    assert statuses["onc_var"]["status"] == "open"
    assert "not_submitted" not in statuses
