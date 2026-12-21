import datetime
import logging

import pymongo
import pytest

from scout.constants import CASE_TAGS

logger = logging.getLogger(__name__)


def test_create_event(adapter, institute_obj, case_obj, user_obj):
    ## GIVEN a database without any events

    assert sum(1 for _ in adapter.event_collection.find()) == 0

    ## WHEN inserting a event
    verb = "status"
    adapter.create_event(
        institute=institute_obj,
        case=case_obj,
        user=user_obj,
        link="a link",
        category="case",
        verb=verb,
        subject="a subject",
        level="specific",
    )

    # THEN assert that the event was added to the database

    assert sum(1 for _ in adapter.event_collection.find()) == 1
    res = adapter.event_collection.find_one()

    assert res["verb"] == verb


def test_assign(adapter, institute_obj, case_obj, user_obj):
    logger.info("Testing assign a user to a case")
    # GIVEN a populated database without events
    adapter.case_collection.insert_one(case_obj)
    adapter.institute_collection.insert_one(institute_obj)
    adapter.user_collection.insert_one(user_obj)

    assert sum(1 for _ in adapter.event_collection.find()) == 0

    ## WHEN assigning a user to a case
    link = "assignlink"
    updated_case = adapter.assign(institute=institute_obj, case=case_obj, user=user_obj, link=link)
    # THEN the case should have the user assigned
    assert updated_case["assignees"] == [user_obj["_id"]]
    # THEN an event should have been created
    assert sum(1 for _ in adapter.event_collection.find()) == 1

    event_obj = adapter.event_collection.find_one()
    assert event_obj["link"] == link


def test_unassign(adapter, institute_obj, case_obj, user_obj):
    case_obj["status"] = "active"

    # GIVEN an adapter to a database with one case
    adapter.case_collection.insert_one(case_obj)
    adapter.institute_collection.insert_one(institute_obj)
    adapter.user_collection.insert_one(user_obj)

    # assign case to test user
    link = "assignlink"
    updated_case = adapter.assign(institute=institute_obj, case=case_obj, user=user_obj, link=link)

    # Make sure that case is active
    assert updated_case["status"] == "active"
    assert updated_case["assignees"] == [user_obj["_id"]]

    assert sum(1 for _ in adapter.event_collection.find()) == 1

    # WHEN unassigning the only user assigned to case
    # and wishes to inactivate it
    updated_case = adapter.unassign(
        institute=institute_obj,
        case=updated_case,
        user=user_obj,
        link="unassignlink",
        inactivate=True,
    )
    # case should become inactive
    assert updated_case["status"] == "inactive"

    # THEN two events should have been created
    assert sum(1 for _ in adapter.event_collection.find()) == 2

    # THEN the case should not be assigned
    assert updated_case.get("assignees") == []

    # THEN a unassign event should be created
    event = adapter.event_collection.find_one({"verb": "unassign"})
    assert event["link"] == "unassignlink"


def test_update_synopsis(adapter, institute_obj, case_obj, user_obj):
    ## GIVEN a populated database without events
    adapter.case_collection.insert_one(case_obj)
    adapter.institute_collection.insert_one(institute_obj)
    adapter.user_collection.insert_one(user_obj)
    assert sum(1 for _ in adapter.event_collection.find()) == 0

    # WHEN updating synopsis for a case
    link = "synopsislink"
    synopsis = "The updated synopsis"
    updated_case = adapter.update_synopsis(
        institute=institute_obj,
        case=case_obj,
        user=user_obj,
        link=link,
        content=synopsis,
    )
    # THEN the case should have the synopsis added
    assert updated_case["synopsis"] == synopsis

    # THEN an event for synopsis should have been added
    event = adapter.event_collection.find_one({"link": link})
    assert event["content"] == synopsis


