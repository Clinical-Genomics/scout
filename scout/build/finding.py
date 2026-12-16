import logging
import re
from typing import Optional

LOG = logging.getLogger(__name__)

FINDING_ID_SEPARATOR = "|"
FINDING_TYPE_PATTERN = re.compile(r"^[a-z][a-z0-9_]*$")


def build_finding_id(finding_type: str, key: str) -> str:
    """Build the stable identifier of a finding.

    The identifier is derived from what the finding is, not from where its data is stored, so
    it stays the same when a case is reloaded or updated. Like a variant, a finding is pinned at
    case level: a result that concerns several samples is one finding, not one per sample.

    Args:
        finding_type(str): Lowercase slug naming the kind of finding, e.g. "paraphase" or "smn"
        key(str): Identifies the finding within its type, e.g. a Paraphase region name

    Returns:
        finding_id(str): e.g. "paraphase|pms2" or "smn|cn"

    Raises:
        ValueError: If any part is invalid or contains the separator character
    """
    if not isinstance(finding_type, str) or not FINDING_TYPE_PATTERN.match(finding_type):
        raise ValueError(
            f"Finding type must be a lowercase slug (letters, digits, underscore), got '{finding_type}'"
        )
    if not isinstance(key, str) or not key:
        raise ValueError(f"Finding key must be a non-empty string, got '{key}'")
    if FINDING_ID_SEPARATOR in key:
        raise ValueError(f"Finding key can not contain '{FINDING_ID_SEPARATOR}': '{key}'")

    return FINDING_ID_SEPARATOR.join((finding_type, key))


def parse_finding_id(finding_id: str) -> tuple[str, str]:
    """Split a finding id into its type and key. The inverse of build_finding_id.

    Raises:
        ValueError: If the id is not a well formed finding id
    """
    if not isinstance(finding_id, str):
        raise ValueError(f"Finding id must be a string, got '{finding_id}'")
    parts = finding_id.split(FINDING_ID_SEPARATOR)
    if len(parts) != 2:
        raise ValueError(f"Malformed finding id '{finding_id}'")
    finding_type, key = parts
    # Rebuilding validates every part, and rejects ids that would not round trip
    if build_finding_id(finding_type, key) != finding_id:
        raise ValueError(f"Malformed finding id '{finding_id}'")
    return finding_type, key


def _validate_optional_fields(
    subtype: Optional[str], hgnc_ids: Optional[list[int]], position: Optional[dict]
):
    """Check the optional fields of a finding.

    Raises:
        ValueError: If a field that is given is malformed
    """
    if subtype is not None and (not isinstance(subtype, str) or not subtype):
        raise ValueError(f"Finding subtype must be a non-empty string, got '{subtype}'")
    if hgnc_ids is not None and not all(
        isinstance(hgnc_id, int) and not isinstance(hgnc_id, bool) for hgnc_id in hgnc_ids
    ):
        raise ValueError("Finding hgnc_ids must be a list of integers")
    if position is not None and not isinstance(position, dict):
        raise ValueError("Finding position must be a dictionary")


def build_finding(
    finding_type: str,
    key: str,
    label: str,
    snapshot: Optional[dict] = None,
    subtype: Optional[str] = None,
    hgnc_ids: Optional[list[int]] = None,
    position: Optional[dict] = None,
) -> dict:
    """Build a finding, a pinnable item that is not a variant document.

    The finding type is an open string on purpose. Storage, events and the generic parts of the
    interface do not depend on the set of types, so a new kind of finding needs no changes there.

    Args:
        finding_type(str): Lowercase slug naming the kind of finding, e.g. "paraphase"
        key(str): Identifies the finding within its type
        label(str): Short human readable description, shown in the interface and in events
        snapshot(dict): Optional state of the finding when it was pinned. Free-form, but it has
            to be storable in MongoDB. Values per sample belong here, not in the identity.
        subtype(str): Optional refinement of the type, e.g. "expression" or "methylation"
        hgnc_ids(list(int)): Optional HGNC ids of the genes the finding concerns. Used to find
            cases by pinned gene
        position(dict): Optional genomic position of a finding that is a region, with the keys
            build, chromosome, start and end

    Returns:
        finding(dict). subtype, hgnc_ids and position are only included if given. None of them is
        part of the identity.
    """
    if not isinstance(label, str) or not label:
        raise ValueError(f"Finding label must be a non-empty string, got '{label}'")
    if snapshot is not None and not isinstance(snapshot, dict):
        raise ValueError("Finding snapshot must be a dictionary")

    _validate_optional_fields(subtype, hgnc_ids, position)

    finding = {
        "finding_id": build_finding_id(finding_type, key),
        "type": finding_type,
        "key": key,
        "label": label,
        "snapshot": snapshot or {},
    }
    if subtype:
        finding["subtype"] = subtype
    if hgnc_ids:
        finding["hgnc_ids"] = sorted(set(hgnc_ids))
    if position:
        finding["position"] = position
    return finding
