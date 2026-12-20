from datetime import datetime, timedelta

from flask import url_for
from werkzeug.datastructures import ImmutableMultiDict

from scout.server.blueprints.dashboard.controllers import (
    dashboard_form,
    duration_stats,
    get_dashboard_info,
    institute_select_choices,
    month_range,
    period_start,
)
from scout.server.blueprints.dashboard.forms import DashboardFilterForm
from scout.server.blueprints.institutes.forms import CaseFilterForm


def test_institute_select_choices(user_obj, app):
    """Test the function that creates the data for the institute select"""

    # GIVEN an app with a logged user
    with app.test_client() as client:
        resp = client.get(url_for("auto_login"))

        # WHEN returning the institute institute select choices
        select_choices = institute_select_choices()

        # It should return the expected list of tuples
        assert len(select_choices) == len(user_obj["institutes"]) + 1
        assert select_choices[0] == ("All", "All institutes")
        user_institute = user_obj["institutes"][0]
        assert select_choices[1][0] == user_institute


def test_dashboard_form(app):
    """Test the function returning the dashboard page form"""

    # GIVEN an app with a logged user
    with app.test_client() as client:
        resp = client.get(url_for("auto_login"))

        # A DashboardFilterForm should be created correctly by dashboard_form
        df = dashboard_form(None)
        assert isinstance(df, DashboardFilterForm)
        assert isinstance(df, CaseFilterForm)
        assert df.search_institute


def test_empty_database(real_adapter):
    ## GIVEN an empty database
    adapter = real_adapter
    ## WHEN asking for data
    data = get_dashboard_info(adapter)
    ## THEN assert that the data is empty
    assert data.get("total_cases") == 0


def test_one_case(real_adapter, case_obj):
    ## GIVEN an database with one case
    adapter = real_adapter
    adapter.case_collection.insert_one(case_obj)

    ## WHEN asking for data
    data = get_dashboard_info(adapter)
    ## THEN assert there is one case in the data
    for group in data["cases"]:
        if group["status"] == "all":
            assert group["count"] == 1
        elif group["status"] == case_obj["status"]:
            assert group["count"] == 1


def test_one_causative(real_adapter, case_obj):
    ## GIVEN an database with two cases where one has a causative
    adapter = real_adapter
    adapter.case_collection.insert_one(case_obj)
    case_obj["causatives"] = ["a variant"]
    case_obj["_id"] = "test1"
    adapter.case_collection.insert_one(case_obj)
    ## WHEN asking for data
    institute_id = case_obj["owner"]
    data = get_dashboard_info(adapter, institute_id=institute_id)
    ## THEN assert there is one case in the causative information
    for info in data["overview"]:
        if info["title"] == "Causative variants":
            assert info["count"] == 1
        else:
            assert info["count"] == 0


def test_with_name_query(real_adapter, case_obj):
    ## GIVEN an database with one case
    adapter = real_adapter
    adapter.case_collection.insert_one(case_obj)
    ## WHEN asking for data
    case_display_id = case_obj["display_name"]

    institute_id = case_obj["owner"]

    name_query = ImmutableMultiDict(
        {
            "case": case_display_id,
        }
    )
    data = get_dashboard_info(adapter, institute_id=institute_id, cases_form=name_query)

    ## THEN assert there is one case in the data
    for group in data["cases"]:
        if group["status"] == "all":
            assert group["count"] == 1
        elif group["status"] == case_obj["status"]:
            assert group["count"] == 1


def test_with_hpo_query(real_adapter, case_obj):
    ## GIVEN an database with one case
    adapter = real_adapter
    adapter.case_collection.insert_one(case_obj)
    phenotype = {"phenotype_id": "HP:0000001", "feature": "Bioterm"}

    ## WITH a phenotype set for one case
    case_obj["phenotype_terms"] = [phenotype]
    case_obj["_id"] = "test1"
    adapter.case_collection.insert_one(case_obj)

    ## WHEN querying for cases with that phenotype id
    institute_id = case_obj["owner"]
    name_query = ImmutableMultiDict(
        {
            "exact_pheno": phenotype["phenotype_id"],
        }
    )

    data = get_dashboard_info(adapter, institute_id=institute_id, cases_form=name_query)
    ## THEN assert there is one case in the data
    for group in data["cases"]:
        if group["status"] == "all":
            assert group["count"] == 1
        elif group["status"] == case_obj["status"]:
            assert group["count"] == 1


def test_with_phenotype_group_query(real_adapter, case_obj):
    ## GIVEN an database with one case
    adapter = real_adapter
    adapter.case_collection.insert_one(case_obj)
    phenotype = {"phenotype_id": "HP:0000001", "feature": "Bioterm"}

    ## WITH a phenotype set for one case
    case_obj["phenotype_groups"] = [phenotype]
    case_obj["_id"] = "test1"
    adapter.case_collection.insert_one(case_obj)

    ## WHEN querying for cases with that phenotype id
    institute_id = case_obj["owner"]
    name_query = ImmutableMultiDict(
        {
            "pheno_group": "HP:0000001",
        }
    )

    data = get_dashboard_info(adapter, institute_id=institute_id, cases_form=name_query)
    ## THEN assert there is one case in the data
    for group in data["cases"]:
        if group["status"] == "all":
            assert group["count"] == 1
        elif group["status"] == case_obj["status"]:
            assert group["count"] == 1


def test_period_start():
    """Test the start date of the dashboard time periods."""
    now = datetime(2026, 12, 19, 10, 0)
    assert period_start("all", now) is None
    assert period_start("1", now) == datetime(2026, 11, 19, 10, 0)
    assert period_start("12", now) == datetime(2025, 12, 19, 10, 0)
    assert period_start("not_a_number", now) is None