def test_archive_case(adapter, institute_obj, case_obj, user_obj):
    logger.info("Set a case to archive status")
    ## GIVEN a populated database without events
    adapter.case_collection.insert_one(case_obj)
    adapter.institute_collection.insert_one(institute_obj)
    adapter.user_collection.insert_one(user_obj)

    assert sum(1 for _ in adapter.event_collection.find()) == 0

    ## WHEN setting a case in archive status
    link = "archivelink"
    updated_case = adapter.archive_case(
        institute=institute_obj, case=case_obj, user=user_obj, link=link
    )
    ## THEN the case status should be archived
    assert updated_case["status"] == "archived"

    ## THEN a event for archiving should be added
    event = adapter.event_collection.find_one({"link": link})
    assert event["link"] == link


def test_open_research(adapter, institute_obj, case_obj, user_obj):
    ## GIVEN a populated database without events
    adapter.case_collection.insert_one(case_obj)
    adapter.institute_collection.insert_one(institute_obj)
    adapter.user_collection.insert_one(user_obj)
    assert sum(1 for _ in adapter.event_collection.find()) == 0

    case = adapter.case_collection.find_one({"_id": case_obj["_id"]})
    assert case.get("research_requested", False) is False

    ## WHEN setting opening research for a case
    link = "openresearchlink"
    updated_case = adapter.open_research(
        institute=institute_obj, case=case_obj, user=user_obj, link=link
    )
    ## THEN research_requested should be True
    assert updated_case["research_requested"] is True

    ## THEN an event for opening research should be created
    event = adapter.event_collection.find_one({"link": link})
    assert event["link"] == "openresearchlink"


def test_add_hpo(adapter, institute_obj, case_obj, user_obj):
    ## GIVEN a populated database without a gene and a hpo term
    adapter.case_collection.insert_one(case_obj)
    adapter.institute_collection.insert_one(institute_obj)
    adapter.user_collection.insert_one(user_obj)

    gene_obj = dict(
        hgnc_id=1,
        hgnc_symbol="test",
        ensembl_id="anothertest",
        chromosome="1",
        start=10,
        end=20,
        build="37",
    )
    adapter.load_hgnc_gene(gene_obj)

    hpo_obj = dict(_id="HP:0000878", hpo_id="HP:0000878", description="A term", genes=[1])

    adapter.load_hpo_term(hpo_obj)

    hpo_term = hpo_obj["hpo_id"]

    ## WHEN adding a hpo term for a case
    link = "addhpolink"

    updated_case = adapter.add_phenotype(
        institute=institute_obj,
        case=case_obj,
        user=user_obj,
        link=link,
        hpo_term=hpo_term,
    )
    ## THEN the case should have a hpo term
    for term in updated_case["phenotype_terms"]:
        assert term["phenotype_id"] == hpo_term

    ## THEN a event should have been created
    event = adapter.event_collection.find_one({"link": link})
    assert event["link"] == link


def test_add_phenotype_group(adapter, institute_obj, case_obj, user_obj):
    ## GIVEN a populated database without a gene and a hpo term
    adapter.case_collection.insert_one(case_obj)
    adapter.institute_collection.insert_one(institute_obj)
    adapter.user_collection.insert_one(user_obj)

    gene_obj = dict(
        hgnc_id=1,
        hgnc_symbol="test",
        ensembl_id="anothertest",
        chromosome="1",
        start=10,
        end=20,
        build="37",
    )
    adapter.load_hgnc_gene(gene_obj)

    hpo_obj = dict(_id="HP:0000878", hpo_id="HP:0000878", description="A term", genes=[1])

    adapter.load_hpo_term(hpo_obj)

    hpo_term = hpo_obj["hpo_id"]

    # GIVEN a populated database with no events
    assert sum(1 for _ in adapter.hpo_term_collection.find()) > 0
    assert adapter.hpo_term_collection.find({"_id": hpo_term})
    assert sum(1 for _ in adapter.event_collection.find()) == 0

    ## WHEN adding a phenotype group
    updated_case = adapter.add_phenotype(
        institute=institute_obj,
        case=case_obj,
        user=user_obj,
        link="hpolink",
        hpo_term=hpo_term,
        is_group=True,
    )
    # THEN the case should have phenotypes
    assert len(updated_case["phenotype_terms"]) > 0
    assert len(updated_case["phenotype_groups"]) > 0

    # THEN there should be phenotype events
    assert sum(1 for _ in adapter.event_collection.find()) > 0


