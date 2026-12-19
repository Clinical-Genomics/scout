import logging
import re

from scout.adapter import MongoAdapter
from scout.constants import (
    ACMG_COMPLETE_MAP,
    CALLERS,
    CCV_COMPLETE_MAP,
    CLINSIG_ABBREVIATIONS,
    CLINSIG_MAP,
    CONFLICTING_CLINSIG,
    DISMISS_VARIANT_OPTIONS,
    VARIANT_FILTERS,
)
from scout.server.links import add_gene_links, add_tx_links
from scout.server.utils import get_case_genome_build
from scout.utils.acmg import get_acmg_temperature, get_evaluation_terms
from scout.utils.cnv_acmg import get_cnv_evaluation_summary, is_cnv_classification_type
from scout.utils.hgvs import get_representative_transcript, transcript_hgvs
from scout.utils.variant_genes import add_hgnc_transcript_info, get_most_severe_gene

LOG = logging.getLogger(__name__)


def sort_compounds(compounds: list[dict], variant_category: str | None) -> list[dict]:
    """Sort a variant's compound SNVs for display.

    For SVs, rank SNVs by their own rank score, highest first. SNVs with the same rank score,
    including SNVs without a rank score, retain their input order. For other variant categories,
    retain combined-score order.
    """
    if variant_category in {"sv", "cancer_sv"}:
        return sorted(
            compounds,
            key=lambda compound: (
                compound.get("rank_score") is None,
                -(compound.get("rank_score") or 0),
            ),
        )

    return sorted(compounds, key=lambda compound: -compound["combined_score"])


def add_panel_specific_gene_info(panel_info: list[dict]) -> dict:
    """Adds manually curated information from a gene panel to a gene

    The panel info is a list of dictionaries since there can be multiple infos about a panel.

    Args:
        panel_info(list(dict)): List of panel information about a gene

    Returns:
        panel_specific(dict): A dictionary with a summary of the information from gene panels
    """
    panel_specific = {}
    # Manually annotated disease associated transcripts
    disease_associated = set()
    # We need to strip the version to compare against others
    disease_associated_no_version = set()
    manual_penetrance = False
    mosaicism = False
    manual_inheritance = set()
    comment = list()
    proxy_region = list()

    # We need to loop since there can be information from multiple panels
    for gene_info in panel_info:
        # Check if there are manually annotated disease transcripts
        for tx in gene_info.get("disease_associated_transcripts", []):
            # We remove the version of transcript at this stage
            stripped = tx.split(".")[0]
            disease_associated_no_version.add(stripped)
            disease_associated.add(tx)

        if gene_info.get("reduced_penetrance"):
            manual_penetrance = True

        if gene_info.get("mosaicism"):
            mosaicism = True

        if panel_gene_comment := gene_info.get("comment"):
            comment.append(panel_gene_comment)

        if panel_gene_proxy_region := gene_info.get("proxy_region"):
            proxy_region.append(panel_gene_proxy_region)

        manual_inheritance.update(gene_info.get("inheritance_models", []))
        manual_inheritance.update(gene_info.get("custom_inheritance_models", []))

    panel_specific["disease_associated_transcripts"] = list(disease_associated)
    panel_specific["disease_associated_no_version"] = disease_associated_no_version
    panel_specific["manual_penetrance"] = manual_penetrance
    panel_specific["mosaicism"] = mosaicism
    panel_specific["manual_inheritance"] = list(manual_inheritance)
    panel_specific["proxy_region"] = proxy_region
    panel_specific["comment"] = comment

    return panel_specific


