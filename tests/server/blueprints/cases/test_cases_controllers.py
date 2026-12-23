"""Tests for the cases controllers"""

import requests
import responses
from flask import Flask, url_for

from scout.server.blueprints.cases.controllers import (
    _get_events,
    _get_partial_causatives,
    add_bayesian_acmg_classification,
    case,
    coverage_report_contents,
    phenotypes_genes,
)
from scout.server.extensions import store


@responses.activate
def test_coverage_report_contents(app, institute_obj, case_obj):
    """Test the method that fetches the coverage report from the chanjo-report body endpoint"""

    base_url = "http://test.com/"

    # GIVEN a mocked response from the chanjo-report body endpoint, which has no <body> tags
    report_html = '<div class="chanjo-report-embed"><h2>Quality report</h2></div>'
    responses.add(
        responses.POST,
        f"{base_url}reports/report/body",
        body=report_html,
        status=200,
    )

    # THEN the returned result should be the HTML of the response, unchanged
    assert coverage_report_contents(base_url, institute_obj, case_obj) == report_html

    # AND the case samples and the institute coverage cutoff should be posted to the endpoint
    posted = responses.calls[0].request.body
    for individual in case_obj["individuals"]:
        assert f"sample_id={individual['individual_id']}" in posted
    assert f"level={institute_obj.get('coverage_cutoff', 15)}" in posted


@responses.activate
def test_coverage_report_contents_timeout(app, institute_obj, case_obj):
    """Test that a placeholder is returned when chanjo-report does not answer in time"""

    base_url = "http://test.com/"

    # GIVEN a chanjo-report endpoint that times out
    responses.add(
        responses.POST,
        f"{base_url}reports/report/body",
        body=requests.Timeout(),
    )

    # THEN a placeholder is returned instead of the report
    assert (
        coverage_report_contents(base_url, institute_obj, case_obj)
        == "<span><b>Coverage report unavailable</b></span>"
    )


@responses.activate
def test_coverage_report_contents_not_ok_response(app, institute_obj, case_obj):
    """Test that a failed response from chanjo-report is not included in the case report"""

    base_url = "http://test.com/"

    # GIVEN a chanjo-report endpoint that answers with an error page, for example a login page
    responses.add(
        responses.POST,
        f"{base_url}reports/report/body",
        body="<html><body>Login with Google</body></html>",
        status=500,
    )

    # THEN a placeholder is returned instead of the error page
    assert (
        coverage_report_contents(base_url, institute_obj, case_obj)
        == "<span><b>Coverage report unavailable</b></span>"
    )


def test_phenotypes_genes_research(gene_database, case_obj, hpo_term, gene_list):
    """Test function that creates phenotype terms dictionaries with gene symbol info"""
    adapter = gene_database
    # Given a database with one phenotype term containing genes
    assert adapter.hpo_term_collection.insert_one(hpo_term)

    # And a case with that dynamic phenotype and gene list
    case_obj["dynamic_panel_phenotypes"] = ["HP:0001250"]
    case_obj["dynamic_gene_list"] = [{"hgnc_id": gene_id} for gene_id in gene_list]

    # WHEN the phenotypes_genes is invoked providing test case
    pheno_dict = phenotypes_genes(adapter, case_obj, is_clinical=False)

    # THEN it should return a dictionary
    # Containing the expected term
    assert pheno_dict["HP:0001250"]["description"] == hpo_term["description"]
    # And the expected genes
    assert pheno_dict["HP:0001250"]["genes"]
    # Coresponding of all HPO term genes
    assert len(pheno_dict["HP:0001250"]["genes"].split(", ")) == len(hpo_term["genes"])