def test_add_wrong_hpo(adapter, institute_obj, case_obj, user_obj):
    ## GIVEN a populated database
    adapter.case_collection.insert_one(case_obj)
    adapter.institute_collection.insert_one(institute_obj)
    adapter.user_collection.insert_one(user_obj)
    # WHEN adding a non exoisting hpo term for a case
    hpo_term = "k"
    with pytest.raises(ValueError):
        # THEN a value error should be raised
        adapter.add_phenotype(
            institute=institute_obj,
            case=case_obj,
            user=user_obj,
            link="addhpolink",
            hpo_term=hpo_term,
        )


def test_add_no_term(adapter, institute_obj, case_obj, user_obj):
    logger.info("Add a HPO term for a case")
    ## GIVEN a populated database
    adapter.case_collection.insert_one(case_obj)
    adapter.institute_collection.insert_one(institute_obj)
    adapter.user_collection.insert_one(user_obj)
    ## WHEN adding hpo term without a term
    with pytest.raises(ValueError):
        ## THEN a value error should be raised
        adapter.add_phenotype(
            institute=institute_obj, case=case_obj, user=user_obj, link="addhpolink"
        )


def test_add_non_existing_mim(adapter, institute_obj, case_obj, user_obj):
    ## GIVEN a populated database
    adapter.case_collection.insert_one(case_obj)
    adapter.institute_collection.insert_one(institute_obj)
    adapter.user_collection.insert_one(user_obj)
    # Non existing mim phenotype
    mim_term = "MIM:0000002"

    # WHEN adding a non-existing OMIM term to a case
    # Then the function should raise ValueError
    with pytest.raises(ValueError):
        updated_case = adapter.add_phenotype(
            institute=institute_obj,
            case=case_obj,
            user=user_obj,
            link="mimlink",
            omim_term=mim_term,
        )


def test_add_mim(adapter, institute_obj, case_obj, user_obj):
    ## GIVEN a populated adapter with a disease term
    adapter.case_collection.insert_one(case_obj)
    adapter.institute_collection.insert_one(institute_obj)
    adapter.user_collection.insert_one(user_obj)

    gene_obj = dict(
        hgnc_id=1,
        hgnc_symbol="test",
        ensembl_id="anothertest",
        chromosome="1",
        start=10,
        end=20,
        build="37",
    )
    adapter.load_hgnc_gene(gene_obj)

    mim_obj = {
        "_id": "OMIM:605606",
        "disease_id": "OMIM:605606",
        "disease_nr": 605606,
        "description": "Psoriasis susceptibility 7",
        "source": "OMIM",
        "genes": [1],
        "inheritance": [],
        "hpo_terms": ["HP:0000878"],
    }
    adapter.disease_term_collection.insert_one(mim_obj)

    hpo_obj = dict(_id="HP:0000878", hpo_id="HP:0000878", description="A term", genes=[1])

    adapter.load_hpo_term(hpo_obj)

    # Existing mim phenotype
    mim_obj = adapter.disease_term_collection.find_one()
    mim_term = mim_obj["_id"]

    assert sum(1 for _ in adapter.hpo_term_collection.find()) > 0
    # GIVEN a populated database
    assert sum(1 for _ in adapter.event_collection.find()) == 0

    # WHEN adding a existing phenotype term
    updated_case = adapter.add_phenotype(
        institute=institute_obj,
        case=case_obj,
        user=user_obj,
        link="mimlink",
        omim_term=mim_term,
    )
    # THEN the case should have phenotypes
    assert len(updated_case["phenotype_terms"]) > 0

    # THEN there should be phenotype events
    assert sum(1 for _ in adapter.event_collection.find()) > 0


