import copy
import logging

from bson.objectid import ObjectId
from flask import get_flashed_messages
from flask_wtf import FlaskForm
from werkzeug.datastructures import MultiDict
from wtforms import SelectField, StringField

from scout.constants import CANCER_EXPORT_HEADER, CHROMOSOMES_38, EXPORT_HEADER
from scout.server.blueprints.variants.controllers import (
    add_current_gene_info,
    compounds_need_updating,
    gene_panel_choices,
    hide_compounds_query,
    match_gene_txs_variant_txs,
    page_hgnc_genes,
    persistent_filter_actions,
    populate_chrom_choices,
    str_variants,
    sv_mei_variants,
    update_form_hgnc_symbols,
    variant_export_lines,
    variants,
    variants_export_header,
)
from scout.server.blueprints.variants.forms import FiltersForm
from scout.server.extensions import store

LOG = logging.getLogger(__name__)


def test_compounds_need_updating():
    """Test function that checks if variant compound objects need updating"""

    # GIVEN a list of compounds for a variant missing the "not loaded key"
    compounds = [{"variant": "aaa"}, {"variant": "bbb"}]
    # THEN the function that checks if the compounds need updating should return True
    assert compounds_need_updating(compounds, []) is True

    # GIVEN a list of dismissed variants for a case
    dismissed_variants = ["aaa", "ddd"]

    # GIVEN a list of compounds with a compound missing dismissed status
    # THEN the function that checks if the compounds need updating should return True
    assert compounds_need_updating(compounds, dismissed_variants) is True

    # GIVEN a list of compounds with a dismissed one that is not up-to-date (not in list of case dismissed variants)
    compounds = [{"variant": "ccc", "is_dismissed": True}, {"variant": "bbb"}]
    # THEN the function that checks if the compounds need updating should return True
    assert compounds_need_updating(compounds, dismissed_variants) is True

    # GIVEN an up-to-date list of compounds
    compounds = [
        {"variant": "aaa", "is_dismissed": True, "not_loaded": False},
        {"variant": "bbb", "not_loaded": True},
    ]
    # THEN the function that checks if the compounds need updating should return False
    assert compounds_need_updating(compounds, dismissed_variants) is False


def test_hide_compounds_follow_filter(app, variant_obj):
    """Test hiding compounds from view given hide compounds follow filter options"""

    # GIVEN a variant
    test_cadd = 15
    compound_variant_obj = {
        "_id": "a_compound",
        "case_id": variant_obj["case_id"],
        "chromosome": variant_obj["chromosome"],
        "position": variant_obj["position"] + 3,
        "end": variant_obj["position"] + 3,
        "reference": "A",
        "alternative": "G",
        "cadd_score": test_cadd,
        "local_obs_old": 10,
    }
    store.variant_collection.insert_one(compound_variant_obj)

    compound_variant_dict = {
        "variant": "a_compound",
        "is_dismissed": False,
    }

    # GIVEN a variant with the other variant as an only compound
    variant_obj["compounds"] = [compound_variant_dict]

    # CADD
    # WHEN asking for hiding compounds with higher cadd score threshold
    query_form = {"cadd_score": test_cadd + 1, "compound_follow_filter": True}

    # WHEN calling the function
    hide_compounds_query(store, variant_obj, query_form)

    # WHEN checking its compounds
    compounds = variant_obj.get("compounds")

    # THEN the only compound now appears dismissed
    assert compounds[0]["is_dismissed"]

    # POSITION
    # WHEN setting it back to visible
    compound_variant_dict["is_dismissed"] = False

    # WHEN asking for hiding compounds with position in the range
    query_form = {
        "position": variant_obj["position"] - 1,
        "end": variant_obj["position"] + 5,
        "compound_follow_filter": True,
    }

    # WHEN calling the function
    hide_compounds_query(store, variant_obj, query_form)

    # WHEN checking its compounds
    compounds = variant_obj.get("compounds")

    # THEN the only compound now appears dismissed
    assert compounds[0]["is_dismissed"]

    # FREQ
    # WHEN setting it back to visible
    compound_variant_dict["is_dismissed"] = False

    # WHEN asking for hiding compounds with more counts
    query_form = {"local_obs": 5, "compound_follow_filter": True}

    # WHEN calling the function
    hide_compounds_query(store, variant_obj, query_form)

    # WHEN checking its compounds
    compounds = variant_obj.get("compounds")

    # THEN the only compound now appears dismissed
    assert compounds[0]["is_dismissed"]