def update_representative_gene(variant_obj: dict, variant_genes: list[dict]):
    """Set the gene with most severe consequence as being representative
    Used for display purposes.

    The representative gene also gets a "representative_transcript" with HGVS information,
    selected by get_representative_transcript (panel disease associated, MANE, primary, canonical).
    """

    if variant_genes:
        first_rep_gene = get_most_severe_gene(variant_genes)
        # get HGVNp identifier from the canonical transcript
        hgvsp_identifier = None
        for tc in first_rep_gene.get("transcripts", []):
            if tc["is_canonical"] is False:
                continue
            hgvsp_identifier = tc.get("protein_sequence_name")
            if first_rep_gene.get("hgvs_identifier") is None:
                first_rep_gene["hgvs_identifier"] = tc.get("coding_sequence_name")

        first_rep_gene["hgvsp_identifier"] = hgvsp_identifier

        representative_transcript = get_representative_transcript(first_rep_gene)
        first_rep_gene["representative_transcript"] = (
            transcript_hgvs(representative_transcript) if representative_transcript else None
        )

        variant_obj["first_rep_gene"] = first_rep_gene
    else:
        variant_obj["first_rep_gene"] = None


def update_transcripts_information(
    variant_gene: dict,
    hgnc_gene: dict,
    variant_obj: dict,
    genome_build: str | None = None,
):
    """Collect tx info from the hgnc gene and panels and update variant transcripts

    Since the hgnc information are continuously being updated we need to run this each time a
    variant is fetched.

    This function will:
        - Add a dictionary with tx_id -> tx_info to the hgnc variant
        - Add information from the panel
        - Adds a list of RefSeq transcripts
    """
    genome_build = genome_build or "37"
    hgnc_transcripts = {tx["ensembl_transcript_id"]: tx for tx in hgnc_gene.get("transcripts", [])}

    for transcript in variant_gene.get("transcripts", []):
        hgnc_transcript = hgnc_transcripts.get(transcript["transcript_id"], {})
        update_variant_transcript(
            transcript=transcript,
            hgnc_transcript=hgnc_transcript,
            variant_gene=variant_gene,
            hgnc_gene=hgnc_gene,
            genome_build=genome_build,
        )


def update_variant_transcript(
    transcript: dict,
    hgnc_transcript: dict,
    variant_gene: dict,
    hgnc_gene: dict,
    genome_build: str,
):
    """Update a single variant transcript with HGNC, MANE and panel derived information.

    RefSeq transcripts annotated directly (e.g. by VEP --merged or --refseq) carry a version,
    so the RefSeq id is compared without version against primary and disease associated
    transcripts.

    Args:
        transcript(dict): The variant transcript to update
        hgnc_transcript(dict): HGNC transcript info, empty if the transcript is unknown to HGNC
        variant_gene(dict): The variant gene the transcript belongs to, with panel info
        hgnc_gene(dict): HGNC gene info
        genome_build(str): "37" or "38"
    """
    hgnc_symbol = hgnc_gene["hgnc_symbol"]
    refseq_id_no_version = add_hgnc_transcript_info(
        transcript=transcript,
        hgnc_transcript=hgnc_transcript,
        variant_gene=variant_gene,
        hgnc_gene=hgnc_gene,
        genome_build=genome_build,
    )

    if refseq_id_no_version in variant_gene.get("disease_associated_no_version", set()):
        transcript["is_disease_associated"] = True

    transcript["refseq_identifiers"] = hgnc_transcript.get("refseq_identifiers", [])
    transcript["change_str"] = transcript_str(transcript, hgnc_symbol)
    add_tx_links(transcript, genome_build, hgnc_symbol)


def update_variant_case_panels(case_obj: dict, variant_obj: dict):
    """Populate variant with case gene panels with info on e.g. if a panel was removed on variant_obj.
    Variant objects panels are only a list of matching panel names.

    The case_obj should be up-to-date first. Call update_case_panels() as needed in context:
    to save some resources we do not call it here for each variant.
    """
    variant_obj["case_panels"] = []
    variant_panel_names = variant_obj.get("panels") or []
    for latest_panel in case_obj.get("latest_panels") or []:
        if latest_panel["panel_name"] not in variant_panel_names:
            continue
        if not set(latest_panel["hgnc_ids"]).isdisjoint(variant_obj.get("hgnc_ids", [])):
            variant_obj["case_panels"].append(latest_panel)


