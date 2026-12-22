# -*- coding: utf-8 -*-
import csv
import datetime
import decimal
import io
import logging
from collections.abc import Iterator
from urllib.parse import unquote

from flask import (
    Response,
    current_app,
    flash,
    request,
    send_file,
    stream_with_context,
    url_for,
)
from flask_login import current_user
from pymongo import ASCENDING, DESCENDING
from pymongo.cursor import Cursor
from werkzeug.datastructures import Headers, MultiDict

from scout.adapter.mongo.base import MongoAdapter
from scout.constants import (
    ACMG_COMPLETE_MAP,
    ACMG_MAP,
    CALLERS,
    CANCER_PHENOTYPE_MAP,
    CASE_STATUSES,
    CCV_COMPLETE_MAP,
    CCV_MAP,
    DATE_DAY_FORMATTER,
    ID_PROJECTION,
    PHENOTYPE_GROUPS,
    PHENOTYPE_MAP,
    SEX_MAP,
    VARIANTS_TARGET_FROM_CATEGORY,
)
from scout.constants.managed_variant import MANAGED_VARIANTS_INFILE_HEADER
from scout.server.blueprints.cases.controllers import set_case_clinvar_submission_variants
from scout.server.blueprints.variant.utils import (
    predictions,
    update_representative_gene,
)
from scout.server.blueprints.variants.controllers import gt_cell
from scout.server.extensions import beacon, store
from scout.server.utils import (
    get_case_genome_build,
    institute_and_case,
    set_case_analysis_type,
    user_institutes,
)

from .forms import (
    DEFAULT_VALIDATION,
    BeaconDatasetForm,
    CaseFilterForm,
    InstituteVariantsFilterForm,
)

LOG = logging.getLogger(__name__)


# Do not assume all cases have a valid track set
TRACKS = {None: "Rare Disease", "rare": "Rare Disease", "cancer": "Cancer"}

VARIANT_PAGE_BY_CATEGORY = {
    "cancer": "variant.cancer_variant",
    "cancer_sv": "variant.sv_variant",
    "fusion": "variant.variant",
    "mei": "variant.variant",
    "snv": "variant.variant",
    "str": "variant.variant",
    "sv": "variant.sv_variant",
}

# These events are registered both for a case and a variant of the same case
VAR_SPECIFIC_EVENTS = [
    "mark_causative",
    "unmark_causative",
    "mark_partial_causative",
    "unmark_partial_causative",
    "pin",
    "unpin",
    "sanger",
    "cancel_sanger",
]

# Query terms in default, non-specific queries for cases
NONSPECIFIC_QUERY_TERMS = [
    "collaborators",
]

# Projection for fetching cases
ALL_CASES_PROJECTION = {
    "analysis_date": 1,
    "assignees": 1,
    "beacon": 1,
    "case_id": 1,
    "display_name": 1,
    "genome_build": 1,
    "has_methylation": 1,
    "individuals": 1,
    "is_rerun": 1,
    "is_research": 1,
    "mme_submission": 1,
    "owner": 1,
    "panels": 1,
    "phenotype_terms": 1,
    "rank_model_version": 1,
    "status": 1,
    "sv_rank_model_version": 1,
    "track": 1,
    "vcf_files": 1,
}


def get_timeline_data(limit):
    """Retrieve chronologially ordered events from the database to display them in the timeline page

    Args:
        limit(str): for instance "50" to display last 50 events. "-1" to display all events

    Returns:
        timeline_results(dict): dictionary containing timeline data
    """
    timeline_results = []
    results = store.user_timeline(current_user.email, int(limit))
    for eventg in results:  # Add links to cases pages
        case_obj = store.case(case_id=eventg["_id"]["case_id"])
        if case_obj is None:
            continue
        # Some events are captured both for case and variant. Display them only once (for the variant)
        if (
            eventg["_id"].get("category") == "case"
            and eventg["_id"].get("verb") in VAR_SPECIFIC_EVENTS
        ):
            continue
        # Build link to case page
        eventg["_id"]["case_name"] = case_obj.get("display_name")
        eventg["_id"]["link"] = url_for(
            "cases.case",
            institute_id=eventg["_id"]["institute"],
            case_name=case_obj["display_name"],
        )
        timeline_results.append(eventg)
    return timeline_results


def decorate_institute_variant(variant_obj: dict) -> dict | None:
    """Fetch data relative to causative/verified variants to be displayed in the institute pages."""

    set_case_analysis_type(variant_obj["case_obj"])

    variant_genes = variant_obj.get("genes", [])
    if variant_obj["category"] in ["snv", "cancer"]:
        update_representative_gene(
            variant_obj, variant_genes
        )  # required to display cDNA and protein change
    variant_obj.update(predictions(variant_genes))
    return variant_obj


def variants_to_managed_variants(
    variants: list[dict],
    type: str,
    institute_id: str | None = None,
    base_url: str | None = None,
) -> list[str]:
    """Converts variants to managed input."""

    valid_categories = {
        "snv": "variant.variant",
        "cancer": "variant.cancer_variant",
        "sv": "variant.sv_variant",
        "cancer_sv": "variant.sv_variant",
    }
    managed_lines = [MANAGED_VARIANTS_INFILE_HEADER]

    for variant in variants:
        category = variant.get("category")
        if category not in valid_categories:
            continue

        chromosome = variant.get("chromosome")
        position = variant.get("position")
        end = variant.get("end", position)
        ref = variant.get("reference")
        alt = variant.get("alternative")
        sub_category = variant.get("sub_category")
        build = variant.get("case_obj", {}).get("genome_build", "37")
        institute = institute_id or variant.get("institute")

        if base_url:
            variant_href = (
                f"{base_url}/{institute}/{variant['case_obj']['display_name']}/{variant['_id']}"
            )
        else:
            variant_href = url_for(
                valid_categories[category],
                institute_id=institute,
                case_name=variant["case_obj"]["display_name"],
                variant_id=variant["_id"],
                _external=True,
            )
        pretty_variant_name = current_app.custom_filters.pretty_variant(variant)
        link = f'<a target="blank" rel="noopener noreferrer" href="{variant_href}">{pretty_variant_name}</a>'
        description = f"{link} ({type},{institute},build{build})"

        if category == "cancer":
            category = "cancer_snv"

        managed_lines.append(
            f"{chromosome};{position};{end};{ref};{alt};"
            f"{category};{sub_category};{build};{description};;{institute}"
        )

    return managed_lines


