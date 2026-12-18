import decimal
import io
import logging
import re
from collections.abc import Iterable
from typing import Any

from flask import Response, flash, request, session, url_for
from flask_login import current_user
from flask_wtf import FlaskForm
from markupsafe import Markup
from pymongo import ASCENDING
from pymongo.cursor import Cursor
from werkzeug.datastructures import Headers, ImmutableMultiDict, MultiDict
from werkzeug.local import LocalProxy
from wtforms import DecimalField

from scout.adapter import MongoAdapter
from scout.build.variant.gene import build_gene
from scout.constants import (
    ACMG_COMPLETE_MAP,
    ACMG_MAP,
    CANCER_EXPORT_HEADER,
    CANCER_SPECIFIC_VARIANT_DISMISS_OPTIONS,
    CANCER_TIER_OPTIONS,
    CCV_COMPLETE_MAP,
    CCV_MAP,
    CHROMOSOMES,
    CHROMOSOMES_38,
    CLINSIG_MAP,
    DISMISS_VARIANT_OPTIONS,
    ESCAT_TIER_OPTIONS,
    EXPORT_HEADER,
    EXPORTED_VARIANTS_LIMIT,
    FUSION_EXPORT_HEADER,
    GENETIC_MODELS_PALETTE,
    INHERITANCE_PALETTE,
    MANUAL_RANK_OPTIONS,
    MOSAICISM_OPTIONS,
    SEVERE_SO_TERMS,
    SV_EXPORT_HEADER,
    VARIANTS_TARGET_FROM_CATEGORY,
)
from scout.constants.filters import CLINICAL_FILTER_BASE_OUTLIER_METHYLATION
from scout.server.blueprints.variant.utils import (
    clinsig_human,
    get_callers,
    get_filters,
    get_str_mc,
    get_str_mc_allele,
    populate_dismiss_variant_choices,
    predictions,
    sort_compounds,
    update_representative_gene,
    update_variant_case_panels,
)
from scout.server.blueprints.variants.forms import BetterDecimalField, VariantFiltersForm
from scout.server.extensions import store
from scout.server.links import add_gene_links, cosmic_links, str_source_link
from scout.server.utils import (
    case_has_alignments,
    case_has_mt_alignments,
    get_case_genome_build,
    institute_and_case,
    safe_redirect_back,
    user_institutes,
)

from .forms import (
    FILTERSFORMCLASS,
    CancerFiltersForm,
    CancerSvFiltersForm,
    FiltersForm,
    FusionFiltersForm,
    MeiFiltersForm,
    StrFiltersForm,
    SvFiltersForm,
)
from .utils import update_case_panels

SV_VARIANT_PAGE = "variant.sv_variant"
VARIANT_PAGE = "variant.variant"
CANCER_VARIANT_PAGE = "variant.cancer_variant"
DISMISS_VARIANT_LINK = {
    "sv": SV_VARIANT_PAGE,
    "cancer_sv": SV_VARIANT_PAGE,
    "mei": SV_VARIANT_PAGE,
    "str": VARIANT_PAGE,
    "snv": VARIANT_PAGE,
    "cancer": CANCER_VARIANT_PAGE,
}

# Variant gene fields shown from the current hgnc gene on the variants lists
CURRENT_GENE_FIELDS = ["hgnc_symbol", "phenotypes", "incomplete_penetrance"]
# The hgnc gene fields used by build_gene, when saving genes on STR variants loaded without them
STR_GENE_BUILD_FIELDS = [
    "hgnc_symbol",
    "ensembl_id",
    "description",
    "inheritance_models",
    "phenotypes",
]

LOG = logging.getLogger(__name__)


def get_variants_page(form=ImmutableMultiDict) -> int:
    """Get current variants page from request data"""
    pages = form.getlist("page")
    if pages:
        return int(Markup.escape(pages[0]))
    else:
        return 1


def get_expand_search(form=ImmutableMultiDict) -> bool:
    """Checks whether to expand filters window or not"""
    pages = form.getlist("page")
    return pages == ["1"]


def populate_force_show_unaffected_vars(institute_obj, form):
    """Whenever a user institute contains the key/value check_show_all_vars=True,
    then all variants (and not only those occurring in affected individuals) should be shown

    Args:
        institute_obj(dict): scout.models.institute
        form(VariantFiltersForm)
    """
    if institute_obj.get("check_show_all_vars"):
        form.show_unaffected.data = True


def populate_persistent_filters_choices(
    institute_id: str, category: str, form: ImmutableMultiDict
) -> list[dict]:
    """Populate the options present in the form.filters on variants page, directly setting on the form.
    Also return a convenient list of filters for use in filter update macros.
    """
    available_filters = list(store.filters(institute_id, category))
    form.filters.choices = [
        (filter.get("_id"), filter.get("display_name"))
        for filter in sorted(available_filters, key=lambda f: f.get("display_name", "").lower())
    ]
    return available_filters


def populate_chrom_choices(form, case_obj):
    """Populate the option of the chromosome select according to the case genome build"""
    # Populate chromosome choices
    chromosomes = CHROMOSOMES if get_case_genome_build(case_obj) == "37" else CHROMOSOMES_38
    form.chrom.choices = [(chrom, chrom) for chrom in chromosomes]


def populate_institute_soft_filters(form, institute_obj: dict):
    """Populate the multiselect field 'institute_soft_filters' with all institute's soft filters."""
    if institute_obj.get("soft_filters") and request.method == "GET":
        form.exclude_soft_filtered.data = True
        form.institute_soft_filters.data = institute_obj["soft_filters"]


def set_overlapping_variants(variant_obj: dict, limit_samples: list):
    """Define DNA or WTS variants that are overlapping with a gene of a variant."""
    overlapping_variants, overlapping_outliers = store.hgnc_overlapping(variant_obj, limit_samples)
    variant_obj["overlapping"] = list(overlapping_variants) or None
    variant_obj["overlapping_outliers"] = list(overlapping_outliers) or None


def set_other_case_evaluations(store: MongoAdapter, variant_obj: dict, case_obj: dict):
    """Set the ACMG evaluations of the variant made in other cases, for the variants list badges.

    Includes both SNV (Richards et al. 2015) and CNV (Riggs et al. 2020) evaluations, which share
    the ACMG classes.
    """
    evaluations = []
    for evaluation_obj in store.get_evaluations(variant_obj):
        if evaluation_obj["case_id"] == case_obj["_id"]:
            continue
        evaluation_obj["classification"] = ACMG_COMPLETE_MAP.get(evaluation_obj["classification"])
        evaluations.append(evaluation_obj)

    variant_obj["evaluations"] = evaluations


def variants(
    store,
    institute_obj,
    case_obj,
    variants_query,
    page=1,
    per_page=50,
    query_form=None,
):
    """Pre-process list of variants."""

    skip_count = per_page * max(page - 1, 0)
    variant_res = list(variants_query.skip(skip_count).limit(per_page))

    genome_build = get_case_genome_build(case_obj)
    save_missing_str_genes(store, variant_res, genome_build)
    hgnc_genes = page_hgnc_genes(store, variant_res, genome_build)

    case_dismissed_vars = store.case_dismissed_variants(institute_obj, case_obj)
    institutes = user_institutes(store, current_user)

    update_case_panels(store, case_obj)

    variants = []
    case_affected_inds: list[str] = store._find_affected(case_obj)
    for variant_obj in variant_res:
        set_overlapping_variants(variant_obj=variant_obj, limit_samples=case_affected_inds)

        is_research = variant_obj["variant_type"] == "research"
        set_other_case_evaluations(store, variant_obj, case_obj)

        variant_obj["dismissals"] = store.get_dismissals(
            variant_obj["variant_id"], exclude_case=case_obj["_id"]
        )

        clinical_var_obj = variant_obj
        if is_research:
            variant_obj["research_assessments"] = get_manual_assessments(variant_obj)

            clinical_var_obj = store.variant(
                case_id=case_obj["_id"],
                simple_id=variant_obj["simple_id"],
                variant_type="clinical",
            )

        variant_obj["clinical_assessments"] = get_manual_assessments(clinical_var_obj)

        if case_obj.get("group"):
            variant_obj["group_assessments"] = _get_group_assessments(store, case_obj, variant_obj)

        update_variant_case_panels(case_obj, variant_obj)

        variants.append(
            parse_variant(
                store,
                institute_obj,
                case_obj,
                variant_obj,
                update=True,
                genome_build=genome_build,
                case_dismissed_vars=case_dismissed_vars,
                query_form=query_form,
                institutes=institutes,
                hgnc_genes=hgnc_genes,
            )
        )

    return {"variants": variants}


def _get_group_assessments(store, case_obj, variant_obj):
    """Return manual variant assessments for other cases grouped with this one.

    Args:
        case_obj
    Returns:
        group_assessments(list(dict))
    """
    group_assessments = []

    group_case_ids = set()
    for group_id in case_obj.get("group"):
        group_case_ids.update(store.case_ids_from_group_id(group_id))

        for group_case_id in group_case_ids:
            # Returning an extra assessment for variants from the same case is pointless
            if group_case_id == case_obj["_id"]:
                continue

            cohort_var_obj = store.variant(
                case_id=group_case_id,
                simple_id=variant_obj["simple_id"],
                variant_type=variant_obj["variant_type"],
            )
            group_assessments.extend(get_manual_assessments(cohort_var_obj))

    return group_assessments