def get_extra_info(gene_panels: list) -> dict[int, dict]:
    """Parse out extra information from gene panels."""
    extra_info = {}

    for panel_obj in gene_panels:
        for gene_info in panel_obj["genes"]:
            hgnc_id = gene_info["hgnc_id"]
            if hgnc_id not in extra_info:
                extra_info[hgnc_id] = []

            extra_info[hgnc_id].append(gene_info)
    return extra_info


def seed_genes_with_only_hgnc_id(variant_obj: dict):
    """Seed genes structure for (STR) variants that have only hgnc_ids."""
    if not variant_obj.get("genes") and variant_obj.get("hgnc_ids"):
        variant_obj["genes"] = []
        for hgnc_id in variant_obj.get("hgnc_ids"):
            variant_gene = {"hgnc_id": hgnc_id}
            variant_obj["genes"].append(variant_gene)


def add_gene_info(
    store: MongoAdapter,
    variant_obj: dict,
    gene_panels: list[dict] | None = None,
    genome_build: str | None = None,
):
    """Adds information to variant genes from hgnc genes and selected gene panels.

    Variants are annotated with gene and transcript information from VEP. In Scout the database
    keeps updated and extended information about genes and transcript. This function will complement
    the VEP information with the updated database information.
    Also there is sometimes additional information that is manually curated in the gene panels.
    Only the selected panels passed to this function (typically the case default panels) are used.
    This information needs to be added to the variant before sending it to the template.

    This function will loop over all genes and add that extra information.
    """
    gene_panels = gene_panels or []
    genome_build = genome_build or "37"

    institute = store.institute(variant_obj["institute"])

    extra_info = get_extra_info(gene_panels)

    seed_genes_with_only_hgnc_id(variant_obj)

    # Loop over the genes in the variant object to add information
    # from hgnc_genes and panel genes to the variant object
    variant_obj["disease_associated_transcripts"] = []
    all_models = set()

    if variant_obj.get("genes"):
        for variant_gene in variant_obj["genes"]:
            hgnc_id = variant_gene["hgnc_id"]
            hgnc_gene = store.hgnc_gene(hgnc_id, build=genome_build)

            if not hgnc_gene:
                continue
            hgnc_symbol = hgnc_gene["hgnc_symbol"]
            # Add omim information if gene is annotated to have incomplete penetrance
            if hgnc_gene.get("incomplete_penetrance"):
                variant_gene["incomplete_penetrance"] = True

            ############# PANEL SPECIFIC INFORMATION #############
            # Panels can have extra information about genes and transcripts
            panel_info = add_panel_specific_gene_info(extra_info.get(hgnc_id, []))
            variant_gene.update(panel_info)

            update_transcripts_information(variant_gene, hgnc_gene, variant_obj, genome_build)

            variant_gene["common"] = hgnc_gene
            add_gene_links(variant_gene, genome_build, institute=institute)

            # Add disease associated transcripts from panel to variant
            for refseq_id in panel_info.get("disease_associated_transcripts", []):
                transcript_str = "{}:{}".format(hgnc_symbol, refseq_id)
                variant_obj["disease_associated_transcripts"].append(transcript_str)

            # Add the associated disease terms, shown in the gene-disease relations table
            disease_terms = store.disease_terms_by_gene(
                hgnc_id,
                filter_project={
                    "inheritance": 1,
                    "description": 1,
                    "source": 1,
                    "clingen_gene_validity": 1,
                },
            )
            variant_gene["disease_terms"] = disease_terms

            all_models.update(set(variant_gene["manual_inheritance"]))
            variant_gene["pli_score"] = hgnc_gene.get("pli_score")
            variant_gene["loeuf"] = hgnc_gene.get("constraint_lof_oe_ci_upper")

            update_inheritance_model(variant_gene, all_models, disease_terms)

    variant_obj["all_models"] = all_models


