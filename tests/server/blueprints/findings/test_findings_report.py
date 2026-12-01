import json

from flask import url_for

from scout.server.extensions import store
from scout.utils.findings import available_findings


def _args(institute_obj, case_obj):
    return dict(institute_id=institute_obj["internal_id"], case_name=case_obj["display_name"])


def _finding_id(case_obj, finding_type):
    findings = available_findings(store.case(case_obj["_id"]), finding_type)
    assert findings, f"the test case has no {finding_type} findings"
    return findings[0]["finding_id"]


def _pin(client, institute_obj, case_obj, finding_id):
    client.post(
        url_for("findings.pin_finding", **_args(institute_obj, case_obj)),
        data={"finding_id": finding_id},
    )


def _report(client, institute_obj, case_obj):
    resp = client.get(url_for("cases.case_report", **_args(institute_obj, case_obj)))
    assert resp.status_code == 200
    return resp.data.decode()


def test_report_without_pinned_findings(app, institute_obj, case_obj):
    """Test that the report is unchanged for a case with no pinned findings."""
    with app.test_client() as client:
        client.get(url_for("auto_login"))

        html = _report(client, institute_obj, case_obj)

        assert "Pinned Findings" not in html
        # AND the section for pinned variants is still there
        assert "Pinned Variants" in html


def test_report_shows_pinned_findings_and_comments(app, institute_obj, case_obj):
    """Test that pinned findings are in the report, with what is known about them and comments."""
    with app.test_client() as client:
        client.get(url_for("auto_login"))
        paraphase_id = _finding_id(case_obj, "paraphase")
        smn_id = _finding_id(case_obj, "smn")
        _pin(client, institute_obj, case_obj, paraphase_id)
        _pin(client, institute_obj, case_obj, smn_id)
        client.post(
            url_for("findings.comment_finding", **_args(institute_obj, case_obj)),
            data={"finding_id": paraphase_id, "content": "a distinctive report comment"},
        )
        case = store.case(case_obj["_id"])
        pinned = {finding["finding_id"]: finding for finding in case["pinned_findings"]}

        html = _report(client, institute_obj, case_obj)

        assert "Pinned Findings" in html
        for finding in pinned.values():
            assert finding["label"] in html
        assert "Paraphase dark region" in html
        assert "SMN copy number" in html
        assert "a distinctive report comment" in html
        # AND nothing is flagged as changed, as the data is as when pinned
        assert "Changed since pinned" not in html
        assert "As pinned:" not in html


def test_report_shows_that_a_pinned_finding_changed(app, institute_obj, case_obj):
    """Test that the report says so if a finding differs from when it was pinned."""
    with app.test_client() as client:
        client.get(url_for("auto_login"))
        finding_id = _finding_id(case_obj, "smn")
        _pin(client, institute_obj, case_obj, finding_id)
        sample = finding_id.split("|")[2]
        store.case_collection.update_one(
            {"_id": case_obj["_id"], "individuals.individual_id": sample},
            {"$set": {"individuals.$.smn1_cn": 99}},
        )

        html = _report(client, institute_obj, case_obj)

        assert "Changed since pinned" in html
        # AND the data as pinned is shown next to the current data
        assert "As pinned:" in html
        assert "SMN1 CN 99" in html


def test_report_shows_pins_that_left_the_case_data_or_are_of_unknown_type(
    app, institute_obj, case_obj
):
    """Test that the report keeps what it knows about pins that can not be checked."""
    with app.test_client() as client:
        client.get(url_for("auto_login"))
        store.case_collection.update_one(
            {"_id": case_obj["_id"]},
            {
                "$set": {
                    "pinned_findings": [
                        {
                            "finding_id": "paraphase|GONE",
                            "type": "paraphase",
                            "key": "GONE",
                            "sample": None,
                            "label": "Paraphase GONE",
                            "snapshot": {"status": "pathological", "per_sample": {"a": "normal"}},
                        },
                        {
                            "finding_id": "future|x",
                            "type": "future",
                            "key": "x",
                            "sample": None,
                            "label": "A finding from the future",
                            "snapshot": {},
                        },
                    ]
                }
            },
        )

        html = _report(client, institute_obj, case_obj)
        # Compare what a reader sees: the browser collapses the whitespace of the template
        text = " ".join(html.split())

        assert "Paraphase GONE" in text
        assert "Not in current data" in text
        assert "Not available in the current case data" in text
        # AND the data as pinned is shown, including per sample values
        assert "status: pathological" in text
        assert "a=normal" in text
        assert "A finding from the future" in text
        assert "Unknown type" in text


def test_api_case_report_includes_findings(app, institute_obj, case_obj):
    """Test that the report data returned as json includes the pinned findings and comments."""
    with app.test_client() as client:
        client.get(url_for("auto_login"))
        finding_id = _finding_id(case_obj, "paraphase")
        _pin(client, institute_obj, case_obj, finding_id)
        client.post(
            url_for("findings.comment_finding", **_args(institute_obj, case_obj)),
            data={"finding_id": finding_id, "content": "json comment"},
        )

        resp = client.get(url_for("cases.api_case_report", **_args(institute_obj, case_obj)))

        assert resp.status_code == 200
        findings = json.loads(resp.data)["data"]["findings"]
        assert [finding["finding_id"] for finding in findings] == [finding_id]
        assert findings[0]["state"] == "current"
        assert [comment["content"] for comment in findings[0]["comments"]] == ["json comment"]
