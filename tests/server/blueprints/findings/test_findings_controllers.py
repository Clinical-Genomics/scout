import pytest

from scout.build.finding import build_finding
from scout.server.blueprints.findings.controllers import (
    dark_region_findings,
    finding_link,
    get_finding,
    pinned_findings_overview,
)
from scout.utils.findings import available_findings

LINK = "/cust000/643594/sma"


@pytest.fixture
def plain_case():
    """A small case as plain dictionaries."""
    return {
        "_id": "internal_id",
        "smn_tsv": "/path/smn.tsv",
        "individuals": [
            {
                "individual_id": "proband",
                "display_name": "Proband",
                "phenotype": 2,
                "is_sma": False,
                "is_sma_carrier": False,
                "smn1_cn": 2,
                "smn2_cn": 2,
                "smn2delta78_cn": 0,
                "smn_27134_cn": 0,
                "paraphrase": {"PMS2": {"status": "pathological"}},
            }
        ],
    }


# -------------------------- get_finding --------------------------


def test_get_finding_from_case_data(plain_case):
    """Test that a finding is built from the case data."""
    finding = get_finding(plain_case, "paraphase|PMS2")
    assert finding["finding_id"] == "paraphase|PMS2"
    assert finding["label"] == "Paraphase PMS2"
    assert finding["snapshot"]["status"] == "pathological"


def test_get_finding_not_in_case_data(plain_case):
    """Test that a finding that the case does not contain can not be fetched."""
    assert get_finding(plain_case, "paraphase|NOPE") is None
    assert get_finding(plain_case, "smn|smn1") is None
    assert get_finding(plain_case, "no_such_type|x") is None


@pytest.mark.parametrize(
    "bad_id", ["", "nopipe", "a|b|c|d", "smn|cn|proband", "Bad Type|x", "paraphase|", None]
)
def test_get_finding_malformed_id(plain_case, bad_id):
    """Test that a malformed id is an error, not just a missing finding."""
    with pytest.raises(ValueError):
        get_finding(plain_case, bad_id)


def test_get_finding_falls_back_to_pinned_entry(plain_case):
    """Test that a pinned finding that left the case data can still be fetched, if allowed."""
    # GIVEN a case with a pinned finding, which the case data does not contain
    plain_case["pinned_findings"] = [
        {
            "finding_id": "paraphase|GONE",
            "type": "paraphase",
            "key": "GONE",
            "label": "Paraphase GONE",
            "snapshot": {"status": "normal"},
            "pinned_by": "someone",
            "pinned_at": "a time",
        }
    ]
    # THEN it is not found unless falling back to pinned entries is allowed
    assert get_finding(plain_case, "paraphase|GONE") is None
    finding = get_finding(plain_case, "paraphase|GONE", allow_pinned=True)
    # AND the fallback returns the finding, without the pinning details
    assert finding == {
        "finding_id": "paraphase|GONE",
        "type": "paraphase",
        "key": "GONE",
        "label": "Paraphase GONE",
        "snapshot": {"status": "normal"},
    }


def test_get_finding_fallback_for_unknown_type(plain_case):
    """Test that a pin of a type this version does not know can still be unpinned."""
    plain_case["pinned_findings"] = [
        {"finding_id": "future|x", "type": "future", "key": "x", "label": "From the future"}
    ]
    finding = get_finding(plain_case, "future|x", allow_pinned=True)
    assert finding["label"] == "From the future"


def test_get_finding_fallback_does_not_invent_findings(plain_case):
    """Test that the fallback only returns what is actually pinned."""
    assert get_finding(plain_case, "paraphase|NOPE", allow_pinned=True) is None


def test_finding_link(plain_case):
    """Test finding the page that shows a finding."""
    assert finding_link(plain_case, {"type": "smn"}) == "dark_regions.sma"
    assert finding_link(plain_case, {"type": "paraphase"}) == "dark_regions.sma"
    assert finding_link(plain_case, {"type": "future"}) is None


# -------------------------- dark_region_findings --------------------------


def test_dark_region_findings(plain_case):
    """Test the ids the dark regions page needs for its pin buttons."""
    plain_case["pinned_findings"] = [{"finding_id": "paraphase|PMS2"}]

    assert dark_region_findings(plain_case) == {
        "pinned_finding_ids": {"paraphase|PMS2"},
        "smn_finding_id": "smn|cn",
        "paraphase_finding_ids": {"PMS2": "paraphase|PMS2"},
    }


def test_dark_region_findings_nothing_pinned(plain_case):
    """Test that a case with no pins gives an empty set of pinned ids."""
    assert dark_region_findings(plain_case)["pinned_finding_ids"] == set()


# -------------------------- on the demo case --------------------------


