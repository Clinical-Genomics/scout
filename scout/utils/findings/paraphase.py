from typing import Optional

from scout.constants import PHENOTYPE_MAP
from scout.constants.case_tags import PARAPHRASE_STATUS
from scout.utils.findings.registry import FindingType

PARAPHASE_TYPE = "paraphase"

# HGNC symbols of the genes each Paraphase region covers, by lowercase region name. A region
# that is not listed has no genes, as a region name is not always a gene (e.g. rccx).
PARAPHASE_REGION_GENES = {
    "cfh": ["CFH", "CFHR3"],
    "cfhr3": ["CFHR3"],
    "gba": ["GBA1"],
    "f8": ["F8"],
    "hba": ["HBA1", "HBA2"],
    "ikbkg": ["IKBKG"],
    "ncf1": ["NCF1"],
    "neb": ["NEB"],
    "opn1lw": ["OPN1LW", "OPN1MW"],
    "pms2": ["PMS2"],
    "rccx": ["CYP21A2", "TNXB", "C4A", "C4B"],
    "smn1": ["SMN1", "SMN2"],
    "strc": ["STRC"],
}


def region_entries(case_obj: dict, region_name: str) -> list[tuple[dict, dict]]:
    """Return (individual, paraphase region entry) for each individual that has the region."""
    entries = []
    for individual in case_obj.get("individuals", []):
        entry = (individual.get("paraphrase") or {}).get(region_name)
        if isinstance(entry, dict):
            entries.append((individual, entry))
    return entries


def is_affected(individual: dict) -> bool:
    """Return True if the individual has the affected phenotype."""
    return PHENOTYPE_MAP.get(individual.get("phenotype", 0)) == "affected"


def case_level_status(
    entries: list[tuple[dict, dict]],
) -> tuple[Optional[str], Optional[list]]:
    """Return the most severe region status among affected individuals, and why it was given.

    This is the one rule for the status of a region at case level, used both for findings and for
    the dark regions page. When several affected individuals have the most severe status, the
    first one counts.

    Args:
        entries(list): (individual, region entry) pairs, as returned by region_entries

    Returns:
        tuple: the status, or None if no affected individual has a known status for the region, and
            the status_matches list of the entry that gave the status, or None if it has none
    """
    status, status_matches = None, None
    for individual, entry in entries:
        entry_status = entry.get("status")
        if not is_affected(individual) or entry_status not in PARAPHRASE_STATUS:
            continue
        if status is None or PARAPHRASE_STATUS[entry_status] > PARAPHRASE_STATUS[status]:
            status = entry_status
            status_matches = entry.get("status_matches") or None
    return status, status_matches


def _reason(status_matches: Optional[list]) -> Optional[str]:
    """Return the reason of the first status match, if it has one."""
    if status_matches and isinstance(status_matches[0], dict):
        return status_matches[0].get("reason")
    return None


def resolve_paraphase(case_obj: dict, key: str) -> Optional[dict]:
    """Read a Paraphase region from the case data, as one finding at case level."""
    entries = region_entries(case_obj, key)
    if not entries:
        return None

    status, status_matches = case_level_status(entries)
    reason = _reason(status_matches)
    # Whether a sample is affected decides the case level status, so it is kept with the status
    per_sample = {
        individual["individual_id"]: {
            "status": entry.get("status"),
            "affected": is_affected(individual),
        }
        for individual, entry in entries
    }
    summary = f"Status {status or 'unknown'}"
    if reason:
        summary += f" - {reason}"
    return {
        "label": f"Paraphase {key.upper()}",
        "status": status,
        "summary": summary,
        "snapshot": {"status": status, "per_sample": per_sample},
        "genes": PARAPHASE_REGION_GENES.get(key.lower(), []),
    }


def paraphase_keys(case_obj: dict) -> list[str]:
    """List the Paraphase regions in the case data, sorted by name."""
    region_names = set()
    for individual in case_obj.get("individuals", []):
        region_names.update(individual.get("paraphrase") or {})
    return sorted(region_names)


PARAPHASE_FINDING_TYPE = FindingType(
    name=PARAPHASE_TYPE,
    title="Paraphase dark region",
    resolve=resolve_paraphase,
    keys=paraphase_keys,
    endpoint="dark_regions.sma",
)
