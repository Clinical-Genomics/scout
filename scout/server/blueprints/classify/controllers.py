import logging

from flask import abort, flash, url_for
from flask_login import current_user

from scout.adapter import MongoAdapter
from scout.constants import ACMG_CRITERIA, ACMG_MAP, ACMG_OPTIONS, CCV_CRITERIA, CCV_OPTIONS
from scout.constants.cnv_acmg import (
    CLINGEN_DOSAGE_HINT_PREFIXES,
    CNV_ACMG_CRITERIA,
    CNV_ACMG_EXCLUSIVE_GROUPS,
    CNV_ACMG_REFERENCE,
    CNV_ACMG_TYPES,
    CNV_CALC_URL,
)
from scout.server.blueprints.variant.utils import add_gene_info, get_variant_genome_build
from scout.server.utils import variant_institute_and_case
from scout.utils.cnv_acmg import get_cnv_acmg_type, get_gene_number_criterion

LOG = logging.getLogger(__name__)


def variant_acmg(store: MongoAdapter, institute_id: str, case_name: str, variant_id: str):
    """Collect data relevant for rendering ACMG classification form.

    Args:
        store(scout.adapter.MongoAdapter)
        institute_id(str): institute_obj['_id']
        case_name(str): case_obj['display_name']
        variant_id(str): variant_obj['document_id']

    Returns:
        data(dict): Things for the template
    """
    variant_obj = store.variant(variant_id)

    if not variant_obj:
        return abort(404)

    institute_obj, case_obj = variant_institute_and_case(
        store, variant_obj, institute_id, case_name
    )

    genome_build = get_variant_genome_build(variant_obj, case_obj)

    add_gene_info(store, variant_obj, genome_build=genome_build)

    return dict(
        institute=institute_obj,
        case=case_obj,
        variant=variant_obj,
        CRITERIA=ACMG_CRITERIA,
        ACMG_OPTIONS=ACMG_OPTIONS,
    )


def check_reset_variant_classification(store: MongoAdapter, evaluation_obj: dict) -> bool:
    """Check if the variant classification should be updated.
    If there is a remaining ACMG evaluation, use its classification.
    Otherwise, reset the variant classification.
    """
    evaluations = list(store.get_evaluations_case_specific(evaluation_obj["variant_specific"]))

    variant_obj = store.variant(document_id=evaluation_obj["variant_specific"])

    if not variant_obj:
        return abort(404)

    acmg_classification = variant_obj.get("acmg_classification")

    if not isinstance(acmg_classification, int):
        flash(
            "The variant document could not be reset to a previous classification because it uses an old ACMG format.",
            "warning",
        )
        return False

    if evaluations:
        classification = evaluations[0]["classification"]
        variant_obj["acmg_classification"] = next(
            key for key, value in ACMG_MAP.items() if value == classification
        )
    else:
        variant_obj.pop("acmg_classification", None)
    store.update_variant(variant_obj)
    return True


def variant_acmg_post(
    store: MongoAdapter,
    institute_id: str,
    case_name: str,
    variant_id: str,
    user_email: str,
    criteria: list,
    classification_type: str | None = None,
) -> tuple[str | None, str]:
    """Calculate an ACMG classification based on a list of criteria.

    classification_type is None for SNV criteria, or "cnv_loss"/"cnv_gain" for CNV criteria.
    """
    variant_obj = store.variant(variant_id)

    if not variant_obj:
        return abort(404)

    institute_obj, case_obj = variant_institute_and_case(
        store, variant_obj, institute_id, case_name
    )

    user_obj = store.user(user_email)
    variant_link = url_for(
        "variant.variant" if variant_obj.get("category") == "snv" else "variant.sv_variant",
        institute_id=institute_id,
        case_name=case_name,
        variant_id=variant_id,
    )
    classification_id, classification = store.submit_evaluation(
        institute_obj=institute_obj,
        case_obj=case_obj,
        variant_obj=variant_obj,
        user_obj=user_obj,
        link=variant_link,
        criteria=criteria,
        classification_type=classification_type,
    )
    return classification_id, classification