def test_remove_hpo(hpo_database, institute_obj, case_obj, user_obj):
    adapter = hpo_database
    logger.info("Add a HPO term for a case")
    adapter.case_collection.insert_one(case_obj)

    # GIVEN a populated database
    assert sum(1 for _ in adapter.event_collection.find()) == 0

    hpo_term = "HP:0000878"

    updated_case = adapter.add_phenotype(
        institute=institute_obj,
        case=case_obj,
        user=user_obj,
        link="addhpolink",
        hpo_term=hpo_term,
    )

    # Assert that the term was added to the case
    assert len(updated_case["phenotype_terms"]) == 1

    # Check that the event exists
    assert sum(1 for _ in adapter.event_collection.find()) == 1

    # WHEN removing the phenotype term
    updated_case = adapter.remove_phenotype(
        institute=institute_obj,
        case=case_obj,
        user=user_obj,
        link="removehpolink",
        phenotype_id=hpo_term,
    )
    # THEN the case should not have phenotype terms
    assert len(updated_case["phenotype_terms"]) == 0

    # THEN an event should have been created
    assert sum(1 for _ in adapter.event_collection.find()) == 2


def test_add_cohort(adapter, institute_obj, case_obj, user_obj):
    ## GIVEN a populated database
    adapter.case_collection.insert_one(case_obj)
    adapter.institute_collection.insert_one(institute_obj)
    adapter.user_collection.insert_one(user_obj)
    assert sum(1 for _ in adapter.event_collection.find()) == 0

    cohort_name = "cohort"

    link = "cohortlink"
    ## WHEN adding a cohort to a case
    updated_case = adapter.add_cohort(
        institute=institute_obj,
        case=case_obj,
        user=user_obj,
        link=link,
        tag=cohort_name,
    )
    # THEN the case should have the cohort saved
    assert set(updated_case["cohorts"]) == set([cohort_name])
    # THEN an event should have been created
    assert sum(1 for _ in adapter.event_collection.find()) == 1

    event_obj = adapter.event_collection.find_one()
    assert event_obj["link"] == link


def test_remove_cohort(adapter, institute_obj, case_obj, user_obj):
    ## GIVEN a populated database
    adapter.case_collection.insert_one(case_obj)
    adapter.institute_collection.insert_one(institute_obj)
    adapter.user_collection.insert_one(user_obj)
    assert sum(1 for _ in adapter.event_collection.find()) == 0

    cohort_name = "cohort"

    link = "cohortlink"
    ## WHEN adding a cohort to a case
    updated_case = adapter.add_cohort(
        institute=institute_obj,
        case=case_obj,
        user=user_obj,
        link=link,
        tag=cohort_name,
    )
    assert sum(1 for _ in adapter.event_collection.find()) == 1

    remove_cohort_link = "removeCohortlink"
    ## WHEN removing a cohort from a case
    updated_case = adapter.remove_cohort(
        institute=institute_obj,
        case=case_obj,
        user=user_obj,
        link=link,
        tag=cohort_name,
    )
    # THEN the case should have the cohort saved
    assert updated_case["cohorts"] == []
    # THEN an event should have been created
    assert sum(1 for _ in adapter.event_collection.find()) == 2


def test_tag_case(adapter, institute_obj, case_obj, user_obj):
    ## GIVEN a populated database
    adapter.case_collection.insert_one(case_obj)
    adapter.institute_collection.insert_one(institute_obj)
    adapter.user_collection.insert_one(user_obj)
    assert sum(1 for _ in adapter.event_collection.find()) == 0

    case_tag = list(CASE_TAGS.keys())[0]

    link = "taglink"
    ## WHEN adding a cohort to a case
    updated_case = adapter.tag_case(
        institute=institute_obj,
        case=case_obj,
        user=user_obj,
        tags=[case_tag],
        link=link,
    )
    # THEN the case should have the tag saved
    assert updated_case["tags"] == [case_tag]
    # THEN an event should have been created
    assert sum(1 for _ in adapter.event_collection.find()) == 1

    event_obj = adapter.event_collection.find_one()
    assert event_obj["link"] == link


