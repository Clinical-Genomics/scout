import logging
import re
from urllib.parse import urlencode

import requests
from flask import (
    Blueprint,
    abort,
    current_app,
    flash,
    get_flashed_messages,
    jsonify,
    redirect,
    render_template,
    request,
    url_for,
)
from flask_login import current_user
from markupsafe import Markup

from scout.constants import (
    ACMG_CRITERIA,
    ACMG_MAP,
    ACMG_OPTIONS,
    CCV_CRITERIA,
    CCV_MAP,
    CCV_OPTIONS,
)
from scout.server.blueprints.alignviewers.controllers import make_igv_preview_tracks
from scout.server.blueprints.variant.controllers import ccv_evaluation as ccv_evaluation_controller
from scout.server.blueprints.variant.controllers import (
    check_reset_variant_ccv_classification,
    check_reset_variant_classification,
)
from scout.server.blueprints.variant.controllers import evaluation as evaluation_controller
from scout.server.blueprints.variant.controllers import (
    get_gene_has_full_coverage,
    observations,
    str_variant_reviewer,
)
from scout.server.blueprints.variant.controllers import variant as variant_controller
from scout.server.blueprints.variant.controllers import variant_acmg as acmg_controller
from scout.server.blueprints.variant.controllers import variant_acmg_post, variant_activity_events
from scout.server.blueprints.variant.controllers import variant_ccv as ccv_controller
from scout.server.blueprints.variant.controllers import variant_ccv_post
from scout.server.blueprints.variant.controllers import variant_cnv_acmg as cnv_acmg_controller
from scout.server.blueprints.variant.verification_controllers import (
    MissingVerificationRecipientError,
    variant_verification,
)
from scout.server.extensions import loqusdb, store
from scout.server.utils import (
    institute_and_case,
    public_endpoint,
    safe_redirect_back,
    templated,
)
from scout.utils.acmg import get_acmg, get_acmg_conflicts, get_acmg_temperature
from scout.utils.broad_liftover_client import BroadLiftoverApiClient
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
LITVAR_SENSOR_URL = "https://www.ncbi.nlm.nih.gov/research/litvar2-api/sensor/{}"
LITVAR_AUTOCOMPLETE_URL = "https://www.ncbi.nlm.nih.gov/research/litvar2-api/variant/autocomplete/"
LITVAR_DOCSUM_URL = "https://www.ncbi.nlm.nih.gov/research/litvar2/docsum"

variant_bp = Blueprint(
    "variant",
    __name__,
    template_folder="templates",
    static_folder="static",
    static_url_path="/variant/static",
)


@variant_bp.route("/update_tracks", methods=["POST"])
def update_tracks_settings():
    """Update custom track settings for a user according to form choices"""
    user_obj = store.user(email=current_user.email)
    selected_tracks = request.form.getlist("user_tracks") or []
    # update user in database with custom tracks info
    user_obj["igv_tracks"] = selected_tracks
    store.update_user(user_obj)
    setattr(current_user, "igv_tracks", selected_tracks)
    return safe_redirect_back(request)


@variant_bp.route("/document_id/<variant_id>")
def variant_by_id(variant_id):
    """Display variant given by its document id. This includes its unique case name.
    The view template is selected based on the variant category."""
    data = variant_controller(
        store=store,
        variant_id=variant_id,
    )
    if data is None:
        flash("An error occurred while retrieving variant object", "danger")
        return redirect(url_for("public.index"))

    if data["variant"].get("category") == "sv":
        return render_template("variant/sv-variant.html", **data)

    if data["variant"].get("category") == "cancer":
        return render_template("variant/cancer-variant.html", **data)

    return render_template("variant/variant.html", **data)


@variant_bp.route("/<institute_id>/<case_name>/<variant_id>")
@templated("variant/variant.html")
def variant(variant_id, institute_id=None, case_name=None):
    """Display a specific SNV variant."""
    LOG.debug("Variants view requesting data for variant %s", variant_id)

    data = variant_controller(
        store=store,
        variant_id=variant_id,
        institute_id=institute_id,
        case_name=case_name,
    )
    if data is None:
        flash("An error occurred while retrieving variant object", "danger")
        return redirect(
            url_for("variants.variants", institute_id=institute_id, case_name=case_name)
        )

    return data


