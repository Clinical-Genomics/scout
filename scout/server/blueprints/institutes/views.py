# -*- coding: utf-8 -*-
import json
import logging

from flask import Blueprint, abort, flash, jsonify, render_template, request
from flask_login import current_user
from pymongo import DESCENDING

from scout.constants import (
    ACMG_COMPLETE_MAP,
    ACMG_MAP,
    CALLERS,
    CCV_COMPLETE_MAP,
    CCV_MAP,
    INHERITANCE_PALETTE,
    SANGER_OPTIONS,
    SECONDARY_CRITERIA,
    VERBS_ICONS_MAP,
    VERBS_MAP,
)
from scout.server.blueprints.variants.controllers import update_form_hgnc_symbols
from scout.server.extensions import beacon, loqusdb, store
from scout.server.utils import (
    institute_and_case,
    jsonconverter,
    safe_redirect_back,
    templated,
    user_institutes,
)

from . import controllers
from .forms import GeneVariantFiltersForm, InstituteForm

LOG = logging.getLogger(__name__)

blueprint = Blueprint(
    "overview",
    __name__,
    template_folder="templates",
    static_folder="static",
    static_url_path="/overview/static",
)


@blueprint.route("/overview/timeline", methods=["GET"])
@templated("overview/timeline.html")
def timeline():
    data = {"events": controllers.get_timeline_data(request.args.get("limit") or "50")}
    data["verbs_map"] = VERBS_MAP
    data["verbs_icons"] = VERBS_ICONS_MAP
    return dict(**data)


@blueprint.route("/api/v1/institutes", methods=["GET"])
def api_institutes():
    """API endpoint that returns institutes data"""
    data = dict(institutes=controllers.institutes())
    return jsonify(data)


@blueprint.route("/api/v1/institutes/<institute_id>/cases", methods=["GET", "POST"])
def api_cases(institute_id):
    """API endpoint that returns all cases for a given institute"""
    case_data = controllers.cases(store, request, institute_id)
    json_cases = json.dumps({"cases": case_data}, default=jsonconverter)
    return json_cases


@blueprint.route("/<institute_id>/cases", methods=["GET", "POST"])
@templated("overview/cases.html")
def cases(institute_id):
    """Display a list of cases for an institute."""
    return controllers.cases(store, request, institute_id)


def _institute_variants_page(institute_id: str, listing: str):
    """Render, or export, the filtered and paginated causatives or verified variants.

    The filter form is submitted with GET. An "export" arg of "csv" or "managed" downloads all
    variants matching the filters instead of a page of them.
    """
    institute_obj = institute_and_case(store, institute_id)
    form, institute_ids = controllers.institute_variants_filter_form(
        store, institute_id, listing, request.args
    )
    data = {"variants": [], "result_size": 0, "page": 1, "verified_stats": None}

    if not form.validate():
        for field_errors in form.errors.values():
            for error in field_errors:
                flash(error, "warning")
    else:
        export = request.args.get("export")
        if export == "csv":
            return controllers.export_institute_variants_csv(store, listing, form, institute_ids)
        if export == "managed":
            return controllers.export_institute_variants_managed(
                store, listing, form, institute_ids
            )
        data = controllers.institute_variants(
            store,
            listing,
            form,
            institute_ids,
            page=request.args.get("page", 1, type=int),
        )

    return render_template(
        f"overview/{listing}.html",
        acmg_map={key: ACMG_COMPLETE_MAP[value] for key, value in ACMG_MAP.items()},
        callers=CALLERS,
        ccv_map={key: CCV_COMPLETE_MAP[value] for key, value in CCV_MAP.items()},
        form=form,
        inherit_palette=INHERITANCE_PALETTE,
        institute=institute_obj,
        listing=listing,
        multi_institute=len(institute_ids) > 1,
        per_page=controllers.INSTITUTE_VARIANTS_PER_PAGE,
        sanger_options=SANGER_OPTIONS,
        **data,
    )


