from flask import request
from flask_login import login_user

from scout.server.blueprints.institutes import controllers
from scout.server.blueprints.login.models import LoginUser
from scout.server.extensions import store


def _displayed_cases(data: dict) -> dict:
    """Return the cases on the caseS page by _id."""
    return {case["_id"]: case for _, cases in data["cases"] for case in cases}


def test_cases_assignees_and_clinvar(app, institute_obj, case_obj, user_obj):
    """Test that the caseS page shows the assignees and the ClinVar badge of a case, which are
    looked up for all displayed cases at once."""

    # GIVEN a case assigned to a user, with a variant in a ClinVar submission
    store.assign(institute=institute_obj, case=case_obj, user=user_obj, link="a_link")
    subm = store.get_open_clinvar_submission(
        institute_id=institute_obj["_id"], user_id=user_obj["_id"], type="germline"
    )
    subm["germlineSubmission"] = [{"case_id": case_obj["_id"], "variant_id": "a_variant"}]
    store.clinvar_submission_collection.find_one_and_replace({"_id": subm["_id"]}, subm)
    # GIVEN another case without assignees or ClinVar variants
    other_case = {**store.case(case_obj["_id"]), "_id": "other_case", "display_name": "other"}
    other_case["assignees"] = []
    store.case_collection.insert_one(other_case)

    with app.test_request_context():
        login_user(LoginUser(user_obj))
        # WHEN showing the caseS page
        cases = _displayed_cases(controllers.cases(store, request, institute_obj["_id"]))

    # THEN the assigned case lists its assignee and has the ClinVar badge
    assert [user["name"] for user in cases[case_obj["_id"]]["assignees"]] == [user_obj["name"]]
    assert cases[case_obj["_id"]]["has_clinvar_variants"] is True
    # THEN the other case has neither
    assert cases["other_case"]["assignees"] == []
    assert cases["other_case"]["has_clinvar_variants"] is False


def test_cases_search_highlights_cases_in_every_show_all_status(
    app, institute_obj, case_obj, user_obj
):
    """Cases in the "show all" statuses are dimmed, unless a specific search finds them. With more
    than one such status, found cases should be highlighted in each of them."""

    # GIVEN an institute that shows all prioritized and all active cases
    store.institute_collection.update_one(
        {"_id": institute_obj["_id"]},
        {"$set": {"show_all_cases_status": ["prioritized", "active"]}},
    )
    # GIVEN a prioritized case and an active case
    store.case_collection.update_one({"_id": case_obj["_id"]}, {"$set": {"status": "prioritized"}})
    active_case = {
        **store.case(case_obj["_id"]),
        "_id": "active_case",
        "display_name": "active_case",
        "status": "active",
    }
    store.case_collection.insert_one(active_case)

    # WHEN searching for the prioritized case by name
    with app.test_request_context(method="POST", data={"case": case_obj["display_name"]}):
        login_user(LoginUser(user_obj))
        cases = _displayed_cases(controllers.cases(store, request, institute_obj["_id"]))

    # THEN the prioritized case is highlighted
    assert cases[case_obj["_id"]]["dimmed_in_search"] is False
    # THEN the active case, which the search didn't find, is still shown but dimmed
    assert cases["active_case"]["dimmed_in_search"] is True
