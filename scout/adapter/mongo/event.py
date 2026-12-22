import logging
from datetime import datetime

import pymongo
from bson import ObjectId
from flask import flash

from scout.constants import DATE_DAY_FORMATTER

from .case_events import CaseEventHandler
from .variant_events import VariantEventHandler

COMMENT_LEVELS = ["global", "specific"]

# Event verbs that can set a case to a finished status
STATUS_EVENT_VERBS = {
    "solved": ["status", "mark_causative"],
    "archived": ["status", "archive"],
}

LOG = logging.getLogger(__name__)


class EventHandler(CaseEventHandler, VariantEventHandler):
    """Class to handle events for the mongo adapter"""

    def user_timeline(self, user_email, limit=100):
        """Retrieve the last events created by a user, grouped by institute, case_name, category, verb and date
           and ordered by descending date (from the newest). Return 100 groups of these events

        Args:
            user_email(string): email of a logged user
            limit(int): 100 to display latest events or -1 to display all events

        Returns:
            pymongo.Cursor: query results
        """
        # Build the query pipeline
        match_query = {
            "$match": {
                "user_id": user_email,
            }
        }  # Return only events created by given user
        add_fields = {
            "$addFields": {
                "yearMonthDay": {
                    "$dateToString": {
                        "format": DATE_DAY_FORMATTER,
                        "date": "$updated_at",
                    }
                },
            }
        }  # Create an additional field: yearMonthDay to group and display events better later
        group = {
            "$group": {
                "_id": {
                    "institute": "$institute",
                    "case_id": "$case",
                    "category": "$category",
                    "verb": "$verb",
                    "yearMonthDay": "$yearMonthDay",
                },
                "count": {"$sum": 1},
            }
        }  # Group events by institute, case_name, category, verb and date
        sort = {
            "$sort": {"_id.yearMonthDay": -1, "_id.institute": 1, "_id.case_id": 1}
        }  # Sort by date desc, institute and case asc

        pipeline = [match_query, add_fields, group, sort]

        if limit > 0:  # Limit number of events to be displayed
            pipeline.append({"$limit": limit})  # 100 events by default

        return self.event_collection.aggregate(pipeline)

    def delete_event(self, event_id):
        """Delete a event

        Arguments:
            event_id (str): The database key for the event
        """
        LOG.info("Deleting event{0}".format(event_id))
        if not isinstance(event_id, ObjectId):
            event_id = ObjectId(event_id)
        self.event_collection.delete_one({"_id": event_id})
        LOG.debug("Event {0} deleted".format(event_id))

    def create_event(
        self,
        institute: dict,
        case: dict,
        user: dict,
        link: str,
        category: str,
        verb: str,
        subject: str,
        level: str = "specific",
        variant: dict = None,
        content: dict = None,
        panel: str = None,
        individuals: list[dict] = [],
        hpo_term: str = None,
    ):
        """Create a Event with the parameters given.

        Arguments:
            institute (dict): A institute
            case (dict): A case
            user (dict): A User
            link (str): The url to be used in the event
            category (str): case or variant
            verb (str): What type of event
            subject (str): What is operated on
            level (str): 'specific' or 'global'. Default is 'specific'
            variant (dict): A variant
            content (str): The content of the comment
            panel(str): gene panel name
            individuals(list): list of case individuals updated with a feature
            hpo_term(str): an HPO term

        Returns:
            event(dict): The inserted event
        """
        variant = variant or {}
        current_time = datetime.now()
        event = dict(
            institute=institute["_id"],
            case=case["_id"],
            user_id=user["_id"],
            user_name=user["name"],
            link=link,
            category=category,
            verb=verb,
            subject=subject,
            level=level,
            variant_id=variant.get("variant_id"),
            content=content,
            panel=panel,
            created_at=current_time,
            updated_at=current_time,
        )
        if individuals:
            event["individuals"] = individuals
        if hpo_term:
            event["hpo_term"] = hpo_term

        LOG.debug("Saving Event")
        self.event_collection.insert_one(event)
        LOG.debug("Event Saved")
        return event

    def events(
        self,
        institute,
        case=None,
        variant_id=None,
        comments=False,
        panel=None,
    ):
        """Fetch events from the database.

        Args:
          institute (dict): An institute
          case (dict): A case
          variant_id (str, optional): global variant id
          comments (bool, optional): restrict events to include only comments
          audits (bool, optional): restrict events to include only audits
          panel (str): A panel name

        Returns:
            pymongo.Cursor: Query result
        """

        query = {}

        if variant_id:
            if comments:
                # If it's comment-related event collect global and variant-specific comment events
                query = {
                    "$or": [
                        {
                            "category": "variant",
                            "variant_id": variant_id,
                            "verb": "comment",
                            "level": "global",
                        },
                        {
                            "category": "variant",
                            "variant_id": variant_id,
                            "institute": institute["_id"],
                            "case": case["_id"],
                            "verb": "comment",
                            "level": "specific",
                        },
                    ]
                }
            else:  # Collect other variant-specific events which are not comments
                query["institute"] = institute["_id"]
                query["category"] = "variant"
                query["variant_id"] = variant_id
                query["case"] = case["_id"]
        else:
            query["institute"] = institute["_id"]
            if panel:
                query["panel"] = panel
            # If no variant_id or panel we know that it is a case level comment
            else:
                query["category"] = "case"

                if case:
                    query["case"] = case["_id"]

                if comments:
                    query["verb"] = "comment"

        return self.event_collection.find(query).sort("created_at", pymongo.DESCENDING)

    def events_by_variant_id(
        self,
        variant_id,
        verb=None,
        institute=None,
    ):
        """Return all events for variant_id, optionally selected for verb.
        Note that this is across all cases. Otherwise use events().

        Args:
            variant_id (str): md5 hash simple id chr_pos_ref_alt
            verb (str): event verb, see eg VERBS_MAP
            institute (str): institute id

        Returns:
            pymongo.Cursor: Query results

        """

        query = {"variant_id": variant_id}

        if verb:
            query["verb"] = verb

        if institute:
            query["institute"] = institute

        return self.event_collection.find(query)

    def institute_events_by_verb(
        self, category: str, institute_id: dict, verb: str
    ) -> pymongo.cursor.Cursor:
        """Return events with a specific verb for an institute from the newest."""
        query = {
            "category": category,
            "institute": institute_id,
            "verb": verb,
        }
        return self.event_collection.find(query).sort("updated_at", pymongo.DESCENDING)

    def latest_status_change_dates(
        self,
        institute_ids: list[str],
        case_ids: list[str] | None = None,
        since: datetime | None = None,
    ) -> dict[str, dict[str, datetime | None]]:
        """Return when cases last had an event that could set them to solved or archived.

        A case can be solved by a status update or by marking a causative variant, and archived
        by a status update or by archiving it. Status update events don't store the new status,
        so callers should combine these dates with the current status of each case.

        Args:
            institute_ids: institutes of the cases
            case_ids: only return these cases. Leave out to return all cases of the institutes,
                which is quicker than a long list of cases.
            since: only consider events created at or after this time

        Returns:
            {case _id: {"solved": date or None, "archived": date or None}}, only for cases with
            at least one such event
        """

        match: dict = {
            "$or": [
                {"category": "case", "verb": {"$in": ["status", "archive"]}},
                {"category": "variant", "verb": "mark_causative"},
            ],
            "institute": {"$in": institute_ids},
        }
        if case_ids is not None:
            match["case"] = {"$in": case_ids}
        if since:
            match["created_at"] = {"$gte": since}

        def latest_of(verbs: list[str]) -> dict:
            return {"$max": {"$cond": [{"$in": ["$verb", verbs]}, "$created_at", None]}}

        pipeline = [
            {"$match": match},
            {
                "$group": {
                    "_id": "$case",
                    **{status: latest_of(verbs) for status, verbs in STATUS_EVENT_VERBS.items()},
                }
            },
        ]
        return {
            group["_id"]: {status: group[status] for status in STATUS_EVENT_VERBS}
            for group in self.event_collection.aggregate(pipeline)
        }

    def first_case_event_dates(
        self, category: str, verb: str, institute_ids: list[str], case_ids: list[str] | None = None
    ) -> dict[str, datetime]:
        """Return when each case first had an event with a given verb, for instance "assign".

        Args:
            category: "case" or "variant"
            verb: an event verb
            institute_ids: institutes of the cases
            case_ids: only return these cases. Leave out to return all cases of the institutes,
                which is quicker than a long list of cases.

        Returns:
            {case _id: date of the first such event}, only for cases with such an event
        """
        match: dict = {"institute": {"$in": institute_ids}, "category": category, "verb": verb}
        if case_ids is not None:
            match["case"] = {"$in": case_ids}
        pipeline = [
            {"$match": match},
            {"$group": {"_id": "$case", "first": {"$min": "$created_at"}}},
        ]
        return {group["_id"]: group["first"] for group in self.event_collection.aggregate(pipeline)}

    def case_events_by_verb(
        self, category: str, institute: dict, case: dict, verb: str
    ) -> pymongo.cursor.Cursor:
        """Return events with a specific verb for a case of an institute
        Args:
            category (str): "case" or "variant"
            institute (dict): an institute id
            case (dict): a case id
            verb (str): an event action verb, example: "dismiss_variant"
        """
        query = {
            "category": category,
            "institute": institute["_id"],
            "case": case["_id"],
            "verb": verb,
        }
        return self.event_collection.find(query)

    def user_events(self, user_obj=None):
        """Fetch all events by a specific user."""
        query = dict(user_id=user_obj["_id"]) if user_obj else dict()
        return self.event_collection.find(query)

    def add_phenotype(
        self,
        institute,
        case,
        user,
        link,
        hpo_term=None,
        omim_term=None,
        is_group=False,
        phenotype_inds=[],
    ):
        """Add a new phenotype term to a case

        Create a phenotype term and event with the given information

        Args:
            institute (Institute): A Institute object
            case (Case): Case object
            user (User): A User object
            link (str): The url to be used in the event
            hpo_term (str): A hpo id
            omim_term (str): A omim id
            is_group (bool): is phenotype term a group?
            phenotype_inds(list): list of case individuals showing a phenotype

        """
        hpo_results = []

        if hpo_term:  # User specified an HPO term
            hpo_results = [hpo_term]
        elif omim_term:  # User specified an OMIM diagnosys, collect its associated HPO terms
            disease_obj = self.disease_term(omim_term, filter_project={"hpo_terms": 1})
            if disease_obj:
                for term in disease_obj.get("hpo_terms", []):
                    hpo_results.append(term)

        if not hpo_results:
            raise ValueError(
                "Must supply either an HPO term or an OMIM diagnosis with associated HPO terms"
            )

        existing_terms = set(term["phenotype_id"] for term in case.get("phenotype_terms", []))

        updated_case = case
        phenotype_terms = []
        for term in hpo_results:
            hpo_obj = self.hpo_term(term)
            if hpo_obj is None:
                raise ValueError("HPO term: %s does not exist in database" % term)

            phenotype_id = hpo_obj["_id"]
            description = hpo_obj["description"]
            if phenotype_id in existing_terms:
                continue

            phenotype_term = dict(phenotype_id=phenotype_id, feature=description)
            if phenotype_inds:
                phenotype_term["individuals"] = [
                    {
                        "individual_id": ind.split("|")[0],
                        "individual_name": ind.split("|")[1],
                    }
                    for ind in phenotype_inds
                ]
            phenotype_terms.append(phenotype_term)

            LOG.info(
                "Creating event for adding phenotype term for case"
                " {0}".format(case["display_name"])
            )

            self.create_event(
                institute=institute,
                case=case,
                user=user,
                link=link,
                category="case",
                verb="add_phenotype",
                subject=case["display_name"],
                content=phenotype_id,
                hpo_term=phenotype_id,
                individuals=[
                    pheno_ind["individual_name"]
                    for pheno_ind in phenotype_term.get("individuals", [])
                ],
            )

            if is_group:
                updated_case = self.case_collection.find_one_and_update(
                    {"_id": case["_id"]},
                    {
                        "$addToSet": {
                            "phenotype_terms": {"$each": phenotype_terms},
                            "phenotype_groups": {"$each": phenotype_terms},
                        }
                    },
                    return_document=pymongo.ReturnDocument.AFTER,
                )
            else:
                updated_case = self.case_collection.find_one_and_update(
                    {"_id": case["_id"]},
                    {
                        "$addToSet": {"phenotype_terms": {"$each": phenotype_terms}},
                    },
                    return_document=pymongo.ReturnDocument.AFTER,
                )

        LOG.debug("Case updated")
        return updated_case

    def remove_phenotype(self, institute, case, user, link, phenotype_id, is_group=False):
        """Remove an existing phenotype from a case

        Args:
            institute (dict): A Institute object
            case (dict): Case object
            user (dict): A User object
            link (dict): The url to be used in the event
            phenotype_id (str): A phenotype id

        Returns:
            updated_case(dict)
        """
        LOG.info("Removing HPO term from case {0}".format(case["display_name"]))

        if is_group:
            updated_case = self.case_collection.find_one_and_update(
                {"_id": case["_id"]},
                {
                    "$pull": {
                        "phenotype_terms": {"phenotype_id": phenotype_id},
                        "phenotype_groups": {"phenotype_id": phenotype_id},
                    }
                },
                return_document=pymongo.ReturnDocument.AFTER,
            )

        else:
            updated_case = self.case_collection.find_one_and_update(
                {"_id": case["_id"]},
                {"$pull": {"phenotype_terms": {"phenotype_id": phenotype_id}}},
                return_document=pymongo.ReturnDocument.AFTER,
            )

        LOG.info(
            "Creating event for removing phenotype term {0}"
            " from case {1}".format(phenotype_id, case["display_name"])
        )

        self.create_event(
            institute=institute,
            case=case,
            user=user,
            link=link,
            category="case",
            verb="remove_phenotype",
            subject=case["display_name"],
        )

        LOG.debug("Case updated")
        return updated_case

    def comment(
        self,
        institute,
        case,
        user,
        link,
        variant=None,
        content="",
        comment_level="specific",
    ):
        """Add a comment to a variant or a case.

        This function will create an Event to log that a user have commented on
        a variant. If a variant id is given it will be a variant comment.
        A variant comment can be 'global' or specific. The global comments will
        be shown for this variation in all cases while the specific comments
        will only be shown for a specific case.

        Arguments:
            institute (dict): A Institute object
            case (dict): A Case object
            user (dict): A User object
            link (str): The url to be used in the event
            variant (dict): A variant object
            content (str): The content of the comment
            comment_level (str): Any one of 'specific' or 'global'.
                                 Default is 'specific'

        Return:
            comment(dict): The comment event that was inserted
        """
        if comment_level not in COMMENT_LEVELS:
            raise SyntaxError("Comment levels can only be in {}".format(",".join(COMMENT_LEVELS)))

        if variant:
            LOG.info(
                "Creating event for a {0} comment on variant {1}".format(
                    comment_level, variant["display_name"]
                )
            )

            comment = self.create_event(
                institute=institute,
                case=case,
                user=user,
                link=link,
                category="variant",
                verb="comment",
                level=comment_level,
                variant=variant,
                subject=variant["display_name"],
                content=content,
            )

        else:
            LOG.info("Creating event for a comment on case {0}".format(case["display_name"]))

            comment = self.create_event(
                institute=institute,
                case=case,
                user=user,
                link=link,
                category="case",
                verb="comment",
                subject=case["display_name"],
                content=content,
            )
        return comment

    def update_comment(self, comment_id, new_content, level="specific"):
        """Update a case or variant comment

        Args:
            comment_id(str): id of comment event
            new_content(str): updated content of the comment
            level (str): 'specific' (default) or 'global'

        Returns:
            updated_comment(dict): The comment event that was updated
        """
        updated_comment = self.event_collection.find_one_and_update(
            {"_id": ObjectId(comment_id)},
            {
                "$set": {
                    "content": new_content,
                    "level": level,  # This may change while editing variants comments
                    "updated_at": datetime.now(),
                }
            },
        )
        if not updated_comment:
            flash(
                "Comment could not be edited because it is no longer available.",
                "warning",
            )
            return
        # create an event to register that user has updated a comment
        current_time = datetime.now()
        event = dict(
            institute=updated_comment["institute"],
            case=updated_comment["case"],
            user_id=updated_comment["user_id"],
            user_name=updated_comment["user_name"],
            link=updated_comment["link"],
            category=updated_comment["category"],
            verb="comment_update",
            subject=updated_comment["subject"],
            level=updated_comment["level"],
            variant_id=updated_comment.get("variant_id", None),
            content=None,
            panel=None,
            created_at=current_time,
            updated_at=current_time,
        )
        self.event_collection.insert_one(event)
        return updated_comment