@blueprint.route("/<institute_id>/verified")
def verified(institute_id):
    """Display verified variants for one or more institutes."""
    return _institute_variants_page(institute_id, "verified")


@blueprint.route("/<institute_id>/causatives")
def causatives(institute_id):
    """Display causative variants for one or more institutes."""
    return _institute_variants_page(institute_id, "causatives")


@blueprint.route("/<institute_id>/<type>/get_managed_infile", methods=["GET"])
def get_managed_infile(institute_id: str, type: str):
    """Download causative or verified variants as a managed variants infile.
    Filters given as request args are applied, as on the causatives and verified pages."""
    if type not in controllers.INSTITUTE_VARIANT_LISTINGS:
        return abort(404)
    institute_and_case(store, institute_id)
    form, institute_ids = controllers.institute_variants_filter_form(
        store, institute_id, type, request.args
    )
    if not form.validate():
        flash("Invalid variant filters", "warning")
        return safe_redirect_back(request)
    return controllers.export_institute_variants_managed(store, type, form, institute_ids)


@blueprint.route("/<institute_id>/filters", methods=["GET"])
@templated("overview/filters.html")
def filters(institute_id):
    form = request.form

    institute_obj = institute_and_case(store, institute_id)

    filters = controllers.filters(store, institute_id)

    return dict(institute=institute_obj, form=form, filters=filters)


@blueprint.route("/<institute_id>/lock_filter/<filter_id>", methods=["POST"])
def lock_filter(institute_id, filter_id):
    filter_lock = request.form.get("filter_lock", "False")
    LOG.debug(
        "Attempting to toggle lock %s for %s with status %s",
        filter_id,
        institute_id,
        filter_lock,
    )

    if filter_lock == "True":
        filter_obj = controllers.unlock_filter(store, current_user, filter_id)

    if filter_lock == "False" or not filter_lock:
        filter_obj = controllers.lock_filter(store, current_user, filter_id)

    return safe_redirect_back(request)


def authorize_institute_access(institute_ids_requested: list, users_institute_ids: list) -> list:
    """Check requested institute identifiers against the current user's institute identifiers
    and return the intersection of the two lists. If the user is admin the request and return lists are allowed to stay empty.
    Otherwise, it is populated with all the users institute identifiers.
    """
    if not institute_ids_requested and current_user.is_admin is False:
        institute_ids_requested = users_institute_ids

    return [inst for inst in institute_ids_requested if inst in users_institute_ids]


@blueprint.route("/<institute_id>/gene_variants", methods=["GET", "POST"])
@templated("overview/gene_variants.html")
def gene_variants(institute_id):
    """Display a list of SNV variants."""

    page = int(request.form.get("page", 1))
    result_size = None
    institute_obj = institute_and_case(store, institute_id)

    data = {}

    institute_choices = [
        (inst["_id"], f"{inst['display_name']} ({inst['_id']})")
        for inst in sorted(
            user_institutes(store, current_user), key=lambda i: i["display_name"].lower()
        )
    ]
    form = GeneVariantFiltersForm()
    form.institute.choices = institute_choices
    users_institute_ids = [choice[0] for choice in institute_choices]

    if request.method == "GET":
        form.process(request.args)
    else:  # POST
        form.process(request.form)

        if isinstance(form.variant_type.data, str):
            form.variant_type.data = [form.variant_type.data]
        if isinstance(form.category.data, str):
            form.category.data = [form.category.data]

        if form.variant_type.data == []:
            form.variant_type.data = ["clinical"]
        variant_type = form.data.get("variant_type")

        category = form.data.get("category") or ["snv", "sv"]

        update_form_hgnc_symbols(store=store, case_obj=None, form=form)

        if not form.hgnc_symbols.data and not form.simple_id.data:
            flash("Either HGNC gene symbols or a simple variant ID is required", "warning")
            return safe_redirect_back(request)

        if form.simple_id.data and any(
            [
                getattr(form, criterium).data
                for criterium in set(["hgnc_symbols"] + SECONDARY_CRITERIA) - set(["rank_score"])
                if hasattr(form, criterium)
            ]
        ):
            flash(
                "Search by variant Simple ID cannot be combined with other variant filter options, only institute and case filter options.",
                "warning",
            )

            return render_template(
                "/overview/gene_variants.html",
                form=form,
                institute=institute_obj,
                result_size=result_size,
                page=page,
            )

        if not form.validate():
            seen = set()
            for field_errors in form.errors.values():
                for error in field_errors:
                    if error not in seen:
                        seen.add(error)
                        flash(error, "warning")
            return safe_redirect_back(request)

        variants_query = store.build_variant_query(
            query=form.data,
            institute_ids=authorize_institute_access(form.institute.data, users_institute_ids),
            category=category,
            variant_type=variant_type,
        )

        results = store.variant_collection.find(variants_query).sort([("rank_score", DESCENDING)])

        result_size = store.variant_collection.count_documents(variants_query)

        if request.form.get("filter_export_variants"):
            return controllers.export_gene_variants(
                store=store,
                gene_symbol=request.form.get("hgnc_symbols").split(",")[0].strip(),
                results=results,
            )

        data = controllers.gene_variants(
            store, results=results, page=page
        )  # decorated variant results, max 50 in a page

    return dict(
        institute=institute_obj,
        form=form,
        inherit_palette=INHERITANCE_PALETTE,
        page=page,
        result_size=result_size,
        **data,
    )