def test_hide_compounds_follow_filter_spliceai(app, variant_obj):
    """Test hiding compounds from view given hide compounds follow filter options"""

    # GIVEN a variant
    compound_variant_obj = {
        "_id": "a_compound",
        "case_id": variant_obj["case_id"],
        "chromosome": variant_obj["chromosome"],
        "position": variant_obj["position"] + 3,
        "end": variant_obj["position"] + 3,
        "reference": "A",
        "alternative": "G",
        "genes": [{"hgnc_id": 0, "spliceai_score": 0.2}],
    }
    store.variant_collection.insert_one(compound_variant_obj)

    compound_variant_dict = {
        "variant": "a_compound",
        "is_dismissed": False,
    }

    # GIVEN a variant with the other variant as an only compound
    variant_obj["compounds"] = [compound_variant_dict]

    # WHEN asking for compounds with a higher SpliceAI score
    query_form = {"spliceai_score": 0.5, "compound_follow_filter": True}

    # WHEN calling the function
    hide_compounds_query(store, variant_obj, query_form)

    # WHEN checking its compounds
    compounds = variant_obj.get("compounds")

    # THEN the only compound appears dismissed
    assert compounds[0]["is_dismissed"]

    # WHEN setting it back to visible
    compound_variant_dict["is_dismissed"] = False

    # GIVEN a variant with the other variant as an only compound
    variant_obj["compounds"] = [compound_variant_dict]

    # WHEN asking for compounds below the SpliceAI score
    query_form = {"spliceai_score": 0.19, "compound_follow_filter": True}

    # WHEN calling the function
    hide_compounds_query(store, variant_obj, query_form)

    # WHEN checking its compounds
    compounds = variant_obj.get("compounds")

    # THEN the only compound does not appear dismissed
    assert not compounds[0]["is_dismissed"]

    # WHEN setting it back to visible
    compound_variant_dict["is_dismissed"] = False

    # GIVEN a variant with the other variant as an only compound
    variant_obj["compounds"] = [compound_variant_dict]

    # WHEN another gene has a score above the SpliceAI threshold
    compound_variant_obj["genes"].append({"hgnc_id": 1, "spliceai_score": 0.9})
    store.variant_collection.replace_one({"_id": "a_compound"}, compound_variant_obj)
    query_form = {"spliceai_score": 0.5, "compound_follow_filter": True}

    # WHEN calling the function
    hide_compounds_query(store, variant_obj, query_form)

    # WHEN checking its compounds
    compounds = variant_obj.get("compounds")

    # THEN the only compound again appears not dismissed
    assert not compounds[0]["is_dismissed"]

    # WHEN setting it back to visible
    compound_variant_dict["is_dismissed"] = False

    # GIVEN a variant with the other variant as an only compound
    variant_obj["compounds"] = [compound_variant_dict]

    # WHEN the compound has a zero SpliceAI score and the threshold is 0
    compound_variant_obj["genes"] = [{"hgnc_id": 0, "spliceai_score": 0.0}]
    store.variant_collection.replace_one({"_id": "a_compound"}, compound_variant_obj)
    query_form = {"spliceai_score": 0, "compound_follow_filter": True}

    # WHEN calling the function
    hide_compounds_query(store, variant_obj, query_form)

    # WHEN checking its compounds
    compounds = variant_obj.get("compounds")

    # THEN the compound is dismissed, as the variants query only returns scores above the threshold
    assert compounds[0]["is_dismissed"]


def test_hide_compounds_follow_filter_region(app, variant_obj):
    """Test hiding compounds from view given hide compounds follow filter options"""

    # GIVEN a variant
    test_cadd = 15
    compound_variant_obj = {
        "_id": "a_compound",
        "case_id": variant_obj["case_id"],
        "chromosome": variant_obj["chromosome"],
        "position": variant_obj["position"] + 3,
        "end": variant_obj["position"] + 3,
        "reference": "A",
        "alternative": "G",
        "cadd_score": test_cadd,
        "spidex": -1.5,
        "local_obs_old": 10,
    }
    store.variant_collection.insert_one(compound_variant_obj)

    compound_variant_dict = {
        "variant": "a_compound",
        "is_dismissed": False,
        "region_annotations": ["exonic"],
    }

    # GIVEN a variant with the other variant as an only compound
    variant_obj["compounds"] = [compound_variant_dict]

    # WHEN asking for hiding compounds that do match a region annotation
    query_form = {"region_annotations": ["exonic"], "compound_follow_filter": True}

    # WHEN calling the function
    hide_compounds_query(store, variant_obj, query_form)

    # WHEN checking its compounds
    compounds = variant_obj.get("compounds")

    # THEN the only compound now appears included
    assert compounds[0]["is_dismissed"] is False

    # but WHEN asking for hiding compounds that do not match a region annotation
    query_form = {"region_annotations": ["intronic"], "compound_follow_filter": True}

    # WHEN calling the function
    hide_compounds_query(store, variant_obj, query_form)

    # WHEN checking its compounds
    compounds = variant_obj.get("compounds")

    # THEN the only compound now appears hidden
    assert compounds[0]["is_dismissed"]

    # WHEN setting it back to visible
    compound_variant_dict["is_dismissed"] = False


def test_hide_compounds_follow_filter_in(app, variant_obj):
    """Test hiding compounds from view given hide compounds follow filter options"""

    # GIVEN a variant
    compound_variant_obj = {
        "_id": "a_compound",
        "case_id": variant_obj["case_id"],
        "chromosome": variant_obj["chromosome"],
        "position": variant_obj["position"] + 3,
        "end": variant_obj["position"] + 3,
        "reference": "A",
        "alternative": "G",
        "category": "sv",
        "sub_category": "del",
    }
    store.variant_collection.insert_one(compound_variant_obj)

    compound_variant_dict = {
        "variant": "a_compound",
        "is_dismissed": False,
    }

    # GIVEN a variant with the other variant as an only compound
    variant_obj["compounds"] = [compound_variant_dict]

    # WHEN asking for hiding compounds that do match a subtype annotation
    query_form = {"svtype": ["dup", "del"], "compound_follow_filter": True}

    # WHEN calling the function
    hide_compounds_query(store, variant_obj, query_form)

    # WHEN checking its compounds
    compounds = variant_obj.get("compounds")

    # THEN the only compound now appears included
    assert compounds[0]["is_dismissed"] is False

    # WHEN asking for hiding compounds that do not match a subtype annotation
    query_form = {"svtype": ["inv"], "compound_follow_filter": True}

    # WHEN calling the function
    hide_compounds_query(store, variant_obj, query_form)

    # WHEN checking its compounds
    compounds = variant_obj.get("compounds")

    # THEN the only compound now appears dismissed
    assert compounds[0]["is_dismissed"]