def test_phenotypes_genes_clinical(gene_database, test_case, hpo_term, panel, gene_list):
    """Test function that creates phenotype terms dictionaries with gene symbol info"""
    adapter = gene_database
    # Given a database with one phenotype term containing genes
    assert adapter.hpo_term_collection.insert_one(hpo_term)

    # given a gene panel with one of the genes from the phenotypes
    insert_panel = adapter.panel_collection.insert_one(panel)
    assert insert_panel

    # And a case with that dynamic phenotype and gene list
    test_case["dynamic_panel_phenotypes"] = ["HP:0001250"]
    test_case["dynamic_gene_list"] = [{"hgnc_id": gene_id} for gene_id in gene_list]
    # and the same panel registered for the case
    test_case["panels"][0]["panel_id"] = insert_panel.inserted_id

    ## GIVEN a variant db with the same case
    adapter.case_collection.insert_one(test_case)

    # WHEN the phenotypes_genes is invoked providing test case
    pheno_dict = phenotypes_genes(adapter, test_case, is_clinical=True)

    # THEN it should return a dictionary
    # Containing the expected term
    assert pheno_dict["HP:0001250"]["description"] == hpo_term["description"]
    # And the expected genes
    assert pheno_dict["HP:0001250"]["genes"]
    # One and only one clinical gene is now returned
    assert len(pheno_dict["HP:0001250"]["genes"].split(", ")) == 1


def test_phenotype_genes_matching_phenotypes(gene_database, case_obj, hpo_term, gene_list):
    """Test the function that creates the phenotype-genes terms dictionaries with genes matching more than 1 phenotype"""

    adapter = gene_database
    assert adapter.hgnc_collection.find_one()
    # Given a database with 2 phenotype term containing matching genes

    hpo_term2 = {
        "_id": "HP:0001298",
        "hpo_id": "HP:0001298",
        "description": "Encephalopathy",
        "genes": gene_list[:3],  # this term has last 3 genes overlapping with term 1
    }
    assert adapter.hpo_term_collection.insert_many([hpo_term, hpo_term2])
    # And a case with that dynamic phenotype and gene list
    case_obj["dynamic_panel_phenotypes"] = ["HP:0001250", "HP:0001298"]
    case_obj["dynamic_gene_list"] = [{"hgnc_id": gene_id} for gene_id in gene_list[:3]]

    # WHEN the phenotypes_genes is invoked providing test case
    pheno_dict = phenotypes_genes(adapter, case_obj, is_clinical=False)

    # THEN it should return a dictionary containing the 3 genes without associated HPO terms
    assert len(pheno_dict["Analysed genes"]["genes"].split(", ")) == 3


def test_case_controller_rank_model_link(adapter, institute_obj, test_case):
    # GIVEN an adapter with a case
    test_case["rank_model_version"] = "1.3"
    adapter.case_collection.insert_one(test_case)
    adapter.institute_collection.insert_one(institute_obj)
    fetched_case = adapter.case_collection.find_one()
    app = Flask(__name__)
    app.config["RANK_MODEL_LINK_PREFIX"] = "http://"
    app.config["RANK_MODEL_LINK_POSTFIX"] = ".ini"
    # WHEN fetching a case with the controller
    with app.app_context():
        data = case(adapter, institute_obj, fetched_case)
    # THEN assert that the link has been added
    assert "rank_model_link" in fetched_case


def test_case_controller(adapter, institute_obj, test_case):
    # GIVEN an adapter with a case
    adapter.case_collection.insert_one(test_case)
    adapter.institute_collection.insert_one(institute_obj)
    fetched_case = adapter.case_collection.find_one()
    app = Flask(__name__)
    # WHEN fetching a case with the controller
    with app.app_context():
        data = case(adapter, institute_obj, fetched_case)
    # THEN assert that the case have no link
    assert "rank_model_link" not in fetched_case


def test_case_controller_no_panels(adapter, institute_obj, test_case):
    # GIVEN an adapter with a case without gene panels
    adapter.case_collection.insert_one(test_case)
    adapter.institute_collection.insert_one(institute_obj)
    fetched_case = adapter.case_collection.find_one()
    assert "panel_names" not in fetched_case
    app = Flask(__name__)
    # WHEN fetching a case with the controller
    with app.app_context():
        data = case(adapter, institute_obj, fetched_case)
    # THEN
    assert fetched_case["panel_names"] == []