def render_variants_page(
    category, institute_id, case_name, form_builder, data_exporter, decorator
) -> dict:
    """Shared logic for SV and MEI variants routes."""
    page = get_variants_page(request.form)
    institute_obj, case_obj = institute_and_case(store, institute_id, case_name)

    # Variant type handling
    variant_type = Markup.escape(
        request.args.get("variant_type", request.form.get("variant_type", "clinical"))
    )
    if variant_type not in ["clinical", "research"]:
        variant_type = "clinical"

    variants_stats = store.case_variants_count(case_obj["_id"], institute_id, variant_type, False)

    set_hpo_clinical_filter(case_obj, request.form)

    if "dismiss_submit" in request.form:
        dismiss_variant_list(
            store,
            institute_obj,
            case_obj,
            DISMISS_VARIANT_LINK[category],
            request.form.getlist("dismiss"),
            request.form.getlist("dismiss_choices"),
        )

    activate_case(store, institute_obj, case_obj, current_user)

    form = form_builder(store, institute_obj, case_obj, category, variant_type)
    populate_institute_soft_filters(form=form, institute_obj=institute_obj)

    populate_chrom_choices(form, case_obj)

    genome_build = get_case_genome_build(case_obj)
    cytobands = store.cytoband_by_chrom(genome_build)

    update_form_hgnc_symbols(store, case_obj, form)

    variants_query = store.variants(
        case_obj["_id"], category=category, query=form.data, build=genome_build
    )
    result_size = store.count_variants(case_obj["_id"], form.data, category, build=genome_build)

    if request.form.get("export"):
        return data_exporter(
            store=store, case_obj=case_obj, variants_query=variants_query, category=category
        )

    args = [store, institute_obj, case_obj, variants_query, page]
    if category == "snv":
        args.append(form.data)
    elif category == "cancer":
        args.append(form)

    data = decorator(*args)

    dismiss_variant_options = (
        {
            **populate_dismiss_variant_choices(institute_obj=institute_obj),
            **CANCER_SPECIFIC_VARIANT_DISMISS_OPTIONS,
        }
        if category in ["cancer_sv", "cancer"]
        else populate_dismiss_variant_choices(institute_obj=institute_obj)
    )

    return dict(
        case=case_obj,
        cytobands=cytobands,
        dismiss_variant_options=dismiss_variant_options,
        scroll_pos=int(float(request.values.get("scroll_pos", 0) or 0)),
        expand_search=get_expand_search(request.form),
        filters=populate_persistent_filters_choices(
            institute_id=institute_id, category=category, form=form
        ),
        form=form,
        genetic_models_palette=GENETIC_MODELS_PALETTE,
        inherit_palette=INHERITANCE_PALETTE,
        institute=institute_obj,
        manual_rank_options=MANUAL_RANK_OPTIONS,
        page=page,
        result_size=result_size,
        severe_so_terms=SEVERE_SO_TERMS,
        show_dismiss_block=get_show_dismiss_block(),
        total_variants=variants_stats.get(variant_type, {}).get(category, "NA"),
        variant_type=variant_type,
        **data,
    )


def sv_mei_variants(
    store: MongoAdapter,
    institute_obj: dict,
    case_obj: dict,
    variants_query: Cursor,
    page: int = 1,
    per_page: int = 50,
) -> dict[str, Any]:
    """Pre-process list of SV or MEI variants."""
    skip_count = per_page * max(page - 1, 0)

    variants = []
    genome_build = get_case_genome_build(case_obj)

    case_dismissed_vars = store.case_dismissed_variants(institute_obj, case_obj)
    institutes = user_institutes(store, current_user)

    variant_res = list(variants_query.skip(skip_count).limit(per_page))
    hgnc_genes = page_hgnc_genes(store, variant_res, genome_build)

    case_affected_inds: list[str] = store._find_affected(case_obj)
    for variant_obj in variant_res:
        set_overlapping_variants(variant_obj=variant_obj, limit_samples=case_affected_inds)
        set_other_case_evaluations(store, variant_obj, case_obj)

        # show previous classifications for research variants
        clinical_var_obj = variant_obj
        if variant_obj["variant_type"] == "research":
            clinical_var_obj = store.variant(
                case_id=case_obj["_id"],
                simple_id=variant_obj["simple_id"],
                variant_type="clinical",
            )
        if clinical_var_obj is not None:
            variant_obj["clinical_assessments"] = get_manual_assessments(clinical_var_obj)

        variants.append(
            parse_variant(
                store,
                institute_obj,
                case_obj,
                variant_obj,
                genome_build=genome_build,
                case_dismissed_vars=case_dismissed_vars,
                institutes=institutes,
                hgnc_genes=hgnc_genes,
            )
        )

    return {"variants": variants}


def str_variants(
    store: MongoAdapter,
    institute_obj: dict,
    case_obj: dict,
    variants_query: Cursor,
    page: int = 1,
    per_page: int = 50,
):
    """Pre-process list of STR variants."""

    variants_query = variants_query.sort(
        [
            ("hgnc_symbols.0", ASCENDING),
            ("str_repid", ASCENDING),
            ("str_trid", ASCENDING),
            ("chromosome", ASCENDING),
            ("position", ASCENDING),
            ("variant_rank", ASCENDING),
        ]
    )

    return_view_data = {}

    # Provide basic info on alignment files availability for this case
    case_has_alignments(case_obj)
    case_has_mt_alignments(case_obj)

    return_view_data.update(
        variants(
            store,
            institute_obj,
            case_obj,
            variants_query,
            page=page,
            per_page=per_page,
        )
    )

    return return_view_data


def fusion_variants(store, institute_obj, case_obj, variants_query, page=1, per_page=50):
    """Pre-process list of fusion variants."""
    skip_count = per_page * max(page - 1, 0)

    variants = []
    genome_build = get_case_genome_build(case_obj)

    case_dismissed_vars = store.case_dismissed_variants(institute_obj, case_obj)
    institutes = user_institutes(store, current_user)

    variant_res = list(variants_query.skip(skip_count).limit(per_page))
    hgnc_genes = page_hgnc_genes(store, variant_res, genome_build)

    for variant_obj in variant_res:
        # show previous classifications for research variants
        clinical_var_obj = variant_obj
        if variant_obj["variant_type"] == "research":
            clinical_var_obj = store.variant(
                case_id=case_obj["_id"],
                simple_id=variant_obj["simple_id"],
                variant_type="clinical",
            )
        if clinical_var_obj is not None:
            variant_obj["clinical_assessments"] = get_manual_assessments(clinical_var_obj)

        parsed_variant = parse_variant(
            store,
            institute_obj,
            case_obj,
            variant_obj,
            genome_build=genome_build,
            case_dismissed_vars=case_dismissed_vars,
            hgnc_genes=hgnc_genes,
            institutes=institutes,
        )

        variants.append(parsed_variant)

    return {"variants": variants}


def get_manual_rank_assessment(value: int) -> dict[str, str]:
    """Build a manual rank assessment for display."""
    options = MANUAL_RANK_OPTIONS[value]
    return {
        "title": f"Manual rank: {options['description']}",
        "label": options["label"],
        "display_class": options["label_class"],
    }


def get_cancer_tier_assessment(value: int) -> dict[str, str]:
    """Build a cancer tier assessment for display."""
    options = CANCER_TIER_OPTIONS[value]
    return {
        "title": f"Cancer tier: {options['description']}",
        "label": options["label"],
        "display_class": options["label_class"],
    }


def get_escat_tier_assessment(value: int) -> dict[str, str]:
    """Build an ESCAT tier assessment for display."""
    options = ESCAT_TIER_OPTIONS[value]
    return {
        "title": f"ESCAT tier: {options['description']}",
        "label": options["label"],
        "display_class": options["label_class"],
    }


def get_acmg_assessment(value: Any) -> dict[str, str]:
    """Build an ACMG classification assessment for display."""
    if isinstance(value, int):
        value = ACMG_COMPLETE_MAP[ACMG_MAP[value]]

    return {
        "title": f"ACMG: {value['label']}",
        "label": value["short"],
        "display_class": value["color"],
    }


def get_ccv_assessment(value: Any) -> dict[str, str]:
    """Build a ClinGen-CGC-VIGG classification assessment for display."""
    if isinstance(value, int):
        value = CCV_COMPLETE_MAP[CCV_MAP[value]]

    return {
        "title": f"ClinGen-CGC-VIGG: {value['label']}",
        "label": value["short"],
        "display_class": value["color"],
    }


def get_dismiss_assessment(value: list[str | int]) -> dict[str, str]:
    """Build a dismissed variant assessment with its reasons for display."""
    dismiss_variant_options = {
        **DISMISS_VARIANT_OPTIONS,
        **CANCER_SPECIFIC_VARIANT_DISMISS_OPTIONS,
    }

    title = "dismiss:<br>"
    for reason in value:
        reason = int(reason)
        title += "<strong>{}</strong> - {}<br><br>".format(
            dismiss_variant_options[reason]["label"],
            dismiss_variant_options[reason]["description"],
        )

    return {
        "label": "Dismissed",
        "title": title,
        "display_class": "secondary",
    }


def get_mosaic_assessment(value: list[str | int]) -> dict[str, str]:
    """Build a mosaicism assessment with its reasons and classification color."""
    reasons = [int(reason) for reason in value]

    title = "mosaicism:<br>"
    for reason in reasons:
        title += "<strong>{}</strong> - {}<br><br>".format(
            MOSAICISM_OPTIONS[reason]["label"],
            MOSAICISM_OPTIONS[reason]["description"],
        )

    if any(reason in (3, 4) for reason in reasons):
        display_class = MOSAICISM_OPTIONS[4]["label_class"]
    elif any(reason in (1, 2) for reason in reasons):
        display_class = MOSAICISM_OPTIONS[2]["label_class"]
    else:
        display_class = MOSAICISM_OPTIONS[5]["label_class"]

    return {
        "label": "Mosaicism",
        "title": title,
        "display_class": display_class,
    }


