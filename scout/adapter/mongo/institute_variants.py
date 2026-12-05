# -*- coding: utf-8 -*-
"""Queries behind the institute causatives and verified variants pages."""

import datetime
import logging
from typing import Dict, Iterable, Iterator, List, Optional, Tuple

from pymongo import ASCENDING, DESCENDING

from scout.server.utils import get_case_genome_build

from .variant import CARRIER, CASE_CAUSATIVES_PROJECTION

LOG = logging.getLogger(__name__)

CAUSATIVE_VERBS = ["mark_causative", "mark_partial_causative"]
VALIDATION_VERB = "validate"
VERIFIED_STATUSES = ["True positive", "False positive"]

# Filters handled by QueryHandler.secondary_query, used as they are on the variants pages
SHARED_SECONDARY_CRITERIA = [
    "cadd_score",
    "cadd_inclusive",
    "functional_annotations",
    "genetic_models",
    "gnomad_frequency",
    "rank_score",
    "region_annotations",
    "revel",
]


def _carrier_value_below(field: str, threshold: float) -> dict:
    """Return an elemMatch on samples that carry the variant with a known value below a threshold.

    Negative values are how missing GQ and depth values are stored, so they are left out.
    """
    return {
        "samples": {
            "$elemMatch": {
                "genotype_call": {"$regex": CARRIER},
                field: {"$gte": 0, "$lt": threshold},
            }
        }
    }


def quality_query(query: dict) -> Optional[dict]:
    """Build the variant quality part of an institute variants query.

    Variants lacking a value are treated as passing that threshold. With the "fail" selector,
    variants failing any of the given thresholds are returned instead of those passing all of them.

    Args:
        query: filter values; reads qual, gq, depth, filter_pass and quality_selector

    Returns:
        a mongo query clause, or None when no quality filter is set
    """
    failing: List[dict] = []
    if query.get("qual") is not None:
        failing.append({"quality": {"$lt": float(query["qual"])}})
    if query.get("gq") is not None:
        failing.append(_carrier_value_below("genotype_quality", float(query["gq"])))
    if query.get("depth") is not None:
        failing.append(_carrier_value_below("read_depth", float(query["depth"])))
    if query.get("filter_pass"):
        failing.append({"filters": {"$exists": True, "$nin": ["PASS"]}})

    if not failing:
        return None
    if query.get("quality_selector") == "fail":
        return {"$or": failing}
    return {"$nor": failing}


