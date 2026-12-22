from copy import deepcopy

import pytest

from scout.utils.findings import (
    FINDING_TYPES,
    STATE_CHANGED,
    STATE_CURRENT,
    STATE_MISSING,
    STATE_UNKNOWN_TYPE,
    FindingType,
    available_findings,
    finding_from_case,
    finding_state,
    get_finding_type,
    register_finding_type,
)
from scout.utils.findings import registry as registry_module
from scout.utils.findings import resolve_finding
from scout.utils.findings.paraphase import case_level_status, region_entries


@pytest.fixture
def findings_case():
    """A trio-like case with SMN data and Paraphase regions, as plain dictionaries."""
    return {
        "_id": "internal_id",
        "smn_tsv": "/path/to/smn.tsv",
        "paraphrase": "/path/to/paraphase.json",
        "individuals": [
            {
                "individual_id": "proband",
                "display_name": "Proband",
                "phenotype": 2,
                "is_sma": False,
                "is_sma_carrier": True,
                "smn1_cn": 1,
                "smn2_cn": 2,
                "smn2delta78_cn": None,
                "smn_27134_cn": 0,
                "paraphrase": {
                    "PMS2": {
                        "status": "pathological",
                        "status_matches": [{"status": "pathological", "reason": "Fusions called"}],
                    },
                    "GBA": {"status": "normal"},
                },
            },
            {
                "individual_id": "mother",
                "display_name": "Mother",
                "phenotype": 1,
                "is_sma": False,
                "is_sma_carrier": False,
                "smn1_cn": 2,
                "smn2_cn": 2,
                "smn2delta78_cn": 0,
                "smn_27134_cn": 0,
                "paraphrase": {"PMS2": {"status": "intermediate"}, "GBA": {"status": "normal"}},
            },
        ],
    }


# ---------------------------- registry ----------------------------


def test_built_in_types_are_registered():
    """Test that the SMN and Paraphase types are available."""
    assert {"smn", "paraphase"} <= set(FINDING_TYPES)
    assert get_finding_type("smn").name == "smn"
    assert get_finding_type("paraphase").name == "paraphase"


def test_get_unknown_finding_type():
    """Test that asking for a type that is not registered gives None."""
    assert get_finding_type("no_such_type") is None


def _resolve_ogm(case_obj, key):
    """Resolve a made-up optical mapping finding from a list of keys in the case."""
    if key not in case_obj.get("ogm", []):
        return None
    return {
        "label": f"OGM {key}",
        "status": "ok",
        "summary": "a new kind of finding",
        "snapshot": {"key": key},
    }


def _ogm_keys(case_obj):
    return list(case_obj.get("ogm", []))


def _new_type(name="optical_mapping"):
    return FindingType(name=name, title="Optical mapping", resolve=_resolve_ogm, keys=_ogm_keys)


def test_register_duplicate_type(monkeypatch):
    """Test that a name can only be registered once."""
    monkeypatch.setattr(registry_module, "FINDING_TYPES", {})
    register_finding_type(_new_type())
    with pytest.raises(ValueError):
        register_finding_type(_new_type())


@pytest.mark.parametrize("bad_name", ["", "Has Caps", "1abc", "a|b"])
def test_register_invalid_name(monkeypatch, bad_name):
    """Test that a type name has to be a valid slug."""
    monkeypatch.setattr(registry_module, "FINDING_TYPES", {})
    with pytest.raises(ValueError):
        register_finding_type(_new_type(bad_name))


def test_new_type_works_without_changes_elsewhere(monkeypatch, findings_case):
    """Test that a type registered later is usable through the generic functions.

    This is what makes the design forward compatible: new types need no change to the registry
    functions, the builder, or the code that lists, builds and compares findings.
    """
    monkeypatch.setattr(registry_module, "FINDING_TYPES", {})
    register_finding_type(_new_type())
    findings_case["ogm"] = ["chr4_fshd"]

    finding = finding_from_case(findings_case, "optical_mapping", "chr4_fshd")
    assert finding["finding_id"] == "optical_mapping|chr4_fshd"
    assert finding["label"] == "OGM chr4_fshd"

    assert [f["finding_id"] for f in available_findings(findings_case)] == [
        "optical_mapping|chr4_fshd"
    ]
    assert finding_state(findings_case, finding) == STATE_CURRENT
    findings_case["ogm"] = []
    assert finding_state(findings_case, finding) == STATE_MISSING


# ---------------------------- SMN ----------------------------