def test_update_clinical_filter_hpo(adapter, institute_obj, case_obj, user_obj):
    # GIVEN a case (and its user, institute)
    adapter.case_collection.insert_one(case_obj)
    adapter.institute_collection.insert_one(institute_obj)
    adapter.user_collection.insert_one(user_obj)
    # GIVEN no events in the event collection
    assert sum(1 for _ in adapter.event_collection.find()) == 0

    # WHEN calling update function
    hpo_clinical_filter = True
    updated_case = adapter.update_clinical_filter_hpo(
        institute_obj=institute_obj,
        case_obj=case_obj,
        user_obj=user_obj,
        link="update_clinical_filter_hpo_link",
        hpo_clinical_filter=hpo_clinical_filter,
    )
    # THEN hpo_clinical_filter is actually updated
    assert updated_case["hpo_clinical_filter"] == hpo_clinical_filter
    # THEN an event should have been created
    assert sum(1 for _ in adapter.event_collection.find()) == 1


def test_filter_stash(adapter, institute_obj, case_obj, user_obj, filter_obj):
    # GIVEN a case, institute and user in a store
    adapter.case_collection.insert_one(case_obj)
    adapter.institute_collection.insert_one(institute_obj)
    adapter.user_collection.insert_one(user_obj)

    # WHEN asking for filters
    institute_id = institute_obj.get("_id")
    category = "snv"
    filters = adapter.filters(institute_id, category)

    # THEN no filters are returned
    assert sum(1 for _ in filters) == 0

    # WHEN no events are yet in the events collection
    assert sum(1 for _ in adapter.event_collection.find()) == 0
    # WHEN storing a filter
    filter_id = adapter.stash_filter(
        filter_obj, institute_obj, case_obj, user_obj, category, link="mock_link"
    )
    # THEN a filter id is returned
    assert filter_id
    # THEN an event can be found in the event collection
    assert sum(1 for _ in adapter.event_collection.find()) > 0

    # WHEN listing filters
    filters = adapter.filters(institute_id, category)
    # THEN one filter is returned
    assert sum(1 for _ in filters) == 1

    # WHEN retrieving a stored filter
    retrieved_filter_obj = adapter.retrieve_filter(filter_id)
    # THEN a filter_obj is retireved
    assert retrieved_filter_obj

    user_id = user_obj.get("_id")
    # WHEN deleting filter
    result = adapter.delete_filter(filter_id, institute_id, user_id)
    # THEN no filters are returned
    filters = adapter.filters(institute_id, category)
    assert sum(1 for _ in filters) == 0


def test_stash_filter_skips_form_fields(adapter, institute_obj, case_obj, user_obj, filter_obj):
    """Test that form fields that are not search terms, and empty values, are not saved with a
    filter."""
    # GIVEN a filter form that, besides the search terms, posts the save button, the selected
    # filter, the CSRF token, the page, the scroll position and an empty value
    skipped_fields = ["save_filter", "filters", "csrf_token", "page", "scroll_pos", "empty_value"]
    filter_obj.add("filters", "some_filter_id")
    filter_obj.add("csrf_token", "a_token")
    filter_obj.add("page", "2")
    filter_obj.add("scroll_pos", "350")

    # WHEN storing the filter
    filter_id = adapter.stash_filter(
        filter_obj, institute_obj, case_obj, user_obj, "snv", link="mock_link"
    )

    # THEN the search terms and display name are saved. Read the stored document directly, since
    # retrieve_filter adds the filter's own id as "filters" to preselect it in the form.
    saved_filter = adapter.filter_collection.find_one({"_id": filter_id})
    assert saved_filter["variant_type"] == ["clinical"]
    assert saved_filter["region_annotations"] == ["exonic", "splicing"]
    assert saved_filter["display_name"] == "clinical-exonic-splicing"
    # THEN none of the other form fields are
    for field in skipped_fields:
        assert field not in saved_filter