def update_inheritance_model(variant_gene: dict, all_models: set, disease_terms: list):
    """Update OMIM inheritance model for variant gene - and update the all models
    variable to contain all inheritance models suggested for the gene/disorder.

    ORPHA disorders can be more of the umbrella kind, where many genes and inheritance
    models are implied. Those models, and the ClinGen (MONDO) gene-disease validity models,
    are still added to all_models for the variant, but not to the list of OMIM inheritance models
    for the particular gene.
    """
    inheritance_models = set()
    omim_inheritance_models = set()

    for disease_term in disease_terms:
        term_models = disease_term.get("inheritance", [])
        inheritance_models.update(term_models)

        if disease_term.get("source") == "OMIM":
            omim_inheritance_models.update(term_models)

    variant_gene["omim_inheritance"] = list(omim_inheritance_models)

    all_models.update(inheritance_models)


def predictions(genes):
    """Adds information from variant specific genes to display.

    Args:
        genes(list[dict])

    Returns:
        data(dict)
    """
    data = {
        "sift_predictions": [],
        "polyphen_predictions": [],
        "region_annotations": [],
        "functional_annotations": [],
        "spliceai_scores": [],
        "spliceai_positions": [],
        "spliceai_predictions": [],
    }
    for gene_obj in genes or []:
        for pred_key in data:
            gene_key = pred_key[:-1]
            if len(genes) == 1:
                value = gene_obj.get(gene_key, "-")
            else:
                gene_id = gene_obj.get("hgnc_symbol") or str(gene_obj.get("hgnc_id", 0))
                value = ":".join([gene_id, str(gene_obj.get(gene_key, "-"))])
            data[pred_key].append(value)

    return data


def frequencies(variant_obj: dict) -> list[tuple]:
    """Convert raw annotations to a more visual format with frequencies.

    Args:
        variant_obj(scout.models.Variant)

    Returns:
        list of tuple: A list of frequencies to display.
    """
    is_mitochondrial_variant = variant_obj.get("chromosome") == "MT"
    category = variant_obj["category"]

    gnomad_link_list = list(
        dict.fromkeys([variant_obj.get("gnomad_link"), variant_obj.get("gnomad_non_ukb_link")])
    )

    # Define frequency mappings for each category
    frequency_mappings = {
        "sv": {
            "gnomad_frequency": ("GnomAD", variant_obj.get("gnomad_sv_link")),
            "clingen_cgh_benign": ("ClinGen CGH (benign)", None),
            "clingen_cgh_pathogenic": ("ClinGen CGH (pathogenic)", None),
            "clingen_ngi": ("ClinGen NGI", None),
            "clingen_mip": ("ClinGen MIP", None),
            "swegen": ("SweGen", None),
            "decipher": ("Decipher", None),
            "thousand_genomes_frequency": ("1000G", None),
            "thousand_genomes_frequency_left": ("1000G(left)", None),
            "thousand_genomes_frequency_right": ("1000G(right)", None),
            "colorsdb_af": ("CoLoRSdb", None),
        },
        "mei": {
            "swegen_alu": ("SweGen ALU", None),
            "swegen_herv": ("SweGen HERV", None),
            "swegen_l1": ("SweGen L1", None),
            "swegen_sva": ("SweGen SVA", None),
            "swegen_mei_max": ("SweGen MEI(max)", None),
        },
        "snv": {
            "gnomad_frequency": (
                "GnomAD",
                gnomad_link_list,
            ),
            "max_gnomad_frequency": (
                "GnomAD(max)",
                gnomad_link_list,
            ),
            "gnomad_obs": ("GnomAD(obs)", gnomad_link_list),
            "gnomad_nhomalt_frequency": ("GnomAD(nhomalt)", gnomad_link_list),
            "gnomad_nhomalt_xy_frequency": ("GnomAD(nhomalt_xy)", gnomad_link_list),
            "gnomad_nhomalt_xx_frequency": ("GnomAD(nhomalt_xx)", gnomad_link_list),
            "gnomad_wes_frequency": (
                "GnomAD WES",
                gnomad_link_list,
            ),
            "max_gnomad_wes_frequency": ("GnomAD WES(max)", gnomad_link_list),
            "gnomad_wes_obs": ("GnomAD WES(obs)", gnomad_link_list),
            "gnomad_wes_nhomalt_frequency": ("GnomAD WES(nhomalt)", gnomad_link_list),
            "gnomad_wes_nhomalt_xy_frequency": ("GnomAD WES(nhomalt_xy)", gnomad_link_list),
            "gnomad_wes_nhomalt_xx_frequency": ("GnomAD WES(nhomalt_xx)", gnomad_link_list),
            "thousand_genomes_frequency": ("1000G", variant_obj.get("thousandg_link")),
            "max_thousand_genomes_frequency": ("1000G(max)", variant_obj.get("thousandg_link")),
            "exac_frequency": ("ExAC", variant_obj.get("exac_link")),
            "max_exac_frequency": ("ExAC(max)", variant_obj.get("exac_link")),
            "swegen": ("SweGen", variant_obj.get("swegen_link")),
            "gnomad_mt_homoplasmic_frequency": (
                "GnomAD MT, homoplasmic",
                variant_obj.get("gnomad_link"),
            ),
            "gnomad_mt_heteroplasmic_frequency": (
                "GnomAD MT, heteroplasmic",
                variant_obj.get("gnomad_link"),
            ),
            "gnomad_mt_homoplasmic_ac": (
                "GnomAD MT, homoplasmic AC",
                variant_obj.get("gnomad_link"),
            ),
            "gnomad_mt_heteroplasmic_ac": (
                "GnomAD MT, heteroplasmic AC",
                variant_obj.get("gnomad_link"),
            ),
            "gnomad_mt_an": ("GnomAD MT, AN", variant_obj.get("gnomad_link")),
            "colorsdb_af": ("CoLoRSdb", None),
        },
    }

    # Select the appropriate frequency dictionary
    freqs = frequency_mappings.get(category, frequency_mappings["snv"])

    frequency_list = []
    for freq_key, (display_name, link) in freqs.items():
        value = variant_obj.get(freq_key)

        if freq_key == "gnomad_frequency":
            if is_mitochondrial_variant:
                continue
            value = value or variant_obj.get("exac_frequency") or "NA"

        if freq_key.startswith("gnomad_mt_") and is_mitochondrial_variant and value is None:
            value = "NA"

        if value is not None:
            frequency_list.append((display_name, value, link))

    return frequency_list


