# -*- coding: utf-8 -*-
import logging
from typing import List, Optional, Tuple

import pymongo
import pymongo.cursor
from bson import ObjectId

from scout.build.acmg import build_evaluation
from scout.models.acmg_evaluation import Criterion
from scout.utils.acmg import get_acmg
from scout.utils.cnv_acmg import get_cnv_acmg, is_cnv_classification_type

log = logging.getLogger(__name__)


class ACMGHandler(object):
    def submit_evaluation(
        self,
        variant_obj: dict,
        user_obj: dict,
        institute_obj: dict,
        case_obj: dict,
        link: str,
        criteria: List[Criterion] | None = None,
        classification: tuple | int | None = None,
        classification_type: str | None = None,
    ) -> Tuple[str | None, str]:
        """Save an ACMG evaluation in the database.

        classification_type is None for SNV criteria (Richards et al. 2015), or "cnv_loss" or
        "cnv_gain" for CNV criteria (Riggs et al. 2020), which carry points instead of modifiers.
        """
        criteria = criteria or []

        variant_specific = variant_obj["_id"]
        variant_id = variant_obj["variant_id"]
        user_id = user_obj["_id"]
        user_name = user_obj.get("name", user_obj["_id"])
        institute_id = institute_obj["_id"]
        case_id = case_obj["_id"]
        classif_id = None
        evaluation_terms = []
        for evaluation_info in criteria:
            term = evaluation_info["term"]
            if evaluation_info.get("modifier"):
                term += "_" + evaluation_info.get("modifier")
            evaluation_terms.append(term)

        if classification is None:
            if is_cnv_classification_type(classification_type):
                classification = get_cnv_acmg(
                    classification_type,
                    {criterion["term"]: criterion.get("points") for criterion in criteria},
                )
            else:
                classification = get_acmg(evaluation_terms)

        if classification:
            evaluation_obj = build_evaluation(
                variant_specific=variant_specific,
                variant_id=variant_id,
                user_id=user_id,
                user_name=user_name,
                institute_id=institute_id,
                case_id=case_id,
                classification=classification,
                criteria=criteria,
                classification_type=classification_type,
            )

            classif_id = self._load_evaluation(evaluation_obj)

        # Update the ACMG classification for the variant:
        self.update_acmg(institute_obj, case_obj, user_obj, link, variant_obj, classification)
        return classif_id, classification

    def _load_evaluation(self, evaluation_obj: dict) -> str:
        """Load a evaluation object into the database"""
        res = self.acmg_collection.insert_one(evaluation_obj)
        return res.inserted_id

    def delete_evaluation(self, evaluation_obj):
        """Delete an evaluation from the database

        Args:
            evaluation_obj(dict)

        """
        self.acmg_collection.delete_one({"_id": evaluation_obj["_id"]})

    def get_evaluation(self, evaluation_id):
        """Get a single evaluation from the database

        Args:
            evaluation_id(str)

        """
        return self.acmg_collection.find_one({"_id": ObjectId(evaluation_id)})

    def get_evaluations(self, variant_obj):
        """Return all evaluations for a certain variant.

        Args:
            variant_obj (dict): variant dict from the database

        Returns:
            pymongo.cursor: database cursor
        """
        query = dict(variant_id=variant_obj["variant_id"])
        res = self.acmg_collection.find(query).sort([("created_at", pymongo.DESCENDING)])
        return res

    def evaluations(self, institute_id: Optional[str] = None) -> pymongo.cursor.Cursor:
        """Return all ACMG evaluations, optionally of one institute, oldest first.

        Evaluations created at the same time are ordered by id, so that the order is stable.

        Args:
            institute_id: only return evaluations made in this institute

        Returns:
            a cursor over the evaluations
        """
        query = {"institute_id": institute_id} if institute_id else {}
        return self.acmg_collection.find(query).sort(
            [("created_at", pymongo.ASCENDING), ("_id", pymongo.ASCENDING)]
        )

    def get_evaluations_case_specific(self, document_id):
        """Return all evaluations for a certain variant, in a certain case as determined by document id.

        Args:
            document_id: variant document id from the db; an md5 hash including the case id.

        Returns:
            res: pymongo.cursor
        """
        query = dict(variant_specific=document_id)
        res = self.acmg_collection.find(query).sort([("created_at", pymongo.DESCENDING)])
        return res