def test_month_range():
    """Test listing the months between two months, across a year boundary."""
    assert month_range("2025-11", "2026-02") == ["2025-11", "2025-12", "2026-01", "2026-02"]
    assert month_range("2026-02", "2026-02") == ["2026-02"]


def test_case_flow(real_adapter, institute_obj, case_obj, user_obj, variant_obj):
    """Test counting cases loaded, solved and archived per month."""

    # GIVEN a database with a case loaded two years ago and solved by marking a causative
    adapter = real_adapter
    now = datetime.now()
    two_years_ago = now - timedelta(days=730)
    case_obj["created_at"] = two_years_ago
    adapter.case_collection.insert_one(case_obj)
    adapter.assign(institute_obj, case_obj, user_obj, "link")
    adapter.update_status(institute_obj, case_obj, user_obj, "active", "link")
    adapter.mark_causative(institute_obj, case_obj, user_obj, "link", variant_obj)

    # GIVEN a case loaded now and archived, and a solved case without any status events
    archived_case = dict(case_obj, _id="archived_case", display_name="archived", created_at=now)
    adapter.case_collection.insert_one(archived_case)
    adapter.archive_case(institute_obj, archived_case, user_obj, "link")
    adapter.case_collection.insert_one(
        dict(case_obj, _id="undated_case", status="solved", created_at=now)
    )

    # WHEN collecting the dashboard data for all time
    data = get_dashboard_info(adapter, institute_id=institute_obj["_id"])

    # THEN the case flow covers the months from the first case loaded until now
    flow = data["case_flow"]
    assert flow["months"][0] == f"{two_years_ago:%Y-%m}"
    assert flow["months"][-1] == f"{now:%Y-%m}"
    # THEN all cases are counted as loaded, each in its month
    assert flow["totals"] == {"loaded": 3, "assigned": 1, "solved": 1, "archived": 1}
    assert flow["loaded"][0] == 1
    assert flow["loaded"][-1] == 2
    # THEN the cases are solved and archived this month
    assert flow["solved"][-1] == 1
    assert flow["archived"][-1] == 1
    # THEN the solved case without status events is reported as undated
    assert flow["undated"] == {"solved": 1, "archived": 0}
    assert flow["period"] == "All time"
    # THEN the first case counts as assigned this month
    assert flow["assigned"][-1] == 1
    assert flow["totals"]["assigned"] == 1
    # THEN the outcome of the cases loaded each month is their current status
    assert flow["outcome"]["solved"][0] == 1
    assert flow["outcome"]["solved"][-1] == 1
    assert flow["outcome"]["archived"][-1] == 1
    assert sum(flow["outcome"]["open_assigned"]) == 0
    assert sum(flow["outcome"]["never_assigned"]) == 0
    # THEN the first case took two years to be assigned and solved, counted this month
    assigned = flow["durations"]["assigned"]["month"][-1]
    assert assigned["n"] == 1
    assert 729 < assigned["median"] < 731
    closed = flow["durations"]["closed"]["month"][-1]
    assert closed["n"] == 2  # the solved case and the archived case loaded now
    assert 364 < closed["median"] < 366  # halfway between 0 and 730 days
    assert flow["durations"]["closed"]["year"][f"{now:%Y}"]["n"] == 2
    assert flow["durations"]["assigned"]["month"][0] is None

    # WHEN collecting the dashboard data for the last 12 months
    data = get_dashboard_info(
        adapter,
        institute_id=institute_obj["_id"],
        cases_form=ImmutableMultiDict({"search_period": "12"}),
    )

    # THEN the statistics only include the cases loaded during the period
    assert data["total_cases"] == 2
    # THEN the case loaded two years ago still counts as solved during the period
    flow = data["case_flow"]
    assert len(flow["months"]) == 13
    assert flow["totals"] == {"loaded": 2, "assigned": 1, "solved": 1, "archived": 1}
    assert flow["undated"] == {"solved": 0, "archived": 0}
    assert flow["period"] == "Last 12 months"


def test_duration_stats():
    """Test summarising durations with quartiles."""
    assert duration_stats([4.0]) == {"n": 1, "p25": 4.0, "median": 4.0, "p75": 4.0}
    assert duration_stats([1, 2, 3, 4, 5]) == {"n": 5, "p25": 2.0, "median": 3.0, "p75": 4.0}


def test_case_flow_open_cases(real_adapter, institute_obj, case_obj, user_obj):
    """Test splitting the open cases loaded each month by whether they were ever assigned."""

    # GIVEN an active case loaded now that was assigned, and an inactive case that never was
    adapter = real_adapter
    case_obj["created_at"] = datetime.now()
    case_obj["status"] = "active"
    adapter.case_collection.insert_one(case_obj)
    adapter.assign(institute_obj, case_obj, user_obj, "link")
    adapter.case_collection.insert_one(dict(case_obj, _id="untouched", status="inactive"))

    # WHEN collecting the dashboard data for the last month
    data = get_dashboard_info(
        adapter,
        institute_id=institute_obj["_id"],
        cases_form=ImmutableMultiDict({"search_period": "1"}),
    )

    # THEN this month has one open assigned case and one case that was never assigned
    outcome = data["case_flow"]["outcome"]
    assert outcome["open_assigned"][-1] == 1
    assert outcome["never_assigned"][-1] == 1
    assert outcome["solved"][-1] == outcome["archived"][-1] == 0