def _has_informative_dosage(feature: dict) -> bool:
    """Return True if a gene or region has a ClinGen HI or TS curation worth a hint."""
    return any(
        (feature.get(key) or "").startswith(CLINGEN_DOSAGE_HINT_PREFIXES)
        for key in ["haploinsufficiency", "triplosensitivity"]
    )


def _overlap(feature: dict, start: int, end: int) -> str:
    """Describe how a gene or region overlaps an interval."""
    if start <= feature["start"] and feature["end"] <= end:
        return "complete"
    if feature["start"] <= start and end <= feature["end"]:
        return "within"
    return "partial"


def get_cnv_acmg_hints(
    store: MongoAdapter, variant_obj: dict, classification_type: str, genome_build: str
) -> dict | None:
    """Collect hints for CNV classification: number of overlapping genes and ClinGen dosage
    sensitivity curated genes and regions in the interval.

    Returns None for variants without a single chromosome interval, such as translocations.
    """
    chromosome = variant_obj.get("chromosome")
    start = variant_obj.get("position")
    end = variant_obj.get("end")
    end_chrom = variant_obj.get("end_chrom") or chromosome
    if (
        variant_obj.get("sub_category") in ["bnd", "ins"]
        or None in [chromosome, start, end]
        or end_chrom != chromosome
        or end < start
    ):
        return None

    genes = store.genes_by_interval(chromosome, start, end, build=genome_build)
    nr_genes = len(genes)

    dosage_features = []
    for gene in genes:
        if _has_informative_dosage(gene):
            dosage_features.append(
                {
                    "name": gene.get("hgnc_symbol") or gene.get("hgnc_id"),
                    "kind": "gene",
                    "hgnc_id": gene.get("hgnc_id"),
                    "overlap": _overlap(gene, start, end),
                    "haploinsufficiency": gene.get("haploinsufficiency"),
                    "triplosensitivity": gene.get("triplosensitivity"),
                }
            )
    for region in store.get_interval_overlapping_regions(
        chromosome, start, end, build=genome_build
    ):
        if region.get("isca_id") and _has_informative_dosage(region):
            dosage_features.append(
                {
                    "name": region.get("display_name") or region["isca_id"],
                    "kind": "region",
                    "isca_id": region["isca_id"],
                    "overlap": _overlap(region, start, end),
                    "haploinsufficiency": region.get("haploinsufficiency"),
                    "triplosensitivity": region.get("triplosensitivity"),
                }
            )

    return {
        "chromosome": chromosome,
        "start": start,
        "end": end,
        "nr_genes": nr_genes,
        "gene_number_criterion": get_gene_number_criterion(classification_type, nr_genes),
        "dosage_features": dosage_features,
    }


def variant_cnv_acmg(
    store: MongoAdapter,
    institute_id: str,
    case_name: str,
    variant_id: str,
    classification_type: str | None = None,
) -> dict:
    """Collect data for rendering the CNV classification form (Riggs et al. 2020).

    Args:
        store: the database adapter
        institute_id: institute_obj['_id']
        case_name: case_obj['display_name']
        variant_id: variant_obj['_id']
        classification_type: "cnv_loss" or "cnv_gain"; chosen from the variant if not given

    Returns:
        Things for the template.
    """
    variant_obj = store.variant(variant_id)

    if not variant_obj:
        return abort(404)

    institute_obj, case_obj = variant_institute_and_case(
        store, variant_obj, institute_id, case_name
    )
    classification_type = get_cnv_acmg_type(variant_obj, classification_type)
    genome_build = get_variant_genome_build(variant_obj, case_obj)

    return dict(
        institute=institute_obj,
        case=case_obj,
        variant=variant_obj,
        classification_type=classification_type,
        hints=get_cnv_acmg_hints(store, variant_obj, classification_type, genome_build),
        **cnv_acmg_form_constants(classification_type),
    )


