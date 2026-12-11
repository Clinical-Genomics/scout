import logging
import os
from concurrent.futures import ThreadPoolExecutor
from typing import Dict, List, Optional, Set, Tuple

import requests
from flask import abort, current_app, flash, url_for
from flask_login import current_user
from markupsafe import Markup

from scout.adapter import MongoAdapter
from scout.constants import (
    ACMG_COMPLETE_MAP,
    ACMG_CRITERIA,
    ACMG_MAP,
    ACMG_OPTIONS,
    CANCER_SPECIFIC_VARIANT_DISMISS_OPTIONS,
    CANCER_TIER_OPTIONS,
    CASE_TAGS,
    CCV_COMPLETE_MAP,
    CCV_CRITERIA,
    CCV_MAP,
    CCV_OPTIONS,
    ESCAT_TIER_OPTIONS,
    IGV_TRACKS,
    INHERITANCE_PALETTE,
    MANUAL_RANK_OPTIONS,
    MOSAICISM_OPTIONS,
    VERBS_MAP,
)
from scout.constants.cnv_acmg import (
    CLINGEN_DOSAGE_HINT_PREFIXES,
    CNV_ACMG_CRITERIA,
    CNV_ACMG_EXCLUSIVE_GROUPS,
    CNV_ACMG_REFERENCE,
    CNV_ACMG_TYPES,
    CNV_CALC_URL,
)
from scout.server.blueprints.variant.utils import (
    get_str_mc,
    update_representative_gene,
    update_variant_case_panels,
)
from scout.server.blueprints.variants.utils import update_case_panels
from scout.server.extensions import (
    LoqusDB,
    chanjo2,
    config_igv_tracks,
    gens,
    variant_library,
)
from scout.server.links import add_tx_links, disease_link, get_variant_links
from scout.server.utils import (
    case_has_alignments,
    case_has_chanjo2_coverage,
    case_has_chanjo_coverage,
    case_has_mt_alignments,
    case_has_rna_tracks,
    get_case_genome_build,
    set_case_analysis_type,
    user_institutes,
    variant_institute_and_case,
)
from scout.utils.cnv_acmg import get_cnv_acmg_type, get_gene_number_criterion

from .utils import (
    add_gene_info,
    associate_variant_genes_with_case_panels,
    ccv_evaluation,
    clinsig_human,
    default_panels,
    end_position,
    evaluation,
    frequencies,
    frequency,
    get_callers,
    get_filters,
    get_variant_genome_build,
    is_affected,
    populate_dismiss_variant_choices,
    predictions,
    sort_compounds,
)

LOG = logging.getLogger(__name__)


def tx_overview(variant_obj: dict, genome_build: str):
    """Prepares the content of the transcript overview to be shown on variant and general report pages.
       Basically show transcripts that contain RefSeq or are canonical.

    Args:
        variant_obj(dict)
    """
    overview_txs = []
    ensembl_txid_mane_transcripts = {}

    genes = variant_obj.get("genes") or []
    if not genes:
        variant_obj["overview_transcripts"] = []
        return

    for gene in genes:
        common = gene.get("common", {})
        hgnc_symbol = common.get("hgnc_symbol", gene.get("hgnc_id"))

        for tx in gene.get("transcripts", []):
            if not tx.get("refseq_identifiers") and not tx.get("is_canonical", False):
                continue

            ovw_tx = {
                "hgnc_symbol": hgnc_symbol,
                "hgnc_id": gene.get("hgnc_id"),
                "mane": tx.get("mane_select_transcript", ""),
                "mane_plus": tx.get("mane_plus_clinical_transcript", ""),
                "decorated_refseq_ids": set(),
                "muted_refseq_ids": set(),
                "transcript_id": tx.get("transcript_id"),
                "is_primary": tx.get("refseq_id") in common.get("primary_transcripts", []),
                "is_canonical": tx.get("is_canonical"),
                "coding_sequence_name": tx.get("coding_sequence_name"),
                "protein_sequence_name": tx.get("protein_sequence_name"),
            }

            tx_id = tx.get("transcript_id", "")
            if not tx_id.startswith("ENST"):
                ovw_tx["decorated_refseq_ids"].add(tx_id)

            for refseq_id in tx.get("refseq_identifiers", []):
                if ovw_tx["mane"] and ovw_tx["mane"].startswith(refseq_id):
                    decorated_tx = ovw_tx["mane"]
                elif ovw_tx["mane_plus"] and ovw_tx["mane_plus"].startswith(refseq_id):
                    decorated_tx = ovw_tx["mane_plus"]
                elif refseq_id.startswith("XM"):
                    ovw_tx["muted_refseq_ids"].add(refseq_id)
                    continue
                else:
                    decorated_tx = refseq_id

                if decorated_tx:
                    ovw_tx["decorated_refseq_ids"].add(decorated_tx)

            add_tx_links(tx, genome_build, hgnc_symbol)

            for link in (
                "cbioportal_link",
                "mutalyzer_link",
                "mycancergenome_link",
                "tp53_link",
                "varsome_link",
                "vutr_link",
            ):
                ovw_tx[link] = tx.get(link)

            ensembl_txid_mane_transcripts[tx_id] = {
                "mane": ovw_tx["mane"],
                "mane_plus": ovw_tx["mane_plus"],
            }

            overview_txs.append(ovw_tx)

    variant_obj["overview_transcripts"] = sorted(
        overview_txs, key=lambda tx: (tx["mane"], tx["mane_plus"]), reverse=True
    )
    variant_obj["mane_transcripts"] = ensembl_txid_mane_transcripts


