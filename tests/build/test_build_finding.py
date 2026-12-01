import pytest

from scout.build.finding import (
    FINDING_ID_SEPARATOR,
    build_finding,
    build_finding_id,
    parse_finding_id,
)


def test_build_finding_id_without_sample():
    """Test that the finding id is made of type and key."""
    # GIVEN a finding type and a key
    # WHEN building the id
    finding_id = build_finding_id("paraphase", "pms2")
    # THEN the id joins them with the separator
    assert finding_id == "paraphase|pms2"


def test_build_finding_id_with_sample():
    """Test that a sample specific finding id includes the sample."""
    assert build_finding_id("smn", "smn1", "sample_1") == "smn|smn1|sample_1"


def test_build_finding_id_is_stable():
    """Test that the same input gives the same id, which is what lets pins survive reloads."""
    assert build_finding_id("smn", "smn1", "s1") == build_finding_id("smn", "smn1", "s1")


def test_build_finding_id_sample_distinguishes_findings():
    """Test that different samples give different ids."""
    assert build_finding_id("smn", "smn1", "s1") != build_finding_id("smn", "smn1", "s2")


@pytest.mark.parametrize("new_type", ["optical_mapping", "future_type2", "a"])
def test_build_finding_id_accepts_new_types(new_type):
    """Test that any slug is accepted as type, so new types need no change in the builder."""
    assert build_finding_id(new_type, "key") == f"{new_type}{FINDING_ID_SEPARATOR}key"


@pytest.mark.parametrize("bad_type", ["", "Paraphase", "1abc", "has space", "a|b", None, 5])
def test_build_finding_id_invalid_type(bad_type):
    """Test that a type which is not a lowercase slug is rejected."""
    with pytest.raises(ValueError):
        build_finding_id(bad_type, "key")


@pytest.mark.parametrize("bad_key", ["", None, 5, "a|b"])
def test_build_finding_id_invalid_key(bad_key):
    """Test that an empty, non-string, or separator-containing key is rejected."""
    with pytest.raises(ValueError):
        build_finding_id("paraphase", bad_key)


@pytest.mark.parametrize("bad_sample", ["", 5, "a|b"])
def test_build_finding_id_invalid_sample(bad_sample):
    """Test that a sample, if given, has to be a valid non-empty string."""
    with pytest.raises(ValueError):
        build_finding_id("smn", "smn1", bad_sample)


def test_build_finding():
    """Test building a finding."""
    # GIVEN a snapshot
    snapshot = {"status": "pathological"}
    # WHEN building a finding
    finding = build_finding(
        "paraphase", "pms2", label="Paraphase PMS2", sample=None, snapshot=snapshot
    )
    # THEN all the fields are set
    assert finding == {
        "finding_id": "paraphase|pms2",
        "type": "paraphase",
        "key": "pms2",
        "sample": None,
        "label": "Paraphase PMS2",
        "snapshot": snapshot,
    }


def test_build_finding_defaults_to_empty_snapshot():
    """Test that the snapshot defaults to an empty dict."""
    finding = build_finding("smn", "smn1", label="SMN1", sample="s1")
    assert finding["snapshot"] == {}
    assert finding["sample"] == "s1"


@pytest.mark.parametrize("bad_label", ["", None, 5])
def test_build_finding_invalid_label(bad_label):
    """Test that a finding needs a label to show in the interface and events."""
    with pytest.raises(ValueError):
        build_finding("paraphase", "pms2", label=bad_label)


def test_build_finding_invalid_snapshot():
    """Test that a snapshot which is not a dict is rejected."""
    with pytest.raises(ValueError):
        build_finding("paraphase", "pms2", label="x", snapshot="pathological")


@pytest.mark.parametrize(
    "finding_type, key, sample",
    [("paraphase", "pms2", None), ("smn", "cn", "sample_1"), ("optical_mapping", "chr4", None)],
)
def test_parse_finding_id_round_trip(finding_type, key, sample):
    """Test that parsing gives back the parts the id was built from."""
    finding_id = build_finding_id(finding_type, key, sample)
    assert parse_finding_id(finding_id) == (finding_type, key, sample)


@pytest.mark.parametrize(
    "bad_id",
    ["", "nopipe", "a|b|c|d", "|key", "Type|key", "type||sample", "type|key|", "type|", None, 5],
)
def test_parse_finding_id_malformed(bad_id):
    """Test that ids that could not have been built are rejected."""
    with pytest.raises(ValueError):
        parse_finding_id(bad_id)