def cnv_acmg_form_constants(classification_type: str) -> dict:
    """Return the constants needed to render the CNV classification form."""
    return dict(
        CNV_TYPES=CNV_ACMG_TYPES,
        CRITERIA=CNV_ACMG_CRITERIA[classification_type],
        EXCLUSIVE_GROUPS=CNV_ACMG_EXCLUSIVE_GROUPS[classification_type],
        ACMG_OPTIONS=ACMG_OPTIONS,
        CNV_ACMG_REFERENCE=CNV_ACMG_REFERENCE,
        CNV_CALC_URL=CNV_CALC_URL,
    )


def variant_ccv(store: MongoAdapter, institute_id: str, case_name: str, variant_id: str):
    """Collect data relevant for rendering ClinGen-CCV-VIGG classification form.

    Args:
        store(scout.adapter.MongoAdapter)
        institute_id(str): institute_obj['_id']
        case_name(str): case_obj['display_name']
        variant_id(str): variant_obj['document_id']

    Returns:
        data(dict): Things for the template
    """
    variant_obj = store.variant(variant_id)

    if not variant_obj:
        return abort(404)

    institute_obj, case_obj = variant_institute_and_case(
        store, variant_obj, institute_id, case_name
    )

    return dict(
        institute=institute_obj,
        case=case_obj,
        variant=variant_obj,
        CRITERIA=CCV_CRITERIA,
        CCV_OPTIONS=CCV_OPTIONS,
    )


def check_reset_variant_ccv_classification(
    store: MongoAdapter, evaluation_obj: dict, link: str
) -> bool:
    """Check if this was the last ClinGen-CGC-VIGG evaluation left on the variant.
    If there is still a classification we want to remove the classification.

    Args:
            stores(cout.adapter.MongoAdapter)
            evaluation_obj(dict): ClinGen-CGC-VIGG evaluation object
            link(str): link for event

    Returns: reset(bool) - True if classification reset was attempted

    """

    if list(store.get_ccv_evaluations_case_specific(evaluation_obj["variant_specific"])):
        return False

    variant_obj = store.variant(document_id=evaluation_obj["variant_specific"])

    if not variant_obj:
        return abort(404)

    ccv_classification = variant_obj.get("ccv_classification")

    if not isinstance(ccv_classification, int):
        return False

    institute_obj, case_obj = variant_institute_and_case(
        store,
        variant_obj,
        evaluation_obj["institute"]["_id"],
        evaluation_obj["case"]["display_name"],
    )
    user_obj = store.user(current_user.email)

    new_ccv = None
    store.submit_ccv_evaluation(
        variant_obj=variant_obj,
        user_obj=user_obj,
        institute_obj=institute_obj,
        case_obj=case_obj,
        link=link,
        classification=new_ccv,
    )
    return True


def variant_ccv_post(
    store: MongoAdapter,
    institute_id: str,
    case_name: str,
    variant_id: str,
    user_email: str,
    criteria: list,
) -> dict:
    """Calculate an ClinGen-CGC-VICC classification based on a list of criteria.

    Args:
        store(scout.adapter.MongoAdapter)
        institute_id(str): institute_obj['_id']
        case_name(str): case_obj['display_name']
        variant_id(str): variant_obj['document_id']
        user_mail(str)
        criteria()

    Returns:
        data(dict): Things for the template

    """
    variant_obj = store.variant(variant_id)

    if not variant_obj:
        return abort(404)

    institute_obj, case_obj = variant_institute_and_case(
        store, variant_obj, institute_id, case_name
    )

    user_obj = store.user(user_email)
    variant_link = url_for(
        "variant.variant",
        institute_id=institute_id,
        case_name=case_name,
        variant_id=variant_id,
    )
    classification = store.submit_ccv_evaluation(
        institute_obj=institute_obj,
        case_obj=case_obj,
        variant_obj=variant_obj,
        user_obj=user_obj,
        link=variant_link,
        criteria=criteria,
    )
    return classification