@variant_bp.route("/<institute_id>/<case_name>/<variant_id>/observations", methods=["GET"])
def variant_observations(institute_id, case_name, variant_id):
    """Render the loqusdb observations table for a variant.

    The variant pages load this after they are shown, so that slow loqusdb requests don't hold up
    the page. Loqusdb errors are shown in the table instead of being flashed on the next page.
    """
    _, case_obj = institute_and_case(store, institute_id, case_name)
    variant_obj = store.variant(variant_id, with_gene_info=False)
    if variant_obj is None or variant_obj.get("case_id") != case_obj["_id"]:
        return abort(404)

    obs_data = {}
    if current_app.config.get("LOQUSDB_SETTINGS"):
        LOG.debug("Fetching loqusdb information for %s", variant_id)
        obs_data = observations(store, loqusdb, variant_obj)

    return render_template(
        "variant/observations.html",
        observations=obs_data,
        messages=get_flashed_messages(with_categories=True),
    )


@variant_bp.route("/<institute_id>/<case_name>/<variant_id>/preview")
def variant_preview(institute_id: str, case_name: str, variant_id: str) -> str:
    """Show a compact, variant-centric IGV view with genotype calls, predictions and frequencies.

    Opened in a floating panel from the variants lists, for a quick look at a variant's read support.
    """
    data = variant_controller(
        store=store,
        variant_id=variant_id,
        institute_id=institute_id,
        case_name=case_name,
        add_other=False,
        get_overlapping=False,
    )
    if not data:
        return abort(404)

    data.update(make_igv_preview_tracks(data["case"], data["variant"]))
    return render_template("variant/variant_preview.html", **data)


@variant_bp.route("/<institute_id>/<case_name>/cancer/<variant_id>")
@templated("variant/cancer-variant.html")
def cancer_variant(institute_id, case_name, variant_id):
    """Display a specific SNV variant."""
    LOG.debug("Variants view requesting data for variant %s", variant_id)

    data = variant_controller(
        store=store, variant_id=variant_id, institute_id=institute_id, case_name=case_name
    )
    if data is None:
        flash("An error occurred while retrieving variant object", "danger")
        return redirect(
            url_for(
                "variants.cancer_variants",
                institute_id=institute_id,
                case_name=case_name,
            )
        )

    return data


@variant_bp.route("/<institute_id>/<case_name>/sv/variants/<variant_id>")
@templated("variant/sv-variant.html")
def sv_variant(institute_id, case_name, variant_id):
    """Display a specific structural variant."""
    data = variant_controller(
        store=store,
        variant_id=variant_id,
        institute_id=institute_id,
        case_name=case_name,
    )

    if data is None:
        flash("An error occurred while retrieving variant object", "danger")
        return redirect(
            url_for("variants.sv_variants", institute_id=institute_id, case_name=case_name)
        )

    return data


@variant_bp.route("/<institute_id>/<case_name>/str/variant/<variant_id>", methods=["GET"])
@templated("variant/str-variant-reviewer.html")
def reviewer_aln(institute_id, case_name, variant_id):
    """Display STR variant alignment using the REViewer service."""
    if request.args.get("variant_type", "clinical") == "research":
        variant_type = "research"
    else:
        variant_type = "clinical"

    institute_obj, case_obj = institute_and_case(store, institute_id, case_name)
    data = str_variant_reviewer(store, case_obj, variant_id)

    return dict(
        institute=institute_obj,
        case=case_obj,
        variant_type=variant_type,
        format="html",
        **data,
    )


@variant_bp.route("/acmg-sandbox", methods=["GET"])
@templated("variant/acmg_base.html")
def acmg_sandbox() -> dict:
    """Return an empty ACMG page for the sake of classifying variants not found in cases with the algorithm."""
    return dict(CRITERIA=ACMG_CRITERIA, ACMG_OPTIONS=ACMG_OPTIONS)


@variant_bp.route("/<institute_id>/<case_name>/<variant_id>/acmg", methods=["GET", "POST"])
@templated("variant/acmg.html")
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
            ".variant" if variant_obj.get("category") == "snv" else ".sv_variant",
            institute_id=institute_id,
            case_name=case_name,
            variant_id=variant_id,
        )
    )


@variant_bp.route("/<institute_id>/<case_name>/<variant_id>/cnv_acmg", methods=["GET", "POST"])
@templated("variant/cnv_acmg.html")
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
            ".sv_variant", institute_id=institute_id, case_name=case_name, variant_id=variant_id
        )
    )


@variant_bp.route("/<institute_id>/<case_name>/<variant_id>/ccv", methods=["GET", "POST"])
@templated("variant/ccv.html")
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
            ".variant",
            institute_id=institute_id,
            case_name=case_name,
            variant_id=variant_id,
        )
    )