def get_igv_tracks() -> Set[str]:
    """Return all available IGV tracks."""
    igv_tracks = set()

    # Collect hardcoded tracks, common for all Scout instances
    for build in ["37", "38"]:
        for track in IGV_TRACKS.get(build, []):
            igv_tracks.add(track.get("name"))

        # Collect instance-specific public tracks, if available
        if hasattr(config_igv_tracks, "tracks"):
            for track in config_igv_tracks.tracks.get(build, []):
                igv_tracks.add(track.get("name"))

    return igv_tracks


def variant_activity_events(
    store: MongoAdapter, institute_obj: dict, case_obj: dict, variant_id: str
) -> List[dict]:
    """Return the events of a variant in a case, with readable verbs for the activity panel.

    variant_id is the variant's "variant_id", shared by the variant in all cases, not its document id.
    """
    events = list(store.events(institute_obj, case=case_obj, variant_id=variant_id))
    for event in events:
        event["verb"] = VERBS_MAP.get(event["verb"], f"did {event['verb']} for")
    return events


def variant(
    store: MongoAdapter,
    variant_id: Optional[str],
    institute_id: str = None,
    case_name: str = None,
    variant_obj: dict = None,
    add_other: bool = True,
    get_overlapping: bool = True,
    variant_type: str = None,
    case_obj: dict = None,
    institute_obj: dict = None,
) -> Optional[dict]:
    """Pre-process a single variant for the detailed variant view.

    Adds information from case and institute that is not present on the variant
    object

    Args:
        store(scout.adapter.MongoAdapter)
        institute_id(str)
        case_name(str)
        variant_id(str)
        variant_obj(dict)
        add_other(bool): If information about other causatives should be added
        get_overlapping(bool): If overlapping variants should be collected
        variant_type(str): in ["clinical", "research"]
        institute_obj(scout.models.Institute)
        case_obj(scout.models.Case)

    Returns:
        variant_info(dict): {
            'variant': <variant_obj>,
            'causatives': <list(other_causatives)>,
            'events': <list(events)>,
            'overlapping_svs': <list(overlapping svs)>,
            'manual_rank_options': MANUAL_RANK_OPTIONS,
            'cancer_tier_options': CANCER_TIER_OPTIONS,
            'escat_tier_options': ESCAT_TIER_OPTIONS
            'dismiss_variant_options': populate_dismiss_variant_choices(institute, variant),
            'ACMG_OPTIONS': ACMG_OPTIONS,
            'CCV_OPTIONS': CCV_OPTIONS,
            'igv_tracks': IGV_TRACKS,
            'gens_info': <dict>,
            'evaluations': <list(evaluations)>,
            'ccv_evaluations': <list(evaluations)>,
            'rank_score_results': <list(rank_score_results)>,
        }

    """

    # If the variant is already collected we skip this part
    if not variant_obj:
        # NOTE this will query with variant_id == document_id, not the variant_id.
        # Gene information is added below by add_gene_info, together with the case panels.
        variant_obj = store.variant(variant_id, with_gene_info=False)

    if not variant_obj:
        return abort(404)

    if not (institute_obj and case_obj):
        institute_obj, case_obj = variant_institute_and_case(
            store, variant_obj, institute_id, case_name
        )

    variant_type = variant_type or variant_obj.get("variant_type", "clinical")

    # request category specific variant display
    variant_category = variant_obj.get("category", "snv")
    LOG.debug("Variant category {}".format(variant_category))

    variant_id = variant_obj["variant_id"]

    genome_build = get_variant_genome_build(variant_obj, case_obj)

    # is variant located on the mitochondria
    variant_obj["is_mitochondrial"] = any(
        [
            (genome_build == "38" and variant_obj["chromosome"] == "M"),
            (genome_build == "37" and variant_obj["chromosome"] == "MT"),
        ]
    )

    # add default panels extra gene information
    panels = default_panels(store, case_obj)

    add_gene_info(store, variant_obj, gene_panels=panels, genome_build=genome_build)

    # Update some case panels info from db and populate it on variant to avoid showing removed panels
    update_case_panels(store, case_obj)
    # The hierarchical call order is relevant: cases are used to populate variants
    update_variant_case_panels(case_obj, variant_obj)

    associate_variant_genes_with_case_panels(case_obj, variant_obj)

    # Provide basic info on alignment files availability for this case
    case_has_alignments(case_obj)
    case_has_mt_alignments(case_obj)
    case_has_chanjo_coverage(case_obj)
    case_has_chanjo2_coverage(case_obj)

    events = variant_activity_events(store, institute_obj, case_obj, variant_id)

    # Comments are not on case level so these needs to be fetched on their own
    variant_obj["comments"] = store.events(
        institute_obj, case=case_obj, variant_id=variant_id, comments=True
    )

    # Adds information about other causative variants
    other_causatives = []
    if add_other:
        other_causatives = [
            causative for causative in store.other_causatives(case_obj, variant_obj)
        ]

    managed_variant = store.find_managed_variant_id(variant_obj["variant_id"])

    current_user_institutes = user_institutes(store, current_user)
    if variant_obj.get("category") == "cancer":
        variant_obj["matching_tiered"] = store.matching_tiered(
            variant_obj, current_user_institutes, "cancer_tier"
        )
        variant_obj["matching_escat_tiered"] = store.matching_tiered(
            variant_obj, current_user_institutes, "escat_tier"
        )
    variant_obj["matching_ranked"] = store.get_matching_manual_ranked_variants(
        variant_obj,
        current_user_institutes,
        exclude_cases=[case_obj["_id"]],
    )

    # Gather display information for the genes
    variant_obj.update(predictions(variant_obj.get("genes", [])))

    # Prepare classification information for visualisation
    classification = variant_obj.get("acmg_classification")
    if isinstance(classification, int):
        acmg_code = ACMG_MAP[variant_obj["acmg_classification"]]
        variant_obj["acmg_classification"] = ACMG_COMPLETE_MAP[acmg_code]

    compounds = variant_obj.get("compounds", [])
    if compounds:
        # Gather display information for the compounds
        for compound_obj in compounds:
            compound_obj.update(predictions(compound_obj.get("genes", [])))

        variant_obj["compounds"] = sort_compounds(compounds, variant_obj.get("category"))

    variant_obj["end_position"] = end_position(variant_obj)
    set_edge_genes(store, case_obj, variant_obj)

    # common motif count for STR variants
    variant_obj["str_mc"] = get_str_mc(variant_obj)

    # Add general variant links
    variant_obj.update(get_variant_links(institute_obj, variant_obj, int(genome_build)))
    variant_obj["frequencies"] = frequencies(variant_obj)
    if variant_category in ["snv", "cancer", "mei"]:
        # This is to convert a summary of frequencies to a string
        variant_obj["frequency"] = frequency(variant_obj)
    # Format ClinVar information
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

    variant_genes = variant_obj.get("genes", [])
    update_representative_gene(variant_obj, variant_genes)

    # Add display information about callers
    variant_obj["callers"] = get_callers(variant_obj)

    # annotate filters
    variant_obj["filters"] = get_filters(variant_obj)

    # Convert affection status to strings for the template
    is_affected(variant_obj, case_obj)

    set_case_analysis_type(case_obj)

    if variant_obj.get("genetic_models"):
        variant_models = set(model.split("_", 1)[0] for model in variant_obj["genetic_models"])
        omim_models = variant_obj.get("omim_models", set())
        variant_obj["is_matching_inheritance"] = set.intersection(variant_models, omim_models)

    # Prepare classification information for visualisation
    classification = variant_obj.get("acmg_classification")
    if isinstance(classification, int):
        acmg_code = ACMG_MAP[variant_obj["acmg_classification"]]
        variant_obj["acmg_classification"] = ACMG_COMPLETE_MAP[acmg_code]

    evaluations = []
    for evaluation_obj in store.get_evaluations(variant_obj):
        evaluation(store, evaluation_obj)
        evaluations.append(evaluation_obj)

    # Prepare classification information for visualisation
    ccv_classification = variant_obj.get("ccv_classification")
    if isinstance(ccv_classification, int):
        ccv_code = CCV_MAP[variant_obj["ccv_classification"]]
        variant_obj["ccv_classification"] = CCV_COMPLETE_MAP[ccv_code]

    ccv_evaluations = []
    for evaluation_obj in store.get_ccv_evaluations(variant_obj):
        ccv_evaluation(store, evaluation_obj)
        ccv_evaluations.append(evaluation_obj)

    case_clinvars = store.case_to_germline_clinvars(case_obj["_id"])

    if variant_id in case_clinvars:
        variant_obj["clinvar_clinsig"] = case_clinvars.get(variant_id)["clinsig"]

    overlapping_variants, overlapping_outliers = [], []
    if get_overlapping:
        case_affected_inds: list[str] = store._find_affected(case_obj)
        overlapping_variants, overlapping_outliers = map(
            list, store.hgnc_overlapping(variant_obj=variant_obj, limit_samples=case_affected_inds)
        )

        for var in overlapping_variants:
            var.update(predictions(var.get("genes", [])))

    variant_obj["end_chrom"] = variant_obj.get("end_chrom", variant_obj["chromosome"])

    dismiss_options = populate_dismiss_variant_choices(
        institute_obj=institute_obj, variant_obj=variant_obj
    )
    if case_obj.get("track") == "cancer":
        dismiss_options = {
            **dismiss_options,
            **CANCER_SPECIFIC_VARIANT_DISMISS_OPTIONS,
        }

    for gene in variant_obj.get("genes", []):
        for disease in gene.get("disease_terms", []):
            disease["disease_link"] = disease_link(disease_id=disease["_id"])

    tx_overview(variant_obj=variant_obj, genome_build=genome_build)

    return {
        "institute": institute_obj,
        "case": case_obj,
        "variant": variant_obj,
        variant_category: True,
        "causatives": other_causatives,
        "managed_variant": managed_variant,
        "events": events,
        "overlapping_vars": overlapping_variants,
        "overlapping_outliers": overlapping_outliers,
        "manual_rank_options": MANUAL_RANK_OPTIONS,
        "cancer_tier_options": CANCER_TIER_OPTIONS,
        "escat_tier_options": ESCAT_TIER_OPTIONS,
        "dismiss_variant_options": dismiss_options,
        "mosaic_variant_options": MOSAICISM_OPTIONS,
        "ACMG_OPTIONS": ACMG_OPTIONS,
        "CCV_OPTIONS": CCV_OPTIONS,
        "case_tag_options": CASE_TAGS,
        "inherit_palette": INHERITANCE_PALETTE,
        "igv_tracks": get_igv_tracks(),
        "has_rna_tracks": case_has_rna_tracks(case_obj),
        "gens_info": gens.connection_settings(genome_build),
        "evaluations": evaluations,
        "ccv_evaluations": ccv_evaluations,
        "rank_score_results": variant_rank_scores(store, case_obj, variant_obj),
        "variant_library": variant_library.links(variant_obj, institute_obj, genome_build),
    }