def test_hide_compounds_follow_filter_clnsig(app, variant_obj):
    """Test hiding compounds from view given hide compounds follow filter options"""

    # GIVEN a variant
    compound_variant_obj = {
        "_id": "a_compound",
        "case_id": variant_obj["case_id"],
        "chromosome": variant_obj["chromosome"],
        "position": variant_obj["position"] + 3,
        "end": variant_obj["position"] + 3,
        "reference": "A",
        "alternative": "G",
        "clnsig": [{"value": "Pathogenic", "accession": "RCV00123456.7", "revstat": "single"}],
    }
    store.variant_collection.insert_one(compound_variant_obj)

    compound_variant_dict = {
        "variant": "a_compound",
        "is_dismissed": False,
    }

    # GIVEN a variant with the other variant as an only compound
    variant_obj["compounds"] = [compound_variant_dict]

    # WHEN asking for hiding compounds that do match a ClinVar annotation
    query_form = {"clinsig": [4, 5], "compound_follow_filter": True}

    # WHEN calling the function
    hide_compounds_query(store, variant_obj, query_form)

    # WHEN checking its compounds
    compounds = variant_obj.get("compounds")

    # THEN the only compound appears included
    assert compounds[0]["is_dismissed"] is False


def test_hide_compounds_follow_filter_clnsig_conflicts(app, variant_obj):
    """Test that compounds conflicting in ClinVar with a matching submission follow "Include conflicts"."""

    # GIVEN a compound conflicting in ClinVar, with a likely pathogenic submission
    compound_variant_obj = {
        "_id": "a_compound",
        "case_id": variant_obj["case_id"],
        "chromosome": variant_obj["chromosome"],
        "position": variant_obj["position"] + 3,
        "end": variant_obj["position"] + 3,
        "reference": "A",
        "alternative": "G",
        "clnsig": [{"value": 8, "accession": 12345, "revstat": "criteria_provided"}],
        "clnsig_conflicts": [{"value": 4, "count": 1}, {"value": 0, "count": 2}],
    }
    store.variant_collection.insert_one(compound_variant_obj)

    # GIVEN a variant with the other variant as an only compound
    variant_obj["compounds"] = [{"variant": "a_compound", "is_dismissed": False}]

    # WHEN hiding compounds following a P/LP filter that includes conflicts
    query_form = {"clinsig": [4, 5], "clinsig_conflicts": True, "compound_follow_filter": True}
    hide_compounds_query(store, variant_obj, query_form)

    # THEN the compound is kept
    assert variant_obj["compounds"][0]["is_dismissed"] is False

    # WHEN hiding compounds following a P/LP filter without conflicts
    variant_obj["compounds"] = [{"variant": "a_compound", "is_dismissed": False}]
    hide_compounds_query(store, variant_obj, {"clinsig": [4, 5], "compound_follow_filter": True})

    # THEN the compound is hidden
    assert variant_obj["compounds"][0]["is_dismissed"] is True


def test_hide_compounds_query_rank(app, variant_obj):
    """Test hiding compounds from view given a compound rank score filter option"""

    # GIVEN a variant
    test_rank_score = 4
    compound_variant_obj = {
        "_id": "a_compound",
        "case_id": variant_obj["case_id"],
        "chromosome": variant_obj["chromosome"],
        "position": variant_obj["position"] + 3,
        "reference": "A",
        "alternative": "G",
        "rank_score": test_rank_score,
        "is_dismissed": False,
    }
    store.variant_collection.insert_one(compound_variant_obj)

    # GIVEN a variant with the other as an only compound
    variant_obj["compounds"] = [compound_variant_obj]

    # WHEN asking for a lower score threshold
    query_form = {"compound_rank_score": test_rank_score - 1}
    # WHEN calling the function
    hide_compounds_query(store, variant_obj, query_form)

    # WHEN checking its compounds
    compounds = variant_obj.get("compounds")

    # THEN the only compound is still not dismissed
    assert compounds[0]["is_dismissed"] is False

    # WHEN asking for hiding compounds with higher rank score threshold
    query_form = {"compound_rank_score": test_rank_score + 1}
    # WHEN calling the function
    hide_compounds_query(store, variant_obj, query_form)

    # WHEN checking its compounds
    compounds = variant_obj.get("compounds")

    # THEN the only compound now appears dismissed
    assert compounds[0]["is_dismissed"]


def test_populate_chrom_choices(app):
    """Test the function that populates the choices of the chromosome select in variants filters"""

    # GIVEN a variants filter form
    with app.test_client() as client:

        class TestForm(FlaskForm):
            chrom = SelectField("Chromosome", choices=[], default="")

        form = TestForm()

    # IF the case build is 38
    case = {"genome_build": "38"}
    # THEN chromosome choices should correspond to genome build 38 chromosomes
    populate_chrom_choices(form, case)
    choices = form.chrom.choices

    for nr, choice in enumerate(choices):
        assert choice[0] == CHROMOSOMES_38[nr]


