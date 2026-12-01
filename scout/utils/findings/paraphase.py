from typing import Optional

from scout.constants import PHENOTYPE_MAP
from scout.constants.case_tags import PARAPHRASE_STATUS
from scout.utils.findings.registry import FindingType

PARAPHASE_TYPE = "paraphase"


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


def resolve_paraphase(case_obj: dict, key: str, sample: Optional[str]) -> Optional[dict]:
    """Read a Paraphase region from the case data. Regions are case level, not per sample."""
    if sample is not None:
        return None
    entries = region_entries(case_obj, key)
    if not entries:
        return None

    status, status_matches = case_level_status(entries)
    reason = _reason(status_matches)
    per_sample = {individual["individual_id"]: entry.get("status") for individual, entry in entries}
    summary = f"Status {status or 'unknown'}"
    if reason:
        summary += f" - {reason}"
    return {
        "label": f"Paraphase {key.upper()}",
        "status": status,
        "summary": summary,
        "snapshot": {"status": status, "per_sample": per_sample},
    }


def paraphase_keys(case_obj: dict) -> list[tuple[str, Optional[str]]]:
    """List the Paraphase regions in the case data, sorted by name."""
    region_names = set()
    for individual in case_obj.get("individuals", []):
        region_names.update(individual.get("paraphrase") or {})
    return [(region_name, None) for region_name in sorted(region_names)]


PARAPHASE_FINDING_TYPE = FindingType(
    name=PARAPHASE_TYPE,
    title="Paraphase dark region",
    resolve=resolve_paraphase,
    keys=paraphase_keys,
    endpoint="dark_regions.sma",
)
