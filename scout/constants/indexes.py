from pymongo import ASCENDING, DESCENDING, TEXT, IndexModel
from pymongo.collation import Collation

INDEXES = {
    "disease_term": [
        IndexModel(
            [("genes", ASCENDING)],
            name="genes",
        )
    ],
    "gene_panel": [
        IndexModel(
            [("panel_name", ASCENDING), ("version", ASCENDING)],
            name="panel_name_version",
            unique=True,
        ),
        IndexModel(
            [("genes.hgnc_id", ASCENDING)],
            name="genes.hgnc_id",
        ),
    ],
    "hgnc_gene": [
        IndexModel(
            [
                ("build", ASCENDING),
                ("chromosome", ASCENDING),
                ("start", ASCENDING),
                ("end", ASCENDING),
            ],
            name="build_chromosome_start_end",
        ),
        IndexModel(
            [("hgnc_id", ASCENDING), ("build", ASCENDING)],
            name="hgncid_build",
        ),
        IndexModel(
            [("aliases", ASCENDING), ("build", ASCENDING)],
            name="aliases_build",
        ),
        IndexModel(
            [("hgnc_symbol", ASCENDING), ("build", ASCENDING)],
            name="hgnc_symbol_build",
        ),
    ],
    "omics_variant": [
        IndexModel(
            # Clear text variant id index
            [
                ("omics_variant_id", ASCENDING),
            ],
            name="omics_variant_id",
        ),
        IndexModel(
            # Index for searching across cases for a change in given genes
            [
                ("hgnc_ids", ASCENDING),
                ("sub_category", ASCENDING),
                ("variant_type", ASCENDING),
            ],
            name="hgnc_ids_sub_category_variant_type",
        ),
        IndexModel(
            # Filterish index
            [
                ("case_id", ASCENDING),
                ("variant_type", ASCENDING),
                ("sub_category", ASCENDING),
                ("hgnc_ids", ASCENDING),
            ],
            name="case_id_variant_type_sub_category_hgnc_ids",
        ),
    ],
    "variant": [
        IndexModel(
            [
                ("case_id", ASCENDING),
                ("category", ASCENDING),
                ("variant_type", ASCENDING),
                ("variant_rank", ASCENDING),
                ("hgnc_ids", ASCENDING),
            ],
            name="caseid_category_varianttype_variantrank_hgncids",
        ),
        IndexModel(
            [
                ("hgnc_symbols", ASCENDING),
                ("rank_score", DESCENDING),
                ("category", ASCENDING),
                ("variant_type", ASCENDING),
            ],
            name="hgncsymbol_rankscore_category_varianttype",
            partialFilterExpression={"rank_score": {"$gte": 5}},
        ),
        IndexModel(
            [
                ("variant_id", ASCENDING),
                ("case_id", ASCENDING),
                ("category", ASCENDING),
            ],
            name="variantid_caseid_category",
        ),
        IndexModel(
            [
                ("category", ASCENDING),
                ("case_id", ASCENDING),
                ("variant_type", ASCENDING),
                ("rank_score", DESCENDING),
                ("hgnc_ids", ASCENDING),
            ],
            name="category_caseid_varianttype_rankscore_hgncids",
        ),
        IndexModel(
            [
                ("chromosome", ASCENDING),
                ("case_id", ASCENDING),
                ("category", ASCENDING),
                ("variant_type", ASCENDING),
                ("start", ASCENDING),
                ("end", ASCENDING),
            ],
            name="chromosome_caseid_category_start_end",
        ),
        IndexModel(
            [("variant_id", ASCENDING), ("institute", ASCENDING)],
            name="variant_id_institute",
        ),
    ],
    "hpo_term": [
        IndexModel([("description", ASCENDING)], name="description"),
        IndexModel([("description", TEXT)], default_language="english", name="description_text"),
        IndexModel([("hpo_number", ASCENDING)], name="number"),
    ],
    "event": [
        IndexModel(
            [("category", ASCENDING), ("verb", ASCENDING), ("subject", ASCENDING)],
            name="category_verb_subject",
        ),
        IndexModel([("variant_id", ASCENDING)], name="variant_id"),
        IndexModel(
            [
                ("institute", ASCENDING),
                ("case", ASCENDING),
                ("category", ASCENDING),
                ("verb", ASCENDING),
            ],
            name="case_verb",
        ),
        IndexModel([("user_id", ASCENDING)], name="user_events"),
    ],
    "transcript": [
        IndexModel(
            [("build", ASCENDING), ("hgnc_id", ASCENDING), ("length", DESCENDING)],
            name="hgncid_length",
        )
    ],
    "exon": [
        IndexModel(
            [("build", ASCENDING), ("hgnc_id", ASCENDING)],
            name="build_hgncid",
        )
    ],
    "case": [
        IndexModel([("synopsis", TEXT)], default_language="english", name="synopsis_text"),
        IndexModel([("causatives", ASCENDING)], name="causatives"),
        IndexModel([("suspects", ASCENDING)], name="suspects"),
        IndexModel([("pinned_findings.hgnc_ids", ASCENDING)], name="pinned_findings_hgnc_ids"),
        IndexModel(
            [("collaborators", ASCENDING), ("status", ASCENDING), ("updated_at", ASCENDING)],
            name="collaborators_status_updated_at",
        ),
        IndexModel(
            [
                ("owner", ASCENDING),
                ("display_name", ASCENDING),
            ],
            name="owner_display_name",
        ),
    ],
    "clinvar": [
        IndexModel(
            [("case_id", ASCENDING), ("csv_type", ASCENDING)],
            name="case_id_csv_type",
        ),
    ],
    "clinvar_submission": [
        IndexModel(
            [("germlineSubmission.case_id", ASCENDING)],
            name="germline_submission_case_id",
        ),
        IndexModel(
            [("oncogenicitySubmission.case_id", ASCENDING)],
            name="oncogenicity_submission_case_id",
        ),
    ],
    "acmg": [
        IndexModel(
            [("variant_id", ASCENDING), ("created_at", DESCENDING)],
            name="variant_id_created_at",
        ),
        IndexModel(
            [("variant_specific", ASCENDING), ("created_at", DESCENDING)],
            name="variant_specific_created_at",
        ),
    ],
    "ccv": [
        IndexModel(
            [("variant_id", ASCENDING), ("created_at", DESCENDING)],
            name="variant_id_created_at",
        ),
        IndexModel(
            [("variant_specific", ASCENDING), ("created_at", DESCENDING)],
            name="variant_specific_created_at",
        ),
    ],
    "managed_variant": [
        IndexModel(
            [("managed_variant_id", ASCENDING)],
            name="managed_variant_id",
        ),
        IndexModel(
            [("chromosome", ASCENDING), ("position", ASCENDING)],
            name="chrom_pos",
            collation=Collation(locale="en_US", numericOrdering=True),
        ),
    ],
    "region": [
        IndexModel(
            [("isca_id", ASCENDING), ("build", ASCENDING)],
            name="isca_id_build",
        ),
        IndexModel(
            [
                ("build", ASCENDING),
                ("chromosome", ASCENDING),
                ("start", ASCENDING),
                ("end", ASCENDING),
            ],
            name="build_chrom_start_end",
        ),
    ],
}

ID_PROJECTION = {"_id": 1}