def frequency(variant_obj):
    """Returns a judgement on the overall frequency of the variant.

    Combines multiple metrics into a single call.

    Args:
        variant_obj(scout.models.Variant)

    Returns:
        str in ['common','uncommon','rare']
    """
    most_common_frequency = max(
        variant_obj.get("thousand_genomes_frequency") or 0,
        variant_obj.get("exac_frequency") or 0,
        variant_obj.get("gnomad_frequency") or 0,
        variant_obj.get("gnomad_mt_homoplasmic_frequency") or 0,
        variant_obj.get("swegen_mei_max") or 0,
        variant_obj.get("colorsdb_af") or 0,
    )

    if most_common_frequency > 0.05:
        return "common"
    if most_common_frequency > 0.01:
        return "uncommon"

    return "rare"


def is_affected(variant_obj, case_obj):
    """Adds information to show in view if sample is affected

    The views sometimes expect strings so we need to convert the raw data. This is an typical
    example of that situation

    Loop over the samples in a variant and add information from the case is they are affected

    Args:
        variant_obj(scout.models.Variant)
    """
    individuals = {
        individual["individual_id"]: individual for individual in case_obj["individuals"]
    }
    for sample_obj in variant_obj["samples"]:
        individual = individuals[sample_obj.get("sample_id")]
        if not individual:
            continue
        sample_obj["is_affected"] = False

        if individual["phenotype"] == 2:
            sample_obj["is_affected"] = True


def evaluation(store, evaluation_obj):
    """Fetch and fill-in evaluation object."""
    evaluation_obj["institute"] = store.institute(evaluation_obj["institute_id"])
    evaluation_obj["case"] = store.case(evaluation_obj["case_id"])
    evaluation_obj["variant"] = store.variant(evaluation_obj["variant_specific"])

    if is_cnv_classification_type(evaluation_obj.get("classification_type")):
        evaluation_obj["cnv_acmg"] = get_cnv_evaluation_summary(evaluation_obj)
    else:
        terms = get_evaluation_terms(evaluation_obj)
        evaluation_obj["bayesian_acmg"] = get_acmg_temperature(terms)

    evaluation_obj["criteria"] = {
        criterion["term"]: criterion for criterion in evaluation_obj["criteria"]
    }

    evaluation_obj["classification"] = ACMG_COMPLETE_MAP.get(evaluation_obj["classification"])
    return evaluation_obj


