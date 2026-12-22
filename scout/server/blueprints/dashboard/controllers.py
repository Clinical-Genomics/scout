import logging
from datetime import datetime
from statistics import quantiles

from dateutil.relativedelta import relativedelta
from flask import flash
from flask_login import current_user
from werkzeug.datastructures.structures import ImmutableMultiDict
from werkzeug.local import LocalProxy

from scout.adapter import MongoAdapter
from scout.constants import CASE_TAGS
from scout.server.extensions import store
from scout.server.utils import user_institutes

from .forms import PERIOD_ALL, PERIOD_CHOICES, DashboardFilterForm

LOG = logging.getLogger(__name__)

FINISHED_STATUSES = ("solved", "archived")

# What has happened to cases since they were loaded
OUTCOMES = ("solved", "archived", "open_assigned", "never_assigned")

PEDIGREE_TITLES = {1: "Single", 2: "Duo", 3: "Trio", 4: "Many"}

OVERVIEW_TITLES = {
    "phenotype": "Phenotype terms",
    "causative": "Causative variants",
    "pinned": "Pinned variants",
    "cohort": "Cohort tag",
    "tagged": "Case status tag",
}


def institute_select_choices():
    """Return a list of tuples with institute _id, institute names to populate a form select.

    Returns:
        institute_choices(list). Example:[(cust000, "Institute 1"), ..]
    """
    institute_choices = [("All", "All institutes")] if current_user.is_admin else []
    # Collect only institutes available to the user
    institute_objs = user_institutes(store, current_user)

    for inst in institute_objs:
        institute_choices.append(
            (inst["_id"], f'{inst.get("display_name", inst["_id"])} ({inst["_id"]})')
        )
    return institute_choices


def dashboard_form(request_form=None):
    """Retrieve data to be displayed on dashboard page"""
    form = DashboardFilterForm(request_form)
    form.search_institute.choices = institute_select_choices()
    return form


def populate_dashboard_data(request: LocalProxy) -> dict:
    """Collect data to display on the dashboard page"""

    data = {"dashboard_form": dashboard_form(request.form)}
    if request.method == "GET":
        return data

    allowed_institutes = [inst[0] for inst in institute_select_choices()]

    institute_id = request.form.get(
        "search_institute", allowed_institutes[0]
    )  # GET request has no institute, select the first option of the select

    if institute_id and institute_id not in allowed_institutes:
        flash("Your user is not allowed to visualize this data", "warning")
        return data

    if institute_id == "All":
        institute_id = None

    get_dashboard_info(adapter=store, data=data, institute_id=institute_id, cases_form=request.form)
    return data


def period_start(period: str, now: datetime) -> datetime | None:
    """Return the start of a dashboard time period, or None for all time.

    Args:
        period: number of months back from now, or "all"
        now: the current time
    """
    if period == PERIOD_ALL:
        return None
    try:
        months = int(period)
    except ValueError:
        LOG.warning("Unknown dashboard period %s, showing all time", period)
        return None
    return now - relativedelta(months=months)


def month_range(first: str, last: str) -> list[str]:
    """Return the months from first to last, both included, formatted as YYYY-MM."""
    year, month = (int(part) for part in first.split("-"))
    months = []
    while f"{year:04d}-{month:02d}" <= last:
        months.append(f"{year:04d}-{month:02d}")
        year, month = (year + 1, 1) if month == 12 else (year, month + 1)
    return months


def month_of(date: datetime) -> str:
    """Return the month of a date as YYYY-MM. Quicker than strftime, which matters per case."""
    return f"{date.year:04d}-{date.month:02d}"


def duration_stats(days: list[float]) -> dict:
    """Return the number, quartiles and median of a list of durations in days."""
    if len(days) == 1:
        p25 = median = p75 = days[0]
    else:
        p25, median, p75 = quantiles(days, n=4, method="inclusive")
    return {"n": len(days), "p25": round(p25, 1), "median": round(median, 1), "p75": round(p75, 1)}


def durations_per_period(durations: dict[str, list[float]], months: list[str]) -> dict:
    """Summarise durations per month and per year.

    Args:
        durations: {YYYY-MM: [days]}
        months: the months to report, in order

    Returns:
        {"month": [stats or None per month], "year": {YYYY: stats}}
    """
    per_year: dict[str, list[float]] = {}
    for month, days in durations.items():
        per_year.setdefault(month[:4], []).extend(days)
    return {
        "month": [
            duration_stats(durations[month]) if month in durations else None for month in months
        ],
        "year": {year: duration_stats(days) for year, days in per_year.items()},
    }


