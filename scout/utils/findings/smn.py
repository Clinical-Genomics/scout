from typing import Optional

from scout.utils.findings.registry import FindingType

SMN_TYPE = "smn"
# SMNCopyNumberCaller reports one row per sample, so there is a single finding per sample
SMN_CN_KEY = "cn"

NO_CALL = "no-call"


def _format_cn(copy_number: Optional[int]) -> str:
    """Format a copy number, where None means that the caller made no call."""
    return NO_CALL if copy_number is None else str(copy_number)


def _smn_status(individual: dict) -> str:
    """Summarize the SMA predictions of a sample as sma, carrier, normal or unknown."""
    if individual.get("is_sma"):
        return "sma"
    if individual.get("is_sma_carrier"):
        return "carrier"
    if individual.get("is_sma") is False and individual.get("is_sma_carrier") is False:
        return "normal"
    return "unknown"


def _smn_individual(case_obj: dict, sample: Optional[str]) -> Optional[dict]:
    """Return the individual of a case with SMN copy number data, or None."""
    if not case_obj.get("smn_tsv") or sample is None:
        return None
    for individual in case_obj.get("individuals", []):
        if individual.get("individual_id") == sample:
            return individual
    return None


def resolve_smn(case_obj: dict, key: str, sample: Optional[str]) -> Optional[dict]:
    """Read the SMN copy number finding of one sample from the case data."""
    individual = _smn_individual(case_obj, sample)
    if individual is None or key != SMN_CN_KEY:
        return None

    status = _smn_status(individual)
    snapshot = {
        "status": status,
        "smn1_cn": individual.get("smn1_cn"),
        "smn2_cn": individual.get("smn2_cn"),
        "smn2delta78_cn": individual.get("smn2delta78_cn"),
        "smn_27134_cn": individual.get("smn_27134_cn"),
    }
    summary = (
        f"SMN1 CN {_format_cn(snapshot['smn1_cn'])}, "
        f"SMN2 CN {_format_cn(snapshot['smn2_cn'])}, "
        f"SMN2Δ7-8 CN {_format_cn(snapshot['smn2delta78_cn'])}, "
        f"g.27134T>G CN {_format_cn(snapshot['smn_27134_cn'])}"
    )
    return {
        "label": f"SMN copy number {individual.get('display_name') or sample}",
        "status": status,
        "summary": summary,
        "snapshot": snapshot,
    }


def smn_keys(case_obj: dict) -> list[tuple[str, Optional[str]]]:
    """List the SMN copy number findings of a case: one per individual, if there is SMN data."""
    if not case_obj.get("smn_tsv"):
        return []
    return [(SMN_CN_KEY, individual["individual_id"]) for individual in case_obj["individuals"]]


SMN_FINDING_TYPE = FindingType(
    name=SMN_TYPE,
    title="SMN copy number",
    resolve=resolve_smn,
    keys=smn_keys,
    endpoint="dark_regions.sma",
)