def test_resolve_smn(findings_case):
    """Test reading the SMN finding, one for the case with the values of each sample."""
    state = resolve_finding(findings_case, "smn", "cn")

    assert state["label"] == "SMN copy number"
    # The status is the most severe of the samples: the proband is a carrier
    assert state["status"] == "carrier"
    assert state["snapshot"] == {
        "status": "carrier",
        "per_sample": {
            "proband": {
                "status": "carrier",
                "smn1_cn": 1,
                "smn2_cn": 2,
                "smn2delta78_cn": None,
                "smn_27134_cn": 0,
            },
            "mother": {
                "status": "normal",
                "smn1_cn": 2,
                "smn2_cn": 2,
                "smn2delta78_cn": 0,
                "smn_27134_cn": 0,
            },
        },
    }
    # AND each sample is summarized, with no-calls shown as such, not as the string None
    assert state["summary"] == (
        "Proband (carrier): SMN1 CN 1, SMN2 CN 2, SMN2Δ7-8 CN no-call, g.27134T>G CN 0; "
        "Mother (normal): SMN1 CN 2, SMN2 CN 2, SMN2Δ7-8 CN 0, g.27134T>G CN 0"
    )


@pytest.mark.parametrize(
    "is_sma, is_carrier, expected",
    [
        (True, False, "sma"),
        (True, True, "sma"),
        (False, True, "carrier"),
        (False, False, "normal"),
        (None, None, "unknown"),
        (False, None, "unknown"),
    ],
)
def test_smn_sample_status(findings_case, is_sma, is_carrier, expected):
    """Test the status of a sample derived from the SMA affected and carrier predictions."""
    findings_case["individuals"][0].update(is_sma=is_sma, is_sma_carrier=is_carrier)
    state = resolve_finding(findings_case, "smn", "cn")
    assert state["snapshot"]["per_sample"]["proband"]["status"] == expected


@pytest.mark.parametrize(
    "proband_status, mother_status, expected",
    [
        ((True, False), (False, False), "sma"),
        ((False, False), (False, True), "carrier"),
        ((False, False), (None, None), "normal"),
        ((None, None), (None, None), "unknown"),
    ],
)
def test_smn_status_is_most_severe_of_samples(
    findings_case, proband_status, mother_status, expected
):
    """Test that the status of the finding is the most severe status of any sample."""
    for individual, (is_sma, is_carrier) in zip(
        findings_case["individuals"], (proband_status, mother_status)
    ):
        individual.update(is_sma=is_sma, is_sma_carrier=is_carrier)
    assert resolve_finding(findings_case, "smn", "cn")["status"] == expected


@pytest.mark.parametrize("key", ["smn1", "", "proband"])
def test_resolve_smn_unknown_key(findings_case, key):
    """Test that keys other than the copy number key do not resolve."""
    assert resolve_finding(findings_case, "smn", key) is None


def test_resolve_smn_without_smn_data(findings_case):
    """Test that nothing resolves for a case that has no SMN file."""
    del findings_case["smn_tsv"]
    assert resolve_finding(findings_case, "smn", "cn") is None
    assert available_findings(findings_case, "smn") == []


def test_resolve_smn_without_individuals(findings_case):
    """Test that a case with an SMN file but no individuals has no SMN finding."""
    findings_case["individuals"] = []
    assert resolve_finding(findings_case, "smn", "cn") is None
    assert available_findings(findings_case, "smn") == []


def test_available_smn_findings_one_per_case(findings_case):
    """Test that there is a single SMN finding for the case, not one per individual."""
    available = available_findings(findings_case, "smn")
    assert [f["finding_id"] for f in available] == ["smn|cn"]
    assert [f["status"] for f in available] == ["carrier"]
    assert "sample" not in available[0]


# ---------------------------- Paraphase ----------------------------


def test_resolve_paraphase(findings_case):
    """Test reading a Paraphase region, which is case level."""
    state = resolve_finding(findings_case, "paraphase", "PMS2")

    assert state["label"] == "Paraphase PMS2"
    assert state["status"] == "pathological"
    assert state["summary"] == "Status pathological - Fusions called"
    assert state["snapshot"] == {
        "status": "pathological",
        "per_sample": {
            "proband": {"status": "pathological", "affected": True},
            "mother": {"status": "intermediate", "affected": False},
        },
    }


def test_paraphase_status_ignores_unaffected_individuals(findings_case):
    """Test that the case level status comes from affected individuals only, as on the page."""
    # GIVEN that the unaffected mother has the worst status
    findings_case["individuals"][1]["paraphrase"]["GBA"]["status"] = "pathological"
    # THEN the case level status still follows the affected proband
    state = resolve_finding(findings_case, "paraphase", "GBA")
    assert state["status"] == "normal"
    # BUT the per sample statuses are kept in the snapshot
    assert state["snapshot"]["per_sample"]["mother"]["status"] == "pathological"


def test_paraphase_status_without_affected_individual(findings_case):
    """Test that a region can be resolved when no affected individual has a status."""
    findings_case["individuals"][0]["phenotype"] = 1
    state = resolve_finding(findings_case, "paraphase", "PMS2")
    assert state["status"] is None
    assert state["summary"] == "Status unknown"


