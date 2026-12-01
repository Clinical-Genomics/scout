from typing import Optional

from scout.constants import PHENOTYPE_MAP
from scout.constants.case_tags import PARAPHRASE_STATUS
from scout.utils.findings.registry import FindingType

PARAPHASE_TYPE = "paraphase"


def _region_entries(case_obj: dict, region_name: str) -> list[tuple[dict, dict]]:
    """Return (individual, paraphase region entry) for each individual that has the region."""
    entries = []
    for individual in case_obj.get("individuals", []):
        entry = (individual.get("paraphrase") or {}).get(region_name)
        if isinstance(entry, dict):
            entries.append((individual, entry))
    return entries


def _is_affected(individual: dict) -> bool:
    return PHENOTYPE_MAP.get(individual.get("phenotype", 0)) == "affected"


def _case_level_status(entries: list[tuple[dict, dict]]) -> tuple[Optional[str], Optional[str]]:
    """Return the most severe region status among affected individuals, and its reason.

    This is the same rule the dark regions page applies when it shows one status per region.
    The status is None if no affected individual has a known status for the region.
    """
    status, reason = None, None
    for individual, entry in entries:
        entry_status = entry.get("status")
        if not _is_affected(individual) or entry_status not in PARAPHRASE_STATUS:
            continue
        if status is None or PARAPHRASE_STATUS[entry_status] > PARAPHRASE_STATUS[status]:
            status = entry_status
            matches = entry.get("status_matches")
            reason = matches[0].get("reason") if matches and isinstance(matches[0], dict) else None
    return status, reason


def resolve_paraphase(case_obj: dict, key: str, sample: Optional[str]) -> Optional[dict]:
    """Read a Paraphase region from the case data. Regions are case level, not per sample."""
    if sample is not None:
        return None
    entries = _region_entries(case_obj, key)
    if not entries:
        return None

    status, reason = _case_level_status(entries)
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