def get_manual_assessments(variant_obj: dict[str, Any] | None) -> list[dict[str, str]]:
    """Return manual assessments ready for display.

    Each assessment contains the keys "title", "label", "color" and "display_class".

    Args:
        variant_obj: Variant document containing manual assessments.

    Returns:
        A list of assessment dictionaries.
    """
    assessment_handlers = {
        "acmg_classification": get_acmg_assessment,
        "ccv_classification": get_ccv_assessment,
        "manual_rank": get_manual_rank_assessment,
        "cancer_tier": get_cancer_tier_assessment,
        "escat_tier": get_escat_tier_assessment,
        "dismiss_variant": get_dismiss_assessment,
        "mosaic_tags": get_mosaic_assessment,
    }

    if variant_obj is None:
        return []

    return [
        handler(variant_obj[assessment_type])
        for assessment_type, handler in assessment_handlers.items()
        if variant_obj.get(assessment_type) is not None
    ]


def compounds_need_updating(compounds, dismissed):
    """Checks if the list of compounds for a variant needs to be updated.
     Returns True or False.

    Args:
      compounds (list): list of compounds dictionaries
      dismissed (list): list of case dismissed variant ids

    Returns:
      True or False (bool)
    """
    for compound in compounds:
        if "not_loaded" not in compound:  # This key should be always present
            return True

        if compound["variant"] in dismissed and compound.get("is_dismissed") is not True:
            return True

        if compound.get("is_dismissed") and compound["variant"] not in dismissed:
            return True

    return False


def update_compounds(store, variant_obj, case_dismissed_vars):
    """Check if gene symbol or compound info needs updating and sort compounds.
    Args:
        store(scout.adapter.MongoAdapter)
        variant_obj(scout.models.Variant)
        case_dismissed_variants(list): dismissed vars for this case
    Returns:
        has_changed(boolean)
    """
    has_changed = False
    compounds = variant_obj.get("compounds", [])

    if compounds:
        # Check if we need to update compound information
        if compounds_need_updating(compounds, case_dismissed_vars):
            new_compounds = store.update_variant_compounds(variant_obj)
            variant_obj["compounds"] = new_compounds
            has_changed = True

        variant_obj["compounds"] = sort_compounds(
            variant_obj["compounds"], variant_obj.get("category")
        )

    return has_changed


def save_missing_str_genes(store: MongoAdapter, variant_objs: list[dict], genome_build: str):
    """Build and save genes for the STR variants of a page that only have hgnc_ids.

    STR variants loaded before Scout 4.105 got hgnc_ids but no genes. Their genes are built
    the way the variant loader builds them and saved in one write, the first time they are
    shown, so that gene filters, exports and reports include them afterwards.

    Args:
        store: the database adapter
        variant_objs: the variants of the page, the STR variants without genes are updated in place
        genome_build: the case genome build
    """
    missing_genes = [
        variant_obj
        for variant_obj in variant_objs
        if variant_obj.get("category") == "str"
        and not variant_obj.get("genes")
        and variant_obj.get("hgnc_ids")
    ]
    if not missing_genes:
        return

    hgnc_genes = store.hgnc_genes_by_id(
        {hgnc_id for variant_obj in missing_genes for hgnc_id in variant_obj["hgnc_ids"]},
        build=genome_build,
        fields=STR_GENE_BUILD_FIELDS,
    )
    for variant_obj in missing_genes:
        variant_obj["genes"] = [
            build_gene({"hgnc_id": hgnc_id}, hgnc_genes)
            for hgnc_id in variant_obj["hgnc_ids"]
            if hgnc_id
        ]
    store.variants_update_field(
        {variant_obj["_id"]: variant_obj["genes"] for variant_obj in missing_genes}, "genes"
    )


def page_hgnc_genes(
    store: MongoAdapter, variant_objs: Iterable[dict], genome_build: str
) -> dict[int, dict]:
    """Fetch the current hgnc gene info for all genes of a page of variants, in one query.

    Returns:
        A dict with hgnc_id as key and a gene document with the CURRENT_GENE_FIELDS as value
    """
    hgnc_ids = {
        gene["hgnc_id"]
        for variant_obj in variant_objs
        for gene in variant_obj.get("genes") or []
        if gene.get("hgnc_id")
    }
    return store.hgnc_genes_by_id(hgnc_ids, build=genome_build, fields=CURRENT_GENE_FIELDS)


def add_current_gene_info(variant_obj: dict, hgnc_genes: dict[int, dict], genome_build: str):
    """Show the current gene symbol, phenotypes and incomplete penetrance on the variant genes.

    The values stored on the variant genes at load are overlaid with the current hgnc genes,
    for display only.

    Args:
        variant_obj: the variant, its genes are updated in place
        hgnc_genes: current hgnc genes by hgnc_id, from page_hgnc_genes()
        genome_build: "37" or "38", for the gene links
    """
    for gene_obj in variant_obj.get("genes") or []:
        if not gene_obj.get("hgnc_id"):
            continue
        hgnc_gene = hgnc_genes.get(gene_obj["hgnc_id"])
        if hgnc_gene:
            gene_obj["hgnc_symbol"] = hgnc_gene["hgnc_symbol"]
            gene_obj["phenotypes"] = hgnc_gene.get("phenotypes") or []
            gene_obj["incomplete_penetrance"] = bool(hgnc_gene.get("incomplete_penetrance"))
        # Links are built from the gene symbol
        if gene_obj.get("hgnc_symbol"):
            add_gene_links(gene_obj, genome_build)


def _compound_follow_filter_freq(compound: dict, compound_var_obj: dict, query_form: dict) -> bool:
    """When compound follow filter is selected, apply relevant settings from the query filter onto dismissing compounds.

    compound_variant_obj follows scout.models.Variant, query_form is form data from a VariantFiltersForm.

    There are some similarities between how the query options are filtered that we can reuse, e.g. the freq items
    are filtered the same way.
    """

    # keys as in form, values as on variant_obj
    compound_follow_freq_items = {
        "gnomad_frequency": "gnomad_frequency",
        "local_obs": "local_obs_old",
        "clingen_ngi": "clingen_ngi",
        "swegen": "swegen",
    }

    for item, compound_item_name in compound_follow_freq_items.items():
        raw_form_value = query_form.get(item)
        if not raw_form_value:
            continue

        compound_item = compound_var_obj.get(compound_item_name)
        if compound_item is None:
            continue

        try:
            query_form_item = float(raw_form_value)
        except (TypeError, ValueError):
            flash(f"error converting {query_form_item}", category="error")
            continue

        if float(compound_item) >= query_form_item:
            compound["is_dismissed"] = True
            return True

    return False


def _compound_follow_filter_lt(compound: dict, compound_var_obj: dict, query_form: dict) -> bool:
    """When compound follow filter is selected, apply relevant settings from the query filter onto dismissing compounds.

    There are some similarities between how the query options are filtered that we can reuse, e.g. the positions.

    compound_variant_obj follows scout.models.Variant, query_form is form data from a VariantFiltersForm.

    Returns true if the compound was hidden.
    """
    compound_follow_lt_items = ["cadd_score", "end"]

    for item in compound_follow_lt_items:
        raw_form_value = query_form.get(item)
        if not raw_form_value:
            continue

        compound_item = compound_var_obj.get(item)
        if compound_item is None:
            compound["is_dismissed"] = True
            return True

        try:
            query_form_item = float(raw_form_value)
        except (TypeError, ValueError):
            flash(f"error converting {query_form_item}", category="error")
            continue

        if float(compound_item) < query_form_item:
            compound["is_dismissed"] = True
            return True

    return False


def _compound_follow_filter_gt(compound: dict, compound_var_obj: dict, query_form: dict) -> bool:
    """When compound follow filter is selected, apply relevant settings from the query filter onto dismissing compounds.

    There are some similarities between how the query options are filtered that we can reuse, e.g. the positions.

    compound_variant_obj follows scout.models.Variant, query_form is form data from a VariantFiltersForm.

    Returns true if the compound was hidden.
    """

    compound_follow_gt_items = ["position"]

    for item in compound_follow_gt_items:
        raw_form_value = query_form.get(item)
        if not raw_form_value:
            continue

        compound_item = compound_var_obj.get(item)
        if compound_item is None:
            compound["is_dismissed"] = True
            return True

        try:
            query_form_item = float(raw_form_value)
        except (TypeError, ValueError):
            flash(f"error converting {query_form_item}", category="error")
            continue

        if float(compound_item) > query_form_item:
            compound["is_dismissed"] = True
            return True

    return False


def _compound_follow_filter_in(compound: dict, compound_var_obj: dict, query_form: dict) -> bool:
    """When compound follow filter is selected, apply relevant settings from the query filter onto dismissing compounds.

    There are some similarities between how the query options are filtered that we can reuse, e.g. the ones with
    multiple categories such as sv_type or clin_sig.

    compound_variant_obj follows scout.models.Variant, query_form is form data from a VariantFiltersForm.

    Returns boolean, true if the compound was hidden.
    """

    # keys as in form, values as on variant_obj
    compound_follow_in_items = {
        "svtype": "sub_category",
    }
    for item, compound_item_name in compound_follow_in_items.items():
        query_form_items = query_form.get(item)
        if query_form_items:
            compound_items = []
            compound_items.append(compound_var_obj.get(compound_item_name))

            if not compound_items:
                compound["is_dismissed"] = True
                LOG.info("dismissing it!")
                return True

            if set(compound_items).isdisjoint(set(query_form_items)):
                compound["is_dismissed"] = True
                LOG.info("dismissing it disjoint!")
                return True
    return False