def test_paraphase_status_unknown_value_is_ignored(findings_case):
    """Test that a status string that is not a known one does not break resolving."""
    findings_case["individuals"][0]["paraphrase"]["GBA"]["status"] = "weird"
    state = resolve_finding(findings_case, "paraphase", "GBA")
    assert state["status"] is None


@pytest.mark.parametrize("key", ["NOPE", "pms2"])
def test_resolve_paraphase_not_in_case(findings_case, key):
    """Test that unknown regions do not resolve, and that region names are case sensitive."""
    assert resolve_finding(findings_case, "paraphase", key) is None


def test_available_paraphase_findings(findings_case):
    """Test that each region is listed once, sorted by name."""
    available = available_findings(findings_case, "paraphase")
    assert [f["finding_id"] for f in available] == ["paraphase|GBA", "paraphase|PMS2"]


def test_individual_without_paraphase_data(findings_case):
    """Test that individuals with no Paraphase data do not break listing and resolving."""
    findings_case["individuals"][1].pop("paraphrase")
    assert list(resolve_finding(findings_case, "paraphase", "PMS2")["snapshot"]["per_sample"]) == [
        "proband"
    ]
    assert len(available_findings(findings_case, "paraphase")) == 2


# ---------------------------- generic functions ----------------------------


def test_finding_from_case(findings_case):
    """Test that a finding built from the case gets label and snapshot from the case data."""
    finding = finding_from_case(findings_case, "paraphase", "PMS2")
    assert finding["finding_id"] == "paraphase|PMS2"
    assert finding["type"] == "paraphase"
    assert finding["label"] == "Paraphase PMS2"
    assert finding["snapshot"]["status"] == "pathological"


@pytest.mark.parametrize(
    "finding_type, key",
    [("no_such_type", "x"), ("paraphase", "NOPE"), ("smn", "smn1")],
)
def test_finding_from_case_not_available(findings_case, finding_type, key):
    """Test that findings the case does not contain can not be built, so can not be pinned."""
    assert finding_from_case(findings_case, finding_type, key) is None


def test_available_findings_of_all_types(findings_case):
    """Test listing the findings of all types, with status and summary for the interface."""
    available = available_findings(findings_case)
    assert {f["type"] for f in available} == {"smn", "paraphase"}
    assert len(available) == 3  # one SMN finding and two Paraphase regions
    assert all("status" in f and "summary" in f for f in available)


def test_available_findings_unknown_type(findings_case):
    """Test that listing an unregistered type gives nothing instead of failing."""
    assert available_findings(findings_case, "no_such_type") == []


def test_finding_state_current(findings_case):
    """Test that a finding is current if the case data is as when it was pinned."""
    finding = finding_from_case(findings_case, "smn", "cn")
    assert finding_state(findings_case, finding) == STATE_CURRENT


def test_finding_state_changed(findings_case):
    """Test that a pin is reported as changed when a reload changes the data."""
    finding = finding_from_case(findings_case, "smn", "cn")
    reloaded_case = deepcopy(findings_case)
    reloaded_case["individuals"][0]["smn1_cn"] = 0
    assert finding_state(reloaded_case, finding) == STATE_CHANGED


def test_finding_state_missing(findings_case):
    """Test that a pin is reported as missing when the data no longer contains the finding."""
    finding = finding_from_case(findings_case, "paraphase", "PMS2")
    reloaded_case = deepcopy(findings_case)
    for individual in reloaded_case["individuals"]:
        individual["paraphrase"].pop("PMS2")
    assert finding_state(reloaded_case, finding) == STATE_MISSING


def test_finding_state_unknown_type(findings_case):
    """Test that a pin of a type this version does not know is reported, and does not fail."""
    pinned = {"finding_id": "future|x", "type": "future", "key": "x", "snapshot": {"a": 1}}
    assert finding_state(findings_case, pinned) == STATE_UNKNOWN_TYPE


def test_available_findings_skips_keys_that_can_not_make_an_id(monkeypatch, findings_case):
    """Test that one odd key in the data does not break listing the findings of a case."""
    monkeypatch.setattr(registry_module, "FINDING_TYPES", {})
    register_finding_type(_new_type())
    findings_case["ogm"] = ["fine", "has|separator"]

    available = available_findings(findings_case)

    assert [finding["finding_id"] for finding in available] == ["optical_mapping|fine"]


def test_built_in_types_link_to_the_dark_regions_page():
    """Test that the built-in types say which page shows them."""
    assert get_finding_type("smn").endpoint == "dark_regions.sma"
    assert get_finding_type("paraphase").endpoint == "dark_regions.sma"


