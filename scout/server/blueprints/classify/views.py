import logging

from flask import (
    Blueprint,
    flash,
    jsonify,
    redirect,
    render_template,
    request,
    url_for,
)
from flask_login import current_user

from scout.constants import (
    ACMG_CRITERIA,
    ACMG_OPTIONS,
    CCV_CRITERIA,
    CCV_OPTIONS,
)
from scout.server.blueprints.classify.controllers import (
    check_reset_variant_ccv_classification,
    check_reset_variant_classification,
)
from scout.server.blueprints.classify.controllers import variant_acmg as acmg_controller
from scout.server.blueprints.classify.controllers import variant_acmg_post
from scout.server.blueprints.classify.controllers import variant_ccv as ccv_controller
from scout.server.blueprints.classify.controllers import variant_ccv_post
from scout.server.blueprints.classify.controllers import variant_cnv_acmg as cnv_acmg_controller
from scout.server.blueprints.variant.utils import ccv_evaluation as ccv_evaluation_controller
from scout.server.blueprints.variant.utils import evaluation as evaluation_controller
from scout.server.extensions import store
from scout.server.utils import (
    institute_and_case,
    public_endpoint,
    safe_redirect_back,
    templated,
)
from scout.utils.acmg import get_acmg, get_acmg_conflicts, get_acmg_temperature
from scout.utils.ccv import get_ccv, get_ccv_conflicts, get_ccv_temperature
from scout.utils.cnv_acmg import (
    get_cnv_acmg,
    get_cnv_acmg_conflicts,
    get_cnv_acmg_points,
    get_cnv_criteria_flat,
    get_cnv_criterion_points,
    is_cnv_classification_type,
    known_cnv_classification_type,
    parse_cnv_criterion,
)

LOG = logging.getLogger(__name__)

classify_bp = Blueprint(
    "classify",
    __name__,
    template_folder="templates",
)


@classify_bp.route("/acmg-sandbox", methods=["GET"])
@templated("classify/acmg_base.html")
def acmg_sandbox() -> dict:
    """Return an empty ACMG page for the sake of classifying variants not found in cases with the algorithm."""
    return dict(CRITERIA=ACMG_CRITERIA, ACMG_OPTIONS=ACMG_OPTIONS)


@classify_bp.route("/<institute_id>/<case_name>/<variant_id>/acmg", methods=["GET", "POST"])
@templated("classify/acmg.html")
def variant_acmg(institute_id, case_name, variant_id):
    """ACMG classification form."""
    if request.method == "GET":
        data = acmg_controller(store, institute_id, case_name, variant_id)
        return data

    criteria_terms = request.form.getlist("criteria")

    if criteria_terms:
        criteria = []
        for term in criteria_terms:
            criteria.append(
                dict(
                    term=term,
                    comment=request.form.get("comment-{}".format(term)),
                    links=[request.form.get("link-{}".format(term))],
                    modifier=request.form.get("modifier-{}".format(term)),
                )
            )
        acmg_id, acmg = variant_acmg_post(
            store, institute_id, case_name, variant_id, current_user.email, criteria
        )
        flash("classified as: {}".format(acmg), "info")

        if request.form.get("action") == "stay":
            return redirect(url_for(".evaluation", evaluation_id=acmg_id))
    else:
        flash("Empty ACMG criteria, redirecting", "info")

    variant_obj = store.variant(variant_id)
    return redirect(
        url_for(
            "variant.variant" if variant_obj.get("category") == "snv" else "variant.sv_variant",
            institute_id=institute_id,
            case_name=case_name,
            variant_id=variant_id,
        )
    )