def _compound_follow_filter_in_compound(
    compound: dict, compound_var_obj: dict, query_form: dict
) -> bool:
    """When compound follow filter is selected, apply relevant settings from the query filter onto dismissing compounds.

    There are some similarities between how the query options are filtered that we can reuse, e.g. the ones with
    multiple categories such as region and functional annotations. These are transferred to the compound dict itself
    upon creation, from the compound_var_obj genes and transcripts.

    compound_variant_obj follows scout.models.Variant, query_form is form data from a VariantFiltersForm.

    Returns boolean, true if the compound was hidden.
    """
    compound_follow_in_items = [
        "region_annotations",
        "functional_annotations",
    ]
    for item in compound_follow_in_items:
        query_form_items = query_form.get(item)
        if query_form_items:
            compound_items = compound.get(item)
            if not compound_items:
                compound["is_dismissed"] = True
                return True

            split_any_gene_items = [
                possible_gene_item.split(":")[-1]
                for possible_gene_item in compound_items
                if ":" in possible_gene_item
            ]
            if split_any_gene_items:
                compound_items = split_any_gene_items

            if set(compound_items).isdisjoint(set(query_form_items)):
                compound["is_dismissed"] = True
                return True
    return False


def _compound_follow_filter_clnsig(
    compound: dict, compound_var_obj: dict, query_form: dict
) -> bool:
    """When compound follow filter is selected, apply relevant settings from the query filter onto dismissing compounds.

    There are some filter options that are rather unique, like the ClinVar one.

    If prioritise_clinvar is checked, variants are currently never dismissed on ClinSig alone.
    With clinsig_conflicts, ClinVar conflicts with a submission among the selected
    classifications are kept, as in the variants query.

    Returns boolean, true if the compound was hidden.
    """
    query_rank = []
    query_str_rank = []

    if query_form.get("prioritise_clinvar"):
        return False

    clinsig = query_form.get("clinsig")
    if clinsig:
        for item in clinsig:
            query_rank.append(int(item))
            # also search for human readable clinsig values
            query_rank.append(CLINSIG_MAP[int(item)])
            query_str_rank.append(CLINSIG_MAP[int(item)])

        str_re = re.compile("|".join(query_str_rank))

        compound_clnsig = compound_var_obj.get("clnsig")
        if compound_clnsig:
            for compound_clnsig_item in compound_clnsig:
                clnsig_value = compound_clnsig_item.get("value")
                if clnsig_value in query_rank or (
                    isinstance(clnsig_value, str) and str_re.match(clnsig_value)
                ):
                    return False

        if query_form.get("clinsig_conflicts") and not query_form.get("clinsig_exclude"):
            for conflict in compound_var_obj.get("clnsig_conflicts") or []:
                if conflict.get("value") in query_rank:
                    return False

        compound["is_dismissed"] = True
        return True

    return False


def _compound_follow_filter_spliceai(
    compound: dict, compound_var_obj: dict, query_form: dict
) -> bool:
    """Apply the SpliceAI threshold when compounds follow the variant filter.

    Return whether the compound was hidden.
    """
    raw_threshold = query_form.get("spliceai_score")
    if raw_threshold is None:
        return False

    try:
        threshold = float(raw_threshold)
    except (TypeError, ValueError):
        flash(f"error converting {raw_threshold}", category="error")
        return False

    scores = [
        gene["spliceai_score"]
        for gene in compound_var_obj.get("genes", [])
        if gene.get("spliceai_score") is not None
    ]
    if not scores or max(scores) <= threshold:
        compound["is_dismissed"] = True
        return True

    return False


def compound_follow_filter(compound: dict, compound_var_obj: dict, query_form: dict):
    """When compound follow filter is selected, apply relevant settings from the query filter onto dismissing compounds.

    There are some similarities between how the query options are filtered that we can reuse, e.g. the freq items
    are filtered the same way.

    compound_variant_obj follows scout.models.Variant, query_form is form data from a VariantFiltersForm.
    """

    if _compound_follow_filter_lt(compound, compound_var_obj, query_form):
        return

    if _compound_follow_filter_gt(compound, compound_var_obj, query_form):
        return

    if _compound_follow_filter_freq(compound, compound_var_obj, query_form):
        return

    if _compound_follow_filter_in(compound, compound_var_obj, query_form):
        return

    if _compound_follow_filter_in_compound(compound, compound_var_obj, query_form):
        return

    if _compound_follow_filter_clnsig(compound, compound_var_obj, query_form):
        return

    if _compound_follow_filter_spliceai(compound, compound_var_obj, query_form):
        return


def hide_compounds_query(store: MongoAdapter, variant_obj: dict, query_form: dict):
    """Check compound against current query form values.
    Check the query hide rank score, and dismiss compound from current view if its rank score is equal or lower.
    If compound follow filter is selected, apply relevant settings from the query filter onto dismissing compounds.
    If a hiding compounds was engaged, non_loaded variants are considered of small interest to the users and also shaded.

    variant_obj follows scout.models.Variant.
    query_form is data derived from a VariantFiltersForm.
    """

    if not query_form:
        return

    for compound in variant_obj.get("compounds", []):
        rank_score = compound.get("rank_score")

        if query_form.get("compound_rank_score") and (
            rank_score is None or rank_score <= int(query_form.get("compound_rank_score"))
        ):
            compound["is_dismissed"] = True
            continue

        if query_form.get("compound_follow_filter"):
            compound_var_obj = store.variant(compound.get("variant"))
            if not compound_var_obj:
                compound["is_dismissed"] = True
                continue
            compound_follow_filter(compound, compound_var_obj, query_form)


def parse_variant(
    store: MongoAdapter,
    institute_obj: dict,
    case_obj: dict,
    variant_obj: dict,
    update: bool = False,
    genome_build: str = "37",
    get_compounds: bool = True,
    case_dismissed_vars: list = [],
    query_form: dict = None,
    institutes: list[dict] | None = None,
    hgnc_genes: dict[int, dict] | None = None,
):
    """Parse information about variants.
    - Adds information about compounds and genes
    - Updates some information about compounds if necessary and 'update=True'
    - Hide compound variants if query form filter indicates so.

    Args details:
        get_compounds - flags if compounds should be added to the returned variant object
        case_dismissed_vars - list of dismissed variants for this case
        query_form - query form data for additional compounds filtering
        institutes - the current user's institutes, fetched once per page by callers that
            parse many variants. Fetched here when not given.
        hgnc_genes - current hgnc genes for a page of variants, from page_hgnc_genes().
            Fetched for this variant when not given.
    """

    compounds_have_changed = False
    if get_compounds:
        compounds_have_changed = update_compounds(store, variant_obj, case_dismissed_vars)
        if update and compounds_have_changed:
            store.variant_update_field(
                variant_id=variant_obj["_id"],
                field_name="compounds",
                field_value=variant_obj["compounds"],
            )

    if hgnc_genes is None:
        hgnc_genes = page_hgnc_genes(store, [variant_obj], genome_build)
    add_current_gene_info(variant_obj, hgnc_genes, genome_build)

    variant_obj["comments"] = store.events(
        institute_obj,
        case=case_obj,
        variant_id=variant_obj["variant_id"],
        comments=True,
    )

    if institutes is None:
        institutes = user_institutes(store, current_user)

    variant_obj["matching_tiered"] = store.matching_tiered(variant_obj, institutes, "cancer_tier")

    variant_obj["matching_escat_tiered"] = store.matching_tiered(
        variant_obj, institutes, "escat_tier"
    )

    variant_obj["matching_ranked"] = store.get_matching_manual_ranked_variants(
        variant_obj, institutes, exclude_cases=[case_obj["_id"]]
    )

    variant_genes = variant_obj.get("genes")
    if variant_genes:
        variant_obj.update(predictions(variant_genes))
        if variant_obj.get("category") == "cancer":
            variant_obj.update(get_variant_info(variant_genes))

    if get_compounds:
        compounds = variant_obj.get("compounds", [])
        for compound_obj in compounds:
            compound_obj.update(predictions(compound_obj.get("genes", [])))

    hide_compounds_query(store, variant_obj, query_form)

    classification = variant_obj.get("acmg_classification")
    if isinstance(classification, int):
        acmg_code = ACMG_MAP[variant_obj["acmg_classification"]]
        variant_obj["acmg_classification"] = ACMG_COMPLETE_MAP[acmg_code]

    ccv_classification = variant_obj.get("ccv_classification")
    if isinstance(ccv_classification, int):
        ccv_code = CCV_MAP[variant_obj["ccv_classification"]]
        variant_obj["ccv_classification"] = CCV_COMPLETE_MAP[ccv_code]

    # convert length for SV variants
    variant_length = variant_obj.get("length")
    variant_obj["length"] = {100000000000: "inf", -1: "n.d."}.get(variant_length, variant_length)
    if not "end_chrom" in variant_obj:
        variant_obj["end_chrom"] = variant_obj["chromosome"]

    # common motif count for STR variants, and the allele it counts (REF for reference-only calls)
    if variant_obj.get("category") == "str":
        variant_obj["str_mc"], variant_obj["str_mc_allele"] = get_str_mc_allele(variant_obj)

    # variant level links shown on variants page
    variant_obj["cosmic_links"] = cosmic_links(variant_obj)
    variant_obj["str_source_link"] = str_source_link(variant_obj)
    # Format clinvar information
    variant_obj["clinsig_human"] = (
        clinsig_human(variant_obj=variant_obj, clnsig_key="clnsig")
        if variant_obj.get("clnsig")
        else None
    )
    variant_obj["clinsig_human_onc"] = (
        clinsig_human(variant_obj=variant_obj, clnsig_key="clnsig_onc")
        if variant_obj.get("clnsig_onc")
        else None
    )

    update_representative_gene(variant_obj, variant_genes)

    # Add display information about callers
    variant_obj["callers"] = get_callers(variant_obj)

    # annotate filters
    variant_obj["filters"] = get_filters(variant_obj)

    return variant_obj


