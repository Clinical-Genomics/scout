import logging
from datetime import datetime
from typing import Optional

import pymongo
from pymongo.cursor import Cursor

LOG = logging.getLogger(__name__)


class FindingEventHandler(object):
    """Handle pinning and commenting of findings for the mongo adapter.

    A finding is a pinnable item that is not a variant document (see scout.build.finding). Pinned
    findings are embedded in the case document under "pinned_findings", and kept apart from
    "suspects", which only holds variant ids.

    Events about a finding are saved with category "finding", so that finding comments never
    appear among the case comments. Pin and unpin are also saved with category "case", to be
    shown in the case activity.
    """

    def pin_finding(
        self, institute: dict, case: dict, user: dict, link: str, finding: dict
    ) -> Optional[dict]:
        """Pin a finding to a case, and create events for it.

        Pinning a finding that is already pinned changes nothing and creates no events.

        Args:
            institute(dict): An institute object
            case(dict): A case object
            user(dict): A user object
            link(str): The url to be used in the event
            finding(dict): A finding, as returned by scout.build.finding.build_finding

        Returns:
            updated_case(dict): The case as it is after the call
        """
        LOG.info("Creating event for pinning finding %s", finding["finding_id"])

        pinned_finding = dict(
            finding,
            pinned_by=user["_id"],
            pinned_at=datetime.now(),
        )
        # Match only if the finding is not yet pinned, to be safe against double clicks
        updated_case = self.case_collection.find_one_and_update(
            {
                "_id": case["_id"],
                "pinned_findings.finding_id": {"$ne": finding["finding_id"]},
            },
            {"$push": {"pinned_findings": pinned_finding}},
            return_document=pymongo.ReturnDocument.AFTER,
        )
        if updated_case is None:
            LOG.info("Finding %s was already pinned", finding["finding_id"])
            return self.case_collection.find_one({"_id": case["_id"]})

        self._create_finding_events(
            institute, case, user, link, finding, verb="pin_finding", categories=["finding", "case"]
        )
        return updated_case

    def unpin_finding(
        self, institute: dict, case: dict, user: dict, link: str, finding: dict
    ) -> Optional[dict]:
        """Remove a finding from the pinned findings of a case, and create events for it.

        Unpinning a finding that is not pinned changes nothing and creates no events.

        Args:
            institute(dict): An institute object
            case(dict): A case object
            user(dict): A user object
            link(str): The url to be used in the event
            finding(dict): A finding, as returned by scout.build.finding.build_finding

        Returns:
            updated_case(dict): The case as it is after the call
        """
        LOG.info("Creating event for unpinning finding %s", finding["finding_id"])

        updated_case = self.case_collection.find_one_and_update(
            {"_id": case["_id"], "pinned_findings.finding_id": finding["finding_id"]},
            {"$pull": {"pinned_findings": {"finding_id": finding["finding_id"]}}},
            return_document=pymongo.ReturnDocument.AFTER,
        )
        if updated_case is None:
            LOG.info("Finding %s was not pinned", finding["finding_id"])
            return self.case_collection.find_one({"_id": case["_id"]})

        self._create_finding_events(
            institute,
            case,
            user,
            link,
            finding,
            verb="unpin_finding",
            categories=["finding", "case"],
        )
        return updated_case

    def comment_finding(
        self, institute: dict, case: dict, user: dict, link: str, finding: dict, content: str = ""
    ) -> dict:
        """Add a comment to a finding. Findings can be commented whether pinned or not.

        Finding comments are always specific to the case. Edit or delete them with the generic
        update_comment and delete_comment, which work on the event id.

        Args:
            institute(dict): An institute object
            case(dict): A case object
            user(dict): A user object
            link(str): The url to be used in the event
            finding(dict): A finding, as returned by scout.build.finding.build_finding
            content(str): The content of the comment

        Returns:
            comment(dict): The comment event that was inserted
        """
        LOG.info("Creating event for a comment on finding %s", finding["finding_id"])
        return self.create_event(
            institute=institute,
            case=case,
            user=user,
            link=link,
            category="finding",
            verb="comment",
            level="specific",
            subject=finding["label"],
            content=content,
            finding_id=finding["finding_id"],
        )

    def finding_events(
        self,
        institute: dict,
        case: dict,
        finding_id: Optional[str] = None,
        comments: bool = False,
    ) -> Cursor:
        """Fetch the events about findings of a case, newest first.

        Args:
            institute(dict): An institute object
            case(dict): A case object
            finding_id(str): Restrict to events about this finding
            comments(bool): Restrict to comments

        Returns:
            pymongo.Cursor: Query result
        """
        query = {"institute": institute["_id"], "case": case["_id"], "category": "finding"}
        if finding_id:
            query["finding_id"] = finding_id
        if comments:
            query["verb"] = "comment"
        return self.event_collection.find(query).sort("created_at", pymongo.DESCENDING)

    def _create_finding_events(
        self,
        institute: dict,
        case: dict,
        user: dict,
        link: str,
        finding: dict,
        verb: str,
        categories: list,
    ):
        """Create one event per category for an action on a finding."""
        for category in categories:
            self.create_event(
                institute=institute,
                case=case,
                user=user,
                link=link,
                category=category,
                verb=verb,
                subject=finding["label"],
                finding_id=finding["finding_id"],
            )
