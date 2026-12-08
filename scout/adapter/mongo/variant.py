# -*- coding: utf-8 -*-
# stdlib modules
import datetime
import logging
import re
from typing import Any, Dict, Iterable, List, Optional, Set, Tuple

# Third party modules
import pymongo

from scout.build.variant.gene import build_gene
from scout.server.utils import get_case_genome_build

# Local modules
from scout.utils.coordinates import is_par
from scout.utils.md5 import generate_md5_key

from .variant_loader import VariantLoader

LOG = logging.getLogger(__name__)

EXISTS = {"$exists": True}
MATCHQ = "$match"
CARRIER = r"[12]"  # same as re.compile()"1|2")
ELEM_MATCH = "$elemMatch"

# STR variants loaded before Scout 4.105 have hgnc_ids but no genes (#5751)
STR_WITHOUT_GENES_QUERY = {
    "category": "str",
    "hgnc_ids": {"$exists": True, "$ne": []},
    "$or": [{"genes": {"$exists": False}}, {"genes": None}, {"genes": []}],
}
# The hgnc gene fields used by build_gene
STR_GENE_PROJECTION = {
    "hgnc_id": 1,
    "hgnc_symbol": 1,
    "ensembl_id": 1,
    "description": 1,
    "inheritance_models": 1,
    "phenotypes": 1,
}

CASE_VARIANT_GET_BUILD_PROJECTION = {"genome_build": 1}
CASE_CAUSATIVES_PROJECTION = {
    "analysis_types": 1,
    "causatives": 1,
    "display_name": 1,
    "genome_build": 1,
    "individuals": 1,
    "partial_causatives": 1,
    "rank_model_version": 1,
    "status": 1,
    "sv_rank_model_version": 1,
    "tags": 1,
}