def test_case_controller_with_panel(app, institute_obj, panel, test_case):
    # GIVEN an adapter with a case with a gene panel
    test_case["panels"] = [
        {
            "panel_name": panel["panel_name"],
            "version": panel["version"],
            "nr_genes": 2,
            "is_default": True,
        }
    ]
    store.case_collection.insert_one(test_case)

    # GIVEN an adapter with a gene panel
    assert store.panel_collection.find_one(
        {"panel_name": panel["panel_name"], "version": panel["version"]}
    )
    fetched_case = store.case_collection.find_one()
    app = Flask(__name__)
    # WHEN fetching a case with the controller
    with app.app_context():
        data = case(store, institute_obj, fetched_case)
    # THEN assert that the display information has been added to case
    assert len(fetched_case["panel_names"]) == 1


def test_case_controller_panel_wrong_version(adapter, app, institute_obj, panel, test_case):
    # GIVEN an adapter with a case with a gene panel with wrong version
    test_case["panels"] = [
        {
            "panel_name": panel["panel_name"],
            "version": panel["version"] + 1,
            "nr_genes": 2,
            "is_default": True,
        }
    ]
    adapter.case_collection.insert_one(test_case)
    adapter.institute_collection.insert_one(institute_obj)
    # GIVEN an adapter with a gene panel
    adapter.panel_collection.insert_one(panel)
    fetched_case = adapter.case_collection.find_one()

    # GIVEN an initialized app
    with app.test_client() as client:
        # GIVEN that the user could be logged in
        resp = client.get(url_for("auto_login"))

        # WHEN fetching a case with the controller
        data = case(adapter, institute_obj, fetched_case)
    # THEN assert that it succeded to fetch another panel version
    assert str(panel["version"]) in fetched_case["panel_names"][0]


def test_case_controller_non_existing_panel(adapter, app, institute_obj, test_case, panel):
    # GIVEN an adapter with a case with a gene panel but no panel objects
    test_case["panels"] = [
        {
            "panel_name": panel["panel_name"],
            "version": panel["version"] + 1,
            "nr_genes": 2,
            "is_default": True,
        }
    ]
    adapter.case_collection.insert_one(test_case)
    fetched_case = adapter.case_collection.find_one()

    # GIVEN an initialized app
    with app.test_client() as client:
        # GIVEN that the user could be logged in
        resp = client.get(url_for("auto_login"))

        # WHEN fetching a case with the controller
        data = case(adapter, institute_obj, fetched_case)
    # THEN assert that it succeeded to fetch another panel version
    assert len(fetched_case["panel_names"]) == 0


def test_case_controller_outdated_removed_panel(adapter, institute_obj, panel, test_case):
    """Test that the case panel list flags a hidden latest panel version, and lists the gene
    differences of a default panel that has a newer version."""

    # GIVEN a case with a default panel, version 1
    test_case["panels"] = [
        {"panel_name": panel["panel_name"], "version": panel["version"], "is_default": True}
    ]
    adapter.case_collection.insert_one(test_case)
    adapter.institute_collection.insert_one(institute_obj)
    adapter.panel_collection.insert_one(dict(panel))

    # GIVEN a hidden version 2 of the panel, with one gene swapped
    latest_panel = dict(panel, version=2.0, hidden=True)
    latest_panel["genes"] = panel["genes"][:-1] + [{"hgnc_id": 1100, "symbol": "BRCA1"}]
    adapter.panel_collection.insert_one(latest_panel)

    fetched_case = adapter.case_collection.find_one()

    # WHEN fetching the case with the controller
    with Flask(__name__).app_context():
        case(adapter, institute_obj, fetched_case)

    # THEN the panel is flagged as removed
    assert fetched_case["panels"][0]["removed"] is True
    # THEN the gene differences to the latest version are listed
    assert fetched_case["outdated_panels"][panel["panel_name"]] == {
        "missing_genes": {"BRCA1"},
        "extra_genes": {"LYST"},
    }
    # THEN the default genes come from the case panel version
    assert set(fetched_case["default_genes"]) == {gene["hgnc_id"] for gene in panel["genes"]}


