import pytest
from flask import url_for

from scout.server.extensions import store
from scout.utils.findings import available_findings


def _login(client):
    resp = client.get(url_for("auto_login"))
    assert resp.status_code == 200


def _finding_id(case_obj, finding_type):
    """Return the id of a finding of this type that the case in the database contains."""
    findings = available_findings(store.case(case_obj["_id"]), finding_type)
    assert findings, f"the test case has no {finding_type} findings"
    return findings[0]["finding_id"]


def _pinned_ids(case_obj):
    case = store.case(case_obj["_id"])
    return [pinned["finding_id"] for pinned in case.get("pinned_findings", [])]


def _url(endpoint, institute_obj, case_obj, **values):
    return url_for(
        endpoint,
        institute_id=institute_obj["internal_id"],
        case_name=case_obj["display_name"],
        **values,
    )


def _unfiltered_dark_regions_url(institute_obj, case_obj):
    """Url of the dark regions page showing all regions.

    Without an explicit, empty gene panel filter the page only shows regions with genes on the
    default panels of the case, which not all regions of the test case are.
    """
    return _url("dark_regions.sma", institute_obj, case_obj, panel_filter_applied="1")


@pytest.mark.parametrize("finding_type", ["paraphase", "smn"])
def test_pin_and_unpin_finding(app, institute_obj, case_obj, finding_type):
    """Test pinning and unpinning a finding through the views."""
    with app.test_client() as client:
        _login(client)
        finding_id = _finding_id(case_obj, finding_type)

        # WHEN pinning
        resp = client.post(
            _url("findings.pin_finding", institute_obj, case_obj), data={"finding_id": finding_id}
        )

        # THEN the user is sent back, and the finding is pinned
        assert resp.status_code == 302
        assert _pinned_ids(case_obj) == [finding_id]
        # AND the pin is saved with its data from the case, not from the request
        pinned = store.case(case_obj["_id"])["pinned_findings"][0]
        assert pinned["type"] == finding_type
        assert pinned["label"]
        assert pinned["pinned_by"]
        # AND an event links to the page showing the finding
        event = store.event_collection.find_one({"verb": "pin_finding", "category": "finding"})
        assert event["finding_id"] == finding_id
        assert event["link"] == _url("dark_regions.sma", institute_obj, case_obj)

        # WHEN unpinning
        resp = client.post(
            _url("findings.unpin_finding", institute_obj, case_obj), data={"finding_id": finding_id}
        )

        # THEN it is gone
        assert resp.status_code == 302
        assert _pinned_ids(case_obj) == []


def test_pin_finding_twice(app, institute_obj, case_obj):
    """Test that pinning twice does not give two pins, e.g. on a double click."""
    with app.test_client() as client:
        _login(client)
        finding_id = _finding_id(case_obj, "paraphase")
        url = _url("findings.pin_finding", institute_obj, case_obj)

        client.post(url, data={"finding_id": finding_id})
        client.post(url, data={"finding_id": finding_id})

        assert _pinned_ids(case_obj) == [finding_id]


@pytest.mark.parametrize(
    "finding_id, status",
    [
        ("paraphase|NOT_A_REGION", 404),
        ("smn|smn1", 404),
        # Findings are case level, an id naming a sample is malformed
        ("smn|cn|not_a_sample", 400),
        ("no_such_type|x", 404),
        ("malformed", 400),
        ("", 400),
        ("Bad Type|x", 400),
    ],
)
def test_pin_finding_not_in_case(app, institute_obj, case_obj, finding_id, status):
    """Test that only findings that the case contains can be pinned."""
    with app.test_client() as client:
        _login(client)
        resp = client.post(
            _url("findings.pin_finding", institute_obj, case_obj), data={"finding_id": finding_id}
        )
        assert resp.status_code == status
        assert _pinned_ids(case_obj) == []


def test_pin_finding_without_id(app, institute_obj, case_obj):
    """Test that a request with no finding id is a bad request."""
    with app.test_client() as client:
        _login(client)
        resp = client.post(_url("findings.pin_finding", institute_obj, case_obj), data={})
        assert resp.status_code == 400