INSTITUTE_VARIANTS_PER_PAGE = 50
INSTITUTE_VARIANTS_EXPORT_BATCH = 1000
INSTITUTE_VARIANT_LISTINGS = ["causatives", "verified"]
# Form fields left out of the variant query: institute, case name, analysis type and dates select
# the causative/verified records before it, verification and ClinVar status filter after it, and
# search and sort are not filters
INSTITUTE_VARIANT_FILTERS_NOT_IN_MONGO_QUERY = [
    "analysis_type",
    "case_name",
    "clinvar",
    "date_from",
    "date_to",
    "institute",
    "search",
    "sort",
    "validation",
]
INSTITUTE_VARIANTS_CSV_HEADER = [
    "Institute",
    "Case",
    "Case status",
    "Variant",
    "Chromosome",
    "Position",
    "End",
    "Reference",
    "Alternative",
    "Category",
    "Sub-category",
    "Variant type",
    "Genes",
    "HGVS[c]",
    "HGVS[p]",
    "Functional annotation",
    "Rank score",
    "CADD score",
    "REVEL score",
    "SpliceAI DS max",
    "QUAL",
    "FILTER",
    "Callers",
    "Genotypes (GT:GQ:DP)",
    "ACMG",
    "ClinGen-CGC-VICC",
    "Verification",
    "Partial causative",
    "ClinVar submission",
    "Date",
    "User",
    "Link",
]


def institute_variants_filter_form(
    store: MongoAdapter, institute_id: str, listing: str, args: MultiDict
) -> tuple[InstituteVariantsFilterForm, list[str]]:
    """Build the causatives/verified filter form from request args.

    Args:
        store: the database adapter
        institute_id: the institute of the page URL, selected when no institute is given
        listing: "causatives" or "verified"
        args: request args; when empty, form defaults are used

    Returns:
        the processed form and the institute ids the current user may search
    """
    user_institute_objs = sorted(
        user_institutes(store, current_user), key=lambda inst: inst["display_name"].lower()
    )
    user_institute_ids = [inst["_id"] for inst in user_institute_objs]

    form = InstituteVariantsFilterForm(formdata=args or None)
    form.institute.choices = [
        (inst["_id"], f"{inst['display_name']} ({inst['_id']})") for inst in user_institute_objs
    ]
    if not args and listing == "verified":
        form.validation.data = DEFAULT_VALIDATION

    selected = [inst_id for inst_id in form.institute.data or [] if inst_id in user_institute_ids]
    form.institute.data = selected or [institute_id]

    panel_display_names = store.institutes_panel_display_names(form.institute.data)
    form.gene_panels.choices = sorted(
        panel_display_names.items(), key=lambda panel: panel[1].lower()
    )

    return form, form.institute.data


def _institute_variants_query_values(form: InstituteVariantsFilterForm) -> dict:
    """Return the causatives/verified filter form values used in the variant query.

    Decimals are returned as floats.
    """
    query = {}
    for key, value in form.data.items():
        if key in INSTITUTE_VARIANT_FILTERS_NOT_IN_MONGO_QUERY or value in (None, "", [], False):
            continue
        query[key] = float(value) if isinstance(value, decimal.Decimal) else value
    return query


def _case_name_matches(case_obj: dict, case_name: str | None) -> bool:
    """Return True if a case display name contains a search string, ignoring case."""
    if not case_name:
        return True
    return case_name.strip().lower() in case_obj.get("display_name", "").lower()


def _case_has_analysis_type(case_obj: dict, analysis_types: list[str] | None) -> bool:
    """Return True if any individual of a case has one of the analysis types, as on the cases page."""
    if not analysis_types:
        return True
    return any(
        ind.get("analysis_type") in analysis_types for ind in case_obj.get("individuals", [])
    )


def _event_in_date_range(
    event: dict | None, date_from: datetime.date | None, date_to: datetime.date | None
) -> bool:
    """Return True if an event falls within an inclusive date range.
    Records without an event fall outside of any range that is set."""
    if not date_from and not date_to:
        return True
    if not event or not event.get("date"):
        return False
    event_day = event["date"].date()
    return (not date_from or event_day >= date_from) and (not date_to or event_day <= date_to)


def _sort_institute_variants(light_variants: list[dict], records: dict[str, dict], sort: str):
    """Sort variants, holding only the fields needed for sorting, in place."""

    def event_date(variant: dict) -> datetime.datetime:
        event = records[variant["_id"]].get("event") or {}
        return event.get("date") or datetime.datetime.min

    if sort == "date_asc":
        light_variants.sort(key=event_date)
    elif sort in ["rank_score", "cadd_score"]:
        light_variants.sort(key=event_date, reverse=True)
        light_variants.sort(
            key=lambda var: var.get(sort) if var.get(sort) is not None else float("-inf"),
            reverse=True,
        )
    elif sort == "case":
        light_variants.sort(key=event_date, reverse=True)
        light_variants.sort(
            key=lambda var: records[var["_id"]]["case_obj"].get("display_name", "").lower()
        )
    else:
        light_variants.sort(key=event_date, reverse=True)


def _verification_stats(light_variants: list[dict]) -> tuple[int, int, int]:
    """Count true positives, false positives and other verification statuses."""
    true_pos = sum(1 for var in light_variants if var.get("validation") == "True positive")
    false_pos = sum(1 for var in light_variants if var.get("validation") == "False positive")
    return true_pos, false_pos, len(light_variants) - true_pos - false_pos


def _filtered_institute_variants(
    store: MongoAdapter, listing: str, form: InstituteVariantsFilterForm, institute_ids: list[str]
) -> tuple[list[dict], dict[str, dict], dict[str, dict], tuple[int, int, int] | None]:
    """Return sorted, filtered variants with only the fields needed to sort and count them.

    Returns:
        the sorted variant stubs, the records (case, event) by variant id, ClinVar statuses
        when they were needed for filtering, and verification stats for the verified listing
    """
    if listing == "causatives":
        records = store.institute_causative_records(institute_ids)
    else:
        records = store.institute_verified_records(institute_ids)

    variant_ids = [
        variant_id
        for variant_id, record in records.items()
        if _case_name_matches(record["case_obj"], form.case_name.data)
        and _case_has_analysis_type(record["case_obj"], form.analysis_type.data)
        and _event_in_date_range(record.get("event"), form.date_from.data, form.date_to.data)
    ]
    mongo_query = store.institute_variants_query(
        variant_ids, _institute_variants_query_values(form)
    )
    light_variants = list(
        store.variant_collection.find(
            mongo_query, projection={"rank_score": 1, "cadd_score": 1, "validation": 1}
        )
    )

    clinvar_statuses = {}
    if form.clinvar.data:
        clinvar_statuses = store.variants_clinvar_status([var["_id"] for var in light_variants])
        in_submission = form.clinvar.data == "submitted"
        light_variants = [
            var for var in light_variants if (var["_id"] in clinvar_statuses) is in_submission
        ]

    stats = _verification_stats(light_variants) if listing == "verified" else None
    if form.validation.data:
        light_variants = [
            var for var in light_variants if var.get("validation") in form.validation.data
        ]

    _sort_institute_variants(light_variants, records, form.sort.data)
    return light_variants, records, clinvar_statuses, stats