def test_case_controller_suspects(adapter, institute_obj, test_case, str_variant_obj):
    """Test that pinned variants are prepared for the case page lists, and that a pinned
    variant that is no longer loaded is returned as its id."""

    # GIVEN a case with a pinned STR variant and a pinned variant that is not loaded
    str_variant_obj["case_id"] = test_case["_id"] = test_case["case_id"]
    adapter.variant_collection.insert_one(str_variant_obj)
    test_case["suspects"] = [str_variant_obj["_id"], "not_loaded_variant"]
    adapter.case_collection.insert_one(test_case)
    adapter.institute_collection.insert_one(institute_obj)
    fetched_case = adapter.case_collection.find_one()

    # WHEN fetching the case with the controller
    with Flask(__name__).app_context():
        data = case(adapter, institute_obj, fetched_case)

    # THEN the loaded variant has what the list shows, including the STR repeat count
    suspect, not_loaded = data["suspects"]
    assert suspect["_id"] == str_variant_obj["_id"]
    assert "str_mc" in suspect
    assert "clinical_assessments" in suspect
    # THEN the variant that is not loaded is returned as its id
    assert not_loaded == "not_loaded_variant"


def test_get_partial_causatives_not_loaded(adapter, test_case):
    """Test that a partial causative that is no longer loaded is returned as its id."""

    # GIVEN a case with a partial causative variant that is not loaded
    test_case["partial_causatives"] = {
        "not_loaded_variant": {"diagnosis_phenotypes": ["OMIM:1"], "phenotype_terms": []}
    }

    # WHEN collecting the partial causatives
    partial_causatives = _get_partial_causatives(adapter, test_case, default_panels=[])

    # THEN the variant id is returned in place of the variant
    assert partial_causatives == [
        {
            "variant": "not_loaded_variant",
            "disease_terms": ["OMIM:1"],
            "hpo_terms": [],
        }
    ]


def test_get_events_variant_description(adapter, institute_obj, case_obj, user_obj):
    """Test that variant events get a gene/HGVS description for the activity panel."""

    # GIVEN a database with a case and a SNV with a gene and HGVS c. annotation
    adapter.case_collection.insert_one(case_obj)
    variant = {
        "_id": "a_document_id",
        "variant_id": "a_variant_id",
        "case_id": case_obj["_id"],
        "category": "snv",
        "simple_id": "1_880086_T_C",
        "display_name": "1_880086_T_C_clinical",
        "genes": [{"hgnc_id": 1, "hgnc_symbol": "POT1", "hgvs_identifier": "c.274G>T"}],
    }
    adapter.variant_collection.insert_one(variant)

    # GIVEN an event for that variant, and one for a variant no longer in the case
    adapter.pin_variant(institute_obj, case_obj, user_obj, "a_link", variant)
    gone_variant = dict(variant, _id="gone_doc_id", variant_id="gone_variant_id")
    adapter.pin_variant(institute_obj, case_obj, user_obj, "a_link", gone_variant)

    # WHEN preparing the events for display
    events = _get_events(adapter, institute_obj, case_obj)

    # THEN the event for the existing variant has a gene and HGVS description
    descriptions = {event["variant_id"]: event.get("variant_description") for event in events}
    assert descriptions["a_variant_id"] == "POT1 c.274G>T"
    # THEN the event for the missing variant has none
    assert descriptions["gone_variant_id"] is None


