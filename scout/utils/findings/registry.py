import logging
from dataclasses import dataclass
from typing import Callable, Optional

from scout.build.finding import FINDING_TYPE_PATTERN, build_finding

LOG = logging.getLogger(__name__)

# Possible outcomes of comparing a pinned finding with the data currently loaded for the case
STATE_CURRENT = "current"  # the finding is as it was when pinned
STATE_CHANGED = "changed"  # the finding is still there, but its data differs from when pinned
STATE_MISSING = "missing"  # the case data no longer contains the finding
STATE_UNKNOWN_TYPE = "unknown_type"  # no finding type is registered with this name


@dataclass(frozen=True)
class FindingType:
    """Describes a kind of finding: what can be pinned, and how to read it from a case.

    All knowledge about a specific kind of data lives in the two functions. Storage, events and
    the generic parts of the interface only use this interface, so adding a finding type is a
    matter of defining one and registering it.

    Attributes:
        name(str): Lowercase slug, stored as the type of each finding of this kind
        title(str): Name to show in the interface
        resolve(Callable): (case_obj, key, sample) -> dict or None. Reads a finding from the case
            data. The dict has "label"(str), "status"(str or None), "summary"(str) and
            "snapshot"(dict, what is saved when pinning and compared to later). None means that the
            case data does not contain the finding. Must not access the database.
        keys(Callable): (case_obj) -> list of (key, sample) tuples. The findings of this type that
            the case data contains, for the interface to offer for pinning. Must not access the
            database.
        endpoint(str): Optional name of the page that shows findings of this type, e.g.
            "dark_regions.sma". Must take institute_id and case_name. Used to link to the finding.
    """

    name: str
    title: str
    resolve: Callable[[dict, str, Optional[str]], Optional[dict]]
    keys: Callable[[dict], list[tuple[str, Optional[str]]]]
    endpoint: Optional[str] = None


FINDING_TYPES: dict[str, FindingType] = {}


def register_finding_type(finding_type: FindingType):
    """Make a finding type available.

    Args:
        finding_type(FindingType)

    Raises:
        ValueError: If the name is not a valid slug, or a type with this name is registered
    """
    if not FINDING_TYPE_PATTERN.match(finding_type.name):
        raise ValueError(f"Invalid finding type name '{finding_type.name}'")
    if finding_type.name in FINDING_TYPES:
        raise ValueError(f"Finding type '{finding_type.name}' is already registered")
    FINDING_TYPES[finding_type.name] = finding_type


def get_finding_type(name: str) -> Optional[FindingType]:
    """Return the finding type registered with this name, or None."""
    return FINDING_TYPES.get(name)


def resolve_finding(
    case_obj: dict, finding_type: str, key: str, sample: Optional[str] = None
) -> Optional[dict]:
    """Read the current state of a finding from the case data.

    Returns:
        dict with label, status, summary and snapshot, or None if the type is not registered or
        the case data does not contain the finding
    """
    registered = get_finding_type(finding_type)
    if registered is None:
        return None
    return registered.resolve(case_obj, key, sample)


def finding_from_case(
    case_obj: dict, finding_type: str, key: str, sample: Optional[str] = None
) -> Optional[dict]:
    """Build a finding from the case data, ready to pin.

    Using this, and not building a finding from request data, makes sure that only findings the
    case data actually contains can be pinned or commented, and that label and snapshot are
    taken from the data and not from the client.

    Returns:
        finding(dict) as built by build_finding, or None if the case does not contain it
    """
    state = resolve_finding(case_obj, finding_type, key, sample)
    if state is None:
        return None
    return build_finding(
        finding_type, key, label=state["label"], sample=sample, snapshot=state["snapshot"]
    )


def available_findings(case_obj: dict, finding_type: Optional[str] = None) -> list[dict]:
    """List the findings the case data contains, with their current state.

    Args:
        case_obj(dict)
        finding_type(str): Only this type. Default is all registered types.

    Returns:
        list(dict): each with the finding keys of build_finding, plus "status" and "summary"
    """
    types = [get_finding_type(finding_type)] if finding_type else list(FINDING_TYPES.values())
    available = []
    for registered in types:
        if registered is None:
            continue
        for key, sample in registered.keys(case_obj):
            state = registered.resolve(case_obj, key, sample)
            if state is None:
                continue
            try:
                finding = build_finding(
                    registered.name,
                    key,
                    label=state["label"],
                    sample=sample,
                    snapshot=state["snapshot"],
                )
            except ValueError as error:
                # One odd key in the data must not take down the page that lists the findings
                LOG.warning("Skipping %s finding '%s': %s", registered.name, key, error)
                continue
            finding.update(status=state["status"], summary=state["summary"])
            available.append(finding)
    return available


def finding_state(case_obj: dict, pinned_finding: dict) -> str:
    """Compare a pinned finding to the data currently loaded for the case.

    Case data can change when a case is reloaded. A pin is kept regardless, but should be shown
    as changed or missing. A pinned finding of a type that is not registered, for instance one
    pinned with a later version of Scout, is reported as such and can still be shown from what
    was saved when it was pinned.

    Returns:
        str: one of the STATE_ constants
    """
    if get_finding_type(pinned_finding["type"]) is None:
        return STATE_UNKNOWN_TYPE
    state = resolve_finding(
        case_obj, pinned_finding["type"], pinned_finding["key"], pinned_finding.get("sample")
    )
    if state is None:
        return STATE_MISSING
    if state["snapshot"] != pinned_finding.get("snapshot", {}):
        return STATE_CHANGED
    return STATE_CURRENT