def ccv_evaluation(store, evaluation_obj):
    """Fetch and fill-in evaluation object."""
    evaluation_obj["institute"] = store.institute(evaluation_obj["institute_id"])
    evaluation_obj["case"] = store.case(evaluation_obj["case_id"])
    evaluation_obj["variant"] = store.variant(evaluation_obj["variant_specific"])
    evaluation_obj["ccv_criteria"] = {
        criterion["term"]: criterion for criterion in evaluation_obj["ccv_criteria"]
    }
    evaluation_obj["ccv_classification"] = CCV_COMPLETE_MAP.get(
        evaluation_obj["ccv_classification"]
    )


def transcript_str(transcript_obj, gene_name=None):
    """Generate amino acid change as a string.

    Args:
        transcript_obj(dict)
        gene_name(str)

    Returns:
        change_str(str): A description of the transcript level change
    """
    # variant between genes
    gene_part = "intergenic"
    part_count_raw = "0"

    if transcript_obj.get("exon"):
        gene_part = "exon"
        part_count_raw = transcript_obj["exon"]
    elif transcript_obj.get("intron"):
        gene_part = "intron"
        part_count_raw = transcript_obj["intron"]

    part_count = part_count_raw.rpartition("/")[0]
    change_str = "{}:{}{}:{}:{}".format(
        transcript_obj.get("refseq_id", ""),
        gene_part,
        part_count,
        transcript_obj.get("coding_sequence_name", "NA"),
        transcript_obj.get("protein_sequence_name", "NA"),
    )
    if gene_name:
        change_str = "{}:".format(gene_name) + change_str

    return change_str


def end_position(variant_obj):
    """Calculate end position for a variant that does not have a set "end",
    eg an indel snv or ins sv.

    Args:
        variant_obj(scout.models.Variant)

    Returns:
        end_position(int)
    """
    alt_len = len(variant_obj["alternative"])
    ref_len = len(variant_obj["reference"])
    if alt_len == ref_len:
        num_bases = alt_len
    else:
        num_bases = max(alt_len, ref_len)

    return variant_obj["position"] + (num_bases - 1)


def default_panels(store: MongoAdapter, case_obj: dict) -> list[dict]:
    """Return the panels that are decided to be default for a case.

    Check what panels that are default, fetch those and return them in a list.

    case_obj is a dict after scout.models.Case.
    """
    default_panels = []
    # Add default panel information to variant
    for panel in case_obj.get("panels", []):
        if not panel.get("is_default"):
            continue
        panel_obj = store.gene_panel(panel["panel_name"], panel.get("version"))
        if not panel_obj:
            LOG.warning(
                "Panel {0} version {1} could not be found".format(
                    panel["panel_name"], panel.get("version")
                )
            )
            continue
        default_panels.append(panel_obj)
    return default_panels


def clnsig_conflicts_human(clnsig_conflicts: list[dict]) -> list[dict]:
    """Add readable names and short forms to the classifications behind a ClinVar conflict."""
    return [
        {
            "value": conflict["value"],
            "count": conflict["count"],
            "human": CLINSIG_MAP.get(conflict["value"], "other"),
            "abbreviation": CLINSIG_ABBREVIATIONS.get(
                conflict["value"], CLINSIG_MAP.get(conflict["value"], "other")
            ),
        }
        for conflict in clnsig_conflicts
    ]