def test_get_events_str_variant_description(adapter, institute_obj, case_obj, user_obj):
    """Test that STR variant events are described by their motif count, which is derived
    from the samples rather than stored on the variant, as in the pinned variants table."""

    # GIVEN a database with a case and an STR with a sequence ALT and a sample motif count
    adapter.case_collection.insert_one(case_obj)
    variant = {
        "_id": "a_str_document_id",
        "variant_id": "a_str_variant_id",
        "case_id": case_obj["_id"],
        "category": "str",
        "simple_id": "6_16327633_CTG_CTGCTGCTG",
        "display_name": "6_16327633_CTG_CTGCTGCTG_clinical",
        "alternative": "CTGCTGCTG",
        "str_repid": "ATXN1",
        "samples": [{"sample_id": "ADM1059A2", "genotype_call": "0/1", "alt_mc": 45}],
    }
    adapter.variant_collection.insert_one(variant)

    # GIVEN an event for that variant
    adapter.pin_variant(institute_obj, case_obj, user_obj, "a_link", variant)

    # WHEN preparing the events for display
    events = _get_events(adapter, institute_obj, case_obj)

    # THEN the event is described by repeat id and motif count, not the ALT sequence
    assert events[0]["variant_description"] == "ATXN1 STR45"


def test_get_events_representative_transcript_description(
    adapter, institute_obj, case_obj, user_obj
):
    """Test that variant event descriptions use the representative transcript brief HGVS."""

    # GIVEN a database with a case and a missense SNV, where the gene HGVS identifier is
    # on a different transcript than the MANE Select one
    adapter.case_collection.insert_one(case_obj)
    variant = {
        "_id": "a_document_id",
        "variant_id": "a_variant_id",
        "case_id": case_obj["_id"],
        "category": "snv",
        "simple_id": "1_880086_T_C",
        "display_name": "1_880086_T_C_clinical",
        "genes": [
            {
                "hgnc_id": 1,
                "hgnc_symbol": "POT1",
                "hgvs_identifier": "c.100G>T",
                "transcripts": [
                    {
                        "transcript_id": "ENST1",
                        "is_canonical": True,
                        "coding_sequence_name": "c.100G>T",
                        "functional_annotations": ["synonymous_variant"],
                    },
                    {
                        "transcript_id": "ENST2",
                        "is_canonical": False,
                        "mane_select_transcript": "NM_2.1",
                        "coding_sequence_name": "c.274G>T",
                        "protein_sequence_name": "p.Asp92Tyr",
                        "functional_annotations": ["missense_variant"],
                    },
                ],
            }
        ],
    }
    adapter.variant_collection.insert_one(variant)

    # GIVEN an event for that variant
    adapter.pin_variant(institute_obj, case_obj, user_obj, "a_link", variant)

    # WHEN preparing the events for display
    events = _get_events(adapter, institute_obj, case_obj)

    # THEN the MANE Select transcript protein change is shown
    assert events[0]["variant_description"] == "POT1 p.Asp92Tyr"


def test_add_bayesian_acmg_classification_cnv(app, institute_obj, case_obj, user_obj):
    """Test that the case report shows CNV points and criteria for a CNV evaluation."""
    # GIVEN a variant with a CNV gain evaluation
    variant_obj = {"_id": "a_cnv", "variant_id": "a_cnv_id", "display_name": "a_cnv"}
    store.variant_collection.insert_one(variant_obj)
    with app.test_request_context():
        store.submit_evaluation(
            variant_obj,
            user_obj,
            institute_obj,
            case_obj,
            "a link",
            criteria=[{"term": "2A", "points": 1.0, "comment": "TS gene"}],
            classification_type="cnv_gain",
        )

        # WHEN adding classification details for the case report
        add_bayesian_acmg_classification(variant_obj)

    # THEN CNV points and criteria are added, and no SNV temperature
    assert variant_obj["cnv_acmg"]["points"] == 1.0
    assert variant_obj["acmg_terms"] == [{"term": "2A", "points": 1.0, "comment": "TS gene"}]
    assert "bayesian_acmg" not in variant_obj