def test_filter_lock(adapter, institute_obj, case_obj, user_obj, filter_obj):
    # GIVEN a case, institute and user in a store
    adapter.case_collection.insert_one(case_obj)
    adapter.institute_collection.insert_one(institute_obj)
    adapter.user_collection.insert_one(user_obj)

    # WHEN storing a filter
    category = "snv"
    filter_id = adapter.stash_filter(
        filter_obj, institute_obj, case_obj, user_obj, category, link="mock_link"
    )
    # THEN a filter id is returned
    assert filter_id
    # THEN an event can be found in the event collection
    assert sum(1 for _ in adapter.event_collection.find()) > 0

    owner_id = "someone@somewhere.se"
    # WHEN locking the filter
    adapter.lock_filter(filter_id, owner_id)

    # WHEN listing filters
    institute_id = institute_obj.get("_id")
    filters = list(adapter.filters(institute_id, category))
    # THEN one filter is returned
    assert len(filters) == 1
    # THEN the one filter is locked
    assert filters[0].get("lock") is True

    # WHEN attempting to unlock filter with a non-owner user
    adapter.unlock_filter(filter_id, "noone@nowhere.no")
    filters = list(adapter.filters(institute_id, category))
    # THEN one filter is returned
    assert len(filters) == 1
    # THEN the one filter is still locked
    assert filters[0].get("lock") is True

    # WHEN attempting to unlock filter with the owner user
    adapter.unlock_filter(filter_id, owner_id)
    filters = list(adapter.filters(institute_id, category))
    # THEN one filter is returned
    assert len(filters) == 1
    # THEN the one filter is still locked
    assert filters[0].get("lock") is False


def test_filter_audit_unaudit(adapter, institute_obj, case_obj, user_obj, filter_obj):
    # GIVEN a case, institute and user in a store
    adapter.case_collection.insert_one(case_obj)
    adapter.institute_collection.insert_one(institute_obj)
    adapter.user_collection.insert_one(user_obj)

    # WHEN storing a filter
    category = "snv"
    filter_id = adapter.stash_filter(
        filter_obj, institute_obj, case_obj, user_obj, category, link="mock_link"
    )
    # THEN an event can be found in the event collection
    n_events_before = sum(1 for _ in adapter.event_collection.find())
    assert n_events_before > 0

    # WHEN marking a filter audited for a case
    returned_filter = adapter.audit_filter(
        filter_id, institute_obj, case_obj, user_obj, category, link="audit_mock_link"
    )
    # THEN the operation was successful
    assert returned_filter is not None
    # THEN another event has been logged for the audit
    n_events_after = sum(1 for _ in adapter.event_collection.find())
    assert n_events_after > n_events_before
    audit_event = adapter.event_collection.find_one({"verb": "filter_audit"})
    assert audit_event

    # WHEN a user un-audits the filter
    adapter.unaudit_filter(audit_id=audit_event["_id"], user_obj=user_obj)

    # THEN audit event should disappear
    assert adapter.event_collection.find_one({"verb": "filter_audit"}) is None

    # And un-audit event should be found instead
    assert adapter.event_collection.find_one({"verb": "filter_unaudit"})


def test_update_default_panels(adapter, institute_obj, case_obj, user_obj, testpanel_obj):
    adapter.case_collection.insert_one(case_obj)
    adapter.institute_collection.insert_one(institute_obj)
    adapter.user_collection.insert_one(user_obj)
    adapter.panel_collection.insert_one(testpanel_obj)
    # GIVEN a case with one gene panel
    case_panels = case_obj["panels"]
    assert len(case_panels) == 1
    panel = case_panels[0]
    assert panel["panel_name"] == "panel1"
    assert panel["is_default"] is True

    new_panel = {
        "_id": "an_id",
        "panel_id": "an_id",
        "panel_name": "panel2",
        "display_name": "Test panel2",
        "version": 1.0,
        "updated_at": datetime.datetime.now(),
        "nr_genes": 263,
        "is_default": False,
    }
    case_obj = adapter.case_collection.find_one_and_update(
        {"_id": case_obj["_id"]},
        {"$addToSet": {"panels": new_panel}},
        return_document=pymongo.ReturnDocument.AFTER,
    )

    assert len(case_obj["panels"]) == 2

    # WHEN updating the default panels

    updated_case = adapter.update_default_panels(
        institute_obj=institute_obj,
        case_obj=case_obj,
        user_obj=user_obj,
        link="update_default_link",
        panel_objs=[new_panel],
    )

    # THEN the the updated case should have panel1 as not default and panel2
    # as default
    for panel in updated_case["panels"]:
        if panel["panel_name"] == "panel1":
            assert panel["is_default"] is False
        elif panel["panel_name"] == "panel2":
            assert panel["is_default"] is True