def clinsig_human(variant_obj: dict, clnsig_key: str) -> dict:
    """Convert germline or oncogenicity evaluations stored in variant documents into human-readable classifications.

    The clinical significance from ClinVar germline classifications are stored as numbers.
    These needs to be converted to a human-readable format. Also the link to the accession is built
    """
    for clinsig_obj in variant_obj.get(clnsig_key, []):
        # The clinsig objects allways have a accession
        if not "accession" in clinsig_obj:
            continue
        # Old version
        link = "https://www.ncbi.nlm.nih.gov/clinvar/{}"
        if isinstance(clinsig_obj["accession"], int):
            # New version
            link = "https://www.ncbi.nlm.nih.gov/clinvar/variation/{}"

        human_str = "not provided"
        clinsig_value = clinsig_obj.get("value")
        if clinsig_value is not None:
            try:
                int(clinsig_value)
                human_str = CLINSIG_MAP.get(clinsig_value, "not provided")
            except ValueError:
                # old version where clinsig value is a string
                human_str = clinsig_value

        clinsig_obj["human"] = human_str
        clinsig_obj["link"] = link.format(clinsig_obj["accession"])

        if (
            clnsig_key == "clnsig"
            and variant_obj.get("clnsig_conflicts")
            and (
                clinsig_value == CONFLICTING_CLINSIG
                or (isinstance(clinsig_value, str) and "conflicting" in clinsig_value)
            )
        ):
            clinsig_obj["conflicts"] = clnsig_conflicts_human(variant_obj["clnsig_conflicts"])

        yield clinsig_obj


def get_callers(variant_obj: dict) -> list[tuple]:
    """Return info about callers.

    Given a scout.models.Variant compliant variant obj dict,
    return a list of the callers that identified the variant.

    Finds calls in the CALLERS constant for the variant category,
    directly on the variant object, gathers them in a set of tuples
    of caller name and status, and returns as a list of tuples.
    """
    category = variant_obj.get("category", "snv")
    calls = set()
    for caller in CALLERS[category]:
        if variant_obj.get(caller["id"]):
            calls.add((caller["name"], variant_obj[caller["id"]]))
    return list(calls)


def get_filters(variant_obj: dict) -> list[dict[str, str]]:
    """Return a list with richer format descriptions about filter status,
    if available. Fall back to display the filter status in a "danger" badge
    if it is not known from the VARIANT_FILTERS constant.

    Currently, the controller may be applied repeatedly to the same variant object
    for redecoration. Check if the filter strings have already been converted
    to dicts before attemting to convert them.
    """
    variant_filters = variant_obj.get("filters", [])

    filters: list[dict[str, str]] = []

    for f in variant_filters:
        if isinstance(f, str):
            if f.lower() in VARIANT_FILTERS:
                filters.append(VARIANT_FILTERS[f.lower()])
            else:
                filters.append(
                    {
                        "label": f.replace("_", " ").upper(),
                        "description": f.replace("_", " "),
                        "label_class": "danger",
                    }
                )
        elif isinstance(f, dict):
            filters.append(f)

    return filters


def associate_variant_genes_with_case_panels(case_obj: dict, variant_obj: dict) -> None:
    """Add associated gene panels to each gene in variant object"""

    geneid_gene: dict[int, dict] = {
        gene["hgnc_id"]: gene for gene in variant_obj.get("genes", [])
    }  # This has max 30 elements for SVs
    geneids: list[int] = variant_obj.get("hgnc_ids", [])  # This can be a long list, n > 30 for SVs

    for hgnc_id in geneids:
        matching_panels = []
        for panel in case_obj.get("latest_panels", []):
            if hgnc_id in panel["hgnc_ids"]:
                matching_panels.append(panel["panel_name"])
        if hgnc_id not in geneid_gene:
            geneid_gene[hgnc_id] = {"hgnc_id": hgnc_id, "associated_gene_panels": matching_panels}
        else:
            geneid_gene[hgnc_id]["associated_gene_panels"] = matching_panels

    variant_obj["genes"] = list(geneid_gene.values())


def get_str_mc(variant_obj: dict) -> int | None:
    """Return the called STR repeat count, preserving reference and missing calls."""
    return get_str_mc_allele(variant_obj)[0]