def get_gene_has_full_coverage(institute_obj, case_obj, variant_obj) -> Dict[int, bool]:
    """
    Query chanjo2, if configured and d4 files are available for this case,
    for coverage completeness on the genes touching this variant.
    """
    case_has_chanjo2_coverage(case_obj)
    if not case_obj.get("chanjo2_coverage"):
        return {}

    genome_build = get_case_genome_build(case_obj)

    gene_has_full_coverage: dict = {
        hgnc_id: chanjo2.get_gene_complete_coverage(
            hgnc_id=hgnc_id,
            threshold=institute_obj.get("coverage_cutoff") or 15,
            individuals=case_obj.get("individuals"),
            build=genome_build,
        )
        for hgnc_id in [gene.get("hgnc_id") for gene in variant_obj.get("genes", [])]
    }
    return gene_has_full_coverage


def set_edge_genes(store: MongoAdapter, case_obj: dict, variant_obj: dict):
    """Set edge genes, "start_genes" and "end_genes" if they exist. Only attempt end_genes if
    start position is different from end_position."""
    if variant_obj["category"] not in ["sv", "cancer_sv"]:
        return

    genome_build = get_variant_genome_build(variant_obj, case_obj)

    start_genes = store.genes_by_coordinate(
        chromosome=variant_obj["chromosome"],
        pos=variant_obj["position"],
        build=genome_build,
    )

    if start_genes:
        variant_obj["start_genes"] = start_genes

    variant_end = variant_obj.get("end") or variant_obj.get("end_position")
    if (
        variant_end
        and variant_obj["position"] != variant_end
        and variant_obj.get("sub_category") != "ins"
    ):
        end_chromosome = variant_obj.get("end_chrom") or variant_obj["chromosome"]
        end_genes = store.genes_by_coordinate(
            chromosome=end_chromosome,
            pos=variant_end,
            build=genome_build,
        )
        if end_genes:
            variant_obj["end_genes"] = end_genes