def test_update_case_group(adapter, institute_obj, case_obj, user_obj):
    adapter.case_collection.insert_one(case_obj)
    adapter.institute_collection.insert_one(institute_obj)
    adapter.user_collection.insert_one(user_obj)
    # GIVEN no events in the event collection
    assert sum(1 for _ in adapter.event_collection.find()) == 0

    group_ids = ["1234", "5678"]

    # WHEN calling update function
    hpo_clinical_filter = True
    updated_case = adapter.update_case_group_ids(
        institute_obj=institute_obj,
        case_obj=case_obj,
        user_obj=user_obj,
        link="update_case_group_link",
        group_ids=group_ids,
    )
    # THEN group ids are actually updated
    assert updated_case["group"] == group_ids
    # THEN an event should have been created
    assert sum(1 for _ in adapter.event_collection.find()) == 1


def test_latest_status_change_dates(real_adapter, institute_obj, case_obj, user_obj):
    """Test finding when cases were last set to solved or archived."""

    # GIVEN a case that was set to solved and later archived
    adapter = real_adapter
    adapter.case_collection.insert_one(case_obj)
    adapter.update_status(institute_obj, case_obj, user_obj, "solved", "link")
    adapter.archive_case(institute_obj, case_obj, user_obj, "link")
    # GIVEN a synopsis update, which doesn't change the status
    adapter.update_synopsis(institute_obj, case_obj, user_obj, "link", content="text")

    # GIVEN that the status update happened a year ago
    a_year_ago = datetime.datetime.now() - datetime.timedelta(days=365)
    adapter.event_collection.update_one({"verb": "status"}, {"$set": {"created_at": a_year_ago}})
    archive_date = adapter.event_collection.find_one({"verb": "archive"})["created_at"]

    # WHEN retrieving the dates of the latest status changes
    dates = adapter.latest_status_change_dates(institute_ids=[case_obj["owner"]])

    # THEN the case was last solved by the status update and archived by the archive event
    assert dates[case_obj["_id"]]["solved"] < archive_date
    assert dates[case_obj["_id"]]["archived"] == archive_date

    # WHEN retrieving only events of the last month
    since = datetime.datetime.now() - datetime.timedelta(days=30)
    dates = adapter.latest_status_change_dates(
        institute_ids=[case_obj["owner"]], case_ids=[case_obj["_id"]], since=since
    )

    # THEN only the archive event is used
    assert dates[case_obj["_id"]] == {"solved": None, "archived": archive_date}

    # WHEN retrieving dates for another case, or another institute
    # THEN nothing is returned
    assert adapter.latest_status_change_dates([case_obj["owner"]], case_ids=["other"]) == {}
    assert adapter.latest_status_change_dates(["other_institute"]) == {}


def test_first_case_event_dates(real_adapter, institute_obj, case_obj, user_obj):
    """Test finding when cases were first assigned."""

    # GIVEN a case that was assigned twice
    adapter = real_adapter
    adapter.case_collection.insert_one(case_obj)
    adapter.assign(institute_obj, case_obj, user_obj, "link")
    adapter.assign(institute_obj, case_obj, user_obj, "link")
    first = min(event["created_at"] for event in adapter.event_collection.find({"verb": "assign"}))

    # WHEN retrieving the first assignment of the cases of the institute
    dates = adapter.first_case_event_dates("case", "assign", institute_ids=[case_obj["owner"]])

    # THEN the date of the first assignment is returned
    assert dates == {case_obj["_id"]: first}

    # WHEN restricting the search to another case
    # THEN nothing is returned
    assert (
        adapter.first_case_event_dates("case", "assign", [case_obj["owner"]], case_ids=["other"])
        == {}
    )
