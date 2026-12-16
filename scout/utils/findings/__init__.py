"""Findings: pinnable items that are not variant documents.

To add a finding type, define a FindingType (see smn.py and paraphase.py) and register it below.
Nothing else, neither storage, events nor the generic interface, depends on the list of types.
"""

from .paraphase import PARAPHASE_FINDING_TYPE
from .registry import (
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
    resolve_finding,
)
from .smn import SMN_FINDING_TYPE

for _finding_type in (SMN_FINDING_TYPE, PARAPHASE_FINDING_TYPE):
    register_finding_type(_finding_type)
