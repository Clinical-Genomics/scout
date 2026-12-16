"""OMICS variant

For potentially causative variants that are not yet in ClinVar
and have yet not been marked causative in any existing case.

"""

import logging
from datetime import datetime

from pydantic import AliasChoices, BaseModel, Field, field_validator, model_validator

from scout.constants.filters import (
    SIGNIFICANT_METHBAT_COMPARE,
    SIGNIFICANT_METHBAT_CPG_LABEL,
    SIGNIFICANT_METHBAT_SUMMARY,
)

LOG = logging.getLogger(__name__)


class OmicsVariantLoader(BaseModel):
    """Omics variants loader
    OmicsVariants are e.g. RNA expression outliers as identified by the DROP pipeline.

    Variable names are as found in the original files, plus a set common to all mixed in after file parsing,
    but before model validation by this class.

    The serialisation names will be used when dumping the model for e.g. db storage.
    """

    case_id: str
    institute: str
    build: str = "38"
    variant_type: str = "clinical"
    category: str  # eg "outlier"
    sub_category: str  # eg "splicing"
    date: datetime = datetime.now()
    display_name: str
    omics_variant_id: str

    # MethBat single dataset comparison profile TSVs

    # the CPG label is temp and will be split into HGNC id, type etc.
    cpg_label: str | None = None
    region_type: str | None = None

    # NoData, Uncategorized < Methylated, Unmethylated << AlleleSpecificMethylation
    summary_label: str | None = None

    # InsufficientData, Uncategorized << HypoASM, HyperASM < HypoMethylated, HyperMethylated
    compare_label: str | None = None
    background_category: str | None = None

    category_pop_count: int | None = None
    category_pop_freq: float | None = None

    mean_meth_delta: float | None = None
    mean_abs_meth_delta_zscore: float | None = None
    asm_fishers_pvalue: float | None = None

    mean_combined_methyl: float | None = None
    mean_combined_methyl_zscore: float | None = None

    num_phased_cpgs: int | None = None
    num_partial_cpgs: int | None = None
    num_unphased_cpgs: int | None = None
    median_total_coverage: int | None = None
    median_hap1_coverage: int | None = None
    median_hap2_coverage: int | None = None

    # DROP Fraser and Outrider outlier TSVs

    # sample id is mandatory: each row pertains to one outlier event in one individual as compared to others
    # In the db object, this will be replaced with a "samples" array of individual dict.
    sample_id: str = Field(
        alias=AliasChoices("sample_id", "sampleID"), serialization_alias="sample_id"
    )

    # outlier variants must identify the gene they pertain to, primarily with an hgnc_id
    hgnc_ids: list[int] | None = Field(alias="hgncId", serialization_alias="hgnc_ids", default=None)
    ensembl_gene_id: str | None = Field(
        alias="geneID", serialization_alias="ensembl_gene_id", default=None
    )

    hgnc_symbols: list[str] | None = Field(
        alias=AliasChoices("hgncSymbol", "hgnc_symbol"), serialization_alias="hgnc_symbols"
    )
    gene_name_orig: str | None = Field(
        alias=AliasChoices("geneNameOrig", "gene_name_orig"),
        serialization_alias="gene_name_orig",
        default=None,
    )

    gene_type: str | None = Field(
        alias=AliasChoices("gene_type", "geneType"), serialization_alias="gene_type", default=None
    )

    # coordinates if applicable
    chromosome: str | None = Field(
        validation_alias=AliasChoices("seqnames", "chrom"), serialization_alias="chromosome"
    )
    position: int | None = Field(alias="start", serialization_alias="position")
    end: int | None
    width: int | None = None
    strand: str | None = None

    p_value: float | None = Field(alias="pValue", serialization_alias="p_value", default=None)

    # Fraser specific
    type: str | None = None
    psi_value: float | None = Field(alias="psiValue", serialization_alias="psi_value", default=None)
    delta_psi: float | None = Field(alias="deltaPsi", serialization_alias="delta_psi", default=None)
    counts: int | None = None
    total_counts: int | None = Field(
        alias="totalCounts", serialization_alias="total_counts", default=None
    )
    mean_counts: float | None = Field(
        alias="meanCounts", serialization_alias="mean_counts", default=None
    )
    mean_total_counts: float | None = Field(
        alias="meanTotalCounts", serialization_alias="mean_total_counts", default=None
    )
    nonsplit_counts: int | None = Field(
        alias="nonsplitCounts", serialization_alias="nonsplit_counts", default=None
    )
    nonsplit_proportion: float | None = Field(
        alias="nonsplitProportion", serialization_alias="nonsplit_proportion", default=None
    )
    nonsplit_proportion_99quantile: float | None = Field(
        alias="nonsplitproportion99quantile",
        serialization_alias="nonsplit_proportion_99quantile",
        default=None,
    )
    annotated_junction: str | None = Field(
        alias="annotatedJunction", serialization_alias="annotated_junction", default=None
    )
    p_value_gene: float | None = Field(
        alias="pValueGene", serialization_alias="p_value_gene", default=None
    )
    p_adjust_gene: float | None = Field(
        alias="padjustGene", serialization_alias="p_adjust_gene", default=None
    )
    paired_end: str | None = Field(
        alias="pairedEnd", serialization_alias="paired_end", default=None
    )
    is_external: bool | None = Field(
        alias="isExternal", serialization_alias="is_external", default=None
    )
    potential_impact: str | None = Field(
        alias="potentialImpact", serialization_alias="potential_impact", default=None
    )
    causes_frameshift: str | None = Field(
        alias="causesFrameshift", serialization_alias="causes_frameshift", default=None
    )
    utr_overlap: str | None = Field(
        alias="utrOverlap", serialization_alias="utr_overlap", default=None
    )

    # Outrider specific
    padjust: float | None = None
    zscore: float | None = Field(alias="zScore", serialization_alias="zscore", default=None)
    l2fc: float | None = None
    raw_counts: int | None = Field(
        alias="rawcounts", serialization_alias="raw_counts", default=None
    )
    norm_counts: float | None = Field(
        alias="normcounts", serialization_alias="norm_counts", default=None
    )
    mean_corrected: float | None = Field(
        alias="meanCorrected", serialization_alias="mean_corrected", default=None
    )
    theta: float | None = None
    aberrant: bool | None = None
    aberrant_by_sample: float | None = Field(
        alias="aberrantBySample", serialization_alias="aberrant_by_sample", default=None
    )
    aberrant_by_gene: float | None = Field(
        alias="aberrantByGene", serialization_alias="aberrant_by_gene", default=None
    )
    padj_rank: float | None = None
    fdr_set: str | None = Field(alias="FDR_set", serialization_alias="fdr_set", default=None)
    fold_change: float | None = Field(
        alias="foldChange", serialization_alias="fold_change", default=None
    )

    @model_validator(mode="before")
    @classmethod
    def empty_str_to_none(cls, values):
        if isinstance(values, dict):
            return {k: (None if v == "" else v) for k, v in values.items()}
        return values

    @field_validator("chromosome")
    def strip_chr(cls, chrom: str) -> str:
        """We store chromosome names without a chr prefix internally."""
        return chrom.lstrip("chr")

    @model_validator(mode="before")
    def ensure_end(cls, values):
        """End is not always set, but sometimes width is.
        Sometimes Imp is given as end. Worst case we default to width 1."""
        end_guess = int(values.get("start")) + int(values.get("width", 1))
        if "end" not in values:
            values["end"] = end_guess

        if isinstance(values["end"], str):
            if values["end"].isdigit():
                values["end"] = int(values["end"])
            if values["end"] == "Imp":
                # imprecise?
                values["end"] = end_guess

        return values

    @model_validator(mode="before")
    def genes_become_lists(cls, values):
        """HGNC ids and gene symbols are found one on each line in DROP tsvs.
        Convert to a list with a single member in omics_variants for storage.

        If there is a valid hgncId we want to use it, if not, we will keep trying with hgnc_id or cpg_label splitting.
        If no valid hgncId is found, set hgncId to the default None.

        In case of MethBat we intend to have the same, but early versions will carry the gene symbol and HGNC id in
        the CPG_label joined by underscore as nanoimprint_PLAGL1_HGNC:9046.
        """

        for symbol_alias in ["hgncSymbol", "hgnc_symbol"]:
            if symbol_alias in values and not isinstance(values.get(symbol_alias), list):
                values[symbol_alias] = [str(values.get(symbol_alias))]

        if "hgncId" in values:
            convert_to_list(values, source_key_name="hgncId", target_key_name="hgncId")

        if "hgnc_id" in values and not values.get("hgncId"):
            convert_to_list(values, source_key_name="hgnc_id", target_key_name="hgncId")

        if "cpg_label" in values and not values.get("hgncId"):
            convert_cpg_label(values)
        return values

    @model_validator(mode="before")
    def set_display_name(cls, values) -> "OmicsVariantLoader":
        """Set a free text qualification, depending on the kind of variant."""

        values["display_name"] = "_".join(
            [
                values.get("hgncSymbol") or values.get("cpg_label"),
                values.get("category"),
                values.get("sub_category"),
                get_qualification(values=values),
                values.get("seqnames") or values.get("chrom"),  # chrom, unserialised
                str(values.get("start")),
                str(values.get("end")),
                values.get("variant_type"),
            ]
        )
        return values

    @model_validator(mode="before")
    def set_omics_variant_id(cls, values) -> "OmicsVariantLoader":
        """Set OMICS variant id based on the kind of variant."""

        omics_variant_id_values = [
            values.get("seqnames") or values.get("chrom"),  # chrom, unserialised
            str(values.get("start")),
            str(values.get("end")),
            values.get("build"),
            values.get("hgncSymbol") or values.get("cpg_label"),
            values.get("sub_category"),
            get_qualification(values=values),
            values.get("variant_type"),
        ]
        values["omics_variant_id"] = "_".join(omics_variant_id_values)
        return values