def download_str_variants(_, case_obj, variant_objs):
    """Download filtered STR variants for a case to a CSV file

    Args:
        case_obj(dict)
        variant_objs(PyMongo cursor)

    Returns:
        an HTTP response containing a csv file
    """

    def generate(header, lines):
        yield header + "\n"
        for line in lines:
            yield line + "\n"

    DOCUMENT_HEADER = [
        "Index",
        "Repeat locus",
        "Repeat unit",
        "Estimated size",
        "Reference size",
        "Status",
        "Genotype",
        "Chromosome",
        "Position",
    ]

    export_lines = []
    for variant in variant_objs.limit(EXPORTED_VARIANTS_LIMIT):
        variant_line = []
        variant_line.append(str(variant.get("variant_rank", "")))  # index
        variant_line.append(variant.get("str_repid", variant.get("str_trid", "")))  # Repeat locus
        variant_line.append(
            variant.get("str_display_ru", variant.get("str_ru", variant.get("str_motifs", "")))
        )  # Reference repeat unit
        str_mc = get_str_mc(variant)
        variant_line.append(str(str_mc if str_mc is not None else "."))  # Estimated size
        variant_line.append(str(variant.get("str_ref", "")))  # Reference size
        variant_line.append(str(variant.get("str_status", "")))

        variant_line.append(gt_cell(variant))
        variant_line.append(variant["chromosome"])
        variant_line.append(str(variant["position"]))

        export_lines.append(",".join(variant_line))

    headers = Headers()
    headers.add(
        "Content-Disposition",
        "attachment",
        filename=str(case_obj["display_name"]) + "-filtered-str_variants.csv",
    )
    # return a csv with the exported variants
    return Response(
        generate(",".join(DOCUMENT_HEADER), export_lines),
        mimetype="text/csv",
        headers=headers,
    )


def gt_cell(variant: dict) -> str:
    """Genotype cell with all individuals and sample genotype calls"""

    gt_cell = ""
    for sample in variant["samples"]:
        if sample["genotype_call"] == "./.":
            continue
        gt_cell += f"{sample['display_name']}:{sample['genotype_call']} "

    return gt_cell


def download_variants(
    store: MongoAdapter, case_obj: dict, variant_objs: Cursor, category: str | None = None
) -> Response:
    """Download filtered variants for a case to a CSV file

    Returns:
        an HTTP response containing a csv file
    """
    document_header = variants_export_header(case_obj, category)
    export_lines = variant_export_lines(
        store, case_obj, variant_objs.limit(EXPORTED_VARIANTS_LIMIT), category
    )

    def generate(header, lines):
        yield header + "\n"
        for line in lines:
            yield line + "\n"

    headers = Headers()
    headers.add(
        "Content-Disposition",
        "attachment",
        filename=str(case_obj["display_name"]) + "-filtered-variants.csv",
    )
    # return a csv with the exported variants
    return Response(
        generate(",".join(document_header), export_lines),
        mimetype="text/csv",
        headers=headers,
    )


def variant_export_lines_common(store: MongoAdapter, variant: dict, case_obj: dict) -> list:
    """
    Get common variant info to be exported. Returns a list to be merged into a string
    in suitable export format.
    """
    variant_line = []
    position = variant["position"]
    change = variant["reference"] + ">" + variant["alternative"]
    variant_line.append(variant.get("rank_score", "N/A"))
    cat = (
        variant.get("sub_category")
        if variant["category"] in ["sv", "cancer_sv"]
        else variant.get("category")
    )
    variant_line.append(cat.upper() if cat else "")
    variant_line.append("  ".join([f"{name}:{caller}" for name, caller in get_callers(variant)]))
    variant_line.append(variant["chromosome"])
    variant_line.append(position)
    variant_line.append(change)
    variant_line.append("_".join([str(position), change]))

    gene_list: list[dict] = variant.get("genes", [])

    if gene_list:
        gene_info = variant_export_genes_info(store, gene_list, case_obj.get("genome_build"))
        variant_line += gene_info
    else:
        empty_col = 0
        while empty_col < 5:
            variant_line.append(
                "-"
            )  # empty HGNC id, empty gene name, two empty transcripts columns, and consequence
            empty_col += 1

    if variant.get("cadd_score"):
        variant_line.append(round(variant["cadd_score"], 2))
    else:
        variant_line.append("N/A")

    if variant.get("gnomad_frequency"):
        variant_line.append(round(variant["gnomad_frequency"], 5))
    else:
        variant_line.append("N/A")

    return variant_line


def get_fusion_variant_field(variant: dict, field: str) -> str:
    """Get fusion variant fields that could be from multiple fusion partners.
    Split if comma separated, and join with 'or' sign, so as not to interfere with csv file generation.
    Avoid empty values and use "N/A" instead.
    """
    value = variant.get(field, "N/A")
    if "," in value:
        value = value.split(",")
    if isinstance(value, list):
        value = " | ".join(value)
    if value is None or value == []:
        value = "N/A"
    return value


def get_fusion_exons(variant: dict) -> str:
    """Get RNAfusion specific variant exons for all genes/transcripts listed. Join with pipe 'or' character."""
    exon = ""
    for gene in variant.get("genes", []):
        for transcript in gene.get("transcripts", []):
            if bool(transcript.get("exon")):
                if exon:
                    exon = exon + " | "
                exon = exon + transcript["exon"]

    return exon


def variant_export_lines_fusion(variant: dict, case_obj: dict) -> list:
    """Get RNAfusion specific variant info to be exported. Returns a list to be merged into a string
    in suitable export format.
    """
    variant_line = []

    for field in ["fusion_genes", "orientation", "frame_status", "found_db"]:
        variant_line.append(get_fusion_variant_field(variant, field))

    variant_line.append(get_fusion_exons(variant))

    variant_gts = variant["samples"]  # list of coverage and gt calls for case samples
    for individual in case_obj["individuals"]:
        for variant_gt in variant_gts:
            if individual["individual_id"] != variant_gt["sample_id"]:
                continue
            variant_line.append(variant_gt.get("read_depth", "N/A"))
            variant_line.append(variant_gt.get("split_read", "N/A"))
            variant_line.append(variant_gt.get("ffpm", "N/A"))

    return variant_line


def variant_export_lines_cancer(variant: dict) -> list:
    """
    Get cancer specific variant info to be exported. Returns a list to be merged into a string
    in suitable export format.
    """
    variant_line = []

    # Add cancer and normal VAFs
    for sample in ["tumor", "normal"]:
        allele = variant.get(sample)
        if not allele:
            variant_line.append("-")
            continue
        alt_freq = round(allele.get("alt_freq", 0), 4)
        alt_depth = allele.get("alt_depth")
        ref_depth = allele.get("ref_depth")

        vaf_sample = f"{alt_freq} ({alt_depth}|{ref_depth})"
        variant_line.append(vaf_sample)

    # ADD eventual COSMIC ID
    cosmic_ids = variant.get("cosmic_ids") or ["-"]
    variant_line.append(" | ".join(cosmic_ids))

    return variant_line


def variant_export_lines_rare(variant: dict, case_obj: dict) -> list:
    """
    Get generic rare disease variant info to be exported. Returns a list to be merged into a string
    in suitable export format.
    """
    variant_line = []

    variant_gts = variant["samples"]  # list of coverage and gt calls for case samples
    for individual in case_obj["individuals"]:
        for variant_gt in variant_gts:
            if individual["individual_id"] != variant_gt["sample_id"]:
                continue

            variant_line.append(variant_gt["genotype_call"])
            # gather coverage info
            variant_line.append(variant_gt["allele_depths"][0])  # AD reference
            variant_line.append(variant_gt["allele_depths"][1])  # AD alternate
            # gather genotype quality info
            variant_line.append(variant_gt["genotype_quality"])

    return variant_line


def variant_export_lines_sv(variant: dict) -> list[str]:
    """Get SV-specific variant info to be exported."""

    chromosome = variant["chromosome"]
    end_chromosome = variant.get("end_chrom")

    return [
        variant.get("rank_score", "N/A"),
        ", ".join(variant.get("filters", [])),
        chromosome if chromosome == end_chromosome else f"{chromosome}::{end_chromosome}",
        variant["position"],
        variant.get("end"),
        variant.get("sub_category").upper(),
        variant.get("length"),
        f'{variant["reference"]}>{variant["alternative"]}',
        "| ".join(variant.get("hgnc_symbols", [])),
    ]


def variant_export_lines(
    store: MongoAdapter, case_obj: dict, variants_query: Iterable, category: str
) -> list[str]:
    """Get variants info to be exported to file, one list (line) per variant."""

    export_variants = []

    for variant in variants_query:
        match category:
            case "sv" | "cancer_sv":
                variant_line = variant_export_lines_sv(variant)
                variant_line.extend(variant_export_lines_rare(variant, case_obj))
            case "fusion":
                variant_line = variant_export_lines_common(store, variant, case_obj)
                variant_line.extend(variant_export_lines_fusion(variant, case_obj))
            case "cancer":
                variant_line = variant_export_lines_common(store, variant, case_obj)
                variant_line.extend(variant_export_lines_cancer(variant))
            case _:
                variant_line = variant_export_lines_common(store, variant, case_obj)
                variant_line.extend(variant_export_lines_rare(variant, case_obj))

        export_variants.append(",".join(map(str, variant_line)))

    return export_variants


