"""Tests of finding events against a real MongoDB.

Pinning relies on MongoDB matching and updating the case document in one atomic operation, with a
query on a field of the array that is updated. That is what the other finding tests, which use
mongomock, can not show, so the behaviour is checked here with the real thing, including from
several threads at once.
"""

from concurrent.futures import ThreadPoolExecutor
from threading import Barrier

from scout.build.finding import build_finding

LINK = "/cust000/643594/sma"
THREADS = 8


def _setup(adapter, institute_obj, case_obj, user_obj):
    adapter.institute_collection.insert_one(institute_obj)
    adapter.case_collection.insert_one(case_obj)
    adapter.user_collection.insert_one(user_obj)


def _pinned_ids(adapter, case_obj):
    return [pinned["finding_id"] for pinned in adapter.case(case_obj["_id"])["pinned_findings"]]


def _run_in_parallel(function, arguments):
    """Call function with each of the arguments from separate threads, starting together."""
    barrier = Barrier(len(arguments))

    def synchronized(argument):
        barrier.wait()
        return function(argument)

    with ThreadPoolExecutor(max_workers=len(arguments)) as executor:
        return list(executor.map(synchronized, arguments))


def test_pin_finding_twice_real_db(real_adapter, institute_obj, case_obj, user_obj):
    """Test that pinning a pinned finding adds neither a second pin nor more events."""
    adapter = real_adapter
    _setup(adapter, institute_obj, case_obj, user_obj)
    finding = build_finding("paraphase", "pms2", label="Paraphase PMS2")

    adapter.pin_finding(institute_obj, case_obj, user_obj, LINK, finding)
    updated_case = adapter.pin_finding(institute_obj, case_obj, user_obj, LINK, finding)

    assert [pinned["finding_id"] for pinned in updated_case["pinned_findings"]] == [
        finding["finding_id"]
    ]
    assert adapter.event_collection.count_documents({}) == 2


def test_pin_and_unpin_findings_real_db(real_adapter, institute_obj, case_obj, user_obj):
    """Test pinning several findings and unpinning one of them, on a real database."""
    adapter = real_adapter
    _setup(adapter, institute_obj, case_obj, user_obj)
    keep = build_finding("smn", "cn", label="SMN", sample="s1")
    remove = build_finding("paraphase", "pms2", label="Paraphase PMS2")
    for finding in (keep, remove):
        adapter.pin_finding(institute_obj, case_obj, user_obj, LINK, finding)

    updated_case = adapter.unpin_finding(institute_obj, case_obj, user_obj, LINK, remove)

    assert [pinned["finding_id"] for pinned in updated_case["pinned_findings"]] == [
        keep["finding_id"]
    ]
    assert adapter.event_collection.count_documents({"verb": "unpin_finding"}) == 2


def test_unpin_finding_not_pinned_real_db(real_adapter, institute_obj, case_obj, user_obj):
    """Test that unpinning a finding that is not pinned changes nothing and creates no events."""
    adapter = real_adapter
    _setup(adapter, institute_obj, case_obj, user_obj)
    finding = build_finding("paraphase", "pms2", label="Paraphase PMS2")

    updated_case = adapter.unpin_finding(institute_obj, case_obj, user_obj, LINK, finding)

    assert updated_case["_id"] == case_obj["_id"]
    assert not updated_case.get("pinned_findings")
    assert adapter.event_collection.count_documents({}) == 0


def test_simultaneous_pins_of_the_same_finding(real_adapter, institute_obj, case_obj, user_obj):
    """Test that simultaneous pins of one finding give one pin and one set of events.

    This is what a double click, or two users, can cause.
    """
    adapter = real_adapter
    _setup(adapter, institute_obj, case_obj, user_obj)
    finding = build_finding("paraphase", "pms2", label="Paraphase PMS2")

    _run_in_parallel(
        lambda _: adapter.pin_finding(institute_obj, case_obj, user_obj, LINK, finding),
        range(THREADS),
    )

    assert _pinned_ids(adapter, case_obj) == [finding["finding_id"]]
    # Only the request that pinned it creates events: one for the finding, one for the case
    assert adapter.event_collection.count_documents({"verb": "pin_finding"}) == 2


def test_simultaneous_pins_of_different_findings(real_adapter, institute_obj, case_obj, user_obj):
    """Test that findings pinned at the same time are all kept, so no pin is lost."""
    adapter = real_adapter
    _setup(adapter, institute_obj, case_obj, user_obj)
    findings = [
        build_finding("smn", "cn", label=f"SMN sample {number}", sample=f"sample_{number}")
        for number in range(THREADS)
    ]

    _run_in_parallel(
        lambda finding: adapter.pin_finding(institute_obj, case_obj, user_obj, LINK, finding),
        findings,
    )

    assert sorted(_pinned_ids(adapter, case_obj)) == sorted(
        finding["finding_id"] for finding in findings
    )


def test_pinned_findings_survive_case_update_real_db(
    real_adapter, institute_obj, case_obj, user_obj
):
    """Test that pinned findings are kept when the case is updated, on a real database."""
    adapter = real_adapter
    _setup(adapter, institute_obj, case_obj, user_obj)
    finding = build_finding("paraphase", "pms2", label="Paraphase PMS2")
    adapter.pin_finding(institute_obj, case_obj, user_obj, LINK, finding)

    updated_case = adapter.update_case(case_obj)

    assert [pinned["finding_id"] for pinned in updated_case["pinned_findings"]] == [
        finding["finding_id"]
    ]
