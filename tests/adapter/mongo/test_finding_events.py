from scout.build.finding import build_finding

LINK = "/cust000/643594/sma"


def _setup(adapter, institute_obj, case_obj, user_obj):
    """Insert the documents the finding events refer to."""
    adapter.institute_collection.insert_one(institute_obj)
    adapter.case_collection.insert_one(case_obj)
    adapter.user_collection.insert_one(user_obj)


def _paraphase_finding():
    return build_finding(
        "paraphase", "pms2", label="Paraphase PMS2", snapshot={"status": "pathological"}
    )


def test_pin_finding(adapter, institute_obj, case_obj, user_obj):
    """Test pinning a finding."""
    _setup(adapter, institute_obj, case_obj, user_obj)
    # GIVEN a case with no pinned findings
    assert not adapter.case(case_obj["_id"]).get("pinned_findings")

    # WHEN pinning a finding
    finding = _paraphase_finding()
    updated_case = adapter.pin_finding(institute_obj, case_obj, user_obj, LINK, finding)

    # THEN it is saved in the case, together with who pinned it and when
    assert len(updated_case["pinned_findings"]) == 1
    pinned = updated_case["pinned_findings"][0]
    for key, value in finding.items():
        assert pinned[key] == value
    assert pinned["pinned_by"] == user_obj["_id"]
    assert pinned["pinned_at"]
    assert adapter.case(case_obj["_id"])["pinned_findings"] == [pinned]


def test_pin_finding_is_not_a_suspect(adapter, institute_obj, case_obj, user_obj):
    """Test that findings are kept apart from suspects, which hold variant ids only."""
    _setup(adapter, institute_obj, case_obj, user_obj)
    finding = _paraphase_finding()
    updated_case = adapter.pin_finding(institute_obj, case_obj, user_obj, LINK, finding)
    assert not updated_case.get("suspects")


def test_pin_finding_creates_finding_and_case_events(adapter, institute_obj, case_obj, user_obj):
    """Test that pinning creates an event for the finding, and one for the case activity."""
    _setup(adapter, institute_obj, case_obj, user_obj)
    finding = _paraphase_finding()

    # WHEN pinning a finding
    adapter.pin_finding(institute_obj, case_obj, user_obj, LINK, finding)

    # THEN there is one finding event and one case event
    events = list(adapter.event_collection.find())
    assert sorted(event["category"] for event in events) == ["case", "finding"]
    for event in events:
        assert event["verb"] == "pin_finding"
        assert event["finding_id"] == finding["finding_id"]
        assert event["subject"] == finding["label"]
        assert event["variant_id"] is None
        assert event["link"] == LINK


def test_pin_finding_twice_is_idempotent(adapter, institute_obj, case_obj, user_obj):
    """Test that pinning an already pinned finding adds neither a second pin nor more events."""
    _setup(adapter, institute_obj, case_obj, user_obj)
    finding = _paraphase_finding()
    adapter.pin_finding(institute_obj, case_obj, user_obj, LINK, finding)

    # WHEN pinning it again
    updated_case = adapter.pin_finding(institute_obj, case_obj, user_obj, LINK, finding)

    # THEN there is still one pin, and the case is returned
    assert updated_case["_id"] == case_obj["_id"]
    assert len(updated_case["pinned_findings"]) == 1
    # AND no further events
    assert adapter.event_collection.count_documents({}) == 2


def test_pin_several_findings(adapter, institute_obj, case_obj, user_obj):
    """Test that findings of different types, and of the same type for different samples, coexist."""
    _setup(adapter, institute_obj, case_obj, user_obj)
    findings = [
        build_finding("paraphase", "pms2", label="Paraphase PMS2"),
        build_finding("smn", "smn1", label="SMN1 sample 1", sample="s1"),
        build_finding("smn", "smn1", label="SMN1 sample 2", sample="s2"),
        build_finding("brand_new_type", "x", label="A type the adapter has never heard of"),
    ]
    for finding in findings:
        updated_case = adapter.pin_finding(institute_obj, case_obj, user_obj, LINK, finding)

    assert [pinned["finding_id"] for pinned in updated_case["pinned_findings"]] == [
        finding["finding_id"] for finding in findings
    ]


def test_unpin_finding(adapter, institute_obj, case_obj, user_obj):
    """Test unpinning a finding."""
    _setup(adapter, institute_obj, case_obj, user_obj)
    keep = build_finding("smn", "smn1", label="SMN1", sample="s1")
    remove = _paraphase_finding()
    adapter.pin_finding(institute_obj, case_obj, user_obj, LINK, keep)
    adapter.pin_finding(institute_obj, case_obj, user_obj, LINK, remove)

    # WHEN unpinning one of them
    updated_case = adapter.unpin_finding(institute_obj, case_obj, user_obj, LINK, remove)

    # THEN only the other one is left
    assert [pinned["finding_id"] for pinned in updated_case["pinned_findings"]] == [
        keep["finding_id"]
    ]
    # AND unpin events were created for the finding and the case activity
    unpin_events = list(adapter.event_collection.find({"verb": "unpin_finding"}))
    assert sorted(event["category"] for event in unpin_events) == ["case", "finding"]