def test_gene_panel_choices(app, institute_obj, case_obj):
    """test controller function that populates gene panel filter select"""

    # GIVEN a case with a gene panel
    case_panel = {
        "panel_name": "case_panel",
        "version": 1,
        "display_name": "Case panel",
        "nr_genes": 3,
    }
    case_obj["panels"] = [case_panel]

    # AND an institute with a custom gene panel:
    institute_obj["gene_panels"] = {"institute_panel_name": "Institute Panel display name"}

    # WHEN the functions creates the option for the filters select
    panel_options = gene_panel_choices(store, institute_obj, case_obj)

    # THEN case-specific panel should be represented
    case_panel_option = (case_panel["panel_name"], case_panel["display_name"])
    assert case_panel_option in panel_options

    # HPO panel should also be represented
    assert ("hpo", "HPO") in panel_options

    # And institute-specific panel should be in the choices as well
    assert ("institute_panel_name", "Institute Panel display name *") in panel_options


def test_gene_panel_choices_hidden_panel(app, institute_obj, case_obj, testpanel_obj):
    """Test that hidden case panels are not offered in the gene panel filter select"""

    # GIVEN a database with a hidden gene panel
    testpanel_obj["panel_name"] = "hidden_panel"
    testpanel_obj["hidden"] = True
    store.panel_collection.insert_one(testpanel_obj)

    # AND a case with that panel
    case_obj["panels"] = [
        {"panel_name": testpanel_obj["panel_name"], "display_name": testpanel_obj["display_name"]}
    ]
    institute_obj["gene_panels"] = {}

    # WHEN the functions creates the option for the filters select
    panel_options = gene_panel_choices(store, institute_obj, case_obj)

    # THEN the hidden panel is not among the choices
    assert panel_options == [("hpo", "HPO")]


def test_variants_assessment_shared_with_group(
    app, mocker, real_variant_database, institute_obj, case_obj
):
    mocker.patch(
        "scout.server.blueprints.variants.controllers.user_institutes",
        return_value=[{"_id": "cust000"}],
    )

    # GIVEN a db with variants,
    adapter = real_variant_database
    case_id = case_obj["_id"]

    other_case_id = "other_" + case_id
    other_case_obj = copy.deepcopy(case_obj)
    other_case_obj["_id"] = other_case_id

    ## WHEN inserting an object with a group id
    group_id = ObjectId("101010101010101010101010")

    other_case_obj["group"] = [group_id]
    adapter.case_collection.insert_one(other_case_obj)

    # WHEN setting the same group id for the original case
    adapter.case_collection.find_one_and_update({"_id": case_id}, {"$set": {"group": [group_id]}})

    # GIVEN a clinical variant from one case
    variant = adapter.variant_collection.find_one({"case_id": case_id, "variant_type": "clinical"})

    # GIVEN a copy of the variant for the other case
    other_variant_obj = copy.deepcopy(variant)
    other_variant_obj["case_id"] = other_case_id
    other_variant_obj["_id"] = "another_variant"
    adapter.variant_collection.insert_one(other_variant_obj)

    # WHEN updating an assessment on the same first case variant
    adapter.variant_collection.find_one_and_update(
        {"_id": variant["_id"]}, {"$set": {"acmg_classification": 4}}
    )

    # WHEN retrieving assessments for the variant from the other case
    variants_query = {"variant_type": "clinical"}
    variants_query_res = adapter.variants(
        other_case_id, query=variants_query, category=variant["category"]
    )
    res = variants(
        store=adapter,
        institute_obj=institute_obj,
        case_obj=other_case_obj,
        variants_query=variants_query_res,
    )
    res_variants = res["variants"]

    # THEN a group assessment is recalled on the other case,
    # since the variant in the first case had an annotation
    assert any(variant.get("group_assessments") for variant in res_variants)


def test_variants_fetch_user_institutes_once(
    app, mocker, real_variant_database, institute_obj, case_obj
):
    """The user's institutes are fetched once per page, not once or more per variant."""
    mocked_user_institutes = mocker.patch(
        "scout.server.blueprints.variants.controllers.user_institutes",
        return_value=[{"_id": "cust000"}],
    )
    # GIVEN a db with several variants for a case
    adapter = real_variant_database
    variants_query_res = adapter.variants(
        case_obj["_id"], query={"variant_type": "clinical"}, category="snv"
    )

    # WHEN preparing a page of variants
    res = variants(
        store=adapter,
        institute_obj=institute_obj,
        case_obj=case_obj,
        variants_query=variants_query_res,
    )

    # THEN several variants are returned
    assert len(res["variants"]) > 1
    # THEN the user's institutes were fetched only once
    assert mocked_user_institutes.call_count == 1