def _get_category_string(
    category,
    version_parameter_name,
) -> str:
    """Return rank model parameter name given variant category"""

    if category == "sv":
        version_parameter_name = f"sv_{version_parameter_name}"

    return version_parameter_name


def get_rank_model_url(store: MongoAdapter, variant_obj: dict, case_obj: dict) -> str | None:
    """Get rank model url.

    Differentiate between "sv" and "snv" (fallback) rank models.
    Attempt to get rank model url from the case.
    If a rank model URL is not given already, attempt to make it from prefix, version and postfix concatenation.
    """

    category = variant_obj.get("category")
    rank_model_url = case_obj.get(_get_category_string(category, "rank_model_url"))
    if rank_model_url:
        return rank_model_url

    rank_model_version = case_obj.get(_get_category_string(category, "rank_model_version"))

    rank_model_link_prefix = current_app.config.get(
        _get_category_string(category, "RANK_MODEL_LINK_PREFIX").upper()
    )
    rank_model_file_extension = current_app.config.get(
        _get_category_string(category, "RANK_MODEL_LINK_POSTFIX").upper()
    )

    if all([rank_model_version, rank_model_link_prefix, rank_model_file_extension]):
        rank_model_url = store.rank_model_url_from_version(
            rank_model_link_prefix=rank_model_link_prefix,
            rank_model_version=rank_model_version,
            rank_model_file_extension=rank_model_file_extension,
        )
    return rank_model_url


