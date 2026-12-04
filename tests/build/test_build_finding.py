import pytest

from scout.build.finding import (
    FINDING_ID_SEPARATOR,
    build_finding,
    build_finding_id,
    parse_finding_id,
)


def test_build_finding_id():
    """Test that the finding id is made of type and key."""
    # GIVEN a finding type and a key
    # WHEN building the id
    finding_id = build_finding_id("paraphase", "pms2")
    # THEN the id joins them with the separator
    assert finding_id == "paraphase|pms2"


def test_build_finding_id_is_stable():
    """Test that the same input gives the same id, which is what lets pins survive reloads."""
    assert build_finding_id("smn", "cn") == build_finding_id("smn", "cn")


def test_build_finding_id_has_no_sample():
    """Test that findings are case level, like variants: an id can not name a sample."""
    with pytest.raises(TypeError):
        build_finding_id("smn", "cn", "sample_1")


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


def test_build_finding():
    """Test building a finding."""
    # GIVEN a snapshot
    snapshot = {"status": "pathological"}
    # WHEN building a finding
    finding = build_finding("paraphase", "pms2", label="Paraphase PMS2", snapshot=snapshot)
    # THEN all the fields are set, and there is no sample
    assert finding == {
        "finding_id": "paraphase|pms2",
        "type": "paraphase",
        "key": "pms2",
        "label": "Paraphase PMS2",
        "snapshot": snapshot,
    }


def test_build_finding_defaults_to_empty_snapshot():
    """Test that the snapshot defaults to an empty dict."""
    finding = build_finding("smn", "cn", label="SMN copy number")
    assert finding["snapshot"] == {}


def test_build_finding_optional_fields():
    """Test that subtype, genes and position are stored, but are not part of the id."""
    position = {"build": "38", "chromosome": "5", "start": 100, "end": 200}
    finding = build_finding(
        "omics_outlier",
        "expression",
        label="Outlier",
        subtype="expression",
        hgnc_ids=[20, 10, 20],
        position=position,
    )
    assert finding["finding_id"] == "omics_outlier|expression"
    assert finding["subtype"] == "expression"
    assert finding["hgnc_ids"] == [10, 20]
    assert finding["position"] == position


def test_build_finding_omits_unset_optional_fields():
    """Test that fields that are not given are left out of the finding."""
    finding = build_finding("smn", "cn", label="SMN", hgnc_ids=[])
    assert not {"subtype", "hgnc_ids", "position"} & set(finding)


@pytest.mark.parametrize(
    "field, value",
    [("subtype", ""), ("hgnc_ids", ["SMN1"]), ("hgnc_ids", [True]), ("position", "chr5")],
)
def test_build_finding_invalid_optional_fields(field, value):
    """Test that malformed optional fields are rejected."""
    with pytest.raises(ValueError):
        build_finding("smn", "cn", label="x", **{field: value})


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
    "finding_type, key",
    [("paraphase", "pms2"), ("smn", "cn"), ("optical_mapping", "chr4")],
)
def test_parse_finding_id_round_trip(finding_type, key):
    """Test that parsing gives back the parts the id was built from."""
    finding_id = build_finding_id(finding_type, key)
    assert parse_finding_id(finding_id) == (finding_type, key)


@pytest.mark.parametrize(
    "bad_id",
    [
        "",
        "nopipe",
        "a|b|c|d",
        "|key",
        "Type|key",
        "type||sample",
        "type|key|",
        "type|",
        # Findings used to be able to name a sample; such ids are no longer valid
        "smn|cn|sample_1",
        None,
        5,
    ],
)
def test_parse_finding_id_malformed(bad_id):
    """Test that ids that could not have been built are rejected."""
    with pytest.raises(ValueError):
        parse_finding_id(bad_id)