class InstituteVariantHandler:
    """Collect causative and verified variants across one or more institutes.

    Both the causatives and verified pages, and the causatives and verified CLI exports, start from
    the records returned by institute_causative_records and institute_verified_records.
    """

    def _latest_variant_events(
        self, institute_ids: List[str], verbs: List[str]
    ) -> Dict[Tuple[str, str], dict]:
        """Return the latest variant event per case and variant_id for some verbs.

        Args:
            institute_ids: institutes the events were registered for
            verbs: event verbs to collect

        Returns:
            dict with (case_id, variant_id) keys and {"date", "user_name", "verb"} values
        """
        pipeline = [
            {
                "$match": {
                    "institute": {"$in": institute_ids},
                    "category": "variant",
                    "verb": {"$in": verbs},
                }
            },
            {"$sort": {"created_at": DESCENDING}},
            {
                "$group": {
                    "_id": {"case": "$case", "variant_id": "$variant_id"},
                    "date": {"$first": "$created_at"},
                    "user_name": {"$first": "$user_name"},
                    "verb": {"$first": "$verb"},
                }
            },
        ]
        return {
            (event["_id"]["case"], event["_id"].get("variant_id")): {
                "date": event.get("date"),
                "user_name": event.get("user_name"),
                "verb": event.get("verb"),
            }
            for event in self.event_collection.aggregate(pipeline)
        }

    def _cases_by_id(self, case_ids: Iterable[str]) -> Dict[str, dict]:
        """Return cases with the fields displayed on the institute variant pages, by case _id."""
        return {
            case_obj["_id"]: case_obj
            for case_obj in self.case_collection.find(
                {"_id": {"$in": list(case_ids)}}, projection=CASE_CAUSATIVES_PROJECTION
            )
        }

    def _attach_events(
        self, records: Dict[str, dict], events: Dict[Tuple[str, str], dict]
    ) -> Dict[str, dict]:
        """Add the event date and user to each record, keyed on the variant's case and variant_id."""
        id_docs = self.variant_collection.find(
            {"_id": {"$in": list(records)}}, projection={"case_id": 1, "variant_id": 1}
        )
        for id_doc in id_docs:
            event = events.get((id_doc["case_id"], id_doc.get("variant_id")))
            if event:
                records[id_doc["_id"]]["event"] = event
        return records

    def institute_causative_records(self, institute_ids: List[str]) -> Dict[str, dict]:
        """Return the current causative and partial causative variants for institutes.

        Cases are those with causative events registered for the institutes. The case causatives
        decide what is still causative; the latest event tells when and by whom it was marked.

        Args:
            institute_ids: list of institute _ids

        Returns:
            dict of variant _id to {"case_obj", "partial", "event"}
        """
        events = self._latest_variant_events(institute_ids, CAUSATIVE_VERBS)
        cases = self._cases_by_id({case_id for case_id, _ in events})

        records = {}
        for case_obj in cases.values():
            partials = case_obj.get("partial_causatives") or {}
            for variant_id in list(case_obj.get("causatives") or []) + list(partials):
                records[variant_id] = {
                    "case_obj": case_obj,
                    "partial": variant_id in partials,
                    "event": None,
                }
        return self._attach_events(records, events)

    def institute_verified_records(self, institute_ids: List[str]) -> Dict[str, dict]:
        """Return variants with a verification status set, for institutes.

        Args:
            institute_ids: list of institute _ids

        Returns:
            dict of variant _id to {"case_obj", "partial", "event"}
        """
        events = self._latest_variant_events(institute_ids, [VALIDATION_VERB])
        if not events:
            return {}
        case_ids = {case_id for case_id, _ in events}
        cases = self._cases_by_id(case_ids)

        id_docs = self.variant_collection.find(
            {
                "variant_id": {"$in": list({variant_id for _, variant_id in events})},
                "case_id": {"$in": list(case_ids)},
            },
            projection={"case_id": 1, "variant_id": 1},
        )
        records = {}
        for id_doc in id_docs:
            event = events.get((id_doc["case_id"], id_doc["variant_id"]))
            case_obj = cases.get(id_doc["case_id"])
            if event is None or case_obj is None:
                continue
            records[id_doc["_id"]] = {
                "case_obj": case_obj,
                "partial": id_doc["_id"] in (case_obj.get("partial_causatives") or {}),
                "event": event,
            }
        return records

    def institute_variants_query(self, variant_ids: List[str], query: dict) -> dict:
        """Build a query for causative or verified variants, from the filters on their pages.

        Args:
            variant_ids: variant _ids to search among
            query: filter values from the institute variants filter form

        Returns:
            a mongo query for the variant collection
        """
        mongo_query = {"_id": {"$in": variant_ids}}

        if query.get("category"):
            mongo_query["category"] = {"$in": query["category"]}
        if query.get("variant_type"):
            mongo_query["variant_type"] = {"$in": query["variant_type"]}
        if query.get("hgnc_symbols") or query.get("gene_panels"):
            # Genes given as symbols or in gene panels, as on the variants pages
            mongo_query["hgnc_ids"] = {"$in": self.gene_filter(query)}
        if query.get("acmg_classification"):
            mongo_query["acmg_classification"] = {
                "$in": [int(code) for code in query["acmg_classification"]]
            }

        secondary_query = {
            key: query[key] for key in SHARED_SECONDARY_CRITERIA if query.get(key) is not None
        }
        and_clauses = self.secondary_query(secondary_query) if secondary_query else []

        if query.get("spliceai_score") is not None:
            and_clauses.append({"genes.spliceai_score": {"$gt": float(query["spliceai_score"])}})
        for caller in query.get("callers") or []:
            and_clauses.append({caller: "Pass"})
        if quality_clause := quality_query(query):
            and_clauses.append(quality_clause)

        if and_clauses:
            mongo_query["$and"] = and_clauses
        return mongo_query

    def institute_causatives(
        self,
        institute_obj: dict,
        limit_genes: Optional[List[int]] = None,
        case_id: Optional[str] = None,
        build: Optional[str] = None,
        category: Optional[List[str]] = None,
        within_days: Optional[int] = None,
    ) -> Iterator[dict]:
        """Yield the causative variants of an institute, with their case as case_obj.

        Args:
            institute_obj: the institute
            limit_genes: only variants in these HGNC ids
            case_id: only causatives of this case
            build: only cases of this genome build, "37" or "38"
            category: only variants of these categories
            within_days: only variants marked causative within this many days
        """
        since = (
            datetime.datetime.now() - datetime.timedelta(days=within_days) if within_days else None
        )
        records = {
            variant_id: record
            for variant_id, record in self.institute_causative_records(
                [institute_obj["_id"]]
            ).items()
            if (not case_id or record["case_obj"]["_id"] == case_id)
            and (not build or get_case_genome_build(record["case_obj"]) == build)
            and (
                not since or ((record["event"] or {}).get("date") or datetime.datetime.min) >= since
            )
        }
        query = {"_id": {"$in": list(records)}}
        if category:
            query["category"] = {"$in": category}
        if limit_genes:
            query["genes.hgnc_id"] = {"$in": limit_genes}

        for variant_obj in self.variant_collection.find(query):
            variant_obj["case_obj"] = records[variant_obj["_id"]]["case_obj"]
            yield variant_obj

    def get_causatives(
        self,
        document_id: Optional[str] = None,
        institute_id: Optional[str] = None,
        case_id: Optional[str] = None,
        build: Optional[str] = None,
        category: Optional[List[str]] = None,
        within_days: Optional[int] = None,
    ) -> List[dict]:
        """Return causative variants, with their full case as case_obj, for the CLI export.

        Args:
            document_id: return only this variant
            institute_id: only causatives of this institute; all institutes if not given
            case_id, build, category, within_days: see institute_causatives
        """
        if document_id:
            return [self.variant(document_id)]

        institutes = [{"_id": institute_id}] if institute_id else self.institutes()
        causatives = []
        for institute_obj in institutes:
            for variant_obj in self.institute_causatives(
                institute_obj=institute_obj,
                case_id=case_id,
                build=build,
                category=category,
                within_days=within_days,
            ):
                variant_obj["case_obj"] = self.case(variant_obj["case_id"])
                causatives.append(variant_obj)
        return causatives

    def verified(self, institute_id: str) -> List[dict]:
        """Return true and false positive variants of an institute, sorted by case _id.

        Args:
            institute_id: institute _id

        Returns:
            variants with their case as case_obj
        """
        records = self.institute_verified_records([institute_id])
        variants = self.variant_collection.find(
            {"_id": {"$in": list(records)}, "validation": {"$in": VERIFIED_STATUSES}}
        ).sort("case_id", ASCENDING)

        verified = []
        for variant_obj in variants:
            variant_obj["case_obj"] = records[variant_obj["_id"]]["case_obj"]
            verified.append(variant_obj)
        return verified