# MOST OF THE CONTENT OF THIS ENDPOINT WILL BE REMOVED AND INCLUDED INTO THE BEACON EXTENSION UNDER SERVER/EXTENSIONS
@blueprint.route("/overview/<institute_id>/add_beacon_dataset", methods=["POST"])
def add_beacon_dataset(institute_id):
    """Add a dataset to Beacon for a given institute"""
    if current_user.is_admin is False:
        flash(
            "Only an admin can create a new Beacon dataset",
            "warning",
        )
        return safe_redirect_back(request)

    dataset_id = request.form.get("beacon_dataset")
    institute_obj = store.institute(institute_id)

    beacon.add_dataset(institute_obj, dataset_id)
    return safe_redirect_back(request)


@blueprint.route("/overview/<institute_id>/settings", methods=["GET", "POST"])
def institute_settings(institute_id):
    """Show institute settings page"""

    if institute_id not in current_user.institutes and current_user.is_admin is False:
        flash(
            "Current user doesn't have the permission to modify this institute",
            "warning",
        )
        return safe_redirect_back(request)

    institute_obj = store.institute(institute_id)
    institute_form = InstituteForm(request.form)

    beacon_form = controllers.populate_beacon_form(institute_obj)

    # if institute is to be updated
    if request.method == "POST" and institute_form.validate_on_submit():
        institute_obj = controllers.update_institute_settings(store, institute_obj, request.form)
        if isinstance(institute_obj, dict):
            flash("institute was updated ", "success")
        else:  # an error message was retuned
            flash(institute_obj, "warning")
            return safe_redirect_back(request)

    data = controllers.institute(store, institute_id)
    loqus_instances = loqusdb.loqus_ids if hasattr(loqusdb, "loqus_ids") else []
    default_phenotypes = controllers.populate_institute_form(institute_form, institute_obj)

    return render_template(
        "/overview/institute_settings.html",
        form=institute_form,
        beacon_form=beacon_form,
        default_phenotypes=default_phenotypes,
        loqus_instances=loqus_instances,
        panel=1,
        **data,
    )


@blueprint.route("/overview/<institute_id>/users", methods=["GET"])
def institute_users(institute_id):
    """Should institute users list"""

    if institute_id not in current_user.institutes and current_user.is_admin is False:
        flash(
            "Current user doesn't have the permission to modify this institute",
            "warning",
        )
        return safe_redirect_back(request)
    data = controllers.institute(store, institute_id)
    return render_template("/overview/users.html", panel=2, **data)