def variant_rank_scores(store: MongoAdapter, case_obj: dict, variant_obj: dict) -> List[dict]:
    """Retrieve rank score values and ranges for the variant

    First, check if the scores already stored on variant are already with model ranges. If so, return them.

    Warn if the version in file differs from the case given.

    Once a URL is available, retrieve the rank model, and try to retrieve rank model param ranges to display on variant page.
    Loop over each rank score category (examples: Splicing, Consequence, Deleteriousness) and collect model explanation to display on variant page.

    """

    rank_score_results = variant_obj.get(
        "rank_score_results", []
    )  # Retrieve rank score results saved in variant document

    if not rank_score_results:
        return []

    for score in rank_score_results:
        if score.get("model_ranges") and score.get("min") and score.get("max"):
            return rank_score_results

    rank_model_url = get_rank_model_url(store, variant_obj, case_obj)
    if not rank_model_url:
        return rank_score_results

    rank_model_version = case_obj.get(
        _get_category_string(variant_obj.get("category"), "rank_model_version")
    )

    if rank_model := store.rank_model_from_url(rank_model_url):
        if version_entry_from_model := rank_model.get("Version"):
            version_from_model = version_entry_from_model.get("version")
            if (
                rank_model_version
                and version_from_model
                and version_from_model != rank_model_version
            ):
                flash(
                    f"Rank model file version {version_from_model} and case rank model version {rank_model_version} disagree.",
                    "warning",
                )

        for score in rank_score_results:
            category = score.get("category")
            score["model_ranges"] = store.get_ranges_info(rank_model, category)
            score["min"], score["max"] = store.range_span(score["model_ranges"])

    return rank_score_results