@classify_bp.route("/<institute_id>/<case_name>/<variant_id>/cnv_acmg", methods=["GET", "POST"])
@templated("classify/cnv_acmg.html")
def variant_cnv_acmg(institute_id: str, case_name: str, variant_id: str):
    """CNV classification form (ACMG/ClinGen, Riggs et al. 2020)."""
    if request.method == "GET":
        return cnv_acmg_controller(
            store,
            institute_id,
            case_name,
            variant_id,
            known_cnv_classification_type(request.args.get("type")),
        )

    classification_type = known_cnv_classification_type(request.form.get("classification_type"))
    if classification_type is None:
        flash("Unknown CNV classification type, nothing was saved", "warning")
        return safe_redirect_back(request)

    criteria = []
    for term in request.form.getlist("criteria"):
        _, given_points = parse_cnv_criterion(f"{term}:{request.form.get(f'points-{term}', '')}")
        points = get_cnv_criterion_points(classification_type, term, given_points)
        if points is None:
            continue
        criteria.append(
            dict(
                term=term,
                points=points,
                comment=request.form.get(f"comment-{term}"),
                links=[request.form.get(f"link-{term}")],
            )
        )

    if not criteria:
        flash("Empty CNV criteria, redirecting", "info")
    else:
        acmg_id, acmg = variant_acmg_post(
            store,
            institute_id,
            case_name,
            variant_id,
            current_user.email,
            criteria,
            classification_type=classification_type,
        )
        flash(f"classified as: {acmg}", "info")
        if request.form.get("action") == "stay":
            return redirect(url_for(".evaluation", evaluation_id=acmg_id))

    return redirect(
        url_for(
            "variant.sv_variant",
            institute_id=institute_id,
            case_name=case_name,
            variant_id=variant_id,
        )
    )


@classify_bp.route("/<institute_id>/<case_name>/<variant_id>/ccv", methods=["GET", "POST"])
@templated("classify/ccv.html")
def variant_ccv(institute_id, case_name, variant_id):
    """ClinGen-CCG-VICC classification form."""
    if request.method == "GET":
        data = ccv_controller(store, institute_id, case_name, variant_id)
        return data

    criteria = []
    criteria_terms = request.form.getlist("criteria")
    for term in criteria_terms:
        criteria.append(
            dict(
                term=term,
                comment=request.form.get("comment-{}".format(term)),
                links=[request.form.get("link-{}".format(term))],
                modifier=request.form.get("modifier-{}".format(term)),
            )
        )
    ccv = variant_ccv_post(store, institute_id, case_name, variant_id, current_user.email, criteria)
    flash("classified as: {}".format(ccv), "info")
    return redirect(
        url_for(
            "variant.variant",
            institute_id=institute_id,
            case_name=case_name,
            variant_id=variant_id,
        )
    )


@classify_bp.route("/evaluations/<evaluation_id>", methods=["GET", "POST"])
@templated("classify/acmg.html")
def evaluation(evaluation_id):
    """Show, edit or delete an ACMG evaluation."""
    evaluation_obj = store.get_evaluation(evaluation_id)
    if evaluation_obj is None:
        flash("Evaluation was not found in database", "warning")
        return safe_redirect_back(request)
    evaluation_controller(store, evaluation_obj)
    # Make sure the user has access to the case of the evaluation, before showing or changing it
    institute_and_case(
        store, evaluation_obj["institute_id"], evaluation_obj["case"]["display_name"]
    )
    if request.method == "POST":
        store.delete_evaluation(evaluation_obj)

        if check_reset_variant_classification(store=store, evaluation_obj=evaluation_obj):
            flash("ACMG classification was modified.", "info")
            link = url_for(
                (
                    "variant.sv_variant"
                    if (evaluation_obj.get("variant") or {}).get("category") in ["sv", "cancer_sv"]
                    else "variant.variant"
                ),
                institute_id=evaluation_obj["institute"]["_id"],
                case_name=evaluation_obj["case"]["display_name"],
                variant_id=evaluation_obj["variant_specific"],
            )
            store.create_event(
                institute=evaluation_obj["institute"],
                case=evaluation_obj["case"],
                user=store.user(current_user.email),
                link=link,
                category="variant",
                verb="acmg",
                variant=evaluation_obj["variant"],
                subject=evaluation_obj["variant"]["display_name"],
            )
        return safe_redirect_back(request)

    if is_cnv_classification_type(evaluation_obj.get("classification_type")):
        data = cnv_acmg_controller(
            store,
            evaluation_obj["institute_id"],
            evaluation_obj["case"]["display_name"],
            evaluation_obj["variant_specific"],
            evaluation_obj["classification_type"],
        )
        data.update(evaluation=evaluation_obj, edit=bool(request.args.get("edit")))
        return render_template("classify/cnv_acmg.html", **data)

    acmg_decorated_variant = acmg_controller(
        store=store,
        institute_id=evaluation_obj["institute_id"],
        case_name=evaluation_obj["case"]["display_name"],
        variant_id=evaluation_obj["variant_specific"],
    ).get("variant")

    return dict(
        evaluation=evaluation_obj,
        edit=bool(request.args.get("edit")),
        institute=evaluation_obj["institute"],
        case=evaluation_obj["case"],
        variant=acmg_decorated_variant,
        CRITERIA=ACMG_CRITERIA,
        ACMG_OPTIONS=ACMG_OPTIONS,
    )


