from typing import Optional

from scout.utils.findings.registry import FindingType

SMN_TYPE = "smn"
# SMNCopyNumberCaller results are one finding for the case, with the values of each sample
SMN_CN_KEY = "cn"
SMN_GENES = ["SMN1", "SMN2"]

NO_CALL = "no-call"
SMN_CN_FIELDS = ("smn1_cn", "smn2_cn", "smn2delta78_cn", "smn_27134_cn")
SMN_CN_LABELS = {
    "smn1_cn": "SMN1 CN",
    "smn2_cn": "SMN2 CN",
    "smn2delta78_cn": "SMN2Δ7-8 CN",
    "smn_27134_cn": "g.27134T>G CN",
}
# The most severe status of the samples is the status of the finding
SMN_STATUS_SEVERITY = {"unknown": 0, "normal": 1, "carrier": 2, "sma": 3}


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


def _sample_summary(individual: dict, sample_snapshot: dict) -> str:
    """Describe the SMN results of one sample, e.g. "proband (sma): SMN1 CN 0, ..."."""
    copy_numbers = ", ".join(
        f"{SMN_CN_LABELS[field]} {_format_cn(sample_snapshot[field])}" for field in SMN_CN_FIELDS
    )
    name = individual.get("display_name") or individual["individual_id"]
    return f"{name} ({sample_snapshot['status']}): {copy_numbers}"


def resolve_smn(case_obj: dict, key: str) -> Optional[dict]:
    """Read the SMN copy number finding from the case data.

    The finding is at case level, like a variant: the values of each sample are part of it, and
    its status is the most severe status of the samples.

    Args:
        case_obj(dict)
        key(str): Only SMN_CN_KEY is a valid key

    Returns:
        dict with label, status, summary and snapshot, or None if the case has no SMN data
    """
    if key != SMN_CN_KEY or not case_obj.get("smn_tsv"):
        return None
    individuals = [ind for ind in case_obj.get("individuals", []) if ind.get("individual_id")]
    if not individuals:
        return None

    per_sample = {}
    summaries = []
    for individual in individuals:
        sample_snapshot = {"status": _smn_status(individual)}
        sample_snapshot.update({field: individual.get(field) for field in SMN_CN_FIELDS})
        per_sample[individual["individual_id"]] = sample_snapshot
        summaries.append(_sample_summary(individual, sample_snapshot))

    status = max(
        (sample_snapshot["status"] for sample_snapshot in per_sample.values()),
        key=SMN_STATUS_SEVERITY.get,
    )
    return {
        "label": "SMN copy number",
        "status": status,
        "summary": "; ".join(summaries),
        "snapshot": {"status": status, "per_sample": per_sample},
        "genes": SMN_GENES,
    }


def smn_keys(case_obj: dict) -> list[str]:
    """List the SMN copy number findings of a case: a single one, if there is SMN data."""
    return [SMN_CN_KEY] if case_obj.get("smn_tsv") else []


SMN_FINDING_TYPE = FindingType(
    name=SMN_TYPE,
    title="SMN copy number",
    resolve=resolve_smn,
    keys=smn_keys,
    endpoint="dark_regions.sma",
)
