import logging

from flask import Blueprint, abort, flash, redirect, request, url_for
from flask_login import current_user

from scout.server.blueprints.findings.controllers import finding_link, get_finding
from scout.server.extensions import store
from scout.server.utils import institute_and_case, safe_redirect_back

LOG = logging.getLogger(__name__)

findings_bp = Blueprint("findings", __name__, template_folder="templates")


def _finding_or_abort(case_obj: dict, allow_pinned: bool) -> dict:
    """Return the finding named in the posted form, or answer 400 or 404."""
    try:
        finding = get_finding(
            case_obj, request.form.get("finding_id", ""), allow_pinned, store=store
        )
    except ValueError:
        return abort(400)
    if finding is None:
        flash("Finding not found in the data of this case", "warning")
        return abort(404)
    return finding


def _event_link(institute_id: str, case_name: str, case_obj: dict, finding: dict) -> str:
    """Return the url to save in events: the page showing the finding, or else the case page."""
    endpoint = finding_link(case_obj, finding)
    return url_for(endpoint or "cases.case", institute_id=institute_id, case_name=case_name)


@findings_bp.route("/<institute_id>/<case_name>/findings/pin", methods=["POST"])
def pin_finding(institute_id: str, case_name: str):
    """Pin a finding of the case."""
    institute_obj, case_obj = institute_and_case(store, institute_id, case_name)
    finding = _finding_or_abort(case_obj, allow_pinned=False)
    user_obj = store.user(current_user.email)
    link = _event_link(institute_id, case_name, case_obj, finding)
    store.pin_finding(institute_obj, case_obj, user_obj, link, finding)
    return safe_redirect_back(request)


@findings_bp.route("/<institute_id>/<case_name>/findings/unpin", methods=["POST"])
def unpin_finding(institute_id: str, case_name: str):
    """Unpin a finding. Works also when the case data no longer contains the finding."""
    institute_obj, case_obj = institute_and_case(store, institute_id, case_name)
    finding = _finding_or_abort(case_obj, allow_pinned=True)
    user_obj = store.user(current_user.email)
    link = _event_link(institute_id, case_name, case_obj, finding)
    store.unpin_finding(institute_obj, case_obj, user_obj, link, finding)
    return safe_redirect_back(request)


@findings_bp.route("/<institute_id>/<case_name>/findings/comment", methods=["POST"])
def comment_finding(institute_id: str, case_name: str):
    """Comment a finding.

    Comments are edited and removed with the case events route, which works on the event id.
    """
    institute_obj, case_obj = institute_and_case(store, institute_id, case_name)
    finding = _finding_or_abort(case_obj, allow_pinned=True)
    content = request.form.get("content", "").strip()
    if not content:
        flash("A comment can not be empty", "warning")
        return safe_redirect_back(request)

    user_obj = store.user(current_user.email)
    link = _event_link(institute_id, case_name, case_obj, finding)
    store.comment_finding(institute_obj, case_obj, user_obj, link, finding, content=content)
    return safe_redirect_back(request)