def test_demo_case_findings_are_available(real_populated_database):
    """Test that the resolvers work on real data: the demo case with SMN and Paraphase files."""
    case_obj = real_populated_database.case("internal_id")

    smn = available_findings(case_obj, "smn")
    paraphase = available_findings(case_obj, "paraphase")

    # THEN there is one SMN finding for the case, with the values of each individual
    assert [finding["finding_id"] for finding in smn] == ["smn|cn"]
    assert set(smn[0]["snapshot"]["per_sample"]) == {
        individual["individual_id"] for individual in case_obj["individuals"]
    }
    # AND the Paraphase regions of the case are found, case level
    assert "rccx" in {finding["key"] for finding in paraphase}
    assert all("sample" not in finding for finding in smn + paraphase)
    # AND every finding has a label, a status and a summary to show
    for finding in smn + paraphase:
        assert finding["label"]
        assert finding["summary"]
        assert "status" in finding


def test_demo_case_dark_region_findings(real_populated_database):
    """Test that the dark regions page data has one SMN id and an id for each region."""
    case_obj = real_populated_database.case("internal_id")

    ids = dark_region_findings(case_obj)

    assert ids["smn_finding_id"] == "smn|cn"
    assert "rccx" in ids["paraphase_finding_ids"]
    assert ids["pinned_finding_ids"] == set()


# -------------------------- pinned_findings_overview --------------------------


def _pin(adapter, case_obj, finding_id):
    """Pin a finding of the case through the adapter, as the pin view does."""
    institute_obj = adapter.institute(case_obj["owner"])
    user_obj = adapter.user_collection.find_one()
    finding = get_finding(case_obj, finding_id)
    adapter.pin_finding(institute_obj, case_obj, user_obj, LINK, finding)
    return institute_obj, user_obj, finding


def test_overview_without_pins(real_populated_database):
    """Test that a case with no pinned findings has an empty overview."""
    case_obj = real_populated_database.case("internal_id")
    institute_obj = real_populated_database.institute(case_obj["owner"])

    assert pinned_findings_overview(real_populated_database, institute_obj, case_obj) == []


def test_overview_of_pinned_finding(real_populated_database):
    """Test the overview of a pinned finding, with its state, current data and comments."""
    adapter = real_populated_database
    case_obj = adapter.case("internal_id")
    institute_obj, user_obj, finding = _pin(adapter, case_obj, "paraphase|rccx")
    adapter.comment_finding(institute_obj, case_obj, user_obj, LINK, finding, content="a note")
    case_obj = adapter.case("internal_id")

    overview = pinned_findings_overview(adapter, institute_obj, case_obj)

    assert len(overview) == 1
    pinned = overview[0]
    assert pinned["finding_id"] == "paraphase|rccx"
    assert pinned["state"] == "current"
    assert pinned["current"]["label"] == finding["label"]
    assert pinned["type_title"] == "Paraphase dark region"
    assert pinned["endpoint"] == "dark_regions.sma"
    assert [comment["content"] for comment in pinned["comments"]] == ["a note"]


def test_overview_comments_belong_to_their_finding(real_populated_database):
    """Test that comments are listed under the finding they were made on."""
    adapter = real_populated_database
    case_obj = adapter.case("internal_id")
    institute_obj, user_obj, first = _pin(adapter, case_obj, "paraphase|rccx")
    second = build_finding("smn", "cn", label="SMN copy number")
    adapter.pin_finding(institute_obj, case_obj, user_obj, LINK, second)
    adapter.comment_finding(institute_obj, case_obj, user_obj, LINK, second, content="on second")
    case_obj = adapter.case("internal_id")

    overview = {
        pinned["finding_id"]: pinned
        for pinned in pinned_findings_overview(adapter, institute_obj, case_obj)
    }

    assert overview["paraphase|rccx"]["comments"] == []
    assert [c["content"] for c in overview["smn|cn"]["comments"]] == ["on second"]


def test_overview_reports_missing_and_unknown_pins(real_populated_database):
    """Test that pins that left the case data, or have an unknown type, are still listed."""
    adapter = real_populated_database
    case_obj = adapter.case("internal_id")
    institute_obj = adapter.institute(case_obj["owner"])
    user_obj = adapter.user_collection.find_one()
    gone = build_finding("paraphase", "GONE", label="Paraphase GONE", snapshot={"status": "normal"})
    future = build_finding("future_type", "x", label="From the future")
    adapter.pin_finding(institute_obj, case_obj, user_obj, LINK, gone)
    adapter.pin_finding(institute_obj, case_obj, user_obj, LINK, future)
    case_obj = adapter.case("internal_id")

    overview = {
        pinned["finding_id"]: pinned
        for pinned in pinned_findings_overview(adapter, institute_obj, case_obj)
    }

    assert overview["paraphase|GONE"]["state"] == "missing"
    assert overview["paraphase|GONE"]["current"] is None
    assert overview["future_type|x"]["state"] == "unknown_type"
    assert overview["future_type|x"]["type_title"] == "future_type"
    assert overview["future_type|x"]["endpoint"] is None


def test_dark_region_findings_without_smn_data(plain_case):
    """Test that there is no SMN pin button for a case without SMN data."""
    del plain_case["smn_tsv"]
    assert dark_region_findings(plain_case)["smn_finding_id"] is None