def _decorated_institute_variants(
    store: MongoAdapter,
    variant_ids: list[str],
    records: dict[str, dict],
    clinvar_statuses: dict[str, dict] | None = None,
) -> list[dict]:
    """Fetch and decorate variants for display or export, keeping the order of variant_ids."""
    variants_by_id = {
        var["_id"]: var for var in store.variant_collection.find({"_id": {"$in": variant_ids}})
    }
    if clinvar_statuses is None or not all(vid in clinvar_statuses for vid in variant_ids):
        clinvar_statuses = store.variants_clinvar_status(variant_ids)

    variants = []
    for variant_id in variant_ids:
        variant_obj = variants_by_id.get(variant_id)
        if variant_obj is None:
            continue
        record = records[variant_id]
        variant_obj["case_obj"] = record["case_obj"]
        variant_obj["is_partial_causative"] = record.get("partial", False)
        variant_obj["listing_event"] = record.get("event")
        variant_obj["clinvar_submission"] = clinvar_statuses.get(variant_id)
        variants.append(decorate_institute_variant(variant_obj))
    return variants


def institute_variants(
    store: MongoAdapter,
    listing: str,
    form: InstituteVariantsFilterForm,
    institute_ids: list[str],
    page: int = 1,
    per_page: int = INSTITUTE_VARIANTS_PER_PAGE,
) -> dict:
    """Return a page of filtered causative or verified variants, with the total count.

    Args:
        store: the database adapter
        listing: "causatives" or "verified"
        form: a validated filter form
        institute_ids: institutes to collect variants from
        page: 1-based page number
        per_page: variants per page

    Returns:
        dict with variants, result_size, page and (verified listing only) verified_stats
    """
    light_variants, records, clinvar_statuses, stats = _filtered_institute_variants(
        store, listing, form, institute_ids
    )
    result_size = len(light_variants)
    last_page = max(1, -(-result_size // per_page))
    page = min(max(page, 1), last_page)
    page_ids = [var["_id"] for var in light_variants[(page - 1) * per_page : page * per_page]]

    return {
        "variants": _decorated_institute_variants(store, page_ids, records, clinvar_statuses),
        "result_size": result_size,
        "page": page,
        "verified_stats": stats,
    }


def _iter_export_variants(
    store: MongoAdapter, listing: str, form: InstituteVariantsFilterForm, institute_ids: list[str]
) -> Iterator[dict]:
    """Yield all filtered variants, decorated, in batches."""
    light_variants, records, clinvar_statuses, _ = _filtered_institute_variants(
        store, listing, form, institute_ids
    )
    variant_ids = [var["_id"] for var in light_variants]
    for start in range(0, len(variant_ids), INSTITUTE_VARIANTS_EXPORT_BATCH):
        batch = variant_ids[start : start + INSTITUTE_VARIANTS_EXPORT_BATCH]
        yield from _decorated_institute_variants(store, batch, records, clinvar_statuses or None)


def _variant_callers(variant: dict) -> str:
    """Return the callers of a variant with their filter status, e.g. "GATK:Pass"."""
    caller_statuses = []
    for caller in CALLERS.get(variant.get("category"), []):
        if caller["id"] in variant:
            caller_statuses.append(f"{caller['name']}:{variant[caller['id']]}")
    return " | ".join(caller_statuses)


def _variant_genotypes(variant: dict) -> str:
    """Return the sample genotypes of a variant with genotype quality and depth."""
    genotypes = []
    for sample in variant.get("samples") or []:
        genotypes.append(
            f"{sample.get('display_name')}:{sample.get('genotype_call')}:"
            f"{sample.get('genotype_quality', '.')}:{sample.get('read_depth', '.')}"
        )
    return " | ".join(genotypes)


def _csv_value(value) -> str:
    """Return a value as a CSV cell."""
    if value is None:
        return ""
    if isinstance(value, float):
        return str(round(value, 3))
    return str(value)


def institute_variant_csv_row(variant: dict) -> list:
    """Return one CSV row for a decorated causative or verified variant."""
    case_obj = variant["case_obj"]
    first_rep_gene = variant.get("first_rep_gene") or {}
    event = variant.get("listing_event") or {}
    clinvar = variant.get("clinvar_submission") or {}
    acmg = ACMG_MAP.get(variant.get("acmg_classification"))
    ccv = CCV_MAP.get(variant.get("ccv_classification"))
    page = VARIANT_PAGE_BY_CATEGORY.get(variant.get("category"), "variant.variant")
    return [
        _csv_value(value)
        for value in [
            case_obj.get("owner"),
            case_obj.get("display_name"),
            case_obj.get("status"),
            variant.get("display_name"),
            variant.get("chromosome"),
            variant.get("position"),
            variant.get("end"),
            variant.get("reference"),
            variant.get("alternative"),
            variant.get("category"),
            variant.get("sub_category"),
            variant.get("variant_type"),
            " | ".join(variant.get("hgnc_symbols") or []),
            unquote(first_rep_gene.get("hgvs_identifier") or ""),
            unquote(first_rep_gene.get("hgvsp_identifier") or ""),
            " | ".join(sorted(set(variant.get("functional_annotations") or []))),
            variant.get("rank_score"),
            variant.get("cadd_score"),
            variant.get("revel"),
            " | ".join(str(score) for score in variant.get("spliceai_scores") or []),
            variant.get("quality"),
            " | ".join(variant.get("filters") or []),
            _variant_callers(variant),
            _variant_genotypes(variant),
            ACMG_COMPLETE_MAP[acmg]["short"] if acmg else None,
            CCV_COMPLETE_MAP[ccv]["short"] if ccv else None,
            variant.get("validation"),
            "yes" if variant.get("is_partial_causative") else None,
            f"{clinvar.get('type')}:{clinvar.get('status')}" if clinvar else None,
            event.get("date").strftime(DATE_DAY_FORMATTER) if event.get("date") else None,
            event.get("user_name"),
            url_for(
                page,
                institute_id=case_obj.get("owner"),
                case_name=case_obj.get("display_name"),
                variant_id=variant["_id"],
                _external=True,
            ),
        ]
    ]


def _export_file_name(institute_ids: list[str], listing: str, extension: str) -> str:
    """Return a file name for an export of causative or verified variants."""
    today = datetime.datetime.now().strftime(DATE_DAY_FORMATTER)
    return f"{'_'.join(institute_ids)}_{today}_{listing}.{extension}"


def export_institute_variants_csv(
    store: MongoAdapter, listing: str, form: InstituteVariantsFilterForm, institute_ids: list[str]
) -> Response:
    """Stream all filtered causative or verified variants as a CSV file."""

    def generate():
        buffer = io.StringIO()
        writer = csv.writer(buffer)
        writer.writerow(INSTITUTE_VARIANTS_CSV_HEADER)
        for variant in _iter_export_variants(store, listing, form, institute_ids):
            writer.writerow(institute_variant_csv_row(variant))
            yield buffer.getvalue()
            buffer.seek(0)
            buffer.truncate(0)
        yield buffer.getvalue()

    headers = Headers()
    headers.add(
        "Content-Disposition",
        "attachment",
        filename=_export_file_name(institute_ids, listing, "csv"),
    )
    return Response(stream_with_context(generate()), mimetype="text/csv", headers=headers)


def export_institute_variants_managed(
    store: MongoAdapter, listing: str, form: InstituteVariantsFilterForm, institute_ids: list[str]
) -> Response:
    """Return all filtered causative or verified variants as a managed variants infile."""
    variants = list(_iter_export_variants(store, listing, form, institute_ids))
    for variant in variants:
        variant["institute"] = variant["case_obj"].get("owner") or variant.get("institute")
    managed_lines = variants_to_managed_variants(variants=variants, type=listing)

    return send_file(
        io.BytesIO("\n".join(managed_lines).encode("utf-8")),
        mimetype="text/plain",
        as_attachment=True,
        download_name=_export_file_name(institute_ids, listing, "txt"),
    )


def institutes():
    """Returns institutes info available for a user
    Returns:
        data(list): a list of institute dictionaries
    """

    institute_objs = user_institutes(store, current_user)
    institutes = []
    for ins_obj in institute_objs:
        sanger_recipients = []
        for user_mail in ins_obj.get("sanger_recipients", []):
            user_obj = store.user(user_mail)
            if not user_obj:
                continue
            sanger_recipients.append(user_obj["name"])
        institutes.append(
            {
                "display_name": ins_obj["display_name"],
                "internal_id": ins_obj["_id"],
                "coverage_cutoff": ins_obj.get("coverage_cutoff", "None"),
                "sanger_recipients": sanger_recipients,
                "frequency_cutoff": ins_obj.get("frequency_cutoff", "None"),
                "phenotype_groups": ins_obj.get("phenotype_groups", PHENOTYPE_GROUPS),
                "case_count": sum(
                    1 for i in store.cases(collaborator=ins_obj["_id"], projection=ID_PROJECTION)
                ),
            }
        )
    return institutes


def institute(store, institute_id):
    """Process institute data.

    Args:
        store(adapter.MongoAdapter)
        institute_id(str)

    Returns
        data(dict): includes institute obj and specific settings
    """

    institute_obj = store.institute(institute_id)
    users = list(store.users(institute_id))

    data = {"institute": institute_obj, "users": users}
    return data


def populate_beacon_form(institute_obj):
    """Populate the form select of scout.server.blueprints.institutes.forms.BeaconDatasetForm with data.
    Available data is a controlled dictionary of dataset names depending of the datasets already existing in the Beacon server

    Args:
        institute_obj(dict) An institute object
    """
    beacon_form = BeaconDatasetForm()

    if current_user.is_admin is False:
        return beacon_form

    if current_app.config.get("BEACON_URL") and current_app.config.get("BEACON_TOKEN"):
        # Collect all dataset IDs names present on the Beacon
        beacon_dsets = beacon.get_datasets()

        dset_options = []  # List of tuples containing dataset select options
        for build in beacon.dataset_builds:
            institute_build = "_".join([institute_obj["_id"], build])
            if (
                institute_build in beacon_dsets
            ):  # If dataset doesn't already exist, add the option to create it
                continue
            dset_options.append(
                (
                    institute_build,
                    f"{institute_obj['_id']} public dataset - Genome build {build}",
                )
            )

        beacon_form.beacon_dataset.choices = dset_options

    return beacon_form


def populate_institute_form(form, institute_obj):
    """Populate institute settings form

    Args:
        form(scout.server.blueprints.institutes.models.InstituteForm)
        institute_obj(dict) An institute object
    """
    # get all other institutes to populate the select of the possible collaborators
    institutes_tuples = []
    all_institutes = list(store.institutes())
    all_institutes.sort(key=lambda i: i.get("display_name", i["_id"]).lower())
    for inst in all_institutes:
        if not inst["_id"] == institute_obj["_id"]:
            institutes_tuples.append((inst["_id"], f'{inst["display_name"]} - {inst["_id"]}'))

    form.display_name.default = institute_obj.get("display_name")
    form.institutes.choices = institutes_tuples
    form.coverage_cutoff.default = institute_obj.get("coverage_cutoff")
    form.frequency_cutoff.default = institute_obj.get("frequency_cutoff")
    form.show_all_cases_status.data = institute_obj.get("show_all_cases_status") or ["prioritized"]

    # collect all available default HPO terms and populate the pheno_groups form select with these values
    default_phenotypes = [choice[0].split(" ")[0] for choice in form.pheno_groups.choices]
    if institute_obj.get("phenotype_groups"):
        for key, value in institute_obj["phenotype_groups"].items():
            if key not in default_phenotypes:
                custom_group = " ".join(
                    [key, ",", value.get("name"), "( {} )".format(value.get("abbr"))]
                )
                form.pheno_groups.choices.append((custom_group, custom_group))

    # populate gene panels multiselect with panels from institute
    available_panels = list(store.latest_panels(institute_obj["_id"]))
    # And from institute's collaborators
    for collaborator in institute_obj.get("collaborators", []):
        available_panels += list(store.latest_panels(collaborator))
    panel_set = set()
    for panel in available_panels:
        panel_set.add((panel["panel_name"], panel["display_name"]))
    form.gene_panels.choices = sorted(panel_set, key=lambda tup: tup[1])
    form.gene_panels_matching.choices = sorted(panel_set, key=lambda tup: tup[1])

    institute_users: list[tuple] = [
        (user["name"], user["email"]) for user in store.users(institute=institute_obj["_id"])
    ]
    form.clinvar_emails.choices = institute_users

    return default_phenotypes


def get_sanger_recipients(form: MultiDict) -> list[str]:
    """
    Return list of Sanger recipients from form multiselect.
    """
    sanger_recipients = []
    for email in form.getlist("sanger_emails"):
        sanger_recipients.append(email.strip())

    return sanger_recipients


def get_clinvar_submitters(form: MultiDict) -> list[str] | None:
    """
    Return list of ClinVar sumbitters from form multiselect.
    This is not available on the form for unprivileged users, only admin.
    """

    clinvar_submitters = None
    if current_user.is_admin:
        clinvar_submitters = []
        for email in form.getlist("clinvar_emails"):
            clinvar_submitters.append(email.strip())
    return clinvar_submitters


def get_admin_setting_list(field_name: str, form: MultiDict) -> list | None:
    """
    Return a list of values for an admin-only settings key.
    For unprivileged users the value is set to None.
    """
    if current_user.is_admin is False:
        return None

    values = []
    for value in form.getlist(field_name):
        values.append(value)

    return values


def get_admin_setting(field_name: str, form: MultiDict) -> str | None:
    """
    Return a value for an admin-only settings key.
    For unprivileged users the value is set to None.
    """
    if current_user.is_admin is False:
        return None

    return form.get(field_name)


def get_admin_checkbox(field_name: str, form: MultiDict) -> bool | None:
    """
    Return the state of a checkbox for an admin-only settings key.
    For unprivileged users the value is set to None, leaving the setting unchanged.
    """
    if current_user.is_admin is False:
        return None

    return form.get(field_name) is not None


def get_show_all_cases_status(form: MultiDict) -> list[str] | None:
    """Return case statuses to always display.."""

    return form.getlist("show_all_cases_status")


def get_check_show_all_vars(form: MultiDict) -> bool | None:
    """Return explicit setting for show-all-vars checkbox."""

    return form.get("check_show_all_vars") is not None


def get_gene_panels(store: MongoAdapter, form: MultiDict, tag: str) -> dict:
    """
    Return gene panel objects checked in the corresponding form multiselect.

    tag as in the form e.g. "gene_panels" or "gene_panels_matching".
    """
    return store.gene_panels_dict(panel_names=form.getlist(tag))


def update_institute_settings(store: MongoAdapter, institute_obj: dict, form: MultiDict) -> dict:
    """Update institute settings with data collected from institute form.

    Some form settings are only available to admins. These should not be set or cleared when an ordinary
    user visits the page and edits something else. Do not call update_institute with admin-only settings
    set to something other than None if the intention is not to update those settings.
    """

    phenotype_groups = []
    group_abbreviations = []

    for pheno_group in form.getlist("pheno_groups"):
        phenotype_groups.append(pheno_group.split(" ,")[0])
        group_abbreviations.append(pheno_group[pheno_group.find("( ") + 2 : pheno_group.find(" )")])

    if form.get("hpo_term") and form.get("pheno_abbrev"):
        phenotype_groups.append(form["hpo_term"].split(" |")[0])
        group_abbreviations.append(form["pheno_abbrev"])

    cohorts = []
    for cohort in form.getlist("cohorts"):
        cohorts.append(cohort.strip())

    updated_institute = store.update_institute(
        internal_id=institute_obj["_id"],
        sanger_recipients=get_sanger_recipients(form),
        coverage_cutoff=(
            int(form["coverage_cutoff"])
            if form.get("coverage_cutoff")
            else form.get("coverage_cutoff")
        ),
        frequency_cutoff=(
            float(form["frequency_cutoff"])
            if form.get("frequency_cutoff")
            else form.get("frequency_cutoff")
        ),
        show_all_cases_status=get_show_all_cases_status(form),
        display_name=form.get("display_name"),
        phenotype_groups=phenotype_groups,
        gene_panels=get_gene_panels(store, form, "gene_panels"),
        gene_panels_matching=get_gene_panels(store, form, "gene_panels_matching"),
        group_abbreviations=group_abbreviations,
        add_groups=False,
        sharing_institutes=get_admin_setting_list(field_name="institutes", form=form),
        cohorts=cohorts,
        loqusdb_ids=get_admin_setting_list(field_name="loqusdb_id", form=form),
        alamut_key=get_admin_setting(field_name="alamut_key", form=form),
        alamut_institution=get_admin_setting(field_name="alamut_institution", form=form),
        check_show_all_vars=get_check_show_all_vars(form),
        clinvar_key=form.get("clinvar_key"),
        clinvar_submitters=get_clinvar_submitters(form),
        soft_filters=get_admin_setting_list(field_name="soft_filters", form=form),
        variant_dismiss_tags=get_admin_setting_list(field_name="variant_dismiss_tags", form=form),
        variant_library=get_admin_checkbox(field_name="variant_library", form=form),
    )
    return updated_institute


def _sort_cases(data, request, all_cases):
    """Set cases data sorting values in cases data

    Args:
        data(dict): dictionary containing cases data
        request(flask.request) request sent by browser to the api_institutes endpoint
        all_cases(pymongo Cursor)

    Returns:
        all_cases(pymongo Cursor): Cursor of eventually sorted cases
    """

    sort_by = request.args.get("sort")
    sort_order = request.args.get("order") or "asc"
    if sort_by:
        pymongo_sort = ASCENDING
        if sort_order == "desc":
            pymongo_sort = DESCENDING
        if sort_by == "analysis_date":
            all_cases.sort("analysis_date", pymongo_sort)
        elif sort_by == "track":
            all_cases.sort("track", pymongo_sort)
        elif sort_by == "status":
            all_cases.sort("status", pymongo_sort)

    data["sort_order"] = sort_order
    data["sort_by"] = sort_by

    return all_cases


def export_case_samples(institute_id, filtered_cases) -> Response:
    """Export to CSV file a list of samples from selected cases."""
    EXPORT_HEADER = [
        "Sample ID",
        "Sample Name",
        "Analysis",
        "Affected status",
        "Sex",
        "Sex confirmed",
        "Parenthood confirmed",
        "Predicted ancestry",
        "Tissue",
        "Case Name",
        "Case ID",
        "Analysis date",
        "Case Status",
        "Case phenotypes",
        "Research",
        "Track",
        "Default panels",
        "Genome build",
        "SNV/SV rank models",
    ]
    export_lines = []
    export_lines.append("\t".join(EXPORT_HEADER))  # Use tab-separated values
    for case in filtered_cases:
        for individual in case.get("individuals", []):
            export_line = [
                individual["individual_id"],
                individual["display_name"],
                individual.get("analysis_type").upper(),
                (
                    CANCER_PHENOTYPE_MAP[individual.get("phenotype", 0)]
                    if case.get("track") == "cancer"
                    else PHENOTYPE_MAP[individual.get("phenotype", 0)]
                ),
                SEX_MAP[individual.get("sex", 0)],
                individual.get("confirmed_sex") or "-",
                individual.get("confirmed_parent") or "-",
                individual.get("predicted_ancestry") or "-",
                individual.get("tissue_type") or "-",
                case["display_name"],
                case["_id"],
                case["analysis_date"].strftime("%Y-%m-%d %H:%M:%S"),
                case["status"],
                ", ".join(hpo["phenotype_id"] for hpo in case.get("phenotype_terms", [])),
                case.get("is_research"),
                case.get("track"),
                ", ".join(
                    panel["panel_name"] for panel in case.get("panels") if panel.get("is_default")
                ),
                case.get("genome_build"),
                f"{case.get('rank_model_version', '-')}/{case.get('sv_rank_model_version', '-')}",
            ]
            export_lines.append("\t".join(str(item) for item in export_line))

    file_content = "\n".join(export_lines)

    return Response(
        file_content,
        mimetype="text/plain",
        headers={
            "Content-Disposition": f"attachment;filename={institute_id}_cases_{datetime.datetime.now().strftime('%Y-%m-%d %H:%M:%S')}.txt"
        },
    )


def get_cases_by_query(
    store: MongoAdapter,
    request: request,
    institute_id: str,
) -> list:
    """Fetch additional cases based on filters given in request query form.

    Sets metadata in data, e.g. sort order.
    """

    name_query = request.form
    all_cases = store.cases(
        collaborator=institute_id,
        name_query=name_query,
        skip_assigned=request.form.get("skip_assigned"),
        is_research=request.form.get("is_research"),
        has_methylation=request.form.get("has_me"),
        has_rna_data=request.form.get("has_rna"),
        verification_pending=request.form.get("validation_ordered"),
        has_clinvar_submission=request.form.get("clinvar_submitted"),
        projection=ALL_CASES_PROJECTION,
    )

    return all_cases


def get_and_set_cases_by_status(
    store: MongoAdapter,
    request: request,
    institute_obj: dict,
    previous_query_result_cases: list,
    data: dict,
) -> dict:
    """Process cases for statuses that require all cases to be shown.
    Group cases by status, process additional cases for the remaining statuses
    and ensure that we don't dim cases that already appeared in query search results.
    """

    status_show_all_cases = institute_obj.get("show_all_cases_status", ["prioritized"])
    nr_cases_showall_statuses = 0

    # Group cases by status
    case_groups = {status: [] for status in CASE_STATUSES}

    for status in status_show_all_cases:
        cases_in_status = store.cases_by_status(
            institute_id=institute_obj["_id"], status=status, projection=ALL_CASES_PROJECTION
        )
        cases_in_status = _sort_cases(data, request, cases_in_status)
        for case_obj in cases_in_status:
            populate_case_obj(case_obj, store)
            case_obj["dimmed_in_search"] = True
            case_groups[status].append(case_obj)
            nr_cases_showall_statuses += 1

    def get_specific_query(request: request) -> bool:
        """Check if only non-specific query terms were used in query,
        by yielding the query without actually executing it.

        If so we assume this is a default query, and dim all cases
        that match the "show_all_cases_status", highlighting the
        (max limit number) other cases that were returned.

        If this is a specific query, cases returned by this query part will be explicitly
        highlighted even if they have a status that matches "show_all_cases_status".
        """
        cases_query: dict = store.cases(
            collaborator=institute_obj["_id"],
            name_query=request.form,
            skip_assigned=request.form.get("skip_assigned"),
            is_research=request.form.get("is_research"),
            has_rna_data=request.form.get("has_rna"),
            verification_pending=request.form.get("validation_ordered"),
            has_clinvar_submission=request.form.get("clinvar_submitted"),
            yield_query=True,
        )
        for key, value in cases_query.items():
            if key not in NONSPECIFIC_QUERY_TERMS and value not in [None, ""]:
                return True
        return False

    specific_query_asked = get_specific_query(request)

    nr_name_query_matching_displayed_cases = 0
    limit = int(request.form.get("search_limit", 100))
    for case_obj in previous_query_result_cases:
        if case_obj["status"] in status_show_all_cases:
            if specific_query_asked:
                for group_case in case_groups[status]:
                    if group_case["_id"] == case_obj["_id"]:
                        group_case["dimmed_in_search"] = False
        elif nr_name_query_matching_displayed_cases == limit:
            break
        else:
            populate_case_obj(case_obj, store)
            case_groups[case_obj["status"]].append(case_obj)
            nr_name_query_matching_displayed_cases += 1

    data["found_cases"] = nr_name_query_matching_displayed_cases + nr_cases_showall_statuses
    data["limit"] = limit
    return case_groups


def cases(store: MongoAdapter, request: request, institute_id: str) -> dict:
    """Preprocess case objects for the 'cases' view.

    Returns data dict for view display, or response in case of file export.
    """
    data = {}

    institute_obj = institute_and_case(store, institute_id)
    data["institute"] = institute_obj
    data["form"] = CaseFilterForm(request.form)
    data["status_ncases"] = store.nr_cases_by_status(institute_id=institute_id)
    data["nr_cases"] = sum(data["status_ncases"].values())

    # Fetch Sanger unevaluated and validated cases
    sanger_ordered_not_validated = get_sanger_unevaluated(store, institute_id, current_user.email)
    data["sanger_unevaluated"], data["sanger_validated_by_others"] = sanger_ordered_not_validated

    all_cases = get_cases_by_query(store, request, institute_id)
    all_cases = _sort_cases(data, request, all_cases)

    if request.form.get("export"):
        return export_case_samples(institute_id, all_cases)

    case_groups = get_and_set_cases_by_status(store, request, institute_obj, all_cases, data)

    data["cases"] = [(status, case_groups[status]) for status in CASE_STATUSES]
    return data


def case_has_rna(case: dict) -> bool:
    """Return True/False depending on whether the case has RNA-related data.
    This function checks:
        - case-level RNA report keys
        - case-level keys present in the omics_files folder
        - Keys present at the case individual level
    """

    def exists(value):
        return value not in (None, "")

    for key in [
        "gene_fusion_report",
        "gene_fusion_report_research",
        "RNAfusion_report",
        "RNAfusion_report_research",
        "RNAfusion_inspector",
        "RNAfusion_inspector_research",
        "multiqc_rna",
        "rna_delivery_report",
    ]:
        if exists(case.get(key)):
            return True

    omics = case.get("omics_files", {})
    if any(
        exists(omics.get(key))
        for key in ("fraser", "outrider", "fraser_research", "outrider_research")
    ):
        return True

    for ind in case.get("individuals", []):
        if any(
            exists(ind.get(key))
            for key in ("rna_alignment_path", "splice_junctions_bed", "rna_coverage_bigwig")
        ):
            return True

    return False


def populate_case_obj(case_obj: dict, store: MongoAdapter):
    """Helper function to populate additional case information."""
    set_case_analysis_type(case_obj)

    case_obj["assignees"] = [
        store.user(user_id=user_id) for user_id in case_obj.get("assignees", [])
    ]

    last_analysis_date = case_obj.get("analysis_date", datetime.datetime.now())
    all_analyses_dates = {
        analysis.get("date", last_analysis_date)
        for analysis in case_obj.get("analyses", [{"date": last_analysis_date}])
    }
    case_obj["is_rerun"] = len(all_analyses_dates) > 1 or last_analysis_date > max(
        all_analyses_dates
    )

    set_case_clinvar_submission_variants(store, case_obj)

    case_obj["display_track"] = TRACKS.get(case_obj.get("track", "rare"))
    case_obj["has_rna"] = case_has_rna(case_obj)


def _get_unevaluated_variants_for_case(
    case_obj: dict,
    var_ids_list: list[str],
    sanger_validated_by_user_by_case: dict[str, list[str]],
) -> tuple[dict[str, list]]:
    """Returns the variants with Sanger ordered by a user that need validation or are validated by another user."""

    case_display_name: str = case_obj["display_name"]
    case_id: str = case_obj["_id"]

    def _variant_has_sanger_ordered(variant_obj: dict) -> bool:
        """Returns True if the sanger_ordered status of a variant is True, else False."""

        if (
            variant_obj is None
            or variant_obj.get("sanger_ordered") is None
            or variant_obj.get("sanger_ordered") is False
        ):
            return False
        return True

    unevaluated_by_case = {case_display_name: []}
    evaluated_by_others_by_case = {case_display_name: []}
    for var_id in var_ids_list:
        # For each variant with sanger validation ordered
        variant_obj = store.variant(document_id=var_id, case_id=case_id)

        # Double check that Sanger was ordered (and not canceled) for the variant
        if _variant_has_sanger_ordered(variant_obj) is False:
            continue

        validation = variant_obj.get("validation", "not_evaluated")

        # Check that the variant is not evaluated
        if validation in ["True positive", "False positive"]:
            if var_id in sanger_validated_by_user_by_case.get(
                case_id, []
            ):  # User had validated this variant
                continue

            # Another user has validated the variant
            evaluated_by_others_by_case[case_display_name].append(variant_obj["_id"])
        else:
            unevaluated_by_case[case_display_name].append(variant_obj["_id"])

    return unevaluated_by_case, evaluated_by_others_by_case


def get_sanger_unevaluated(
    store: MongoAdapter, institute_id: str, user_id: str
) -> tuple[list[dict[str, list]]]:
    """Return all variant with Sanger sequencing ordered by a user with validation missing or validated by another user.

    Returns:
        unevaluated: a list that looks like this: [ {'case1': [varID_1, varID_2, .., varID_n]}, .. ],
                     where the keys are case_ids and the values are lists of variants with Sanger ordered but not yet validated
        evaluated_by_others: a list that looks like the one above where varID_1, varID_2 etc are variants validated by some other user

    """
    sanger_ordered_by_user_by_case: dict[str, list[str]] = {
        case_variants["_id"]: case_variants["vars"]
        for case_variants in store.sanger_ordered(institute_id=institute_id, user_id=user_id)
    }
    sanger_validated_by_user_by_case: dict[str, list[str]] = {
        case_variants["_id"]: case_variants["vars"]
        for case_variants in store.validated(institute_id=institute_id, user_id=user_id)
    }

    unevaluated = []
    evaluated_by_others = []

    for case_id, var_ids_list in sanger_ordered_by_user_by_case.items():
        # Get the case to collect display name
        CASE_SANGER_UNEVALUATED_PROJECTION = {"display_name": 1}
        case_obj = store.case(case_id=case_id, projection=CASE_SANGER_UNEVALUATED_PROJECTION)

        if not case_obj:  # the case might have been removed
            continue

        case_display_name = case_obj.get("display_name")
        unevaluated_by_case, evaluated_by_others_by_case = _get_unevaluated_variants_for_case(
            case_obj=case_obj,
            var_ids_list=var_ids_list,
            sanger_validated_by_user_by_case=sanger_validated_by_user_by_case,
        )

        # If for a case there is at least one Sanger validation to evaluate add the object to the unevaluated objects list
        if len(unevaluated_by_case[case_display_name]) > 0:
            unevaluated.append(unevaluated_by_case)

        if len(evaluated_by_others_by_case[case_display_name]) > 0:
            evaluated_by_others.append(evaluated_by_others_by_case)

    return unevaluated, evaluated_by_others


def export_gene_variants(store: MongoAdapter, gene_symbol: str, results: Cursor) -> Response:
    """Export 500 gene variants for an institute resulting from a customer query"""

    def generate(header, lines):
        yield header + "\n"
        for line in lines:
            yield line + "\n"

    data: dict = gene_variants(
        store=store,
        results=results,
        per_page=500,
    )

    DOCUMENT_HEADER = [
        "Case Display Name",
        "Institute",
        "Position",
        "Genotype",
        "Score",
        "Genes",
        "GnomAD Frequency",
        "CADD Score",
        "Region",
        "Function",
        "HGVS",
    ]

    export_lines = []
    for variant in data.get("variants", []):
        variant_line = []
        variant_line.append(variant.get("case_display_name"))  # Case Display Name
        variant_line.append(variant.get("institute"))  # Institute
        variant_line.append(variant.get("display_name"))  # Position
        variant_line.append(gt_cell(variant))
        variant_line.append(str(variant.get("rank_score", "")))  # Score
        variant_genes = [
            gene.get("hgnc_symbol", str(gene.get("hgnc_id"))) for gene in variant.get("genes", [])
        ]
        variant_line.append(" | ".join(variant_genes))  # Genes

        gnomad_freq = []
        if "gnomad_mt_homoplasmic_frequency" in variant:
            gnomad_freq.append(
                f"gnomAD(MT) hom:{str(round(variant.get('gnomad_mt_homoplasmic_frequency'),4))}"
            )
        if "gnomad_mt_heteroplasmic_frequency" in variant:
            gnomad_freq.append(
                f"gnomAD(MT) het:{str(round(variant.get('gnomad_mt_heteroplasmic_frequency'),4))}"
            )
        if "gnomad_frequency" in variant:
            gnomad_freq.append(f"gnomAD:{str(round(variant.get('gnomad_frequency'),4))}")
        if "max_gnomad_frequency" in variant:
            gnomad_freq.append(f"gnomAD (max):{str(round(variant.get('max_gnomad_frequency'),4))}")
        variant_line.append(" | ".join(gnomad_freq) if gnomad_freq else "-")  # GnomAD Frequency

        variant_line.append(
            str(round(variant.get("cadd_score"), 1)) if variant.get("cadd_score") else "-"
        )  # CADD score
        variant_line.append(" | ".join(variant.get("region_annotations", [])))  # Region
        variant_line.append(" | ".join(variant.get("functional_annotations", [])))  # Function
        variant_line.append(
            " | ".join(current_app.custom_filters.format_variant_canonical_transcripts(variant))
        )

        export_lines.append(",".join(variant_line))

    headers = Headers()
    today = datetime.datetime.now().strftime(DATE_DAY_FORMATTER)
    headers.add(
        "Content-Disposition",
        "attachment",
        filename=f"{gene_symbol}_gene_variants_{today}.csv",
    )
    # return a csv with the exported variants
    return Response(
        generate(",".join(DOCUMENT_HEADER), export_lines),
        mimetype="text/csv",
        headers=headers,
    )


def gene_variants(store: MongoAdapter, results: Cursor, page: int = 1, per_page: int = 50) -> dict:
    """Pre-process list of variants.
    We retrieve the case for each variant, to populate variant case_display_name and
    to have other case properties, such as individual disease status available for display.
    """

    skip_count = per_page * max(page - 1, 0)
    variant_res = results.skip(skip_count).limit(per_page)
    variants = []

    for variant_obj in variant_res:

        variant_case_obj = store.case(case_id=variant_obj["case_id"])
        if variant_case_obj is None:
            continue
        case_display_name = variant_case_obj.get("display_name")
        variant_obj["case_display_name"] = case_display_name

        variant_obj["case"] = variant_case_obj

        genome_build = get_case_genome_build(variant_case_obj)
        update_variant_genes(store, variant_obj, genome_build)
        variants.append(variant_obj)

    return {"variants": variants}


def filters(store, institute_id):
    """Retrieve all filters for an institute"""
    filters = []

    categories = VARIANTS_TARGET_FROM_CATEGORY.keys()
    for category in categories:
        category_filters = store.filters(institute_id, category)
        filters.extend(category_filters)

    return filters


def update_variant_genes(store, variant_obj, genome_build):
    """Update the HGNC symbols and HGVS predictions if they are not set

    Accepts:
        store(adapter.MongoAdapter)
        variant_obj(scout.models.variant.Variant): a dictionary
        genome_build(str): "37" or "38"
    """

    hgvs_c = []
    hgvs_p = []
    gene_symbols = []
    canonical_transcripts = []
    functional_annotations = []
    region_annotations = []

    for gene_obj in variant_obj.get("genes", []):
        hgnc_id = gene_obj.get("hgnc_id")
        if hgnc_id is None:
            continue
        gene_caption = store.hgnc_gene_caption(hgnc_id, genome_build)
        if gene_caption is None:
            continue
        # Make sure that gene symbol and description have a value
        gene_obj["hgnc_symbol"] = gene_caption["hgnc_symbol"]
        gene_obj["description"] = gene_caption["description"]

        gene_symbols.append(gene_obj["hgnc_symbol"])

        # ensure annotations are populated
        functional_annotations.append(gene_obj.get("functional_annotation"))
        region_annotations.append(gene_obj.get("region_annotation"))

        # gather HGVS info from gene transcripts
        canonical_transcript, hgvs_nucleotide, hgvs_protein = get_hgvs(gene_obj)

        canonical_transcripts.append(canonical_transcript)
        hgvs_c.append(hgvs_nucleotide)
        hgvs_p.append(hgvs_protein)

    variant_obj["hgvs"] = hgvs_str(gene_symbols, canonical_transcripts, hgvs_p, hgvs_c)
    variant_obj["region_annotations"] = get_annotations(gene_symbols, region_annotations)
    variant_obj["functional_annotations"] = get_annotations(gene_symbols, functional_annotations)


def get_hgvs(gene_obj: dict) -> tuple[str, str, str]:
    """Analyse gene object for hgvs info
    Return:
       (canonical_transcript, hgvs_nucleotide, hgvs_protein)"""
    canonical_transcript = ""
    hgvs_nucleotide = "-"
    hgvs_protein = ""

    transcripts_list = gene_obj.get("transcripts")
    for transcript_obj in transcripts_list:
        if transcript_obj.get("is_canonical") is True:
            canonical_transcript = transcript_obj.get("transcript_id")
            hgvs_nucleotide = str(transcript_obj.get("coding_sequence_name"))
            hgvs_protein = str(transcript_obj.get("protein_sequence_name"))
            break
    return (canonical_transcript, hgvs_nucleotide, hgvs_protein)


def get_annotations(gene_symbols: list, gene_annotations: list) -> list:
    """Get annotations for variant from the db transcript level from each gene
    and make a final string. Only add gene symbols if there is more than one gene for the variant.
    """
    if len(gene_annotations) == 1:
        return gene_annotations

    variant_annotations = set()
    for gene_symbol, gene_annotation in zip(gene_symbols, gene_annotations):
        variant_annotations.add(gene_symbol + ":" + gene_annotation)
    return sorted(list(variant_annotations))


def hgvs_str(gene_symbols, canonical_transcripts, hgvs_ps, hgvs_cs):
    """Produce HGVS string from canonical transcripts, gene symbols, dna and protein changes."""
    hgvs = "-"
    for transcript, gene, hgvs_c, hgvs_p in zip(
        canonical_transcripts, gene_symbols, hgvs_cs, hgvs_ps
    ):
        hgvs = f"{transcript} ({gene})"

        if hgvs_c != "None":
            hgvs += " " + hgvs_c
        if hgvs_p != "None":
            hgvs += " " + hgvs_p

    return hgvs


def lock_filter(store, user_obj, filter_id):
    """Lock filter and set owner from"""
    filter_obj = store.lock_filter(filter_id, user_obj.email)
    if filter_obj is None:
        flash("Requested filter could not be locked", "warning")
    return filter_obj


def unlock_filter(store, user_obj, filter_id):
    """Unlock filter, unset owner"""
    filter_obj = store.unlock_filter(filter_id, user_obj.email)
    if filter_obj is None:
        flash("Requested filter could not be unlocked.", "warning")
    return filter_obj