def get_case_flow(
    adapter: MongoAdapter,
    case_query: dict,
    since: datetime | None,
    now: datetime,
) -> dict:
    """Follow cases over time: when they were loaded, solved and archived, and how long it took.

    A case counts as solved or archived in the month when it last had an event that could set
    its current status: a status update, archiving it, or (for solved cases) marking a
    causative variant. Status update events don't record the new status, so this is only known
    for the current status of each case.

    Args:
        adapter: the database adapter
        case_query: query for the cases to include, not restricted by period
        since: start of the period, or None for all time
        now: end of the period

    Returns:
        {"months": [YYYY-MM],
         "loaded"/"assigned"/"solved"/"archived": [number of cases loaded, first assigned, solved
            or archived per month],
         "outcome": {"solved"/"archived"/"open_assigned"/"never_assigned": [number of the cases
            loaded each month with that outcome now]},
         "durations": {"assigned"/"closed": days from loading until the first assignment or until
            solved/archived, per month of that event, see `durations_per_period`},
         "totals": {series: count},
         "undated": {"solved"/"archived": number of cases without a status event, all time only}}
    """
    cases = list(adapter.case_milestones(case_query))
    finished_cases = [case for case in cases if case.get("status") in FINISHED_STATUSES]

    # Events are looked up by institute. Restrict them to the matching cases only for searches,
    # since a list of all cases of an institute is slower than no list.
    institute_ids = list({case["owner"] for case in cases})
    narrow_search = set(case_query) - {"owner"}
    status_dates = adapter.latest_status_change_dates(
        institute_ids=institute_ids,
        case_ids=[case["_id"] for case in finished_cases] if narrow_search else None,
        since=since,
    )
    first_assigned = adapter.first_case_event_dates(
        category="case",
        verb="assign",
        institute_ids=institute_ids,
        case_ids=[case["_id"] for case in cases] if narrow_search else None,
    )

    per_month: dict[str, dict[str, int]] = {
        "loaded": {},
        "assigned": {},
        "solved": {},
        "archived": {},
    }
    outcome_per_month: dict[str, dict[str, int]] = {}
    undated = {"solved": 0, "archived": 0}
    durations: dict[str, dict[str, list[float]]] = {"assigned": {}, "closed": {}}

    def count(counts: dict[str, int], month: str):
        counts[month] = counts.get(month, 0) + 1

    def add_duration(kind: str, case: dict, date: datetime):
        """Save the days from loading a case until an event, by the month of the event."""
        created_at = case.get("created_at")
        if not isinstance(created_at, datetime) or date < created_at:
            return
        days = (date - created_at).total_seconds() / 86400
        durations[kind].setdefault(month_of(date), []).append(days)

    for case in cases:
        status = case.get("status")
        assigned_at = first_assigned.get(case["_id"])
        created_at = case.get("created_at")

        # Cases loaded during the period, and what has happened to them since
        if isinstance(created_at, datetime) and (since is None or created_at >= since):
            month = month_of(created_at)
            count(per_month["loaded"], month)
            if status in FINISHED_STATUSES:
                outcome = status
            else:
                outcome = "open_assigned" if assigned_at else "never_assigned"
            count(outcome_per_month.setdefault(month, {}), outcome)

        # Cases first assigned during the period
        if assigned_at and (since is None or assigned_at >= since):
            count(per_month["assigned"], month_of(assigned_at))
            add_duration("assigned", case, assigned_at)

        # Cases solved or archived during the period
        if status in FINISHED_STATUSES:
            closed_at = status_dates.get(case["_id"], {}).get(status)
            if closed_at is None:
                if since is None:
                    undated[status] += 1
                continue
            count(per_month[status], month_of(closed_at))
            add_duration("closed", case, closed_at)

    dated_months = [month for counts in per_month.values() for month in counts]
    if not dated_months:
        months = []
    else:
        first = month_of(since) if since else min(dated_months)
        months = month_range(first, month_of(now))

    flow = {"months": months, "totals": {}, "undated": undated}
    for series, counts in per_month.items():
        flow[series] = [counts.get(month, 0) for month in months]
        flow["totals"][series] = sum(counts.values())

    flow["outcome"] = {
        outcome: [outcome_per_month.get(month, {}).get(outcome, 0) for month in months]
        for outcome in OUTCOMES
    }

    flow["durations"] = {
        kind: durations_per_period(per_kind, months) for kind, per_kind in durations.items()
    }
    return flow


def get_dashboard_info(
    adapter: MongoAdapter,
    data: dict | None = None,
    institute_id: str | None = None,
    cases_form: ImmutableMultiDict | None = None,
) -> dict:
    """Append case data stats to data display object"""

    if not data:
        data = {}

    # Build the case query once. Some filters (similar cases, assigned user) query the
    # database themselves, so the query is reused by all the aggregations below.
    case_query = adapter.cases(owner=institute_id, name_query=cases_form, yield_query=True)

    now = datetime.now()
    period = (cases_form.get("search_period") if cases_form else None) or PERIOD_ALL
    since = period_start(period, now)
    period_query = dict(case_query)
    if since:
        period_query = {"$and": [case_query, {"created_at": {"$gte": since}}]}

    stats = adapter.case_stats(period_query, tags=list(CASE_TAGS.keys()))
    data["case_flow"] = get_case_flow(
        adapter=adapter,
        case_query=case_query,
        since=since,
        now=now,
    )
    data["case_flow"]["period"] = dict(PERIOD_CHOICES).get(period, dict(PERIOD_CHOICES)[PERIOD_ALL])

    total_cases = stats["total"]
    data["total_cases"] = total_cases
    if total_cases == 0:
        return data

    data["pedigree"] = [
        {
            "title": title,
            "count": stats["pedigree_sizes"].get(size, 0),
            "percent": stats["pedigree_sizes"].get(size, 0) / total_cases,
        }
        for size, title in PEDIGREE_TITLES.items()
    ]

    data["cases"] = [{"status": "all", "count": total_cases, "percent": 1}] + [
        {"status": status, "count": count, "percent": count / total_cases}
        for status, count in stats["statuses"].items()
    ]

    data["analysis_types"] = [
        {"name": name, "count": count} for name, count in stats["analysis_types"].items()
    ]

    overview_counts = [(title, stats["with"][key]) for key, title in OVERVIEW_TITLES.items()] + [
        (f"{tag['label']} status tag", stats["tags"][key]) for key, tag in CASE_TAGS.items()
    ]
    data["overview"] = [
        {"title": title, "count": count, "percent": count / total_cases}
        for title, count in overview_counts
    ]

    return data
