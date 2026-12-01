import logging
import re
from typing import Optional

LOG = logging.getLogger(__name__)

FINDING_ID_SEPARATOR = "|"
FINDING_TYPE_PATTERN = re.compile(r"^[a-z][a-z0-9_]*$")


def build_finding_id(finding_type: str, key: str, sample: Optional[str] = None) -> str:
    """Build the stable identifier of a finding.

    The identifier is derived from what the finding is, not from where its data is stored, so
    it stays the same when a case is reloaded or updated.

    Args:
        finding_type(str): Lowercase slug naming the kind of finding, e.g. "paraphase" or "smn"
        key(str): Identifies the finding within its type, e.g. a Paraphase region name
        sample(str): Optional individual id, for findings that are specific to one sample

    Returns:
        finding_id(str): e.g. "paraphase|pms2" or "smn|smn1|sample_1"

    Raises:
        ValueError: If any part is invalid or contains the separator character
    """
    if not isinstance(finding_type, str) or not FINDING_TYPE_PATTERN.match(finding_type):
        raise ValueError(
            f"Finding type must be a lowercase slug (letters, digits, underscore), got '{finding_type}'"
        )

    parts = [finding_type]
    for name, value in (("key", key), ("sample", sample)):
        if name == "sample" and value is None:
            continue
        if not isinstance(value, str) or not value:
            raise ValueError(f"Finding {name} must be a non-empty string, got '{value}'")
        if FINDING_ID_SEPARATOR in value:
            raise ValueError(f"Finding {name} can not contain '{FINDING_ID_SEPARATOR}': '{value}'")
        parts.append(value)

    return FINDING_ID_SEPARATOR.join(parts)


def parse_finding_id(finding_id: str) -> tuple[str, str, Optional[str]]:
    """Split a finding id into its type, key and sample. The inverse of build_finding_id.

    Raises:
        ValueError: If the id is not a well formed finding id
    """
    if not isinstance(finding_id, str):
        raise ValueError(f"Finding id must be a string, got '{finding_id}'")
    parts = finding_id.split(FINDING_ID_SEPARATOR)
    if len(parts) not in (2, 3):
        raise ValueError(f"Malformed finding id '{finding_id}'")
    finding_type, key = parts[0], parts[1]
    sample = parts[2] if len(parts) == 3 else None
    # Rebuilding validates every part, and rejects ids that would not round trip
    if build_finding_id(finding_type, key, sample) != finding_id:
        raise ValueError(f"Malformed finding id '{finding_id}'")
    return finding_type, key, sample


def build_finding(
    finding_type: str,
    key: str,
    label: str,
    sample: Optional[str] = None,
    snapshot: Optional[dict] = None,
) -> dict:
    """Build a finding, a pinnable item that is not a variant document.

    The finding type is an open string on purpose. Storage, events and the generic parts of the
    interface do not depend on the set of types, so a new kind of finding needs no changes there.

    Args:
        finding_type(str): Lowercase slug naming the kind of finding, e.g. "paraphase"
        key(str): Identifies the finding within its type
        label(str): Short human readable description, shown in the interface and in events
        sample(str): Optional individual id, for findings that are specific to one sample
        snapshot(dict): Optional state of the finding when it was pinned. Free-form, but it has
            to be storable in MongoDB.

    Returns:
        finding(dict)
    """
    if not isinstance(label, str) or not label:
        raise ValueError(f"Finding label must be a non-empty string, got '{label}'")
    if snapshot is not None and not isinstance(snapshot, dict):
        raise ValueError("Finding snapshot must be a dictionary")

    return {
        "finding_id": build_finding_id(finding_type, key, sample),
        "type": finding_type,
        "key": key,
        "sample": sample,
        "label": label,
        "snapshot": snapshot or {},
    }