class VariantHandler(VariantLoader):
    """Methods to handle variants in the mongo adapter"""

    def add_gene_info(self, variant_obj, gene_panels=None, build=None):
        """Add extra information about genes from gene panels

        Args:
            variant_obj(dict): A variant from the database
            gene_panels(list(dict)): List of panels from database
            build(str): chromosome build 37 or 38
        """
        gene_panels = gene_panels or []

        # extra_info will hold information from gene panels
        # Collect all extra info from the panels in a dictionary with hgnc_id as keys
        extra_info = {}
        for panel_obj in gene_panels:
            for gene_info in panel_obj["genes"]:
                hgnc_id = gene_info["hgnc_id"]
                if hgnc_id not in extra_info:
                    extra_info[hgnc_id] = []

                extra_info[hgnc_id].append(gene_info)

        # Loop over the genes in the variant object to add information
        # from hgnc_genes and panel genes to the variant object
        for variant_gene in variant_obj.get("genes", []):
            hgnc_id = variant_gene["hgnc_id"]
            # Get the hgnc_gene
            hgnc_gene = self.hgnc_gene(hgnc_id, build)

            if not hgnc_gene:
                continue

            # Create a dictionary with transcripts information
            # Use ensembl transcript id as keys
            transcripts_dict = {}
            # Add transcript information from the hgnc gene
            for transcript in hgnc_gene.get("transcripts", []):
                tx_id = transcript["ensembl_transcript_id"]
                transcripts_dict[tx_id] = transcript

            # Add the transcripts to the gene object
            hgnc_gene["transcripts_dict"] = transcripts_dict

            if hgnc_gene.get("incomplete_penetrance"):
                variant_gene["incomplete_penetrance"] = True

            ############# PANEL SPECIFIC INFORMATION #############
            # Panels can have extra information about genes and transcripts
            panel_info = extra_info.get(hgnc_id, [])

            # Manually annotated disease associated transcripts
            disease_associated = set()
            # We need to strip the version to compare against others
            disease_associated_no_version = set()
            manual_penetrance = False
            mosaicism = False
            manual_inheritance = set()

            # We need to loop since there can be information from multiple panels
            for gene_info in panel_info:
                # Check if there are manually annotated disease transcripts
                for tx in gene_info.get("disease_associated_transcripts", []):
                    # We remove the version of transcript at this stage
                    stripped = re.sub(r"\.[0-9]", "", tx)
                    disease_associated_no_version.add(stripped)
                    disease_associated.add(tx)

                if gene_info.get("reduced_penetrance"):
                    manual_penetrance = True

                if gene_info.get("mosaicism"):
                    mosaicism = True

                manual_inheritance.update(gene_info.get("inheritance_models", []))

            variant_gene["disease_associated_transcripts"] = list(disease_associated)
            variant_gene["manual_penetrance"] = manual_penetrance
            variant_gene["mosaicism"] = mosaicism
            variant_gene["manual_inheritance"] = list(manual_inheritance)

            # Now add the information from hgnc and panels
            # to the transcripts on the variant

            # First loop over the variants transcripts
            for transcript in variant_gene.get("transcripts", []):
                tx_id = transcript["transcript_id"]
                if not tx_id in transcripts_dict:
                    continue

                # This is the common information about the transcript
                hgnc_transcript = transcripts_dict[tx_id]

                # Check in the common information if it is a primary transcript
                if hgnc_transcript.get("is_primary"):
                    transcript["is_primary"] = True
                # If the transcript has a ref seq identifier we add that
                # to the variants transcript
                if not hgnc_transcript.get("refseq_id"):
                    continue

                refseq_id = hgnc_transcript["refseq_id"]
                transcript["refseq_id"] = refseq_id
                # Check if the refseq id are disease associated
                if refseq_id in disease_associated_no_version:
                    transcript["is_disease_associated"] = True

                # Since a ensemble transcript can have multiple refseq identifiers we add all of
                # those
                transcript["refseq_identifiers"] = hgnc_transcript.get("refseq_identifiers", [])

            variant_gene["common"] = hgnc_gene
            # Add the associated disease terms
            variant_gene["disease_terms"] = self.disease_terms_by_gene(
                hgnc_id,
                filter_project={
                    "inheritance": 1,
                    "description": 1,
                    "source": 1,
                    "clingen_gene_validity": 1,
                },
            )

        return variant_obj

    def variants(
        self,
        case_id,
        query=None,
        category="snv",
        nr_of_variants=10,
        skip=0,
        sort_key="variant_rank",
        build="37",
    ):
        """Returns variants specified in question for a specific case.

        If skip not equal to 0 skip the first n variants.

        Arguments:
            case_id(str): A string that represents the case
            query(dict): A dictionary with querys for the database
            category(str): 'sv', 'str', 'snv', 'cancer' or 'cancer_sv'
            nr_of_variants(int): if -1 return all variants
            skip(int): How many variants to skip
            sort_key: ['variant_rank', 'rank_score', 'position']
            build(str): genome build
        Returns:
             pymongo.cursor
        """
        LOG.debug("Fetching variants from {0}".format(case_id))

        if nr_of_variants == -1:
            nr_of_variants = 0  # This will return all variants

        else:
            nr_of_variants = skip + nr_of_variants

        mongo_query = self.build_query(
            case_id,
            query=query,
            category=category,
            build=build,
        )
        sorting = []
        if sort_key == "variant_rank":
            sorting = [("variant_rank", pymongo.ASCENDING)]
        if sort_key == "rank_score":
            sorting = [("rank_score", pymongo.DESCENDING)]
        if sort_key == "position":
            sorting = [("position", pymongo.ASCENDING)]

        result = self.variant_collection.find(mongo_query, skip=skip, limit=nr_of_variants).sort(
            sorting
        )

        return result

    def count_variants(self, case_id, query, category, build="37"):
        """Returns number of variants

        Arguments:
            case_id(str): A string that represents the case
            query(dict): A dictionary with input used to build a database query
            category(str): 'sv', 'str', 'snv', 'cancer' or 'cancer_sv'

        Returns:
             integer
        """

        query = self.build_query(case_id, query=query, category=category, build=build)
        return self.variant_collection.count_documents(query)

    def case_variants_by_variant_ids(
        self, case_id: str, variant_ids: Iterable[str], projection: Optional[dict] = None
    ) -> Iterable[dict]:
        """Return variants of any category from a case, given a list of variant_ids.

        Args:
            case_id: the case _id
            variant_ids: (md5) variant_ids, as stored e.g. on events
            projection: optional MongoDB projection to limit returned fields

        Returns:
            a pymongo cursor of matching variant documents
        """
        return self.variant_collection.find(
            {"case_id": case_id, "variant_id": {"$in": list(variant_ids)}}, projection
        )

    def variant_update_field(self, variant_id: str, field_name: str, field_value: Any) -> dict:
        """Updates the value of the given key(field_name) in the variant document in the database."""
        return self.variant_collection.find_one_and_update(
            {"_id": variant_id},
            {"$set": {field_name: field_value}},
            return_document=pymongo.ReturnDocument.AFTER,
        )

    def add_missing_str_genes(
        self, case_id: Optional[str] = None, dry_run: bool = False
    ) -> Dict[str, int]:
        """Add genes to STR variants that only have hgnc_ids.

        STR variants loaded before Scout 4.105 got hgnc_ids but no genes. The genes are built from
        the hgnc_ids and the case genome build, the same way the variant loader builds them.
        Only variants that still have no genes are updated, so the method can be run again.

        Args:
            case_id: only update the STR variants of this case
            dry_run: count the variants and cases without updating them

        Returns:
            A dict with the number of "cases" and "variants" found, and "updated" variants
        """
        query = dict(STR_WITHOUT_GENES_QUERY)
        if case_id:
            query["case_id"] = case_id

        result = {"cases": 0, "variants": 0, "updated": 0}
        for variant_case_id in self.variant_collection.distinct("case_id", query):
            case_query = dict(query, case_id=variant_case_id)
            variants = list(self.variant_collection.find(case_query, {"hgnc_ids": 1}))
            result["cases"] += 1
            result["variants"] += len(variants)
            if dry_run:
                continue

            case_obj = self.case(case_id=variant_case_id, projection={"genome_build": 1})
            if case_obj is None:
                LOG.warning("Case %s not found, skipping its STR variants", variant_case_id)
                continue
            build = get_case_genome_build(case_obj)

            hgnc_ids = {hgnc_id for variant in variants for hgnc_id in variant["hgnc_ids"]}
            hgncid_to_gene = {
                gene["hgnc_id"]: gene
                for gene in self.hgnc_collection.find(
                    {"hgnc_id": {"$in": list(hgnc_ids)}, "build": build}, STR_GENE_PROJECTION
                )
            }
            updates = [
                pymongo.UpdateOne(
                    dict(STR_WITHOUT_GENES_QUERY, _id=variant["_id"]),
                    {
                        "$set": {
                            "genes": [
                                build_gene({"hgnc_id": hgnc_id}, hgncid_to_gene)
                                for hgnc_id in variant["hgnc_ids"]
                                if hgnc_id
                            ]
                        }
                    },
                )
                for variant in variants
            ]
            result["updated"] += self.variant_collection.bulk_write(
                updates, ordered=False
            ).modified_count
        return result

    def variant(
        self,
        document_id=None,
        gene_panels=None,
        case_id=None,
        simple_id=None,
        variant_type="clinical",
        projection=None,
        with_gene_info: bool = True,
    ):
        """Returns the specified variant.

        Args:
            document_id : A md5 key that represents the variant or "variant_id"
            gene_panels(List[GenePanel])
            case_id (str): case id (will search with "variant_id")
            simple_id (str): a variant simple_id (example: 1_161184089_G_GTA)
            variant_type(str): 'research' or 'clinical' - default 'clinical'
            with_gene_info(bool): add HGNC gene, transcript and disease information to the genes.
                Callers that add gene information themselves can skip it to save queries.

        Returns:
            variant_object(Variant): A odm variant object
        """
        query = {}
        if case_id and document_id:
            # search for a variant in a case by variant_id
            query["case_id"] = case_id
            query["variant_id"] = document_id
        elif case_id and simple_id:
            # search for a variant in a case by its simple_id
            query["case_id"] = case_id
            query["simple_id"] = simple_id
            query["variant_type"] = variant_type
        else:
            # search with a unique id
            query["_id"] = document_id

        variant_obj = self.variant_collection.find_one(query, projection=projection)
        if not variant_obj:
            return variant_obj

        if with_gene_info:
            case_obj = self.case(
                case_id=variant_obj["case_id"], projection=CASE_VARIANT_GET_BUILD_PROJECTION
            )
            variant_obj = self.add_gene_info(
                variant_obj=variant_obj,
                gene_panels=gene_panels,
                build=case_obj["genome_build"] if case_obj else None,
            )

        if variant_obj["chromosome"] in ["X", "Y"]:
            # TO DO add the build here
            variant_obj["is_par"] = is_par(variant_obj["chromosome"], variant_obj["position"])

        return variant_obj

    def variants_in_cases(
        self, variant_ids: List[str], case_ids: List[str], projection: Optional[dict] = None
    ) -> Dict[Tuple[str, str], dict]:
        """Fetch variants by variant_id from a set of cases in a single query.

        Unlike variant(), no gene information is added, so a narrow projection keeps this cheap.
        Returns a dict keyed on (case_id, variant_id).
        """
        if not (variant_ids and case_ids):
            return {}
        query = {"variant_id": {"$in": list(variant_ids)}, "case_id": {"$in": list(case_ids)}}
        projection = {**projection, "case_id": 1, "variant_id": 1} if projection else None
        variants = {}
        for variant_obj in self.variant_collection.find(query, projection):
            variants.setdefault((variant_obj["case_id"], variant_obj["variant_id"]), variant_obj)
        return variants

    def overlapping_sv_variant(self, case_id, variant_obj):
        """Returns a SV for a case that is as similar as possible to a SV from another case

        Args:
            case_id (str): case id for the variant query
            variant_obj (dict): a variant dictionary from another case

        Returns:
            hit (Variant): a variant object dictionary
        """
        coordinate_query = self.sv_coordinate_query(
            {
                "chrom": variant_obj["chromosome"],
                "start": variant_obj["position"],
                "end": variant_obj["end"],
            }
        )
        query = {
            "case_id": case_id,
            "category": variant_obj["category"],  # sv
            "variant_type": variant_obj["variant_type"],  # clinical or research
            "sub_category": variant_obj["sub_category"],  # example -> "del"
            "$or": coordinate_query["$or"],  # query for overlapping SV variants
        }
        overlapping_svs = list(
            self.variant_collection.find(
                query,
            )
        )

        if not overlapping_svs:
            return None
        if len(overlapping_svs) == 1:
            return overlapping_svs[0]

        # If more than one SV is overlapping with this variant
        # return the one with most similar size
        query_size = variant_obj["length"]
        hit_lengths = [hit["length"] for hit in overlapping_svs]
        closest_length = min(hit_lengths, key=lambda x: abs(x - query_size))

        # return the variant with the closes size
        for hit in overlapping_svs:
            if hit["length"] == closest_length:
                return hit

    def validations_ordered(self, institute_id):
        """Return all unique variant validations ordered for a given institute (events collection)

        Args:
            institute_id(str): institute id

        Returns:
            pymongo.cursor
        """
        # Build the query pipeline
        query = {MATCHQ: {"verb": "validate", "institute": institute_id, "category": "variant"}}
        group = {
            "$group": {
                "_id": {
                    "case": "$case",
                    "variant_id": "$variant_id",
                },
            }
        }
        sort = {"$sort": {"_id.case": 1}}  # Sort by case _id
        return self.event_collection.aggregate([query, group, sort])

    def verified(self, institute_id):
        """Return all verified (True Positive or False positive) variants for a given institute, sorted by case _id

        Args:
            institute_id(str): institute id

        Returns:
            res(list): a list with validated variants
        """
        res = []
        validate_events = self.validations_ordered(institute_id)
        for event in validate_events:
            case_id = event["_id"]["case"]
            variant_id = event["_id"]["variant_id"]
            var_obj = self.variant(case_id=case_id, document_id=variant_id)
            CASE_VERIFIED_PROJECTION = {
                "display_name": 1,
                "individuals": 1,
                "status": 1,
                "partial_causatives": 1,
            }
            case_obj = self.case(case_id=case_id, projection=CASE_VERIFIED_PROJECTION)
            if not case_obj or not var_obj:
                continue  # Take into account that stuff might have been removed from database
            if var_obj.get("validation") not in ["True positive", "False positive"]:
                continue  # Not validated, or still under verification

            var_obj["case_obj"] = {
                "display_name": case_obj["display_name"],
                "individuals": case_obj["individuals"],
                "status": case_obj["status"],
                "partial_causatives": case_obj.get("partial_causatives", []),
            }
            res.append(var_obj)

        return res

    def get_causatives(
        self,
        document_id: Optional[str] = None,
        institute_id: Optional[str] = None,
        case_id: Optional[str] = None,
        build: Optional[str] = None,
        category: Optional[list] = None,
        within_days: Optional[int] = None,
    ) -> List[str]:
        """Fetch causative variants."""

        def decorate_causative(var: dict):
            case_obj = self.case(var["case_id"])
            var["case_obj"] = case_obj
            return var

        if document_id:
            return [self.variant(document_id)]

        institutes = [{"_id": institute_id}] if institute_id else self.institutes()

        causatives = [
            decorate_causative(causative)
            for inst in institutes
            for causative in self.institute_causatives(
                institute_obj=inst,
                case_id=case_id,
                build=build,
                category=category,
                within_days=within_days,
            )
        ]
        return causatives

    def check_managed(
        self, case_obj: dict = None, limit_genes: list[int] = None, build: Optional[str] = "37"
    ):
        """Check if there are any variants in case that match a managed variant.

            Given a case, limit search to affected individuals.
        Returns:
            managed_variants(iterable(Variant))
        """
        positional_variant_ids = self.get_managed_variants(build=build)

        if len(positional_variant_ids) == 0:
            return []

        return self.match_affected_gt(case_obj, positional_variant_ids, limit_genes)

    def _find_affected(self, case_obj):
        """Internal method to find affected individuals.

        Assumes an affected individual has phenotype == 2

        Args:
            case_obj (dict): A Case object

        Returns:
            affected (list): a list of affected IDs (collected as "individual_id" and "omics_sample_id").
        """

        # affected is phenotype == 2; assume
        affected_ids = []
        if case_obj:
            for subject in case_obj.get("individuals"):
                if subject.get("phenotype") == 2:
                    affected_ids.append(subject.get("individual_id"))
                    if subject.get("omics_sample_id"):
                        affected_ids.append(subject["omics_sample_id"])

        return affected_ids

    def match_affected_gt(self, case_obj, positional_variant_ids, limit_genes):
        """Match positional_variant_ids against variants from affected individuals
        in a case, ensuring that they at least are carriers.

        Args:
            case_obj (dict): A Case object.
            positional_variant_ids (iterable): A set of possible variant_ids (md5 key based upon a list like this: [ "17", "7577559", "G" "A", "research"]
            limit_genes (list): list of gene hgnc_ids to limit the search to

        Returns:
            (iterable(Variant))
        """

        filters = {"variant_id": {"$in": list(positional_variant_ids)}}

        affected_ids = self._find_affected(case_obj)
        if len(affected_ids) == 0:
            return []
        filters["case_id"] = case_obj["_id"]
        filters["$or"] = [
            {"samples": {"$size": 1}},  # Condition for samples with exactly one element
            {
                "samples": {
                    ELEM_MATCH: {  # Condition for samples with more than one element: individual/sample should be carrier
                        "sample_id": {"$in": affected_ids},
                        "genotype_call": {"$regex": CARRIER},
                    }
                }
            },
        ]

        if limit_genes:
            filters["genes.hgnc_id"] = {"$in": limit_genes}

        return self.variant_collection.find(filters)

    def institute_causatives(
        self,
        institute_obj: str,
        limit_genes: Optional[list] = None,
        case_id: Optional[str] = None,
        build: Optional[str] = None,
        category: Optional[str] = None,
        within_days: Optional[int] = None,
    ) -> Iterable:
        """Return all causative variants for an institute - conditionally within the provided list of genes, case_id, genome build, category, and withing a time range."""
        query = {
            "institute": institute_obj["_id"],
            "verb": {"$in": ["mark_causative", "mark_partial_causative"]},
            "category": "case",
        }
        if case_id:
            query["case"] = case_id
        if within_days:
            days_datetime = datetime.datetime.now() - datetime.timedelta(days=within_days)
            query["created_at"] = {"$gte": days_datetime}

        case_ids = self.event_collection.distinct(
            "case",
            query,
        )
        cases = self.case_collection.find(
            {"_id": {"$in": case_ids}}, projection=CASE_CAUSATIVES_PROJECTION
        )

        variant_to_case = {}
        causative_ids = set()
        for case_obj in cases:

            if case_obj is None or build and get_case_genome_build(case_obj) != build:
                continue

            causatives = case_obj.get("causatives", [])
            partials = case_obj.get("partial_causatives", {})

            all_causatives = list(causatives) + list(partials.keys())

            for var_id in all_causatives:
                causative_ids.add(var_id)
                variant_to_case[var_id] = case_obj

        filters = {"_id": {"$in": list(causative_ids)}}
        if category:
            filters["category"] = {"$in": category}
        if limit_genes:
            filters["genes.hgnc_id"] = {"$in": limit_genes}

        variants = self.variant_collection.find(filters)

        def attach_case():
            for var in variants:
                var["case_obj"] = variant_to_case.get(var["_id"])
                yield var

        return attach_case()

    def case_matching_causatives(self, case_obj, limit_genes=None):
        """Returns the variants of a case that were marked as causatives in other cases of the same institute.
           Checks that the individuals of the case that are carriers of the variant are affected

        Args:
            case_obj (dict): A Case object
            limit_genes (list): list of gene hgnc_ids to limit the search to

        Returns:
            iterable(Variant)
        """
        var_causative_events = self.event_collection.find(
            {
                "institute": case_obj["owner"],
                "verb": {"$in": ["mark_causative", "mark_partial_causative"]},
                "category": "variant",
            },
            {"case": 1, "link": 1, "subject": 1},
        )

        positional_variant_ids = set()
        for var_event in var_causative_events:
            if var_event["case"] == case_obj["_id"]:
                # exclude causatives from the same case
                continue

            other_case = self.case(var_event["case"], CASE_CAUSATIVES_PROJECTION)
            if other_case is None:
                # Other variant belongs to a case that doesn't exist anymore
                continue
            other_link = var_event["link"]
            # link contains other variant ID
            other_causative_id = other_link.split("/")[-1]  # md5-key _id of a variant

            if (
                other_causative_id not in other_case.get("causatives", [])
                and other_causative_id not in other_case.get("partial_causatives", {}).keys()
            ):
                continue

            other_var_simple = var_event.get("subject").split("_")[
                0:4
            ]  # example: [ "17", "7577559", "G" "A"]

            for variant_type in ["clinical", "research"]:
                positional_variant_ids.add(generate_md5_key(other_var_simple + [variant_type]))

        return self.match_affected_gt(case_obj, positional_variant_ids, limit_genes)

    def other_causatives(self, case_obj, variant_obj):
        """Find the same variant marked causative in other cases.

        Should not yield the same variant multiple times if a variant has been marked causative multiple times, and still
        is causative for the case.

        Args:
            case_obj(dict)
            variant_obj(dict)

        Yields:
            other_causative(dict)
        """
        # variant id without "*_[variant_type]"
        variant_prefix = variant_obj["simple_id"]
        clinical_variant = "".join([variant_prefix, "_clinical"])
        research_variant = "".join([variant_prefix, "_research"])

        var_causative_events = self.event_collection.find(
            {
                "verb": {"$in": ["mark_causative", "mark_partial_causative"]},
                "subject": {"$in": [clinical_variant, research_variant]},
                "category": "variant",
            }
        )

        CASE_VARIANT_OTHER_CAUSATIVES_PROJECTION = {
            "collaborators": 1,
            "causatives": 1,
            "display_name": 1,
            "owner": 1,
            "partial_causatives": 1,
            "status": 1,
            "tags": 1,
        }
        yielded_other_causative_ids = []
        for var_event in var_causative_events:
            if var_event["case"] == case_obj["_id"]:
                # This is the variant the search started from, do not collect it
                continue
            other_case = self.case(
                var_event["case"], projection=CASE_VARIANT_OTHER_CAUSATIVES_PROJECTION
            )
            if other_case is None:
                # Other variant belongs to a case that doesn't exist any more
                continue
            if variant_obj["institute"] not in other_case.get("collaborators"):
                # User doesn't have access to this case/variant
                continue

            other_link = var_event["link"]
            # link contains other variant ID
            other_causative_id = other_link.split("/")[-1]
            if other_causative_id in yielded_other_causative_ids:
                continue

            other_case_causatives = other_case.get("causatives", [])
            if other_causative_id in other_case_causatives:
                other_causative = {
                    "_id": other_causative_id,
                    "institute_id": other_case["owner"],
                    "case_id": other_case["_id"],
                    "case_display_name": other_case["display_name"],
                    "case_tags": other_case.get("tags", []),
                    "case_status": other_case.get("status"),
                }
                yielded_other_causative_ids.append(other_causative_id)
                yield other_causative

            other_case_partial_causatives = other_case.get("partial_causatives", {}).keys()
            if other_causative_id in other_case_partial_causatives:
                other_causative = {
                    "_id": other_causative_id,
                    "institute_id": other_case["owner"],
                    "case_id": other_case["_id"],
                    "case_display_name": other_case["display_name"],
                    "partial": True,
                }
                yielded_other_causative_ids.append(other_causative_id)
                yield other_causative

    def delete_variants(self, case_id, variant_type, category=None):
        """Delete variants of one type for a case

        This is used when a case is reanalyzed

        Args:
            case_id(str): The case id
            variant_type(str): 'research' or 'clinical'
            category(str): 'snv', 'sv', 'cancer' or 'cancer_sv'
        """
        category = category or ""
        LOG.info(
            "Deleting old {0} {1} variants for case {2}".format(variant_type, category, case_id)
        )
        query = {"case_id": case_id, "variant_type": variant_type}
        if category:
            query["category"] = category
        result = self.variant_collection.delete_many(query)
        LOG.info("{0} variants deleted".format(result.deleted_count))

    def get_variants_hgnc_overlapping(
        self,
        hgnc_ids: List[int],
        variant_type: str,
        limit: Optional[int],
        limit_samples: List[str],
        variant_obj: dict,
    ) -> Iterable[Dict]:
        """Return DNA other categories of DNA variants matching the genes of the DNA variant in question."""
        category = (
            {"$in": ["sv", "mei"]}
            if variant_obj["category"] == "snv"
            else {"$in": ["sv", "snv", "mei", "cancer", "cancer_sv"]}
        )

        if not limit:
            limit = 30 if variant_obj["category"] == "snv" else 45

        query = {
            "$and": [
                {"case_id": variant_obj["case_id"]},
                {"category": category},
                {"variant_type": variant_type},
                {"hgnc_ids": {"$in": hgnc_ids}},
                {
                    "samples": {
                        ELEM_MATCH: {
                            "sample_id": {"$in": limit_samples},
                            "genotype_call": {"$regex": CARRIER},
                        }
                    }
                },
            ]
        }
        sort_key = [("rank_score", pymongo.DESCENDING)]

        return [
            variant
            for variant in self.variant_collection.find(query).sort(sort_key).limit(limit)
            if variant["variant_id"] != variant_obj["variant_id"]
        ]

    def hgnc_overlapping(
        self,
        variant_obj: dict,
        limit_samples: list,
        limit: int = None,
    ) -> Tuple[Iterable[Dict], Iterable[Dict]]:
        """Return overlapping variants.

        Look at the genes that a variant overlaps, then return all variants that overlap these genes.

        The operation is slightly different depending on the category of the variants that we want to collect.
        If variant_obj is an SV it will return the hgnc_id matching SVs, SNVs, and MEIs but
        for SNVs we will only return the SVs and MEIs since the genmod compounds are way better.

        Do not return the present variant as matching.
        Do not return variants present only in unaffected.

        limit: A maximum count of returned variants is introduced: mainly this is a problem when SVs are huge since there can be many genes and overlapping variants.
               We sort to offer the LIMIT most severe overlapping variants.
        """
        hgnc_ids = variant_obj.get("hgnc_ids", [])
        variant_type = variant_obj.get("variant_type", "clinical")

        return (
            self.get_variants_hgnc_overlapping(
                hgnc_ids=hgnc_ids,
                variant_type=variant_type,
                limit=limit,
                limit_samples=limit_samples,
                variant_obj=variant_obj,
            ),
            self.get_omics_variants_hgnc_overlapping(
                hgnc_ids=hgnc_ids,
                variant_type=variant_type,
                limit_samples=limit_samples,
                variant_obj=variant_obj,
            ),
        )

    def evaluated_true_dismissed(self, case_id: str, institute_id: str) -> Set[str]:
        """Returns a unique set of variants which have been dismissed for a case."""
        pipeline = [
            {
                "$match": {
                    "case": case_id,
                    "institute": institute_id,
                    "category": "variant",
                    "verb": {"$in": ["dismiss_variant", "reset_dismiss_variant"]},
                }
            },
            # Newest events first for each variant
            {"$sort": {"variant_id": 1, "created_at": -1}},
            # Group so the first (newest) event per variant is captured
            {"$group": {"_id": "$variant_id", "latestVerb": {"$first": "$verb"}}},
            # Keep only those where the latest event is a dismissal
            {"$match": {"latestVerb": "dismiss_variant"}},
            # Project only the variant ID
            {"$project": {"_id": 0, "variant_id": "$_id"}},
        ]
        cursor = self.event_collection.aggregate(pipeline)
        return {doc["variant_id"] for doc in cursor}

    def evaluated_variant_ids_from_events(
        self,
        case_id: str,
        institute_id: str,
        include_verbs: List[str],
    ) -> list[str]:
        """Returns variant ids for variants that have been evaluated with a list of verbs.
        This version can include duplicates if the same variant appears in multiple events.
        """
        pipeline = [
            {
                "$match": {
                    "category": "variant",
                    "institute": institute_id,
                    "case": case_id,
                    "verb": {"$in": include_verbs},
                }
            },
            {"$project": {"variant_id": 1, "_id": 0}},
        ]

        result = list(self.event_collection.aggregate(pipeline))
        variant_ids = [r["variant_id"] for r in result]

        return variant_ids

    def evaluated_variants(
        self, case_id: str, institute_id: str, limit_dismissed: Optional[int] = None
    ) -> Tuple[Iterable[dict], int]:
        """Returns variants that have been evaluated

        Return all variants from case case_id and institute_id
        which have a entry for 'acmg_classification', 'ccv_classification', 'manual_rank',
        'cancer_tier', 'escat_tier' or if they are commented. These categories of variants might as well be dismissed.

        Variants which are dismissed could have been reset to un-dismissed and that's why they are fetched from
        a dedicated function "evaluated_true_dismissed".

        Return only if the variants still exist and still have the assessment.
        Variants can be removed on re-analysis, and assessments can be cleared.
        """

        EVAL_VERBS = [
            "acmg",
            "ccv",
            "manual_rank",
            "cancer_tier",
            "escat_tier",
            "mosaic_tags",
        ]
        variant_ids_events = set(
            self.evaluated_variant_ids_from_events(case_id, institute_id, include_verbs=EVAL_VERBS)
        )
        dismissed_vars_ids: set = self.evaluated_true_dismissed(
            case_id=case_id, institute_id=institute_id
        )
        n_unique_dismissed = len(dismissed_vars_ids)
        if limit_dismissed:
            search_ids = (
                list(variant_ids_events)
                + list(dismissed_vars_ids - variant_ids_events)[:limit_dismissed]
            )
        else:
            search_ids = list(variant_ids_events) + list(dismissed_vars_ids - variant_ids_events)

        query = {
            "$and": [
                {"variant_id": {"$in": search_ids}},
                {"case_id": case_id},
                {
                    "$or": [
                        {"acmg_classification": EXISTS},
                        {"ccv_classification": EXISTS},
                        {"manual_rank": EXISTS},
                        {"cancer_tier": EXISTS},
                        {"dismiss_variant": EXISTS},
                        {"escat_tier": EXISTS},
                    ]
                },
            ]
        }

        # Collect the result in a dictionary
        variants = {}
        case_obj = self.case(case_id=case_id, projection=CASE_VARIANT_GET_BUILD_PROJECTION)

        for var in self.variant_collection.find(query):
            variants[var["variant_id"]] = self.add_gene_info(
                variant_obj=var, build=case_obj["genome_build"]
            )

        # Collect all variant comments from the case
        event_query = {"$and": [{"case": case_id}, {"category": "variant"}, {"verb": "comment"}]}

        # Get all variant ids for commented variants
        comment_variants = {
            event["variant_id"] for event in self.event_collection.find(event_query)
        }

        # Get the variant objects for commented variants not already added, if they exist.
        # There could be cases with comments that refer to non existing variants
        # if a case has been reanalysed
        for variant_obj in self.case_variants_by_variant_ids(
            case_id, comment_variants - variants.keys()
        ):
            variant_obj = self.add_gene_info(
                variant_obj=variant_obj, build=case_obj["genome_build"]
            )
            if variant_obj["chromosome"] in ["X", "Y"]:
                variant_obj["is_par"] = is_par(variant_obj["chromosome"], variant_obj["position"])
            variant_obj["is_commented"] = True
            variants[variant_obj["variant_id"]] = variant_obj

        return variants.values(), n_unique_dismissed

    def get_variant_file(self, case_obj, category, variant_type):
        """Retrieve file name for file that should be parsed to extract variants

        Accepts:
            case_obj(dict): a case dictionary
            category(str): "snv", "sv", "str", "cancer"
            variant_type(str): "clinical" or "research"

        Returns:
            variant_file(str): string path to a VCF file on disk
        """
        variant_file = None
        for var_type in ["snv", "sv", "str", "cancer", "mei"]:
            if category != var_type:
                continue
            if variant_type == "clinical":
                variant_file = case_obj["vcf_files"].get("_".join(["vcf", var_type]))
            elif variant_type == "research":
                variant_file = case_obj["vcf_files"].get("_".join(["vcf", var_type, "research"]))
        return variant_file

    def case_variants_count(
        self,
        case_id: str,
        institute_id: str,
        variant_type: Optional[str] = None,
        force_update_case: Optional[bool] = True,
    ) -> Dict:
        """Returns the sum of all variants for a case by type
        Returns:
            variants_by_type(dict). A dictionary like this:
                {
                    "clinical": {
                        "snv": 789, (or "cancer")
                        "sv": 63 (or "cancer-sv")
                    },
                    "research":{
                        "snv": 789, (or "cancer")
                        "sv": 63 (or "cancer-sv")
                    }
                }
        """

        case_obj = self.case(case_id=case_id)
        variants_stats = case_obj.get("variants_stats") or {}

        # if case has stats and no update is needed, return variant count
        if variant_type and variant_type in variants_stats and force_update_case is False:
            return case_obj["variants_stats"]

        # Update case variant stats
        match = {MATCHQ: {"case_id": case_id, "institute": institute_id}}
        group = {
            "$group": {
                "_id": {"type": "$variant_type", "category": "$category"},
                "total": {"$sum": 1},
            }
        }
        pipeline = [match, group]
        results = list(self.variant_collection.aggregate(pipeline))

        omics_results = list(self.omics_variant_collection.aggregate(pipeline))
        results.extend(omics_results)

        variants_by_type = {}
        is_research = False
        for item in results:
            var_type = item["_id"]["type"]
            var_category = item["_id"]["category"]
            # classify by type (clinical or research)
            if var_type in variants_by_type:
                # classify by category (snv, sv, str, mei, cancer, cancer-sv, outlier)
                variants_by_type[var_type][var_category] = item["total"]
            else:
                variants_by_type[var_type] = {var_category: item["total"]}

            if var_type == "research" and item["total"] > 0:
                is_research = True

        case_obj["variants_stats"] = variants_by_type
        if is_research:
            case_obj["is_research"] = is_research
        self.update_case(case_obj=case_obj, keep_date=True)

        return variants_by_type

    def sample_variant(self, variant_id, sample_name):
        """Given a variant_id, get the variant document found in a specific patient

        Args:
            variant_id(string): a variant _id
            sample_name(str): a sample display name

        Returns:
            result(iterable(Variant))
        """
        query = {
            "$and": [
                {"_id": variant_id},
                {"category": {"$in": ["snv", "sv"]}},
                {
                    "samples": {
                        ELEM_MATCH: {
                            "display_name": sample_name,
                            "genotype_call": {"$regex": CARRIER},
                        }
                    }
                },
            ]
        }

        result = self.variant_collection.find_one(query)
        return result