@classify_bp.route("/api/v1/acmg")
@public_endpoint
def acmg():
    """Calculate an ACMG classification from submitted criteria."""
    criteria = request.args.getlist("criterion")
    classification = get_acmg(criteria)

    acmg_bayesian = get_acmg_temperature(criteria)
    acmg_conflicts = get_acmg_conflicts(criteria)
    return jsonify({"classification": classification, "conflicts": acmg_conflicts, **acmg_bayesian})


@classify_bp.route("/api/v1/cnv_acmg")
@public_endpoint
def cnv_acmg():
    """Calculate a CNV classification (Riggs et al. 2020) from submitted criteria.

    Query arguments: type ("cnv_loss" or "cnv_gain") and one or more criterion, each a criterion
    code optionally followed by a colon and the points given, e.g. criterion=2C-1:0.45.
    Suggested points are used when none are given, and points are limited to the allowed range.
    """
    classification_type = known_cnv_classification_type(request.args.get("type"))
    if classification_type is None:
        return jsonify({"error": "type must be cnv_loss or cnv_gain"}), 400

    known_criteria = get_cnv_criteria_flat(classification_type)
    criteria = {}
    for criterion in request.args.getlist("criterion"):
        code, points = parse_cnv_criterion(criterion)
        if code in known_criteria:
            criteria[code] = points

    return jsonify(
        {
            "classification": get_cnv_acmg(classification_type, criteria),
            "points": get_cnv_acmg_points(classification_type, criteria),
            "criteria_points": {
                code: get_cnv_criterion_points(classification_type, code, points)
                for code, points in criteria.items()
            },
            "conflicts": get_cnv_acmg_conflicts(classification_type, criteria),
        }
    )


@classify_bp.route("/ccv_evaluations/<evaluation_id>", methods=["GET", "POST"])
@templated("classify/ccv.html")
def ccv_evaluation(evaluation_id):
    """Show, edit or delete an ClinGen-CGC-VIGG evaluation."""

    evaluation_obj = store.get_ccv_evaluation(evaluation_id)
    if evaluation_obj is None:
        flash("Evaluation was not found in database", "warning")
        return safe_redirect_back(request)
    ccv_evaluation_controller(store, evaluation_obj)
    # Make sure the user has access to the case of the evaluation, before showing or changing it
    institute_and_case(
        store, evaluation_obj["institute_id"], evaluation_obj["case"]["display_name"]
    )
    if request.method == "POST":
        link = url_for(
            "variant.variant",
            institute_id=evaluation_obj["institute"]["_id"],
            case_name=evaluation_obj["case"]["display_name"],
            variant_id=evaluation_obj["variant_specific"],
        )
        store.delete_ccv_evaluation(evaluation_obj)

        if check_reset_variant_ccv_classification(store, evaluation_obj, link):
            flash("Cleared ClinGen-CGC-VIGG classification.", "info")

        return redirect(link)

    return dict(
        evaluation=evaluation_obj,
        edit=bool(request.args.get("edit")),
        institute=evaluation_obj["institute"],
        case=evaluation_obj["case"],
        variant=evaluation_obj["variant"],
        CRITERIA=CCV_CRITERIA,
        CCV_OPTIONS=CCV_OPTIONS,
    )


@classify_bp.route("/api/v1/ccv")
@public_endpoint
def ccv():
    """Calculate an ClinGen-CVC-VIGG classification from submitted criteria."""
    criteria = request.args.getlist("criterion")
    classification = get_ccv(criteria)

    ccv_bayesian = get_ccv_temperature(criteria)
    ccv_conflicts = get_ccv_conflicts(criteria)
    return jsonify({"classification": classification, "conflicts": ccv_conflicts, **ccv_bayesian})