def test_variants_research_no_shadow_clinical_assessments(
    app, mocker, real_variant_database, institute_obj, case_obj
):
    mocker.patch(
        "scout.server.blueprints.variants.controllers.user_institutes",
        return_value=[{"_id": "cust000"}],
    )

    # GIVEN a db with variants,
    adapter = real_variant_database
    case_id = case_obj["_id"]

    # GIVEN a clinical variant from one case
    variant_clinical = adapter.variant_collection.find_one(
        {"case_id": case_id, "variant_type": "clinical"}
    )

    # GIVEN a copy of that variant marked research
    variant_research = copy.deepcopy(variant_clinical)
    variant_research["_id"] = "research_version"
    variant_research["variant_type"] = "research"
    adapter.variant_collection.insert_one(variant_research)

    # WHEN filtering for that variant in research
    variants_query = {"variant_type": "research"}
    variants_query_res = adapter.variants(
        case_obj["_id"], query=variants_query, category=variant_clinical["category"]
    )

    # NOTE in tests list length will be used, in live code count_documents{query} is
    # called.
    number_variants = len(list(variants_query_res.clone()))

    res = variants(adapter, institute_obj, case_obj, variants_query_res, number_variants)
    res_variants = res["variants"]

    LOG.debug("Variants: {}".format(res_variants))
    # THEN it is returned
    assert any([variant["_id"] == variant_research["_id"] for variant in res_variants])

    # THEN no previous annotations are reported back for the reseach case..
    assert not any([variant.get("clinical_assessments") for variant in res_variants])


def test_variants_research_shadow_clinical_assessments(
    app, mocker, real_variant_database, institute_obj, case_obj
):
    mocker.patch(
        "scout.server.blueprints.variants.controllers.user_institutes",
        return_value=[{"_id": "cust000"}],
    )

    # GIVEN a db with variants,
    adapter = real_variant_database
    case_id = case_obj["_id"]

    # GIVEN a clinical variant from one case
    variant_clinical = adapter.variant_collection.find_one(
        {"case_id": case_id, "variant_type": "clinical"}
    )

    # GIVEN a copy of that variant marked research
    variant_research = copy.deepcopy(variant_clinical)
    variant_research["_id"] = "research_version"
    variant_research["variant_type"] = "research"
    adapter.variant_collection.insert_one(variant_research)

    # WHEN updating the manual assessments of the clinical variant
    adapter.variant_collection.update_one(
        {"_id": variant_clinical["_id"]},
        {
            "$set": {
                "manual_rank": 2,
                "mosaic_tags": ["1"],
                "dismiss_variant": ["2", "3"],
                "acmg_classification": 0,
                "ccv_classification": 1,
            }
        },
    )

    # WHEN filtering for that variant in research
    variants_query = {"variant_type": "research"}
    variants_query_res = adapter.variants(
        case_obj["_id"], query=variants_query, category=variant_clinical["category"]
    )
    # NOTE in tests list length will be used, in live code count_documents{query} is
    # called.
    number_variants = len(list(variants_query_res.clone()))
    res = variants(adapter, institute_obj, case_obj, variants_query_res, number_variants)
    res_variants = res["variants"]

    # THEN it is returned
    assert any([variant["_id"] == variant_research["_id"] for variant in res_variants])

    # THEN previous annotations are reported back for the reseach case.
    assert any([variant.get("clinical_assessments") for variant in res_variants])


def test_sv_variants_research_shadow_clinical_assessments(
    app, mocker, real_variant_database, institute_obj, case_obj
):
    mocker.patch(
        "scout.server.blueprints.variants.controllers.user_institutes",
        return_value=[{"_id": "cust000"}],
    )

    # GIVEN a db with variants,
    adapter = real_variant_database
    case_id = case_obj["_id"]

    # GIVEN a clinical variant from one case
    variant_clinical = adapter.variant_collection.find_one(
        {"case_id": case_id, "variant_type": "clinical"}
    )
    # GIVEN the variant is an SV
    adapter.variant_collection.update_one(
        {"_id": variant_clinical["_id"]},
        {"$set": {"category": "sv", "sub_category": "dup"}},
    )

    # GIVEN a copy of that variant marked research
    variant_research = copy.deepcopy(variant_clinical)
    variant_research["_id"] = "research_version"
    variant_research["variant_type"] = "research"
    variant_research["category"] = "sv"
    variant_research["sub_category"]: "dup"
    adapter.variant_collection.insert_one(variant_research)

    # WHEN updating the manual assessments of the clinical variant
    adapter.variant_collection.update_one(
        {"_id": variant_clinical["_id"]},
        {
            "$set": {
                "manual_rank": 2,
                "mosaic_tags": ["1"],
                "dismiss_variant": ["2", "3"],
            }
        },
    )

    # WHEN filtering for that variant in research
    variants_query = {"variant_type": "research"}
    variants_query_res = adapter.variants(case_obj["_id"], query=variants_query, category="sv")
    assert variants_query_res
    # NOTE in tests list length will be used, in live code count_documents{query} is
    # called.
    number_variants = len(list(variants_query_res.clone()))
    res = sv_mei_variants(adapter, institute_obj, case_obj, variants_query_res, number_variants)
    res_variants = res["variants"]

    LOG.debug("Variants: {}".format(res_variants))

    # THEN it is returned
    assert any([variant["_id"] == variant_research["_id"] for variant in res_variants])

    # THEN previous annotations are reported back for the reseach case.
    assert any([variant.get("clinical_assessments") for variant in res_variants])