LOQUSDB_OBS_CASES_LIMIT = 50
LOQUSDB_OBS_CASE_PROJECTION = {"display_name": 1, "owner": 1}
LOQUSDB_OBS_VARIANT_PROJECTION = {"category": 1}


def get_loqusdb_obs_cases(
    store: MongoAdapter,
    variant_obj: dict,
    category: str,
    obs_families: list,
    user_institute_ids: List[str],
) -> List[dict]:
    """Get a list of cases where variant observations occurred. These are only the cases the user has access to.
    We need to add links to the variant in other cases where the variant has been observed.

    Only cases owned by or shared with one of user_institute_ids are returned, in loqusdb family
    order and at most LOQUSDB_OBS_CASES_LIMIT of them. Cases and variants are fetched in bulk, with
    only the fields the observation badges need.
    """
    other_case_ids = [case_id for case_id in obs_families if case_id != variant_obj["case_id"]]
    accessible_cases = store.accessible_cases(
        case_ids=other_case_ids,
        institute_ids=user_institute_ids,
        projection=LOQUSDB_OBS_CASE_PROJECTION,
    )
    obs_case_objs = [
        accessible_cases[case_id] for case_id in other_case_ids if case_id in accessible_cases
    ][:LOQUSDB_OBS_CASES_LIMIT]

    other_variants = store.variants_in_cases(
        variant_ids=[variant_obj["variant_id"]],
        case_ids=[case_obj["_id"] for case_obj in obs_case_objs],
        projection=LOQUSDB_OBS_VARIANT_PROJECTION,
    )

    obs_cases = []
    for other_case in obs_case_objs:
        other_variant = other_variants.get((other_case["_id"], variant_obj["variant_id"]))

        # IF variant is SV variant, look for variants with different sub_category occurring at the same coordinates
        if other_variant is None and category == "sv":
            other_variant = store.overlapping_sv_variant(other_case["_id"], variant_obj)

        obs_cases.append(dict(case=other_case, variant=other_variant))

    return obs_cases


def observations(store: MongoAdapter, loqusdb: LoqusDB, variant_obj: dict) -> Dict[str, dict]:
    """Check if variant_obj have been observed before in the loqusdb instances available in the institute settings.
    If not return empty dictionary.
    """
    obs_data = {}
    institute_id = variant_obj["institute"]
    institute_obj = store.institute(institute_id)

    inst_loqus_ids = institute_obj.get("loqusdb_id", [])

    # institute_obj.get("loqusdb_id") was a string initially because only one instance of loqus could be associated to a institute
    if isinstance(inst_loqus_ids, str):
        inst_loqus_ids = [inst_loqus_ids]

    # Compose variant query to submit to one or more loqusdb instances
    category = variant_obj["category"]
    if category == "cancer":
        category = "snv"
    if category == "cancer_sv":
        category = "sv"
    loqus_query = loqusdb.get_loqus_query(variant_obj, category)
    user_institute_ids = (
        [inst["_id"] for inst in user_institutes(store, current_user)] if inst_loqus_ids else []
    )

    for loqus_id in inst_loqus_ids:  # Loop over all loqusdb instances of an institute
        # collect observation on that loqusdb instance
        obs_data[loqus_id] = loqusdb.get_variant(loqus_query, loqusdb_id=loqus_id)

        if obs_data[loqus_id] is None:
            flash(
                f"Could not find a Loqus instance with id:{loqus_id}",
                "warning",
            )
            obs_data[loqus_id] = {"observations": "N/A"}
            continue

        variant_found = obs_data[loqus_id] != {}

        instance_description = loqusdb.loqusdb_settings.get(loqus_id, {}).get("description")
        if instance_description:
            obs_data[loqus_id]["instance_description"] = instance_description

        if not variant_found:
            obs_data[loqus_id]["observations"] = 0
            continue

        # Check if the current case is represented in the loqusdb instance
        obs_data[loqus_id]["case_match"] = variant_obj["case_id"] in obs_data[loqus_id].get(
            "families", []
        )
        # collect other cases where observations occurred
        obs_data[loqus_id]["cases"] = get_loqusdb_obs_cases(
            store,
            variant_obj,
            category,
            obs_data[loqus_id].get("families", []),
            user_institute_ids,
        )

    return obs_data