def test_finding_type_endpoint_is_optional():
    """Test that a type does not need a page to be shown on."""
    assert _new_type().endpoint is None


# ---------------------------- Paraphase case level status ----------------------------


def _entries(*individual_entry_pairs):
    """Make (individual, region entry) pairs from (phenotype, entry) tuples."""
    return [
        ({"individual_id": f"ind_{number}", "phenotype": phenotype}, entry)
        for number, (phenotype, entry) in enumerate(individual_entry_pairs)
    ]


def test_case_level_status_most_severe_affected_wins():
    """Test that the most severe status among affected individuals is the case level status."""
    entries = _entries(
        (2, {"status": "intermediate"}),
        (2, {"status": "pathological"}),
        (2, {"status": "normal"}),
    )
    assert case_level_status(entries) == ("pathological", None)


def test_case_level_status_ignores_unaffected_and_unknown():
    """Test that unaffected individuals and status values that are not known do not count."""
    entries = _entries(
        (1, {"status": "pathological"}),
        (0, {"status": "pathological"}),
        (2, {"status": "weird"}),
        (2, {}),
    )
    assert case_level_status(entries) == (None, None)


def test_case_level_status_returns_matches_of_the_deciding_entry():
    """Test that the status matches returned are those of the entry that gave the status."""
    matches = [{"reason": "Fusions called"}]
    entries = _entries(
        (2, {"status": "intermediate", "status_matches": [{"reason": "less severe"}]}),
        (2, {"status": "pathological", "status_matches": matches}),
    )
    assert case_level_status(entries) == ("pathological", matches)


def test_case_level_status_does_not_keep_matches_of_a_less_severe_entry():
    """Test that a more severe entry without matches does not get the matches of a lesser one."""
    entries = _entries(
        (2, {"status": "intermediate", "status_matches": [{"reason": "less severe"}]}),
        (2, {"status": "pathological"}),
    )
    assert case_level_status(entries) == ("pathological", None)


def test_case_level_status_first_of_equal_severity_counts():
    """Test that with equal status the first affected individual decides."""
    first, second = [{"reason": "first"}], [{"reason": "second"}]
    entries = _entries(
        (2, {"status": "intermediate", "status_matches": first}),
        (2, {"status": "intermediate", "status_matches": second}),
    )
    assert case_level_status(entries) == ("intermediate", first)


def test_region_entries_skips_individuals_without_the_region(findings_case):
    """Test that only individuals that have the region, with a dictionary entry, are returned."""
    findings_case["individuals"][1]["paraphrase"]["PMS2"] = "not a dictionary"
    entries = region_entries(findings_case, "PMS2")
    assert [individual["individual_id"] for individual, _ in entries] == ["proband"]
    assert region_entries(findings_case, "NOPE") == []


# ---------------------------- genes and affected status ----------------------------


def test_paraphase_snapshot_keeps_affected_status(findings_case):
    """Test that the snapshot says which samples were affected, as it decides the case status."""
    per_sample = resolve_finding(findings_case, "paraphase", "PMS2")["snapshot"]["per_sample"]
    assert per_sample["proband"] == {"status": "pathological", "affected": True}
    assert per_sample["mother"]["affected"] is False


def test_pin_is_changed_when_affected_status_changes(findings_case):
    """Test that a pin shows as changed if a sample's phenotype changes after pinning."""
    finding = finding_from_case(findings_case, "paraphase", "PMS2")
    pinned = dict(finding)
    assert finding_state(findings_case, pinned) == "current"
    findings_case["individuals"][1]["phenotype"] = 2
    assert finding_state(findings_case, pinned) == "changed"


def test_finding_from_case_without_lookup_has_no_hgnc_ids(findings_case):
    """Test that findings get no HGNC ids unless a lookup is given."""
    assert "hgnc_ids" not in finding_from_case(findings_case, "paraphase", "PMS2")


def test_finding_from_case_looks_up_hgnc_ids(findings_case):
    """Test that the genes of a finding are turned into sorted HGNC ids, skipping unknown genes."""
    known = {"SMN1": 11117, "SMN2": 11118}
    finding = finding_from_case(findings_case, "smn", "cn", hgnc_id_lookup=known.get)
    assert finding["hgnc_ids"] == [11117, 11118]
    assert finding["finding_id"] == "smn|cn"  # the genes are not part of the identity

    finding = finding_from_case(findings_case, "smn", "cn", hgnc_id_lookup={"SMN2": 11118}.get)
    assert finding["hgnc_ids"] == [11118]


def test_unlisted_paraphase_region_has_no_genes(findings_case):
    """Test that a region without a known gene mapping does not guess one."""
    findings_case["individuals"][0]["paraphrase"]["unknown_region"] = {"status": "normal"}
    assert resolve_finding(findings_case, "paraphase", "unknown_region")["genes"] == []