def test_sv_variants_other_case_evaluations(
    app, mocker, real_variant_database, institute_obj, case_obj, user_obj
):
    """Test that SNV and CNV (Riggs) ACMG evaluations from other cases are shown on SV lists."""
    mocker.patch(
        "scout.server.blueprints.variants.controllers.user_institutes",
        return_value=[{"_id": "cust000"}],
    )

    # GIVEN a db with an SV
    adapter = real_variant_database
    variant_obj = adapter.variant_collection.find_one(
        {"case_id": case_obj["_id"], "variant_type": "clinical"}
    )
    adapter.variant_collection.update_one(
        {"_id": variant_obj["_id"]}, {"$set": {"category": "sv", "sub_category": "del"}}
    )

    # GIVEN a CNV and an SNV evaluation of that variant in another case
    other_case_obj = {**case_obj, "_id": "other_case"}
    adapter.submit_evaluation(
        variant_obj=variant_obj,
        user_obj=user_obj,
        institute_obj=institute_obj,
        case_obj=other_case_obj,
        link="cnv_link",
        criteria=[{"term": "2A", "points": 1}],
        classification_type="cnv_loss",
    )
    adapter.submit_evaluation(
        variant_obj=variant_obj,
        user_obj=user_obj,
        institute_obj=institute_obj,
        case_obj=other_case_obj,
        link="snv_link",
        classification="likely_pathogenic",
    )
    # GIVEN an evaluation in the case itself, which has its own badge
    adapter.submit_evaluation(
        variant_obj=variant_obj,
        user_obj=user_obj,
        institute_obj=institute_obj,
        case_obj=case_obj,
        link="case_link",
        classification="benign",
    )

    # WHEN preparing the SV list
    variants_query_res = adapter.variants(case_obj["_id"], query={}, category="sv")
    res = sv_mei_variants(adapter, institute_obj, case_obj, variants_query_res)

    # THEN both evaluations from the other case are set for the list badges
    res_variant = next(var for var in res["variants"] if var["_id"] == variant_obj["_id"])
    assert sorted(
        evaluation["classification"]["short"] for evaluation in res_variant["evaluations"]
    ) == ["LP", "P"]


def test_match_gene_txs_variant_txs():
    """Test function matching gene and variant transcripts to export variants to file"""

    variant_gene = {
        "hgnc_id": 17284,
        "transcripts": [
            {
                "transcript_id": "ENST00000357628",  # canonical
                "coding_sequence_name": "c.903G>T",
                "protein_sequence_name": "p.Gln301His",
                "is_canonical": True,
            },
            {
                "transcript_id": "ENST00000393329",  # primary
                "coding_sequence_name": "c.510G>T",
                "protein_sequence_name": "p.Gln170His",
            },
        ],
    }
    hgnc_gene = {
        "hgnc_id": 17284,
        "primary_transcripts": ["NM_001042594"],
        "transcripts": [
            {
                "ensembl_transcript_id": "ENST00000357628",  # canonical
                "refseq_identifiers": ["NM_015450"],
                "refseq_id": "NM_015450",
            },
            {
                "ensembl_transcript_id": "ENST00000393329",  # primary
                "is_primary": True,
                "refseq_identifiers": ["NM_001042594"],
                "refseq_id": "NM_001042594",
            },
        ],
    }

    canonical_txs, primary_txs = match_gene_txs_variant_txs(variant_gene, hgnc_gene)
    assert canonical_txs == ["NM_015450/c.903G>T/p.Gln301His"]
    assert primary_txs == ["NM_001042594/c.510G>T/p.Gln170His"]


def test_variant_csv_export(real_variant_database, case_obj):
    """Tests the download variants functionality for a few variants"""
    adapter = real_variant_database
    case_id = case_obj["_id"]

    # Given a database with variants from a case
    snv_variants = adapter.variant_collection.find({"case_id": case_id, "category": "snv"})

    # Given 5 variants to be exported
    variants_to_export = []
    for variant in snv_variants.limit(5):
        assert type(variant) is dict
        variants_to_export.append(variant)
    n_vars = len(variants_to_export)
    assert n_vars == 5

    # Collect export header from variants controller
    export_header = variants_export_header(case_obj=case_obj, category="snv")

    # Assert that exported document has n fields:
    # n = (EXPORT_HEADER items in variants_export.py) + (4 * number of individuals analysed for the case)
    assert len(export_header) == len(EXPORT_HEADER) + 4 * len(case_obj["individuals"])

    # Given the lines of the document to be exported
    export_lines = variant_export_lines(adapter, case_obj, variants_to_export, "snv")

    # Assert that all five variants are going to be exported to CSV
    assert len(export_lines) == 5

    # Assert that all of 5 variants contain the fields specified by the document header
    for export_line in export_lines:
        export_cols = export_line.split(",")
        assert len(export_cols) == len(export_header)


def test_variant_csv_export_cancer(real_variant_database, case_obj):
    """Tests the download variants functionality for a few cancer variants"""
    adapter = real_variant_database

    # GIVEN a database with snv variants
    variants = adapter.variant_collection.find({"category": "snv", "case_id": case_obj["_id"]})

    # Given 5 variants to be exported
    variants_to_export = list(variants.limit(5))

    # Collect export header from variants controller
    export_header = variants_export_header(case_obj=case_obj, category="cancer")

    # Assert that exported document has n fields:
    # n = CANCER_EXPORT_HEADER items
    for item in export_header:
        assert item in CANCER_EXPORT_HEADER

    # Given the lines of the document to be exported
    export_lines = variant_export_lines(adapter, case_obj, variants_to_export, "cancer")

    # Assert that all five variants are going to be exported to CSV
    assert len(export_lines) == 5

    # Assert that all of 5 variants contain the fields specified by the document header
    for export_line in export_lines:
        export_cols = export_line.split(",")
        assert len(export_cols) == len(export_header)