def test_unpin_finding_not_pinned(adapter, institute_obj, case_obj, user_obj):
    """Test that unpinning a finding that is not pinned changes nothing and creates no events."""
    _setup(adapter, institute_obj, case_obj, user_obj)

    finding = _paraphase_finding()
    updated_case = adapter.unpin_finding(institute_obj, case_obj, user_obj, LINK, finding)

    assert updated_case["_id"] == case_obj["_id"]
    assert not updated_case.get("pinned_findings")
    assert adapter.event_collection.count_documents({}) == 0


def test_comment_finding(adapter, institute_obj, case_obj, user_obj):
    """Test commenting a finding."""
    _setup(adapter, institute_obj, case_obj, user_obj)
    finding = _paraphase_finding()

    # WHEN commenting a finding that is not pinned
    comment = adapter.comment_finding(
        institute_obj, case_obj, user_obj, LINK, finding, content="Looks real in IGV"
    )

    # THEN a specific comment event is saved for the finding
    saved = adapter.event_collection.find_one({"_id": comment["_id"]})
    assert saved["category"] == "finding"
    assert saved["verb"] == "comment"
    assert saved["level"] == "specific"
    assert saved["content"] == "Looks real in IGV"
    assert saved["finding_id"] == finding["finding_id"]
    assert saved["subject"] == finding["label"]


def test_finding_comments_not_among_case_comments(adapter, institute_obj, case_obj, user_obj):
    """Test that finding comments do not leak into the comments shown for the case."""
    _setup(adapter, institute_obj, case_obj, user_obj)
    adapter.comment_finding(
        institute_obj, case_obj, user_obj, LINK, _paraphase_finding(), content="finding comment"
    )
    adapter.comment(institute_obj, case_obj, user_obj, LINK, content="case comment")

    case_comments = list(adapter.events(institute_obj, case=case_obj, comments=True))

    assert [comment["content"] for comment in case_comments] == ["case comment"]


def test_pin_events_in_case_activity_only_once(adapter, institute_obj, case_obj, user_obj):
    """Test that a pin shows up once in the case activity, while finding history is separate."""
    _setup(adapter, institute_obj, case_obj, user_obj)
    finding = _paraphase_finding()
    adapter.pin_finding(institute_obj, case_obj, user_obj, LINK, finding)
    adapter.comment_finding(institute_obj, case_obj, user_obj, LINK, finding, content="note")

    activity = list(adapter.events(institute_obj, case=case_obj))

    assert [event["verb"] for event in activity] == ["pin_finding"]


def test_finding_events(adapter, institute_obj, case_obj, user_obj):
    """Test fetching the events of findings, for all findings, one finding, or comments only."""
    _setup(adapter, institute_obj, case_obj, user_obj)
    pms2 = _paraphase_finding()
    smn = build_finding("smn", "smn1", label="SMN1", sample="s1")
    adapter.pin_finding(institute_obj, case_obj, user_obj, LINK, pms2)
    adapter.comment_finding(institute_obj, case_obj, user_obj, LINK, pms2, content="on pms2")
    adapter.comment_finding(institute_obj, case_obj, user_obj, LINK, smn, content="on smn")

    # All finding events for the case: pin + two comments, no case-category copy
    assert len(list(adapter.finding_events(institute_obj, case_obj))) == 3
    # Restricted to one finding
    pms2_id = pms2["finding_id"]
    pms2_events = list(adapter.finding_events(institute_obj, case_obj, finding_id=pms2_id))
    assert {event["finding_id"] for event in pms2_events} == {pms2_id}
    assert len(pms2_events) == 2
    # Restricted to comments for one finding
    pms2_comments = list(
        adapter.finding_events(institute_obj, case_obj, finding_id=pms2_id, comments=True)
    )
    assert [comment["content"] for comment in pms2_comments] == ["on pms2"]


def test_finding_comment_can_be_updated(adapter, institute_obj, case_obj, user_obj):
    """Test that the generic comment update, which works on the event id, handles finding comments."""
    _setup(adapter, institute_obj, case_obj, user_obj)
    comment = adapter.comment_finding(
        institute_obj, case_obj, user_obj, LINK, _paraphase_finding(), content="first"
    )

    adapter.update_comment(comment["_id"], "second")

    saved = adapter.event_collection.find_one({"_id": comment["_id"]})
    assert saved["content"] == "second"
    assert saved["category"] == "finding"


def test_pinned_findings_survive_case_update(adapter, institute_obj, case_obj, user_obj):
    """Test that pinned findings are kept when the case is updated, e.g. when reloaded."""
    _setup(adapter, institute_obj, case_obj, user_obj)
    finding = _paraphase_finding()
    adapter.pin_finding(institute_obj, case_obj, user_obj, LINK, finding)

    # WHEN the case is updated with data that knows nothing about pinned findings
    updated_case = adapter.update_case(case_obj)

    # THEN the pinned finding is still there
    assert [pinned["finding_id"] for pinned in updated_case["pinned_findings"]] == [
        finding["finding_id"]
    ]
