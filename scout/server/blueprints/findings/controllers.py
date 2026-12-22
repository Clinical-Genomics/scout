import logging
from collections import defaultdict
from typing import Optional

from scout.adapter.mongo import MongoAdapter
from scout.build.finding import parse_finding_id
from scout.utils.findings import (
    available_findings,
    finding_from_case,
    finding_state,
    get_finding_type,
    resolve_finding,
)

LOG = logging.getLogger(__name__)

PINNED_FINDING_FIELDS = (
    "finding_id",
    "type",
    "key",
    "label",
    "snapshot",
    "subtype",
    "hgnc_ids",
    "position",
)


def get_finding(
    case_obj: dict,
    finding_id: str,
    allow_pinned: bool = False,
    store: Optional[MongoAdapter] = None,
) -> Optional[dict]:
    """Return the finding with this id, for pinning, unpinning or commenting.

    The finding is built from the case data, never from request data, so only findings that the
    case contains can be pinned. A pinned finding that has since left the case data, or whose
    type this version does not know, can still be unpinned or commented: pass allow_pinned to
    fall back to what was saved when it was pinned.

    Args:
        case_obj(dict)
        finding_id(str): As posted from the interface, e.g. "paraphase|pms2"
        allow_pinned(bool): Fall back to the pinned entry if the case data lacks the finding
        store(MongoAdapter): Used to find the HGNC ids of the genes of the finding. Without it
            the finding has no HGNC ids

    Returns:
        finding(dict), or None if there is no such finding

    Raises:
        ValueError: If finding_id is not a well formed finding id
    """
    finding_type, key = parse_finding_id(finding_id)
    finding = finding_from_case(
        case_obj, finding_type, key, hgnc_id_lookup=store.hgnc_id if store else None
    )
    if finding or not allow_pinned:
        return finding

    for pinned in case_obj.get("pinned_findings", []):
        if pinned["finding_id"] == finding_id:
            return {field: pinned[field] for field in PINNED_FINDING_FIELDS if field in pinned}
    return None


def finding_link(case_obj: dict, finding: dict) -> Optional[str]:
    """Return the name of the page that shows this kind of finding, if its type has one."""
    finding_type = get_finding_type(finding["type"])
    return finding_type.endpoint if finding_type else None


def pinned_findings_overview(
    store: MongoAdapter, institute_obj: dict, case_obj: dict
) -> list[dict]:
    """Prepare the pinned findings of a case for display.

    Each pinned finding is returned with its type title, the page that shows it, how it compares
    to the current case data ("state"), its current data, and its comments.

    Args:
        store(MongoAdapter)
        institute_obj(dict)
        case_obj(dict)

    Returns:
        list(dict): the pinned findings, in the order they were pinned
    """
    pinned_findings = case_obj.get("pinned_findings", [])
    if not pinned_findings:
        return []

    comments = defaultdict(list)
    for comment in store.finding_events(institute_obj, case_obj, comments=True):
        comments[comment["finding_id"]].append(comment)

    overview = []
    for pinned in pinned_findings:
        finding_type = get_finding_type(pinned["type"])
        overview.append(
            dict(
                pinned,
                state=finding_state(case_obj, pinned),
                current=resolve_finding(case_obj, pinned["type"], pinned["key"]),
                type_title=finding_type.title if finding_type else pinned["type"],
                endpoint=finding_type.endpoint if finding_type else None,
                comments=comments.get(pinned["finding_id"], []),
            )
        )
    return overview


def dark_region_findings(case_obj: dict) -> dict:
    """Return what the dark regions page needs to show pin buttons.

    Returns:
        dict with
            pinned_finding_ids(set): ids of the findings pinned for the case
            smn_finding_id(str): id of the SMN copy number finding, or None if there is none
            paraphase_finding_ids(dict): Paraphase finding id for each region name
    """
    return {
        "pinned_finding_ids": {
            pinned["finding_id"] for pinned in case_obj.get("pinned_findings", [])
        },
        "smn_finding_id": next(
            (finding["finding_id"] for finding in available_findings(case_obj, "smn")), None
        ),
        "paraphase_finding_ids": {
            finding["key"]: finding["finding_id"]
            for finding in available_findings(case_obj, "paraphase")
        },
    }