def test_update_form_hgnc_symbols_valid_gene_symbol(app, case_obj):
    """Test controller that populates HGNC symbols form filter in variants page. Provide valid gene symbol"""

    # GIVEN a case analysed with a gene panel
    test_panel = store.panel_collection.find_one()
    case_obj["panels"] = [{"panel_id": test_panel["_id"]}]

    # GIVEN a variants filter form
    class TestForm(FlaskForm):
        hgnc_symbols = StringField()
        data = StringField()

    form = TestForm()

    # GIVEN a user trying to filter research variants using a valid gene symbol
    form.hgnc_symbols.data = ["POT1"]
    form.data = {"gene_panels": [], "variant_type": "research"}
    updated_form = update_form_hgnc_symbols(store, case_obj, form)

    # Form should be updated correctly
    assert form.hgnc_symbols.data == ["POT1"]


def test_update_form_hgnc_symbols_valid_gene_id(app, case_obj):
    """Test controller that populates HGNC symbols form filter in variants page. Provide HGNC ID"""

    # GIVEN a case analysed with a gene panel
    test_panel = store.panel_collection.find_one()
    case_obj["panels"] = [{"panel_id": test_panel["_id"]}]

    # GIVEN a variants filter form
    class TestForm(FlaskForm):
        hgnc_symbols = StringField()
        data = StringField()

    form = TestForm()

    # GIVEN a user trying to filter clinical variants using a valid gene ID
    form.hgnc_symbols.data = ["17284"]
    form.data = {"gene_panels": [], "variant_type": "clinical"}
    updated_form = update_form_hgnc_symbols(store, case_obj, form)

    # Form should be updated correctly
    assert form.hgnc_symbols.data == ["POT1"]


def test_str_variants_sort_has_variant_rank_tiebreaker(app, institute_obj, case_obj, mocker):
    """STR variants sharing all other sort keys must be ordered deterministically by rank,
    otherwise pagination may skip or repeat variants."""

    # GIVEN a query cursor and a mocked variants pre-processing function
    cursor = mocker.MagicMock()
    cursor.sort.return_value = cursor
    mocker.patch(
        "scout.server.blueprints.variants.controllers.variants", return_value={"variants": []}
    )

    # WHEN pre-processing STR variants
    with app.test_request_context():
        str_variants(store, institute_obj, case_obj, cursor, page=2, per_page=50)

    # THEN the sort ends with variant_rank, which breaks ties between otherwise equal variants
    sort_spec = cursor.sort.call_args[0][0]
    assert sort_spec[-1][0] == "variant_rank"


def _load_saved_filter(institute_obj, case_obj, user_obj, filter_obj) -> tuple:
    """Stash a filter, load it on the SNV variants page and return the form and flashed messages."""
    filter_id = store.stash_filter(filter_obj, institute_obj, case_obj, user_obj, "snv")
    form = persistent_filter_actions(
        store,
        institute_obj,
        case_obj,
        user_obj,
        "snv",
        MultiDict({"load_filter": "Load filter", "filters": str(filter_id)}),
        FiltersForm,
    )
    return form, get_flashed_messages(with_categories=True)


def test_load_filter_with_unused_terms(app, institute_obj, case_obj, user_obj, filter_obj):
    """Test that loading a saved filter with terms the filter form no longer has warns the user."""

    # GIVEN a saved filter with a SPIDEX term, which was replaced by SpliceAI
    filter_obj["spidex_human"] = "high"

    with app.test_request_context():
        # WHEN loading the filter
        form, flashed = _load_saved_filter(institute_obj, case_obj, user_obj, filter_obj)

    # THEN the remaining terms are loaded into the form
    assert form.region_annotations.data == ["exonic", "splicing"]

    # AND the user is warned that the SPIDEX term was not used
    assert len(flashed) == 1
    category, message = flashed[0]
    assert category == "warning"
    assert "clinical-exonic-splicing" in message
    assert "not used in the search: spidex_human." in message


def test_load_filter_without_unused_terms(app, institute_obj, case_obj, user_obj, filter_obj):
    """Test that loading a saved filter with only current terms gives no warning."""

    # GIVEN a saved filter with only current terms
    with app.test_request_context():
        # WHEN loading the filter
        form, flashed = _load_saved_filter(institute_obj, case_obj, user_obj, filter_obj)

    # THEN the filter is loaded without warnings
    assert form.region_annotations.data == ["exonic", "splicing"]
    assert flashed == []


def test_page_hgnc_genes(adapter):
    """Test fetching the current hgnc genes for a page of variants"""

    # GIVEN hgnc genes
    for hgnc_id, symbol in [(1, "AAA"), (2, "BBB"), (3, "CCC")]:
        adapter.load_hgnc_gene(
            {"hgnc_id": hgnc_id, "hgnc_symbol": symbol, "build": "37", "description": "A gene"}
        )

    # AND variants with genes, and a variant without genes
    variant_objs = [
        {"genes": [{"hgnc_id": 1}, {"hgnc_id": None}], "hgnc_ids": [1]},
        {"genes": [{"hgnc_id": 2}, {"hgnc_id": 4}]},
        {"hgnc_ids": [3]},
    ]

    # WHEN fetching the hgnc genes for the page
    hgnc_genes = page_hgnc_genes(adapter, variant_objs, "37")

    # THEN the genes of the variants found among the hgnc genes are returned
    assert set(hgnc_genes) == {1, 2}

    # AND they have the gene fields shown on the variants lists
    assert hgnc_genes[1]["hgnc_symbol"] == "AAA"
    assert "description" not in hgnc_genes[1]