def _reviewer_service_error(resp: requests.Response) -> str:
    """Return the message of a failed Scout-REViewer-service response.

    The service answers with {"detail": message}, where FastAPI gives a list of errors for
    invalid requests. Other servers on the way, e.g. a proxy, may answer with something else.
    """
    try:
        detail = resp.json()["detail"]
    except (ValueError, KeyError, TypeError):
        return f"{resp.status_code} {resp.reason}"
    if isinstance(detail, list):
        return "; ".join(
            f"{'.'.join(str(loc) for loc in error.get('loc', []))}: {error.get('msg')}"
            for error in detail
            if isinstance(error, dict)
        )
    return str(detail)


def _reviewer_service_svg(url: str, query: dict) -> Tuple[Markup, Optional[str]]:
    """POST a query to Scout-REViewer-service. Return the svg, and an error message if the request failed."""
    empty_svg = Markup("<SVG></SVG>")
    try:
        resp = requests.post(url, json=query)
    except Exception as err:
        return empty_svg, f"An error occurred while connecting to Scout-REViewer-Service: {err}"
    if not resp.ok:
        return (
            empty_svg,
            f"Scout-REViewer-Service could not make the plot: {_reviewer_service_error(resp)}",
        )
    return Markup(resp.text), None


def str_variant_reviewer(
    store: MongoAdapter,
    case_obj: dict,
    variant_id: str,
) -> dict:
    """Controller populating data and calling REViewer Service to fetch svg.

    Individuals with TRGT data get a waterfall plot as well as the allele plot. All plots
    for the page are requested in parallel.

    Returns:
        data(dict): {"individuals": list(dict())}}
            individual dicts being dict with keys:
                svg(str): image Markup text
                waterfall_svg(str): TRGT waterfall plot Markup text, only for TRGT individuals
                display_name(str): display name
                individual_id(str): internal id
    """

    variant_obj = store.variant(variant_id)

    str_repid = variant_obj.get("str_repid") or variant_obj.get("str_trid")

    base_url = current_app.config.get("SCOUT_REVIEWER_URL")

    display_individuals = []
    plot_requests = []  # (display individual, svg key, url, query)
    for ind in case_obj.get("individuals"):
        display_individual = {
            "display_name": ind.get("display_name"),
            "individual_id": ind.get("individual_id"),
        }
        display_individuals.append(display_individual)

        ind_reviewer = ind.get("reviewer")
        if not base_url or not str_repid or not ind_reviewer:
            display_individual["svg"] = Markup("<SVG></SVG>")
            continue

        srs_query_data = {
            "reads": ind_reviewer.get("alignment"),
            "vcf": ind_reviewer.get("vcf"),
            "catalog": ind_reviewer.get("catalog"),
            "locus": str_repid,
        }
        if ind_reviewer.get("reference"):
            srs_query_data["reference"] = ind_reviewer.get("reference")

        if ind_reviewer.get("alignment_index"):
            srs_query_data["reads_index"] = ind_reviewer.get("alignment_index")
        elif ind_reviewer.get("alignment") and os.path.exists(ind_reviewer["alignment"] + ".bai"):
            srs_query_data["reads_index"] = f"{ind_reviewer['alignment']}.bai"

        if ind_reviewer.get("trgt"):
            url = base_url + "/trgt"
            plot_requests.append((display_individual, "svg", url, srs_query_data))
            plot_requests.append(
                (
                    display_individual,
                    "waterfall_svg",
                    url,
                    {**srs_query_data, "plot_type": "waterfall"},
                )
            )
        else:
            plot_requests.append(
                (display_individual, "svg", base_url + "/reviewer", srs_query_data)
            )

    if plot_requests:
        with ThreadPoolExecutor(max_workers=min(len(plot_requests), 8)) as executor:
            results = executor.map(
                lambda plot_request: _reviewer_service_svg(*plot_request[2:]), plot_requests
            )
            for (display_individual, svg_key, _, _), (svg, error) in zip(plot_requests, results):
                display_individual[svg_key] = svg
                if error:
                    plot = "waterfall plot" if svg_key == "waterfall_svg" else "plot"
                    flash(f"{display_individual['display_name']} {plot}: {error}", "warning")

    return {
        "individuals": display_individuals,
        "str_repid": str_repid,
    }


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
    classification_type: Optional[str] = None,
) -> Tuple[str | None, str]:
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
) -> Optional[dict]:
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
    classification_type: Optional[str] = None,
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