@variant_bp.route("/<institute_id>/<case_name>/<variant_id>/update", methods=["POST"])
def variant_update(institute_id, case_name, variant_id):
    """Update user-defined information about a variant: manual rank, cancer tier,
    CLinGen-CGC-VICC classification, dismissal & mosaic tags."""
    institute_obj, case_obj = institute_and_case(store, institute_id, case_name)
    # The updates only need the stored variant fields, not the HGNC gene information
    variant_obj = store.variant(variant_id, with_gene_info=False)
    if variant_obj is None or variant_obj.get("case_id") != case_obj["_id"]:
        return abort(404)
    user_obj = store.user(current_user.email)
    link = request.referrer

    manual_rank = (
        Markup.escape(request.form.get("manual_rank")) if request.form.get("manual_rank") else None
    )
    cancer_tier = (
        Markup.escape(request.form.get("cancer_tier")) if request.form.get("cancer_tier") else None
    )
    escat_tier = (
        Markup.escape(request.form.get("escat_tier")) if request.form.get("escat_tier") else None
    )
    if manual_rank:
        try:
            new_manual_rank = int(manual_rank) if manual_rank != "-1" else None
        except ValueError:
            LOG.warning("Attempt to update manual rank with invalid value {}".format(manual_rank))
            manual_rank = "-1"
            new_manual_rank = -1

        store.update_manual_rank(
            institute_obj, case_obj, user_obj, link, variant_obj, new_manual_rank
        )
        if new_manual_rank:
            flash("Variant tag was updated", "info")
        else:
            flash("Variant tag was reset", "info")
    elif cancer_tier:
        try:
            new_cancer_tier = cancer_tier if cancer_tier != "-1" else None
        except ValueError:
            LOG.warning(
                "Attempt to update AMP cancer tier with invalid value {}".format(cancer_tier)
            )
            cancer_tier = "-1"
            new_cancer_tier = "-1"

        store.update_cancer_tier(
            institute_obj, case_obj, user_obj, link, variant_obj, "cancer_tier", new_cancer_tier
        )
        if new_cancer_tier:
            flash("AMP variant tier was updated", "info")
        else:
            flash("AMP variant tier was reset", "info")
    elif escat_tier:
        try:
            new_escat_tier = escat_tier if escat_tier != "-1" else None
        except ValueError:
            LOG.warning("Attempt to update ESCAT tier with invalid value {}".format(escat_tier))
            escat_tier = "-1"
            new_escat_tier = "-1"

        store.update_cancer_tier(
            institute_obj, case_obj, user_obj, link, variant_obj, "escat_tier", new_escat_tier
        )
        if new_escat_tier:
            flash("ESCAT variant tier was updated", "info")
        else:
            flash("ESCAT variant tier was reset", "info")
    elif request.form.get("acmg_classification"):
        new_acmg = request.form["acmg_classification"]
        acmg_classification = variant_obj.get("acmg_classification")
        # If there already is a classification and the same one is sent again this means that
        # We want to remove the classification
        if isinstance(acmg_classification, int) and (new_acmg == ACMG_MAP[acmg_classification]):
            new_acmg = None

        store.submit_evaluation(
            variant_obj=variant_obj,
            user_obj=user_obj,
            institute_obj=institute_obj,
            case_obj=case_obj,
            link=link,
            classification=new_acmg,
        )
        flash("updated ACMG classification: {}".format(new_acmg), "info")

    elif request.form.get("ccv_classification"):
        new_ccv = request.form["ccv_classification"]
        ccv_classification = variant_obj.get("ccv_classification")
        # If there already is a classification and the same one is sent again this means that
        # We want to remove the classification
        if isinstance(ccv_classification, int) and (new_ccv == CCV_MAP[ccv_classification]):
            new_ccv = None

        store.submit_ccv_evaluation(
            variant_obj=variant_obj,
            user_obj=user_obj,
            institute_obj=institute_obj,
            case_obj=case_obj,
            link=link,
            classification=new_ccv,
        )
        flash("updated ClinGen-CGC-VIGG classification: {}".format(new_ccv), "info")

    new_dismiss = request.form.getlist("dismiss_variant")
    if new_dismiss:
        store.update_dismiss_variant(
            institute_obj, case_obj, user_obj, link, variant_obj, new_dismiss
        )
        flash("Dismissed variant: {}".format(new_dismiss), "info")

    variant_dismiss = variant_obj.get("dismiss_variant")
    if variant_dismiss and not new_dismiss:
        if "dismiss" in request.form:
            store.update_dismiss_variant(
                institute_obj, case_obj, user_obj, link, variant_obj, new_dismiss
            )
            flash(
                "Reset variant dismissal: {}".format(variant_obj.get("dismiss_variant")),
                "info",
            )
        else:
            LOG.debug(
                "DO NOT reset variant dismissal: {}".format(",".join(variant_dismiss), "info")
            )

    mosaic_tags = request.form.getlist("mosaic_tags")
    if mosaic_tags:
        store.update_mosaic_tags(institute_obj, case_obj, user_obj, link, variant_obj, mosaic_tags)
        flash("Added mosaic tags: {}".format(mosaic_tags), "info")

    variant_mosaic = variant_obj.get("mosaic_tags")
    if variant_mosaic and not mosaic_tags:
        if "mosaic" in request.form:
            store.update_mosaic_tags(
                institute_obj, case_obj, user_obj, link, variant_obj, mosaic_tags
            )
            flash("Reset mosaic tags: {}".format(",".join(variant_mosaic), "info"))

    if _wants_json(request):
        return jsonify(
            {
                "messages": get_flashed_messages(with_categories=True),
                "activity_html": render_template(
                    "variant/activity.html",
                    events=variant_activity_events(
                        store, institute_obj, case_obj, variant_obj["variant_id"]
                    ),
                ),
            }
        )
    return safe_redirect_back(request)