def get_qualification(values: dict) -> str:
    """Get qualification string for ID and display name.
    This string further qualifies the kind of omics event,
    e.g. for an expression outlier it could be 'up' or 'down'."""
    qualification = "affected"
    match values.get("sub_category"):
        case "expression":
            qualification = "up" if float(values.get("zScore", 0)) > 0 else "down"
        case "splicing":
            qualification = values.get("potentialImpact")
        case "methylation":
            if values.get("compare_label") in SIGNIFICANT_METHBAT_COMPARE:
                qualification = values.get("compare_label")
                return qualification
            if SIGNIFICANT_METHBAT_CPG_LABEL in values.get("cpg_label"):
                qualification = "Imprinting"
                return qualification
            if values.get("summary_label") in SIGNIFICANT_METHBAT_SUMMARY:
                qualification = values.get("summary_label")
                return qualification
    return qualification


def convert_to_list(values, source_key_name, target_key_name):
    """Test each entry with a try / except to avoid ValueErrors when converting to int, and log a warning if the conversion fails."""
    try:
        values[target_key_name] = [int(values.get(source_key_name))]
    except (ValueError, TypeError):
        values[target_key_name] = None
        LOG.warning(
            "Blank or invalid %s (%s) found in omics variant.",
            source_key_name,
            values.get(source_key_name),
        )


def convert_cpg_label(values):
    """Test each entry with a try / except to avoid ValueErrors when converting to int, and log a warning if the conversion fails.

    A CPG label is expected to be in the format regionType_HGNCsymbol_HGNCid, e.g.
    nanoimprint_MEG3_HGNC:14575
    Do not parse the label if it does not have exactly 3 parts separated by underscores.

    If no valid hgncId is found, set hgncId to the default None."""

    cpg_label = values.get("cpg_label").split("_")
    if len(cpg_label) == 3:
        values["region_type"] = cpg_label[0]
        values["hgncSymbol"] = [cpg_label[1]]
        hgnc_id = cpg_label[2].split(":")[1]
        try:
            values["hgncId"] = [int(hgnc_id)]
        except (ValueError, TypeError):
            values["hgncId"] = None
            LOG.warning(
                "Blank or invalid hgncId (%s) found in omics variant cpg_label (%s).",
                hgnc_id,
                values["cpg_label"],
            )