def match_gene_txs_variant_txs(variant_gene, hgnc_gene):
    """Match gene transcript with variant transcript to extract primary and canonical tx info

    Args:
        variant_gene(dict): A gene dictionary with limited info present in variant.genes.
                        contains info on which transcript is canonical, hgvs and protein changes
        hgnc_gene(dict): A gene object obtained from the database containing a complete list of transcripts.

    Returns:
        canonical_txs, primary_txs(tuple): columns containing canonical and primary transcript info
    """
    canonical_txs = []
    primary_txs = []

    for tx in hgnc_gene.get("transcripts", []):
        tx_id = tx["ensembl_transcript_id"]

        # collect only primary of refseq trancripts from hgnc_gene gene
        if not tx.get("refseq_identifiers") and tx.get("is_primary") is False:
            continue

        for var_tx in variant_gene.get("transcripts", []):
            if var_tx["transcript_id"] != tx_id:
                continue

            tx_refseq = tx.get("refseq_id")
            hgvs = var_tx.get("coding_sequence_name") or "-"
            pt_change = var_tx.get("protein_sequence_name") or "-"

            # collect info from primary transcripts
            if tx_refseq in hgnc_gene.get("primary_transcripts", []):
                primary_txs.append("/".join([tx_refseq or tx_id, hgvs, pt_change]))

            # collect info from canonical transcript
            if var_tx.get("is_canonical") is True:
                canonical_txs.append("/".join([tx_refseq or tx_id, hgvs, pt_change]))

    return canonical_txs, primary_txs


def variant_export_genes_info(store, gene_list, genome_build="37"):
    """Adds gene info to a list of fields corresponding to a variant to be exported.

    Args:
        gene_list(list) A list of gene objects (with limited info) contained in the variant
        genome_build(str): genome build to export gene list to

    Returns:
        gene_info(list) A list of gene-relates string info
    """
    gene_ids = []
    gene_names = []
    canonical_txs = []
    primary_txs = []
    funct_annos = []
    gene_info = []

    for gene_obj in gene_list:
        hgnc_id = gene_obj["hgnc_id"]
        gene_ids.append(hgnc_id)
        hgnc_gene = store.hgnc_gene(hgnc_id, genome_build)
        if hgnc_gene is None:
            continue
        gene_names.append(hgnc_gene.get("hgnc_symbol"))

        gene_canonical_txs, gene_primary_txs = match_gene_txs_variant_txs(gene_obj, hgnc_gene)

        canonical_txs += gene_canonical_txs
        primary_txs += gene_primary_txs
        funct_anno = gene_obj.get("functional_annotation", "-")
        funct_annos.append(funct_anno.replace("_", " "))

    for item in [gene_ids, gene_names, canonical_txs, primary_txs, funct_annos]:
        gene_info.append(" | ".join(str(x) for x in item))

    return gene_info


def variants_export_header(case_obj: dict, category: str) -> list[str]:
    """Returns a header for the CSV file with the filtered variants to be exported."""

    match category:
        case "fusion":
            header = FUSION_EXPORT_HEADER.copy()
        case "sv" | "cancer_sv":
            header = SV_EXPORT_HEADER.copy()
        case "cancer":
            header = CANCER_EXPORT_HEADER.copy()
        case _:
            header = EXPORT_HEADER.copy()

    if category not in ("fusion", "cancer"):
        for individual in case_obj["individuals"]:
            display_name = str(individual["display_name"])
            header.extend(
                [
                    f"GT_{display_name}",
                    f"AD_reference_{display_name}",
                    f"AD_alternate_{display_name}",
                    f"GT_quality_{display_name}",
                ]
            )

    return header


def get_variant_info(genes):
    """Get variant information"""
    data = {"canonical_transcripts": []}
    for gene_obj in genes:
        if not gene_obj.get("canonical_transcripts"):
            tx = gene_obj["transcripts"][0]
            tx_id = tx["transcript_id"]
            exon = tx.get("exon", "-")
            c_seq = tx.get("coding_sequence_name", "-")
        else:
            tx_id = gene_obj["canonical_transcripts"]
            exon = gene_obj.get("exon", "-")
            c_seq = gene_obj.get("hgvs_identifier", "-")

        if len(c_seq) > 20:
            c_seq = c_seq[:20] + "..."

        gene_id = gene_obj.get("hgnc_symbol") or str(gene_obj["hgnc_id"])
        value = ":".join([gene_id, tx_id, exon, c_seq])
        data["canonical_transcripts"].append(value)

    return data


def cancer_variants(
    store: MongoAdapter,
    institute_obj: dict,
    case_obj: dict,
    variants_query: dict,
    page: int,
    form: CancerFiltersForm,
):
    """Fetch data related to cancer variants for a case.

    For each variant, if one or more gene panels are selected, assign the gene present
    in the panel as the second representative gene. If no gene panel is selected don't assign such a gene.
    """

    case_dismissed_vars = store.case_dismissed_variants(institute_obj, case_obj)
    institutes = user_institutes(store, current_user)
    per_page = 50
    skip_count = per_page * max(page - 1, 0)

    variant_res = list(variants_query.skip(skip_count).limit(per_page))
    genome_build = get_case_genome_build(case_obj)
    hgnc_genes = page_hgnc_genes(store, variant_res, genome_build)

    gene_panel_lookup = store.gene_to_panels(case_obj)
    variants_list = []
    case_affected_inds: list[str] = store._find_affected(case_obj)
    selected_panels = set(form.gene_panels.data)

    for variant in variant_res:
        variant_obj = parse_variant(
            store,
            institute_obj,
            case_obj,
            variant,
            update=True,
            genome_build=genome_build,
            case_dismissed_vars=case_dismissed_vars,
            institutes=institutes,
            hgnc_genes=hgnc_genes,
        )

        secondary_gene = None
        first_gene = variant_obj.get("first_rep_gene")

        if first_gene and first_gene.get("hgnc_id") not in gene_panel_lookup:
            secondary_gene = next(
                (
                    gene
                    for gene in variant_obj["genes"]
                    if set(gene_panel_lookup.get(gene["hgnc_id"], [])) & selected_panels
                ),
                None,
            )

        variant_obj["second_rep_gene"] = secondary_gene
        variant_obj["clinical_assessments"] = get_manual_assessments(variant_obj)

        set_overlapping_variants(
            variant_obj=variant_obj,
            limit_samples=case_affected_inds,
        )

        evaluations = []
        # Get previous ClinGen-CGC-VIGG evaluations of the variant from other cases
        for evaluation_obj in store.get_ccv_evaluations(variant_obj):
            if evaluation_obj["case_id"] != case_obj["_id"]:
                ccv_classification = evaluation_obj["ccv_classification"]
                evaluation_obj["ccv_classification"] = CCV_COMPLETE_MAP.get(ccv_classification)
                evaluations.append(evaluation_obj)

        variant_obj["ccv_evaluations"] = evaluations
        variants_list.append(variant_obj)

    data = dict(
        variants=variants_list,
        cancer_tier_options=CANCER_TIER_OPTIONS,
        escat_tier_options=ESCAT_TIER_OPTIONS,
    )
    return data


def upload_panel(store, institute_id, case_name, stream):
    """Parse out HGNC symbols from a stream."""
    institute_obj, case_obj = institute_and_case(store, institute_id, case_name)
    raw_symbols = [
        line.strip().split("\t")[0] for line in stream if line and not line.startswith("#")
    ]
    # check if supplied gene symbols exist, search genes by official symbol or alias
    hgnc_symbols = set()
    for raw_symbol in raw_symbols:
        matching_genes = list(
            store.gene_by_symbol_or_aliases(
                symbol=raw_symbol, build=get_case_genome_build(case_obj)
            )
        )
        if not matching_genes:
            flash("HGNC symbol not found: {}".format(raw_symbol), "warning")
            continue
        for gene_dict in matching_genes:
            hgnc_symbols.add(gene_dict.get("hgnc_symbol"))

    return hgnc_symbols


def gene_panel_choices(store: MongoAdapter, institute_obj: dict, case_obj: dict) -> list[tuple]:
    """Populates the multiselect containing all the gene panels to be used in variants filtering."""

    case_panels = []
    for case_panel in case_obj.get("panels", []):
        latest_panel = store.gene_panel(case_panel["panel_name"], projection={"hidden": 1})
        if latest_panel is None or not latest_panel.get("hidden", False):
            case_panels.append((case_panel["panel_name"], f'{case_panel["display_name"]}'))

    institute_panels = [
        (name, f"{display_name} *")
        for name, display_name in institute_obj.get("gene_panels", {}).items()
        if (name, display_name) not in case_panels
    ]

    all_panels = case_panels + institute_panels
    all_panels.sort(key=lambda t: t[1].lower())
    all_panels.append(("hpo", "HPO"))

    return all_panels


def populate_filters_form(store, institute_obj, case_obj, user_obj, category, request_form):
    """Update filter settings if Clinical Filter was requested.
        Ensure that persistent actions get acted on.

    Args:
        store: scout.adapter.MongoAdapter
        institute_obj: scout.models.Institute dict
        case_obj: scout.models.Case dict
        user_obj: scout.models.Users
        category: str
        request_form: FiltersForm

    Returns:
        form: FiltersForm
    """
    default_panels = []
    for panel in case_obj.get("panels", []):
        if panel.get("is_default"):
            default_panels.append(panel["panel_name"])

    if case_obj.get("hpo_clinical_filter"):
        clinical_filter_panels = ["hpo"]
    else:
        clinical_filter_panels = default_panels

    FiltersFormClass = FILTERSFORMCLASS[category]
    clinical_filter = MultiDict()

    match category:
        case "snv":
            clinical_filter_dict = FiltersFormClass.clinical_filter_base
            clinical_filter_dict.update(
                {
                    "gnomad_frequency": str(institute_obj["frequency_cutoff"]),
                    "gene_panels": clinical_filter_panels,
                }
            )
            clinical_filter = MultiDict(clinical_filter_dict)
        case "sv" | "cancer" | "cancer_sv" | "mei":
            clinical_filter_dict = FiltersFormClass.clinical_filter_base
            clinical_filter_dict.update(
                {
                    "gene_panels": clinical_filter_panels,
                }
            )
            clinical_filter = MultiDict(clinical_filter_dict)
        case "outlier":
            if request_form.get("svtype") == "methylation":
                clinical_filter_dict = CLINICAL_FILTER_BASE_OUTLIER_METHYLATION
            else:
                clinical_filter_dict = FiltersFormClass.clinical_filter_base
            clinical_filter_dict.update(
                {
                    "gene_panels": clinical_filter_panels,
                }
            )
            clinical_filter = MultiDict(clinical_filter_dict)

    if bool(request_form.get("clinical_filter")):
        form = FiltersFormClass(clinical_filter)
    else:
        form = persistent_filter_actions(
            store,
            institute_obj,
            case_obj,
            user_obj,
            category,
            request_form,
            FiltersFormClass,
        )

    return form


