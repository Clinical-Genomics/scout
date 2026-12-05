# -*- coding: utf-8 -*-
import logging
import re
from datetime import datetime
from typing import Dict, List, Optional

import pymongo
from bson.objectid import ObjectId
from pymongo import ReturnDocument

from scout.constants.clinvar import (
    ASSERTION_CRITERIA_GERM_ID,
    ASSERTION_CRITERIA_ONC_ID,
    ASSERTION_GERM_GERM_DB,
    ASSERTION_ONC_ONC_DB,
)

LOG = logging.getLogger(__name__)
REGEX = "$regex"


class ClinVarHandler(object):
    """Class to handle clinvar submissions for the mongo adapter"""

    from datetime import datetime

    def deprecate_type_none_germline_submissions(self, institute_id: str):
        """Set 'deprecated_at' and close open submissions without a type for an institute."""
        result = self.clinvar_submission_collection.update_many(
            {
                "institute_id": institute_id,
                "type": {"$exists": False},
                "deprecated_at": {"$exists": False},
            },
            [
                {
                    "$set": {
                        "deprecated_at": datetime.now(),
                        "status": {
                            "$cond": [
                                {"$eq": ["$status", "open"]},
                                "closed",
                                "$status",
                            ]
                        },
                    }
                }
            ],
        )
        LOG.info(f"Deprecated ClinVar submission objects: {result.modified_count}")

    def create_germline_submission(self, institute_id: str, user_id: str) -> ObjectId:
        """Create an open ClinVar germline submission for an institute."""

        submission_obj = {
            "status": "open",
            "type": "germline",
            "created_at": datetime.now(),
            "institute_id": institute_id,
            "created_by": user_id,
            "assertionCriteria": {"db": ASSERTION_GERM_GERM_DB, "id": ASSERTION_CRITERIA_GERM_ID},
            "germlineSubmission": [],
        }
        LOG.info("Creating a new ClinVar germline submission for institute %s", institute_id)
        result = self.clinvar_submission_collection.insert_one(submission_obj)
        return result.inserted_id

    def create_oncogenicity_submission(self, institute_id: str, user_id: str) -> ObjectId:
        """Create an open ClinVar oncogenicity submission for an institute."""

        submission_obj = {
            "status": "open",
            "type": "oncogenicity",
            "created_at": datetime.now(),
            "updated_at": datetime.now(),
            "institute_id": institute_id,
            "created_by": user_id,
            "assertionCriteria": {"db": ASSERTION_ONC_ONC_DB, "id": ASSERTION_CRITERIA_ONC_ID},
            "oncogenicitySubmission": [],
        }
        LOG.info("Creating a new ClinVar oncogenicity submission for institute %s", institute_id)
        result = self.clinvar_submission_collection.insert_one(submission_obj)
        return result.inserted_id

    def delete_submission(self, submission_id):
        """Deletes a ClinVar submission object, along with all associated objects (variants and casedata)

        Args:
            submission_id(str): the ID of the submission to be deleted

        Returns:
            deleted_objects(int): the number of associated objects removed (variants and/or casedata)
            deleted_submissions(int): 1 if it's deleted, 0 if something went wrong
        """
        LOG.info("Deleting clinvar submission %s", submission_id)
        submission_obj = self.clinvar_submission_collection.find_one(
            {"_id": ObjectId(submission_id)}
        )

        submission_variants = submission_obj.get("variant_data")
        submission_casedata = submission_obj.get("case_data")

        submission_objects = []

        if submission_variants and submission_casedata:
            submission_objects = submission_variants + submission_casedata
        elif submission_variants:
            submission_objects = submission_variants
        elif submission_casedata:
            submission_objects = submission_casedata

        # Delete all variants and casedata objects associated with this submission
        result = self.clinvar_collection.delete_many({"_id": {"$in": submission_objects}})
        deleted_objects = result.deleted_count

        # Delete the submission itself
        result = self.clinvar_submission_collection.delete_one({"_id": ObjectId(submission_id)})
        deleted_submissions = result.deleted_count

        # return deleted_count, deleted_submissions
        return deleted_objects, deleted_submissions

    def get_open_clinvar_submission(self, institute_id: str, user_id: str, type: str) -> dict:
        """Retrieve the database id of an open ClinVar submission (germline or oncogenicity) for an institute,
        if none is available then creates a new submission dictionary and returns it.
        """
        query = {"institute_id": institute_id, "status": "open", "type": type}
        submission = self.clinvar_submission_collection.find_one(query)
        if submission is None:
            if type == "germline":
                submission_id = self.create_germline_submission(institute_id, user_id)
            else:
                submission_id = self.create_oncogenicity_submission(institute_id, user_id)
            submission = self.clinvar_submission_collection.find_one({"_id": submission_id})
        return submission

    def update_clinvar_id(self, clinvar_id: str, submission_id: str) -> dict:
        """saves an official ClinVar submission ID in a ClinVar submission object

        Args:
            clinvar_id(str): a string with a format: SUB[0-9]. It is obtained from ClinVar portal when starting a new submission
            submission_id(str): submission_id(str) : internal id of the submission to be updated

        Returns:
            updated_submission(obj): a ClinVar submission object, updated
        """
        updated_submission = self.clinvar_submission_collection.find_one_and_update(
            {"_id": ObjectId(submission_id)},
            {"$set": {"clinvar_subm_id": clinvar_id, "updated_at": datetime.now()}},
            upsert=True,
            return_document=pymongo.ReturnDocument.AFTER,
        )
        return updated_submission

    def get_clinvar_id(self, submission_id):
        """Returns the official ClinVar submission ID for a submission object

        Args:
            submission_id(str): submission_id(str) : id of the submission

        Returns:
            clinvar_subm_id(str): a string with a format: SUB[0-9]. It is obtained from clinvar portal when starting a new submission

        """
        submission_obj = self.clinvar_submission_collection.find_one(
            {"_id": ObjectId(submission_id)}
        )
        clinvar_subm_id = submission_obj.get(
            "clinvar_subm_id"
        )  # This key does not exist if it was not previously provided by user
        return clinvar_subm_id

    def update_clinvar_submission_status(
        self, institute_id: str, submission_id: str, status: str
    ) -> dict:
        """Update the status of a ClinVar submission.
        Deprecated submissions cannot be set to open and are instead set to closed.
        When a submission is set to open, any other open submissions for the same institute are closed.
        """
        submission = self.clinvar_submission_collection.find_one({"_id": ObjectId(submission_id)})

        if status == "open" and "deprecated_at" in submission:
            status = "closed"

        # When setting one submission as open
        # Close all other submissions for this institute first
        if status == "open":
            self.clinvar_submission_collection.update_many(
                {"institute_id": institute_id, "status": "open"},
                {"$set": {"status": "closed", "updated_at": datetime.now()}},
            )

        updated_submission = self.clinvar_submission_collection.find_one_and_update(
            {"_id": ObjectId(submission_id)},
            {"$set": {"status": status, "updated_at": datetime.now()}},
            return_document=pymongo.ReturnDocument.AFTER,
        )

        return updated_submission

    def sort_clinvar_case_data(self, variant_list, case_data_list):
        """Sort Case Data for a ClinVar submission reflecting the order of the submission's Variant Data.

        Args:
            variant_list(list): The list of variants in a ClinVar submission (list of dictionaries)
            case_data_list(list): The list of Case info, each relative to a variant in a submission (list of dictionaries)

        Returns:
            sorted_case_data(list): case_data dictionaries sorted according to the order of variants
        """

        # Sort case data according to the order of submissions variant data:
        sorted_case_data = []
        # Loop over submission variants
        for variant_info in variant_list:
            # Loop over submission case data
            for cdata_info in case_data_list:
                # Check that case data linking_id and variant linking_id match to sort case data
                if cdata_info["linking_id"] != variant_info["linking_id"]:
                    continue
                sorted_case_data.append(cdata_info)

        return sorted_case_data or case_data_list

    def _basic_submission_info(self, result: dict) -> dict:
        """Extracts the basic submission fields."""
        user = self.user(user_id=result.get("created_by"))
        return {
            "_id": result.get("_id"),
            "status": result.get("status"),
            "institute_id": result.get("institute_id"),
            "created_at": result.get("created_at"),
            "created_by": user["name"] if user else None,
            "updated_at": result.get("updated_at"),
        }

    def get_clinvar_submissions(
        self,
        institute_id: str,
        type: str,
        subm_id: Optional[str] = None,
        gene_symbol_aliases: Optional[str] = None,
        skip: int = 0,
        limit: int = 15,
    ) -> tuple[list[dict], int]:
        """Collect open and closed ClinVar submissions of type oncogenicity or germline for an institute.
        Further filter and limit the submissions returned by submission id, gene symbol or skip/limit values.
        """

        query = {"institute_id": institute_id, "type": type}

        if subm_id:
            query["clinvar_subm_id"] = {REGEX: re.escape(subm_id.strip())}

        if gene_symbol_aliases:
            gene_pattern = "|".join(re.escape(alias) for alias in gene_symbol_aliases)
            if type == "germline":
                query["germlineSubmission.variantSet.variant.gene.symbol"] = {
                    "$regex": rf"(^|,)({gene_pattern})(,|$)"
                }
            else:
                query["oncogenicitySubmission.variantSet.variant.gene.symbol"] = {
                    "$regex": rf"(^|,)({gene_pattern})(,|$)"
                }

        total_count = self.clinvar_submission_collection.count_documents(query)

        sort_pipeline = [
            {"$match": query},
            {"$addFields": {"statusOrder": {"$cond": [{"$eq": ["$status", "open"]}, 0, 1]}}},
            {"$sort": {"statusOrder": pymongo.ASCENDING, "updated_at": pymongo.DESCENDING}},
            {"$skip": skip},
            {"$limit": limit},
            {"$project": {"statusOrder": 0}},
        ]

        results = self.clinvar_submission_collection.aggregate(sort_pipeline)
        return list(results), total_count

    def _populate_cases_from_variant_data(self, variant_data, institute_id):
        """Populate case information for the variants in a deprecatd ClinVar submission."""
        cases = {}
        for var_info in variant_data:
            case_id = var_info["_id"].rsplit("_", 1)[0]
            CASE_CLINVAR_SUBMISSION_PROJECTION = {"display_name": 1}
            var_info["added_by"] = self.clinvar_variant_submitter(
                institute_id=institute_id,
                case_id=case_id,
                variant_id=var_info["local_id"],
            )
            case_obj = self.case(
                case_id=case_id,
                projection=CASE_CLINVAR_SUBMISSION_PROJECTION,
            )
            if not case_obj:
                cases[case_id] = f"{case_id} (N/A)"
                continue
            cases[case_id] = case_obj.get("display_name")
        return cases

    def get_and_deprecate_type_none_germline_submissions(
        self,
        institute_id: str,
        clinvar_id_filter: Optional[str] = None,
        gene_symbol_aliases: Optional[str] = None,
        skip: int = 0,
        limit: int = 15,
    ) -> tuple[List[dict], int]:
        """Collect and, if needed, deprecate ClinVar germline submissions without a type."""
        self.deprecate_type_none_germline_submissions(institute_id)

        query = {"institute_id": institute_id, "type": {"$exists": False}}
        total_count = self.clinvar_submission_collection.count_documents(query)

        if clinvar_id_filter:
            query["clinvar_subm_id"] = {REGEX: clinvar_id_filter, "$options": "i"}

        sort_pipeline = [
            {"$match": query},
            {"$sort": {"updated_at": pymongo.DESCENDING}},
            {"$skip": skip},
            {"$limit": limit},
        ]

        results = self.clinvar_submission_collection.aggregate(sort_pipeline)
        submissions = []

        for result in results:
            submission = self._basic_submission_info(result)
            submission["deprecated_at"] = result.get("deprecated_at")

            if result.get("clinvar_subm_id"):
                submission["clinvar_subm_id"] = result["clinvar_subm_id"]

            variant_data = result.get("variant_data")
            if not variant_data:
                submission["cases"] = {}
                submissions.append(submission)
                continue

            submission["variant_data"] = list(
                self.clinvar_collection.find({"_id": {"$in": variant_data}}).sort(
                    "last_evaluated", pymongo.ASCENDING
                )
            )

            if gene_symbol_aliases and all(
                not any(
                    symbol.strip() in gene_symbol_aliases
                    for symbol in var.get("gene_symbol", "").split(",")
                )
                for var in submission["variant_data"]
            ):
                continue

            submission["cases"] = self._populate_cases_from_variant_data(
                submission["variant_data"], institute_id
            )

            if result.get("case_data"):
                unsorted_case_data = list(
                    self.clinvar_collection.find({"_id": {"$in": result["case_data"]}})
                )
                submission["case_data"] = self.sort_clinvar_case_data(
                    submission["variant_data"], unsorted_case_data
                )

            submissions.append(submission)

        return submissions, total_count

    def clinvar_objs(self, submission_id: str, key_id: str) -> list:
        """Collects a list of objects from the ClinVar collection (variants of case data) as specified by the key_id in the submission.

        Args:
            submission_id(str): the _id key of a clinvar submission
            key_id(str) : either 'variant_data' or 'case_data'. It's a key in a clinvar_submission object.
                          Its value is a list of ids of clinvar objects (either variants of casedata objects)

        Returns:
            clinvar_objects(list) : a list of clinvar objects (either variants of casedata)
        """

        # Get a submission object
        submission = self.clinvar_submission_collection.find_one({"_id": ObjectId(submission_id)})

        # a list of clinvar object ids, they can be of csv_type 'variant' or 'casedata'
        if submission.get(key_id):
            clinvar_obj_ids = list(submission.get(key_id))
            clinvar_objects = self.clinvar_collection.find({"_id": {"$in": clinvar_obj_ids}})
            return list(clinvar_objects)

        return []

    def delete_clinvar_object(self, object_id: str, object_type: str, submission_id: str) -> dict:
        """Remove a variant object from ClinVar database and update the relative submission object

        Args:
            object_id(str) : the id of an object to remove from clinvar_collection database collection (a variant of a case)
            object_type(str) : either 'variant_data' or 'case_data'. It's a key in the clinvar_submission object.
            submission_id(str): the _id key of a ClinVar submission

        Returns:
            updated_submission(obj): an updated ClinVar submission
        """
        # If it's a variant object to be removed:
        #   remove reference to it in the submission object 'variant_data' list field
        #   remove the variant object from ClinVar collection
        #   remove casedata object from ClinVar collection
        #   remove reference to it in the submission object 'case_data' list field

        # if it's a casedata object to be removed:
        #   remove reference to it in the submission object 'case_data' list field
        #   remove casedata object from ClinVar collection

        if object_type == "variant_data":
            # pull out a variant from submission object
            self.clinvar_submission_collection.find_one_and_update(
                {"_id": ObjectId(submission_id)}, {"$pull": {"variant_data": object_id}}
            )

            variant_object = self.clinvar_collection.find_one({"_id": object_id})
            if variant_object:
                linking_id = variant_object.get(
                    "linking_id"
                )  # it's the original ID of the variant in scout, it's linking clinvar variants and casedata objects together

                # remove any object with that linking_id from clinvar_collection. This removes variant and casedata
                self.clinvar_collection.delete_many({"linking_id": linking_id})

        else:  # remove case_data but keep variant in submission
            # delete the object itself from clinvar_collection
            self.clinvar_collection.delete_one({"_id": object_id})

        # in any case remove reference to it in the submission object 'case_data' list field

        return self.clinvar_submission_collection.find_one_and_update(
            {"_id": ObjectId(submission_id)},
            {
                "$set": {"updated_at": datetime.now()},
                "$pull": {"case_data": {REGEX: f"^{re.escape(object_id)}"}},
            },
            return_document=ReturnDocument.AFTER,
        )

    def delete_variant_from_submission(
        self, submission_id: str, variant_id: str, type: str
    ) -> dict:
        """Removes a single variant from a submission object."""

        return self.clinvar_submission_collection.find_one_and_update(
            {"_id": ObjectId(submission_id)},
            {"$pull": {f"{type}Submission": {"variant_id": variant_id}}},
            return_document=pymongo.ReturnDocument.AFTER,
        )

    def case_to_germline_clinvars(self, case_id: str) -> Dict[str, dict]:
        """Returns the ID of all variants included in any germline submission for a case."""

        # Query deprecated ClinVar submissions
        query = {"case_id": case_id, "csv_type": "variant"}
        case_germline_clinvars = {}
        for germvar in self.clinvar_collection.find(query):
            case_germline_clinvars[germvar.get("local_id")] = germvar

        case_germline_clinvars.update(
            self.get_clinvar_submission_variants_for_case(case_id=case_id, type="germline")
        )

        return case_germline_clinvars

    def get_clinvar_submission_variants_for_case(self, case_id: str, type: str) -> dict[str, dict]:
        """Return variants from ClinVar submissions that belong to the specified case."""
        query = {
            "type": type,
            f"{type}Submission.case_id": case_id,
        }
        case_clinvars = {}
        for subm_obj in self.clinvar_submission_collection.find(query):
            for var in subm_obj.get(f"{type}Submission"):
                if (
                    var.get("case_id") != case_id
                ):  # A submission might contain variants from different cases
                    continue
                case_clinvars[var["variant_id"]] = var
        return case_clinvars

    def variants_clinvar_status(self, variant_ids: List[str]) -> Dict[str, dict]:
        """Return the ClinVar submission each variant was added to, if any, across cases.

        Covers germline and oncogenicity submissions and the deprecated germline submission
        format. When a variant is in several submissions, the newest is returned.

        Args:
            variant_ids: variant _ids

        Returns:
            dict of variant _id to {"type", "status", "submission_id", "updated_at"}
        """
        statuses: Dict[str, dict] = {}
        wanted_ids = set(variant_ids)

        def set_status(variant_id: str, subm_type: str, subm: dict):
            if variant_id in statuses or variant_id not in wanted_ids:
                return
            statuses[variant_id] = {
                "type": subm_type,
                "status": subm.get("status"),
                "submission_id": str(subm["_id"]),
                "updated_at": subm.get("updated_at") or subm.get("created_at"),
            }

        status_projection = {"status": 1, "updated_at": 1, "created_at": 1}
        for subm_type in ["germline", "oncogenicity"]:
            key = f"{subm_type}Submission"
            for subm in self.clinvar_submission_collection.find(
                {"type": subm_type, f"{key}.variant_id": {"$in": variant_ids}},
                projection={f"{key}.variant_id": 1, **status_projection},
            ).sort("created_at", pymongo.DESCENDING):
                for var in subm.get(key) or []:
                    set_status(var.get("variant_id"), subm_type, subm)

        # Deprecated submissions list clinvar_collection documents, linked to variants by local_id
        legacy_ids = {
            doc["_id"]: doc["local_id"]
            for doc in self.clinvar_collection.find(
                {"csv_type": "variant", "local_id": {"$in": variant_ids}},
                projection={"local_id": 1},
            )
        }
        if legacy_ids:
            for subm in self.clinvar_submission_collection.find(
                {"variant_data": {"$in": list(legacy_ids)}},
                projection={"variant_data": 1, **status_projection},
            ).sort("created_at", pymongo.DESCENDING):
                for doc_id in subm.get("variant_data") or []:
                    if doc_id in legacy_ids:
                        set_status(legacy_ids[doc_id], "germline", subm)

        return statuses

    def clinvar_cases(self, institute_id: str = None) -> List[str]:
        """Fetch all cases with variants contained in a ClinVar submission object"""
        clinvar_case_ids = set()
        inst_submissions, _ = self.get_clinvar_submissions(
            institute_id=institute_id, type="germline"
        )
        inst_onc_submissions, _ = self.get_clinvar_submissions(
            institute_id=institute_id, type="oncogenicity"
        )
        for subm in inst_submissions + inst_onc_submissions:
            for var in subm.get("variant_data"):
                clinvar_case_ids.add(var["case_id"])
        return list(clinvar_case_ids)

    def clinvar_variant_submitter(
        self, institute_id: str, case_id: str, variant_id: str
    ) -> Optional[str]:
        """Return the name of the user which added a specific variant to a submission."""
        case_events_query = {
            "verb": "clinvar_add",
            "institute": institute_id,
            "case": case_id,
            "category": "variant",
        }
        projection = {"_id": 0, "user_name": 1, "link": 1}
        clinvar_vars_for_case: pymongo.cursor.Cursor = self.event_collection.find(
            case_events_query, projection
        ).sort("created_at", -1)

        for clinvar_var in clinvar_vars_for_case:
            if variant_id in clinvar_var["link"]:
                return clinvar_var["user_name"]

    def get_json_submission(self, submission: str, subm_type: str) -> Optional[dict]:
        """Returns a submission file ready to be submitted to ClinVar, as a dictionary."""

        submission_dict = self.clinvar_submission_collection.find_one(
            {"_id": ObjectId(submission), "type": subm_type}
        )
        if not submission_dict:
            return

        # Remove keys that are scout-specific from main submission doc
        for key in [
            "_id",
            "clinvar_subm_id",
            "status",
            "type",
            "created_at",
            "updated_at",
            "created_by",
            "institute_id",
        ]:
            submission_dict.pop(key, None)

        # And from variant objects
        for var in submission_dict.get(f"{subm_type}Submission", []):
            for key in ["institute_id", "case_id", "case_name", "variant_id"]:
                var.pop(key, None)

        return submission_dict