def test_pin_finding_only_accepts_post(app, institute_obj, case_obj):
    """Test that pinning can not be done with a GET."""
    with app.test_client() as client:
        _login(client)
        resp = client.get(_url("findings.pin_finding", institute_obj, case_obj))
        assert resp.status_code == 405


def test_unpin_finding_that_left_the_case_data(app, institute_obj, case_obj):
    """Test that a pin can be removed even if the case data no longer contains the finding."""
    with app.test_client() as client:
        _login(client)
        # GIVEN a case with pins for a missing region and for a type this version does not know
        store.case_collection.update_one(
            {"_id": case_obj["_id"]},
            {
                "$set": {
                    "pinned_findings": [
                        {
                            "finding_id": "paraphase|GONE",
                            "type": "paraphase",
                            "key": "GONE",
                            "label": "Paraphase GONE",
                            "snapshot": {},
                        },
                        {
                            "finding_id": "future|x",
                            "type": "future",
                            "key": "x",
                            "label": "From the future",
                            "snapshot": {},
                        },
                    ]
                }
            },
        )

        for finding_id in ["paraphase|GONE", "future|x"]:
            resp = client.post(
                _url("findings.unpin_finding", institute_obj, case_obj),
                data={"finding_id": finding_id},
            )
            assert resp.status_code == 302

        assert _pinned_ids(case_obj) == []


def test_unpin_finding_that_is_not_pinned(app, institute_obj, case_obj):
    """Test that unpinning a finding of the case that is not pinned is harmless."""
    with app.test_client() as client:
        _login(client)
        resp = client.post(
            _url("findings.unpin_finding", institute_obj, case_obj),
            data={"finding_id": _finding_id(case_obj, "paraphase")},
        )
        assert resp.status_code == 302
        assert store.event_collection.count_documents({"verb": "unpin_finding"}) == 0


def test_comment_finding(app, institute_obj, case_obj):
    """Test commenting a finding."""
    with app.test_client() as client:
        _login(client)
        finding_id = _finding_id(case_obj, "paraphase")

        resp = client.post(
            _url("findings.comment_finding", institute_obj, case_obj),
            data={"finding_id": finding_id, "content": "  Looks real in IGV  "},
        )

        assert resp.status_code == 302
        comment = store.event_collection.find_one({"category": "finding", "verb": "comment"})
        assert comment["finding_id"] == finding_id
        # AND surrounding whitespace is removed
        assert comment["content"] == "Looks real in IGV"
        # AND it is not among the case comments
        institute = store.institute(institute_obj["internal_id"])
        case = store.case(case_obj["_id"])
        assert list(store.events(institute, case=case, comments=True)) == []


@pytest.mark.parametrize("content", ["", "   ", None])
def test_comment_finding_empty(app, institute_obj, case_obj, content):
    """Test that an empty comment is not saved."""
    with app.test_client() as client:
        _login(client)
        data = {"finding_id": _finding_id(case_obj, "paraphase")}
        if content is not None:
            data["content"] = content

        resp = client.post(_url("findings.comment_finding", institute_obj, case_obj), data=data)

        assert resp.status_code == 302
        assert store.event_collection.count_documents({"verb": "comment"}) == 0


def test_comment_finding_not_in_case(app, institute_obj, case_obj):
    """Test that a finding the case does not contain, and that is not pinned, can not be commented."""
    with app.test_client() as client:
        _login(client)
        resp = client.post(
            _url("findings.comment_finding", institute_obj, case_obj),
            data={"finding_id": "paraphase|NOT_A_REGION", "content": "hello"},
        )
        assert resp.status_code == 404
        assert store.event_collection.count_documents({"verb": "comment"}) == 0


def test_unknown_case_is_not_found(app, institute_obj):
    """Test that findings of a case that does not exist can not be pinned."""
    with app.test_client() as client:
        _login(client)
        resp = client.post(
            url_for(
                "findings.pin_finding",
                institute_id=institute_obj["internal_id"],
                case_name="no_such_case",
            ),
            data={"finding_id": "paraphase|x"},
        )
        assert resp.status_code == 404


# ---------------------------- pages ----------------------------


