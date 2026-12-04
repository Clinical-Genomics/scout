import datetime
import logging

LOG = logging.getLogger(__name__)


def build_evaluation(
    variant_specific,
    variant_id,
    user_id,
    user_name,
    institute_id,
    case_id,
    classification,
    criteria,
    classification_type=None,
):
    """Build a evaluation object ready to be inserted to database

    Args:
        variant_specific(str): md5 string for the specific variant
        variant_id(str): md5 string for the common variant
        user_id(str)
        user_name(str)
        institute_id(str)
        case_id(str)
        classification(str): The ACMG classification
        criteria(list(dict)): A list of dictionaries with ACMG criteria
        classification_type(str): None for SNV criteria, "cnv_loss" or "cnv_gain" for CNV
            criteria (Riggs et al. 2020)

    Returns:
        evaluation_obj(dict): Correctly formatted evaluation object

    """
    LOG.info("Creating classification: %s for variant %s", classification, variant_id)
    criteria = criteria or []
    evaluation_obj = dict(
        variant_specific=variant_specific,
        variant_id=variant_id,
        institute_id=institute_id,
        case_id=case_id,
        classification=classification,
        user_id=user_id,
        user_name=user_name,
        created_at=datetime.datetime.now(),
    )
    if classification_type:
        evaluation_obj["classification_type"] = classification_type
    criteria_objs = []
    for info in criteria:
        criteria_obj = {}
        for criterion_key in ["term", "comment", "links", "modifier", "points"]:
            if criterion_key in info:
                criteria_obj[criterion_key] = info[criterion_key]
        criteria_objs.append(criteria_obj)

    evaluation_obj["criteria"] = criteria_objs

    return evaluation_obj