# Keys a saved filter can hold besides search terms: set when stashing or locking it, or
# posted along with the filter form.
SAVED_FILTER_METADATA_KEYS = {
    "category",
    "display_name",
    "filters",
    "institute_id",
    "lock",
    "owner",
    "page",
    "scroll_pos",
}


def flash_unused_filter_terms(filter_obj: dict, form: FlaskForm):
    """Warn when a saved filter has search terms that the filter form no longer has, e.g. a
    removed filter like SPIDEX. The form drops them, so the search runs without them."""
    unused_terms = sorted(set(filter_obj) - set(form._fields) - SAVED_FILTER_METADATA_KEYS)
    if not unused_terms:
        return
    flash(
        f"Filter \"{filter_obj.get('display_name')}\" has search terms that are no longer available "
        f"and were not used in the search: {', '.join(unused_terms)}. Please review the filter "
        "settings, and save an updated filter if needed.",
        "warning",
    )


def persistent_filter_actions(
    store, institute_obj, case_obj, user_obj, category, request_form, FiltersFormClass
):
    """Act on persistent filter action requests.
        Check request form for what action, call corresponding adapter function and then update Form.

    Args
        store: scout.adapter.MongoAdapter
        institute_obj: scout.models.Institute dict
        case_obj: scout.models.Case dict
        user_obj: scout.models.Users
        category: str
        request_form: FiltersForm
        FiltersFormClass: FiltersFormClass

    Returns:
        form: FiltersForm
    """

    form = None

    if bool(request_form.get("lock_filter")):
        filter_id = request_form.get("filters")

        filter_obj = store.retrieve_filter(filter_id)
        if not filter_obj:
            flash("Requested filter could not be found", "warning")
            return form

        if filter_obj.get("lock"):
            filter_obj = store.unlock_filter(filter_id, current_user.email)
        else:
            filter_obj = store.lock_filter(filter_id, current_user.email)

        if filter_obj is not None:
            form = FiltersFormClass(request_form)
        else:
            flash("Requested filter lock could not be toggled", "warning")
            form = FiltersFormClass(request_form)

    if bool(request_form.get("audit_filter")):
        filter_id = request_form.get("filters")
        audit_for = dict(
            category=category, variant_type=request_form.get("variant_type", "clinical")
        )
        link: str = url_for(
            VARIANTS_TARGET_FROM_CATEGORY.get(category),
            case_name=case_obj.get("display_name"),
            institute_id=institute_obj.get("_id"),
            **audit_for,
        )
        filter_obj = store.audit_filter(
            filter_id=filter_id,
            institute_obj=institute_obj,
            case_obj=case_obj,
            user_obj=user_obj,
            category=category,
            link=link,
        )
        if filter_obj is not None:
            filter_obj = store.retrieve_filter(filter_id)
            form = FiltersFormClass(MultiDict(filter_obj))
            flash_unused_filter_terms(filter_obj, form)
        else:
            flash("Requested filter could not be audited.", "warning")
            form = FiltersFormClass(request_form)

    if bool(request_form.get("save_filter")):
        # The form should be applied and remain set the page after saving
        form = FiltersFormClass(request_form)
        # Stash the filter to db to make available for this institute
        filter_obj = request_form
        store.stash_filter(filter_obj, institute_obj, case_obj, user_obj, category)

    if bool(request_form.get("load_filter")):
        filter_id = request_form.get("filters")
        filter_obj = store.retrieve_filter(filter_id)
        if filter_obj is not None:

            def _coerce_formdata(filter: dict) -> MultiDict:
                """According to wtforms docs https://wtforms.readthedocs.io/en/3.1.x/forms/#the-form-class,
                formdata passed to Form init needs to be pre-coerced to types. Hence especially the replacement
                of locale specific chars in numbers on class process_formdata would not be enough for the
                better_decimal form fields.

                Check all filters in the current FiltersFormClass by making an instance, finding any BetterDecimalField
                or DecimalFields. Replace "," with "." in any string value, and check that the remaining string will
                convert to a number before finally instantiating the form with values.
                """

                test_form = FiltersFormClass()
                for decimal_value_form_field in dir(FiltersFormClass):
                    if decimal_value_form_field not in filter:
                        continue

                    if not isinstance(
                        test_form[decimal_value_form_field],
                        (BetterDecimalField, DecimalField),
                    ):
                        continue

                    if type(filter[decimal_value_form_field][0]) is not str:
                        continue

                    target_value = filter[decimal_value_form_field][0].replace(",", ".")
                    if not target_value.replace(".", "", 1).isnumeric():
                        flash(
                            f"Requested filter field {decimal_value_form_field} not numeric",
                            "warning",
                        )
                        del filter[decimal_value_form_field]
                        continue

                    raw_value = decimal.Decimal(target_value)
                    filter[decimal_value_form_field] = [raw_value]

                return MultiDict(filter)

            form = FiltersFormClass(_coerce_formdata(filter_obj))
            flash_unused_filter_terms(filter_obj, form)
        else:
            flash("Requested filter was not found", "warning")

    if bool(request_form.get("delete_filter")):
        filter_id = request_form.get("filters")
        institute_id = institute_obj.get("_id")
        filter_obj = store.delete_filter(filter_id, institute_id, current_user.email)
        if filter_obj is not None:
            form = FiltersFormClass(request_form)
        else:
            flash("Requested filter was locked or not found", "warning")

    if form is None:
        form = FiltersFormClass(request_form)

    return form


def case_default_panels(case_obj):
    """Get a list of case default panels from a case dictionary

    Args:
        case_obj(dict): a case object

    Returns:
        case_panels(list): a list of panels (panel_name)
    """
    case_panels = [
        panel["panel_name"]
        for panel in case_obj.get("panels", [])
        if panel.get("is_default", None) is True
    ]
    return case_panels


def _populate_form_genes_from_file(
    institute_obj: dict, case_obj: dict, form: FiltersForm, request_obj: LocalProxy
) -> None:
    """Populate the list of genes in the form from an uploaded file containing gene symbols, if available."""

    if request_obj.files:
        file = request_obj.files[form.symbol_file.name]

    if request_obj.files and file and file.filename != "":
        try:
            stream = io.StringIO(file.stream.read().decode("utf-8"), newline=None)
        except UnicodeDecodeError:
            flash("Only text files are supported!", "warning")
            return safe_redirect_back(request_obj)

        hgnc_symbols_set = set(form.hgnc_symbols.data)
        new_hgnc_symbols = upload_panel(
            store, institute_obj["_id"], case_obj["display_name"], stream
        )
        hgnc_symbols_set.update(new_hgnc_symbols)
        form.hgnc_symbols.data = hgnc_symbols_set


def populate_variants_filters_form(
    store: MongoAdapter, institute_obj: dict, case_obj: dict, category: str, request_obj: LocalProxy
) -> StrFiltersForm | SvFiltersForm | CancerSvFiltersForm | MeiFiltersForm:
    """Populate a filters form for SVs, cancer SVs, MEIs and STRs pages."""

    user_obj = store.user(current_user.email)
    variant_type = request_obj.values.get("variant_type", "clinical")

    form_class = FILTERSFORMCLASS[category]

    if request_obj.method == "GET":
        form = form_class(request_obj.args)
        form.chrom.data = request_obj.args.get("chrom", "")  # set chromosome to all chromosomes
        if form.gene_panels.data == [] and variant_type == "clinical":
            form.gene_panels.data = case_default_panels(case_obj)
    else:  # POST
        form = populate_filters_form(
            store, institute_obj, case_obj, user_obj, category, request_obj.form
        )

    form.variant_type.data = variant_type
    populate_force_show_unaffected_vars(institute_obj, form)
    form.gene_panels.choices = gene_panel_choices(store, institute_obj, case_obj)

    _populate_form_genes_from_file(
        institute_obj=institute_obj, case_obj=case_obj, form=form, request_obj=request_obj
    )

    return form


def populate_fusion_filters_form(store, institute_obj, case_obj, category, request_obj):
    """Populate a filters form object of the type FusionFiltersForm

    Accepts:
        store(adapter.MongoAdapter)
        institute_obj(dict)
        case_obj(dict)
        category(str)
        request_obj(Flask.requests obj)

    Returns:
        form(FusionFiltersForm)
    """

    form = FusionFiltersForm(request_obj.args)
    user_obj = store.user(current_user.email)

    if request_obj.method == "GET":
        if category == "fusion":
            form = FusionFiltersForm(request_obj.args)
        variant_type = request_obj.args.get("variant_type", "clinical")
        form.variant_type.data = variant_type
        # set chromosome to all chromosomes
        form.chrom.data = request_obj.args.get("chrom", "")
        if form.gene_panels.data == [] and variant_type == "clinical":
            form.gene_panels.data = case_default_panels(case_obj)

    else:  # POST
        form = populate_filters_form(
            store, institute_obj, case_obj, user_obj, category, request_obj.form
        )

    populate_force_show_unaffected_vars(institute_obj, form)

    # populate available panel choices
    form.gene_panels.choices = gene_panel_choices(store, institute_obj, case_obj)

    return form