def get_alt_and_ref_called_samples(samples: list[dict]) -> tuple[list[dict], list[dict]]:
    """Separate samples by which kind of allele their genotype call contains.

    A genotype call like "0/1" or "1|1" lists allele indices, where 0 is the reference allele and
    any other number an alternative allele. Missing alleles (".") are ignored.

    Args:
        samples: Variant samples with a "genotype_call", e.g. "0/1", "0/0", "0/." or "./."

    Returns:
        A tuple of two lists:
            - samples with at least one called alternative allele, e.g. "0/1", "1/." or "1/1"
            - samples with only reference alleles called, e.g. "0/0" or "0/."
        Samples with no called allele at all, e.g. "./." or no genotype call, are in neither list.
    """
    samples_with_alt_call = []
    samples_with_ref_only_call = []

    for sample in samples:
        alleles = re.split(r"[/|]", sample.get("genotype_call") or "")
        called = [allele for allele in alleles if allele.isdigit()]
        # A called alt allele counts even if its partner is missing (decomposed "1/." or "./1")
        if any(allele != "0" for allele in called):
            samples_with_alt_call.append(sample)
        elif called:
            samples_with_ref_only_call.append(sample)

    return samples_with_alt_call, samples_with_ref_only_call


def get_str_mc_allele(variant_obj: dict) -> tuple[int | None, str | None]:
    """Return the called STR repeat count and the allele (REF or ALT sequence) it counts.

    If any sample has an alt call, return the largest alt repeat count among them (as Stranger
    uses the most severe count for STR_STATUS), falling back to the number in an ALT like
    '<STR25>'. Otherwise, if any sample has only reference alleles called (e.g. "0/0", or "0/."
    on a decomposed row), return the reference repeat count, with the reference allele.
    """
    samples_with_alt_call, samples_with_ref_only_call = get_alt_and_ref_called_samples(
        variant_obj["samples"]
    )

    alternative = variant_obj.get("alternative")
    if samples_with_alt_call:
        alt_mcs = [
            sample["alt_mc"] for sample in samples_with_alt_call if sample.get("alt_mc") is not None
        ]
        if alt_mcs:
            return max(alt_mcs), alternative
        alt_num = re.search(r"\d+", alternative or "")
        return (int(alt_num.group()) if alt_num else None), alternative

    if samples_with_ref_only_call:
        ref_mcs = [
            sample["ref_mc"]
            for sample in samples_with_ref_only_call
            if sample.get("ref_mc") is not None
        ]
        ref_mc = max(ref_mcs) if ref_mcs else variant_obj.get("str_ref")
        if ref_mc is not None:
            return ref_mc, variant_obj.get("reference")

    return None, alternative


def get_variant_genome_build(variant_obj: dict, case_obj: dict) -> str:
    """Return variant genome build from variant object or case object.
    Some variants, e.g. omics outliers, have genome build set. Otherwise, use case build.
    """

    return variant_obj.get("build", get_case_genome_build(case_obj))


def populate_dismiss_variant_choices(
    institute_obj: dict, variant_obj: dict | None = None
) -> dict[int, dict]:
    """Return variant dismiss options configured for an institute.
    If the institute defines a non-empty `variant_dismiss_tags` list,
    only the corresponding entries from `DISMISS_VARIANT_OPTIONS` are
    returned. Otherwise, all dismiss options are returned.
    Some variants might have been dismissed with criteria no longer available in institute settings.
    These criteria will also be shown on variant page.
    """
    dismiss_tags = institute_obj.get("variant_dismiss_tags") if institute_obj else None

    if not dismiss_tags:
        return DISMISS_VARIANT_OPTIONS

    dismiss_tags = set(dismiss_tags)
    previously_dismissed_tags = set(variant_obj.get("dismiss_variant", []) if variant_obj else [])

    available_tags = {}

    for key, value in DISMISS_VARIANT_OPTIONS.items():
        key_str = str(key)

        if key_str in dismiss_tags or key_str in previously_dismissed_tags:
            value_copy = dict(value)

            if key_str not in dismiss_tags and key_str in previously_dismissed_tags:
                value_copy["label"] = f"{value_copy['label']} *"

            available_tags[key] = value_copy

    return available_tags