def test_dark_regions_page_has_pin_buttons(app, institute_obj, case_obj):
    """Test that the dark regions page offers pin buttons for SMN and for each region."""
    with app.test_client() as client:
        _login(client)
        paraphase_id = _finding_id(case_obj, "paraphase")
        smn_id = _finding_id(case_obj, "smn")

        resp = client.get(_unfiltered_dark_regions_url(institute_obj, case_obj))

        assert resp.status_code == 200
        pin_url = _url("findings.pin_finding", institute_obj, case_obj)
        assert f'formaction="{pin_url}"'.encode() in resp.data
        assert f'value="{paraphase_id}"'.encode() in resp.data
        assert f'value="{smn_id}"'.encode() in resp.data


def test_dark_regions_page_shows_pinned_state(app, institute_obj, case_obj):
    """Test that a pinned finding is shown as pinned, with a button to unpin it."""
    with app.test_client() as client:
        _login(client)
        finding_id = _finding_id(case_obj, "paraphase")
        client.post(
            _url("findings.pin_finding", institute_obj, case_obj), data={"finding_id": finding_id}
        )

        resp = client.get(_unfiltered_dark_regions_url(institute_obj, case_obj))

        assert resp.status_code == 200
        unpin_url = _url("findings.unpin_finding", institute_obj, case_obj)
        assert f'formaction="{unpin_url}"'.encode() in resp.data
        assert b"Pinned" in resp.data


def test_smn_has_one_pin_button_for_the_case(app, institute_obj, case_obj):
    """Test that SMN copy number is pinned once for the case, not once per sample.

    Like variants, findings are pinned at case level. The button is outside the form of the
    individuals table, since browsers drop a form that is nested in another form.
    """
    with app.test_client() as client:
        _login(client)
        smn_id = _finding_id(case_obj, "smn")
        assert smn_id == "smn|cn"

        html = client.get(_unfiltered_dark_regions_url(institute_obj, case_obj)).data.decode()

        # THEN there is a single SMN pin button
        assert html.count(f'value="{smn_id}"') == 1
        # AND it is not in the individuals table, which is wrapped in a form
        button_start = html.index(f'value="{smn_id}"')
        table_form_start = html.index(_url("cases.update_individual", institute_obj, case_obj))
        assert html.index("</form>", table_form_start) < button_start


def test_case_page_without_pins_has_no_findings_panel(app, institute_obj, case_obj):
    """Test that the case page stays as before when nothing is pinned."""
    with app.test_client() as client:
        _login(client)
        resp = client.get(_url("cases.case", institute_obj, case_obj))
        assert resp.status_code == 200
        assert b"Findings pinned" not in resp.data


def test_case_page_shows_pinned_findings_and_comments(app, institute_obj, case_obj):
    """Test that the case page lists pinned findings with their comments."""
    with app.test_client() as client:
        _login(client)
        finding_id = _finding_id(case_obj, "paraphase")
        client.post(
            _url("findings.pin_finding", institute_obj, case_obj), data={"finding_id": finding_id}
        )
        client.post(
            _url("findings.comment_finding", institute_obj, case_obj),
            data={"finding_id": finding_id, "content": "a distinctive comment text"},
        )

        resp = client.get(_url("cases.case", institute_obj, case_obj))

        assert resp.status_code == 200
        assert b"Findings pinned (1)" in resp.data
        assert b"a distinctive comment text" in resp.data
        comment_url = _url("findings.comment_finding", institute_obj, case_obj)
        assert f'action="{comment_url}"'.encode() in resp.data


def test_case_page_shows_changed_pin(app, institute_obj, case_obj):
    """Test that a pin whose data changed since pinning is flagged on the case page."""
    with app.test_client() as client:
        _login(client)
        finding_id = _finding_id(case_obj, "smn")
        client.post(
            _url("findings.pin_finding", institute_obj, case_obj), data={"finding_id": finding_id}
        )
        # WHEN the case data of one sample changes, as when a case is reloaded with a new result
        store.case_collection.update_one(
            {"_id": case_obj["_id"]}, {"$set": {"individuals.0.smn1_cn": 99}}
        )

        resp = client.get(_url("cases.case", institute_obj, case_obj))

        assert resp.status_code == 200
        assert b"Changed since pinned" in resp.data