def _flash_gene_symbol_errors(
    non_clinical_symbols, not_found_symbols, not_found_ids, outdated_symbols, aliased_symbols
):
    """Flash error messages to make user aware that submitted gene symbols could not be directly used in variants search
    Args:
        non_clinical_symbols(set)
        not_found_symbols(set)
        not_found_ids(set)
        not_found_ids(set)
        outdated_symbols(set)
        aliased_symbols(set)
    """

    errors = {
        "non_clinical_symbols": {
            "message": "Genes not included in gene panel versions in use when loading this case (clinical list)",
            "gene_list": non_clinical_symbols,
            "label": "info",
        },
        "not_found_symbols": {
            "message": "HGNC symbols not present in database's genes collection",
            "gene_list": not_found_symbols,
            "label": "warning",
        },
        "not_found_ids": {
            "message": "HGNC ids not present in database's genes collection",
            "gene_list": not_found_ids,
            "label": "warning",
        },
        "outdated_symbols": {
            "message": "Outdated gene symbols found in the clinical panels loaded for the analysis.",
            "gene_list": outdated_symbols,
            "label": "info",
        },
        "aliased_symbols": {
            "message": "Outdated gene symbols found in the search - alias used.",
            "gene_list": aliased_symbols,
            "label": "info",
        },
    }

    # warn user if gene symbols are corresponding to any current gene,
    for error in errors.values():
        if not error["gene_list"]:
            continue
        flash(f'{error["message"]}:{error["gene_list"]}', error["label"])


def check_form_gene_symbols(
    store, case_obj, is_clinical, genome_build, hgnc_symbols, not_found_ids
):
    """Check that gene symbols provided by user exist and are up to date.
       Flash a warning if gene is not found, gene symbol present in panel is outdated
       or is not found in clinical list when search is performed on clinical variants

     Args:
        store(adapter.MongoAdapter)
        case_obj(dict)
        is_clinical(bool): type of variants (clinical, research)
        genome_build(str): "37" or "38"
        hgnc_symbols(list): list of gene symbols (strings)
        not_found_ids(list): list of HGNC IDs not found if user provided numberical HGNC IDs in search form

    Returns:
        updated_hgnc_symbols(list): List of gene symbols that are found in database and are up to date
    """
    non_clinical_symbols = set()
    not_found_symbols = set()
    outdated_symbols = set()
    aliased_symbols = set()
    updated_hgnc_symbols = set()

    clinical_hgnc_ids = store.clinical_hgnc_ids(case_obj) if case_obj else []
    clinical_symbols = store.clinical_symbols(case_obj) if case_obj else []

    # if no clinical symbols / panels were found loaded, warnings are treated as with research
    if len(clinical_hgnc_ids) == 0 and len(clinical_symbols) == 0:
        is_clinical = False

    for hgnc_symbol in hgnc_symbols:
        # Retrieve a gene with "hgnc_symbol" as hgnc symbol or a list of genes where hgnc_symbol is among the aliases
        hgnc_genes = store.gene_by_symbol_or_aliases(symbol=hgnc_symbol, build=genome_build)

        if (
            isinstance(hgnc_genes, list) is False
        ):  # Gene was not found using provided symbol, aliases were returned
            hgnc_genes = list(hgnc_genes)
            if hgnc_genes:
                aliased_symbols.add(hgnc_symbol)

        if not hgnc_genes:
            not_found_symbols.add(hgnc_symbol)
            continue

        for hgnc_gene in hgnc_genes:
            gene_symbol = hgnc_gene.get("hgnc_symbol")

            # collect queried symbols for both clinical variants and research variants
            if hgnc_gene["hgnc_id"] in clinical_hgnc_ids or is_clinical is False:
                updated_hgnc_symbols.add(gene_symbol)

                # research variants
                if is_clinical is False:
                    continue

                # warn if queried symbol or corresponding gene symbol in panel is outdated
                if hgnc_symbol not in clinical_symbols:
                    outdated_symbols.add(hgnc_symbol)

            else:
                non_clinical_symbols.add(gene_symbol)

    _flash_gene_symbol_errors(
        non_clinical_symbols, not_found_symbols, not_found_ids, outdated_symbols, aliased_symbols
    )

    return updated_hgnc_symbols


def update_form_hgnc_symbols(
    store: MongoAdapter, case_obj: dict | None, form: FlaskForm
) -> FlaskForm:
    """Update variants filter form with HGNC symbols from HPO, and check if any non-clinical genes for the case were
    requested. If so, flash a warning to the user.
    """

    hgnc_symbols = []
    not_found_ids = []
    case_obj = case_obj or {}

    genome_build = get_case_genome_build(case_obj) if case_obj else None

    # retrieve current symbols from form
    if form.hgnc_symbols.data:
        # if symbols are numeric HGNC id, translate to current symbols
        for hgnc_symbol in form.hgnc_symbols.data:
            if hgnc_symbol.isdigit():
                hgnc_gene_caption = store.hgnc_gene_caption(int(hgnc_symbol), genome_build)
                if hgnc_gene_caption is None:
                    not_found_ids.append(hgnc_symbol)
                    continue
                hgnc_symbols.append(hgnc_gene_caption.get("hgnc_symbol", hgnc_symbol))
                continue

            hgnc_symbols.append(hgnc_symbol)

    # add HPO genes to list, if they were missing
    if "hpo" in form.data.get("gene_panels", []):
        hpo_symbols = list(
            set(term_obj["hgnc_symbol"] for term_obj in case_obj.get("dynamic_gene_list", []))
        )

        current_symbols = set(hgnc_symbols)
        current_symbols.update(hpo_symbols)

        hgnc_symbols = list(current_symbols)

    # check if supplied gene symbols exist and are clinical
    is_clinical = form.data.get("variant_type", "clinical") == "clinical"

    updated_hgnc_symbols = check_form_gene_symbols(
        store, case_obj, is_clinical, genome_build, hgnc_symbols, not_found_ids
    )
    form.hgnc_symbols.data = sorted(updated_hgnc_symbols)
    return form


def activate_case(store, institute_obj, case_obj, current_user):
    """Activate case when visited for the first time.

    Args:
        store(adapter.MongoAdapter)
        institute_obj(dict) a scout institutet object
        case_obj(dict) a scout case object
        current_user(UserMixin): a scout user
    """

    # update status of case if visited for the first time
    if case_obj["status"] == "inactive" and not current_user.is_admin:
        flash("You just activated this case!", "info")

        user_obj = store.user(current_user.email)
        case_link = url_for(
            "cases.case",
            institute_id=institute_obj["_id"],
            case_name=case_obj["display_name"],
        )
        store.update_status(institute_obj, case_obj, user_obj, "active", case_link)


def reset_all_dismissed(store, institute_obj, case_obj):
    """Reset all dismissed variants for a case.

    Args:
        store(adapter.MongoAdapter)
        institute_obj(dict): an institute dictionary
        case_obj(dict): a case dictionary
    """
    evaluated_vars, _ = store.evaluated_variants(
        case_id=case_obj["_id"], institute_id=case_obj["owner"]
    )
    user_obj = store.user(current_user.email)
    # Create an associated case-level event
    link = url_for(
        "cases.case",
        institute_id=institute_obj["_id"],
        case_name=case_obj["display_name"],
    )
    store.order_dismissed_variants_reset(institute_obj, case_obj, user_obj, link)

    # Reset dismissed for each single dismissed variant
    for variant in evaluated_vars:
        if not variant.get("dismiss_variant"):  # not a dismissed variant
            continue
        link_page = (
            "variant.sv_variant"
            if variant.get("category") in ("sv", "cancer_sv")
            else "variant.variant"
        )
        link = url_for(
            link_page,
            institute_id=institute_obj["_id"],
            case_name=case_obj["display_name"],
            variant_id=variant["_id"],
        )
        store.update_dismiss_variant(institute_obj, case_obj, user_obj, link, variant, [])


def dismiss_variant_list(store, institute_obj, case_obj, link_page, variants_list, dismiss_reasons):
    """Dismiss a list of variants for a case

    Args:
        store(adapter.MongoAdapter)
        institute_obj(dict): an institute dictionary
        case_obj(dict): a case dictionary
        link_page(str): "variant.variant" for snvs, "variant.sv_variant" for SVs and so on
        variants_list(list): list of variant._ids (strings)
        dismiss_reasons(list): list of dismiss options.
    """
    user_obj = store.user(current_user.email)
    for variant_id in variants_list:
        variant_obj = store.variant(variant_id)
        if variant_obj is None:
            continue
        # create variant link
        link = url_for(
            link_page,
            institute_id=institute_obj["_id"],
            case_name=case_obj["display_name"],
            variant_id=variant_id,
        )
        # dismiss variant
        store.update_dismiss_variant(
            institute_obj, case_obj, user_obj, link, variant_obj, dismiss_reasons
        )


def get_show_dismiss_block():
    """Return the contents of this user session show dismiss block setting.
    The first time around it may be undefined / None, and in that case we set it to True
    to default to showing the dismiss bar.
    """

    show_dismiss_block = session.get("show_dismiss_block")
    if show_dismiss_block is None:
        show_dismiss_block = True
        session["show_dismiss_block"] = show_dismiss_block

    return show_dismiss_block


def set_hpo_clinical_filter(case_obj: dict, request_form: dict):
    """Set HPO clinical filter on case if requested through the form."""
    if request_form.get("hpo_clinical_filter"):
        case_obj["hpo_clinical_filter"] = True