def test_add_current_gene_info():
    """Test that variant genes show the current hgnc gene info"""

    # GIVEN current hgnc genes, one without phenotypes or incomplete penetrance
    hgnc_genes = {
        1: {
            "hgnc_id": 1,
            "hgnc_symbol": "AAA",
            "phenotypes": [{"mim_number": 100}],
            "incomplete_penetrance": True,
        },
        2: {"hgnc_id": 2, "hgnc_symbol": "BBB"},
    }

    # AND a variant with genes as stored at load, with an outdated symbol and phenotypes,
    # a gene missing from the hgnc genes and one without hgnc id
    variant_obj = {
        "genes": [
            {"hgnc_id": 1},
            {
                "hgnc_id": 2,
                "hgnc_symbol": "OLD_BBB",
                "phenotypes": [{"mim_number": 200}],
                "incomplete_penetrance": True,
            },
            {"hgnc_id": 3, "hgnc_symbol": "CCC"},
            {"hgnc_id": 4},
            {"hgnc_id": None},
        ]
    }

    # WHEN adding the current gene info
    add_current_gene_info(variant_obj, hgnc_genes, "37")

    # THEN the genes show the current hgnc gene info, with empty defaults when it lacks some
    gene_1, gene_2, gene_3, gene_4, gene_5 = variant_obj["genes"]
    assert gene_1["hgnc_symbol"] == "AAA"
    assert gene_1["phenotypes"] == [{"mim_number": 100}]
    assert gene_1["incomplete_penetrance"] is True
    assert gene_2["hgnc_symbol"] == "BBB"
    assert gene_2["phenotypes"] == []
    assert gene_2["incomplete_penetrance"] is False

    # AND genes with a symbol get links
    assert gene_2["hgnc_link"]
    assert gene_3["hgnc_link"]

    # AND genes missing from the hgnc genes keep their stored info
    assert gene_3["hgnc_symbol"] == "CCC"
    assert gene_4 == {"hgnc_id": 4}
    assert gene_5 == {"hgnc_id": None}


def test_variants_gene_info_not_saved(app, mocker, real_variant_database, institute_obj, case_obj):
    """Test that the variants list shows the current gene info without saving it on the variants"""

    mocker.patch(
        "scout.server.blueprints.variants.controllers.user_institutes",
        return_value=[{"_id": "cust000"}],
    )
    adapter = real_variant_database

    # GIVEN a case with variants with genes
    query = {"case_id": case_obj["_id"], "genes.0": {"$exists": True}}
    stored_genes = {var["_id"]: var["genes"] for var in adapter.variant_collection.find(query)}
    assert stored_genes

    # WHEN showing the variants list
    hgnc_query = mocker.spy(adapter, "hgnc_genes_by_id")
    variants_query_res = adapter.variants(case_obj["_id"], query={}, category="snv")
    res = variants(adapter, institute_obj, case_obj, variants_query_res)

    # THEN the gene info for the page is fetched in one query
    assert res["variants"]
    assert hgnc_query.call_count == 1

    # AND the stored genes are unchanged
    for variant_obj in adapter.variant_collection.find(query):
        assert variant_obj["genes"] == stored_genes[variant_obj["_id"]]


def test_str_variants_save_missing_genes(
    app, mocker, real_populated_database, institute_obj, case_obj
):
    """Test that STR variants loaded with hgnc_ids only, as before Scout 4.105, get their genes saved once"""

    mocker.patch(
        "scout.server.blueprints.variants.controllers.user_institutes",
        return_value=[{"_id": "cust000"}],
    )
    adapter = real_populated_database

    # GIVEN a case with STR variants loaded today, which get genes from their hgnc_ids
    adapter.load_variants(
        case_obj, variant_type="clinical", category="str", rank_threshold=None, build="37"
    )
    str_query = {"category": "str", "hgnc_ids.0": {"$exists": True}}
    loaded_genes = {var["_id"]: var["genes"] for var in adapter.variant_collection.find(str_query)}
    assert loaded_genes

    # GIVEN that the genes are missing, as for STR variants loaded before Scout 4.105
    adapter.variant_collection.update_many(str_query, {"$unset": {"genes": ""}})

    # WHEN showing the STR variants page
    save_genes = mocker.spy(adapter, "variants_update_field")
    with app.test_request_context():
        res = str_variants(
            adapter,
            institute_obj,
            case_obj,
            adapter.variants(case_obj["_id"], query={}, category="str"),
            per_page=len(loaded_genes) + 100,
        )

    # THEN the variants are shown with genes
    assert all(var["genes"] for var in res["variants"] if var["_id"] in loaded_genes)

    # AND the genes are saved in one write, the same as when loading the case today
    assert save_genes.call_count == 1
    for variant_obj in adapter.variant_collection.find(str_query):
        assert variant_obj["genes"] == loaded_genes[variant_obj["_id"]]

    # WHEN showing the page again
    with app.test_request_context():
        str_variants(
            adapter,
            institute_obj,
            case_obj,
            adapter.variants(case_obj["_id"], query={}, category="str"),
        )

    # THEN nothing is saved
    assert save_genes.call_count == 1