def _wants_json(req) -> bool:
    """True if the request asks for JSON rather than a page, as the variant page scripts do when
    they save a form without reloading the page."""
    return req.accept_mimetypes.best == "application/json"


@variant_bp.route("/evaluations/<evaluation_id>", methods=["GET", "POST"])
@templated("variant/acmg.html")
def evaluation(evaluation_id):
    """Show, edit or delete an ACMG evaluation."""
    evaluation_obj = store.get_evaluation(evaluation_id)
    if evaluation_obj is None:
        flash("Evaluation was not found in database", "warning")
        return safe_redirect_back(request)
    evaluation_controller(store, evaluation_obj)
    if request.method == "POST":
        store.delete_evaluation(evaluation_obj)

        if check_reset_variant_classification(store=store, evaluation_obj=evaluation_obj):
            flash("ACMG classification was modified.", "info")
            link = url_for(
                (
                    ".sv_variant"
                    if (evaluation_obj.get("variant") or {}).get("category") in ["sv", "cancer_sv"]
                    else ".variant"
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
        return render_template("variant/cnv_acmg.html", **data)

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


@variant_bp.route("/api/v1/acmg")
@public_endpoint
def acmg():
    """Calculate an ACMG classification from submitted criteria."""
    criteria = request.args.getlist("criterion")
    classification = get_acmg(criteria)

    acmg_bayesian = get_acmg_temperature(criteria)
    acmg_conflicts = get_acmg_conflicts(criteria)
    return jsonify({"classification": classification, "conflicts": acmg_conflicts, **acmg_bayesian})


@variant_bp.route("/api/v1/cnv_acmg")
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


@variant_bp.route("/api/v1/gene_has_full_coverage/<institute_id>/<case_name>/<variant_id>/")
def gene_has_full_coverage(institute_id, case_name, variant_id):
    """Check if gene has full coverage using chanjo2 endpoint"""
    institute_obj, case_obj = institute_and_case(store, institute_id, case_name)
    variant_obj = store.variant(variant_id)

    return jsonify(
        {"gene_has_full_coverage": get_gene_has_full_coverage(institute_obj, case_obj, variant_obj)}
    )


@variant_bp.route("/ccv_evaluations/<evaluation_id>", methods=["GET", "POST"])
@templated("variant/ccv.html")
def ccv_evaluation(evaluation_id):
    """Show, edit or delete an ClinGen-CGC-VIGG evaluation."""

    evaluation_obj = store.get_ccv_evaluation(evaluation_id)
    if evaluation_obj is None:
        flash("Evaluation was not found in database", "warning")
        return safe_redirect_back(request)
    ccv_evaluation_controller(store, evaluation_obj)
    if request.method == "POST":
        link = url_for(
            ".variant",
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


@variant_bp.route("/api/v1/ccv")
@public_endpoint
def ccv():
    """Calculate an ClinGen-CVC-VIGG classification from submitted criteria."""
    criteria = request.args.getlist("criterion")
    classification = get_ccv(criteria)

    ccv_bayesian = get_ccv_temperature(criteria)
    ccv_conflicts = get_ccv_conflicts(criteria)
    return jsonify({"classification": classification, "conflicts": ccv_conflicts, **ccv_bayesian})


@variant_bp.route("/api/v1/litvar/sensor/<rsid>", methods=["GET"])
def litvar_sensor(rsid):
    """Check if an rsID is available in LitVar without triggering browser CORS restrictions.

    Returns 200 with rsid, link and pmids_count when found; 200 with empty body when not found.
    Returns 400 for an invalid rsID format, 503 for upstream/network/payload errors.
    """
    if not re.fullmatch(r"rs\d+", rsid):
        return jsonify({}), 400

    try:
        response = requests.get(LITVAR_SENSOR_URL.format(rsid), timeout=5)
    except requests.RequestException:
        LOG.warning("LitVar request failed for %s", rsid)
        return jsonify({}), 503

    if response.status_code == 404:
        return jsonify({}), 200

    if response.status_code != 200:
        LOG.warning("LitVar request returned status %s for %s", response.status_code, rsid)
        return jsonify({}), 503

    try:
        litvar_payload = response.json()
    except ValueError:
        LOG.warning("LitVar response could not be decoded for %s", rsid)
        return jsonify({}), 503

    link = litvar_payload.get("link")
    if not link:
        return jsonify({}), 200

    return jsonify(
        {
            "rsid": rsid,
            "link": link,
            "pmids_count": litvar_payload.get("pmids_count", 0),
        }
    )


@variant_bp.route("/api/v1/litvar/autocomplete", methods=["GET"])
def litvar_autocomplete():
    """Resolve a LitVar deep link from an autocomplete query using the first rsID match."""
    query = (request.args.get("query") or "").strip()
    if not query:
        return jsonify({}), 400

    try:
        response = requests.get(LITVAR_AUTOCOMPLETE_URL, params={"query": query}, timeout=5)
    except requests.RequestException:
        LOG.warning("LitVar autocomplete request failed for query %s", query)
        return jsonify({}), 503

    if response.status_code != 200:
        LOG.warning(
            "LitVar autocomplete returned status %s for query %s", response.status_code, query
        )
        return jsonify({}), 503

    try:
        autocomplete_payload = response.json()
    except ValueError:
        LOG.warning("LitVar autocomplete payload could not be decoded for query %s", query)
        return jsonify({}), 503

    if not isinstance(autocomplete_payload, list):
        LOG.warning("LitVar autocomplete payload had unexpected type for query %s", query)
        return jsonify({}), 503

    match = next(
        (
            item
            for item in autocomplete_payload
            if re.fullmatch(r"rs\d+", str(item.get("rsid", "")))
        ),
        None,
    )
    if not match:
        return jsonify({"query": query}), 200

    rsid = match["rsid"]
    link = f"{LITVAR_DOCSUM_URL}?{urlencode({'variant': f'litvar@{rsid}##', 'query': query})}"

    return jsonify(
        {
            "query": query,
            "rsid": rsid,
            "link": link,
            "pmids_count": match.get("pmids_count", 0),
        }
    )


@variant_bp.route(
    "/<institute_id>/<case_name>/<variant_id>/<order>",
    methods=["POST"],
)
def verify(institute_id, case_name, variant_id, order):
    """Start procedure to validate variant using other techniques."""
    comment = request.form.get("verification_comment")

    try:
        variant_verification(
            store=store,
            institute_id=institute_id,
            case_name=case_name,
            comment=comment,
            variant_id=variant_id,
            sender=current_app.config.get("MAIL_USERNAME"),
            variant_url=request.referrer,
            order=order,
            url_builder=url_for,
        )
    except MissingVerificationRecipientError:
        flash(
            "No Sanger verification recipients are configured for this institute. Please update the institute settings to add recipient email addresses.",
            "danger",
        )

    return safe_redirect_back(request)


@variant_bp.route("/marrvel/<build>/<variant_id>", methods=["GET"])
def marrvel_link(build, variant_id):
    """Redirect to MARRVEL when user clicks on the relative button on variant page"""
    variant_obj = store.variant(document_id=variant_id)
    build = "38" if "38" in str(build) else "37"

    url_template = "http://marrvel.org/human/variant/{}:{} {}>{}"
    chrom = variant_obj["chromosome"]
    start = variant_obj["position"]
    ref = variant_obj["reference"]
    alt = variant_obj["alternative"]

    if build == "38":  # liftover is necessary before returning link
        client = BroadLiftoverApiClient()
        if mapped_coords := client.liftover(
            build_from=build,
            chrom=variant_obj.get("chromosome"),
            start=variant_obj.get("position"),
            end=variant_obj.get("end"),
        ):
            chrom = mapped_coords["output_chrom"].replace("chr", "")
            start = mapped_coords["output_start"]
        else:
            flash(
                "MARRVEL requires variant coordinates in genome build 37, but variant liftover failed",
                "warning",
            )
            return safe_redirect_back(request)

    return redirect(url_template.format(chrom, start, ref, alt), code=302)
