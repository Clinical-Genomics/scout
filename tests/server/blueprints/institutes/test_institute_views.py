# -*- coding: utf-8 -*-
import csv
import datetime
import io
from functools import partial

import pytest
from flask import url_for
from werkzeug.datastructures import MultiDict

from scout.constants.managed_variant import MANAGED_VARIANTS_INFILE_HEADER
from scout.server.blueprints.institutes.controllers import (
    _institute_variants_query_values,
    institute_variants,
)
from scout.server.blueprints.institutes.forms import InstituteVariantsFilterForm
from scout.server.extensions import store

OVERVIEW_GENE_VARIANTS_ENDPOINT = "overview.gene_variants"
VARIANT_ID = "4c7d5c70d955875504db72ef8e1abe77"
OTHER_VARIANT_ID = "e24b65bf27feacec6a81c8e9e19bd5f1"


def test_gene_variants(app, user_obj, institute_obj):
    """Test submitting the variant search form without a gene symbol or simple ID.
    It should redirect back with a warning instead of searching."""

    # GIVEN an initialized app
    with app.test_client() as client:
        # WITH a logged user
        client.get(url_for("auto_login"))

        # WHEN form is submitted by POST request
        resp = client.post(
            url_for(
                OVERVIEW_GENE_VARIANTS_ENDPOINT,
                institute_id=institute_obj["internal_id"],
            ),
        )
        # THEN it should redirect back to the page the form was sent from
        assert resp.status_code == 302

        # THEN the user should be told that a gene symbol or simple ID is required
        with client.session_transaction() as session:
            flashed = [message for _, message in session["_flashes"]]
        assert "Either HGNC gene symbols or a simple variant ID is required" in flashed


def test_gene_variants_gene_filter(app, user_obj, institute_obj):
    """Test the page that returns all SNPs and INDELs given a gene provided by user"""

    # GIVEN a form filled in by the user
    form_data = {
        "hgnc_symbols": "POT1",
        "variant_type": [],  # This will set variant type to ["clinical"] in the endpoint function
        "category": "snv",
        "institute": ["cust000"],
        "rank_score": 5,
    }

    # GIVEN an initialized app
    with app.test_client() as client:
        # WITH a logged user
        client.get(url_for("auto_login"))

        # WHEN form is submitted by POST request
        resp = client.post(
            url_for(
                OVERVIEW_GENE_VARIANTS_ENDPOINT,
                institute_id=institute_obj["internal_id"],
            ),
            data=form_data,
        )
        # THEN it should return a valid page
        assert resp.status_code == 200

        # containing the expected results
        assert "POT1" in str(resp.data)


def test_gene_variants_requires_gene_symbol_or_simple_id(app, institute_obj):
    """Empty submission should warn and redirect instead of running an empty query."""

    with app.test_client() as client:
        resp = client.get(url_for("auto_login"))
        assert resp.status_code == 200

        variants_url = url_for(
            OVERVIEW_GENE_VARIANTS_ENDPOINT,
            institute_id=institute_obj["internal_id"],
            _external=True,
        )
        resp = client.post(variants_url, data={}, headers={"Referer": variants_url})

        assert resp.status_code == 302
        assert (
            url_for(
                OVERVIEW_GENE_VARIANTS_ENDPOINT,
                institute_id=institute_obj["internal_id"],
                _external=False,
            )
            in resp.location
        )

        with client.session_transaction() as session:
            assert (
                "warning",
                "Either HGNC gene symbols or a simple variant ID is required",
            ) in session.get("_flashes", [])


def test_gene_variants_with_simple_id(app, institute_obj):
    """Test gene variants search using a valid simple_id query."""

    variant_obj = store.variant(document_id=VARIANT_ID)
    assert variant_obj
    simple_id = (
        f"{variant_obj['chromosome']}-{variant_obj['position']}-"
        f"{variant_obj['reference']}-{variant_obj['alternative']}"
    )

    with app.test_client() as client:
        resp = client.get(url_for("auto_login"))
        assert resp.status_code == 200

        resp = client.post(
            url_for(OVERVIEW_GENE_VARIANTS_ENDPOINT, institute_id=institute_obj["internal_id"]),
            data={
                "simple_id": simple_id,
                "variant_type": ["clinical"],
                "category": "snv",
                "institute": ["cust000"],
            },
        )

        assert resp.status_code == 200
        assert variant_obj["_id"] in str(resp.data)


def test_gene_variants_export(app, user_obj, institute_obj):
    """Test that the SNPs and INDELs page exports data given a gene provided by user"""

    # GIVEN a form filled in by the user
    form_data = {
        "hgnc_symbols": "POT1",
        "variant_type": [],  # This will set variant type to ["clinical"] in the endpoint function
        "category": "snv",
        "rank_score": 5,
        "institute": ["cust000"],
        "filter_export_variants": "yes",
    }

    # GIVEN an initialized app
    with app.test_client() as client:
        # WITH a logged user
        client.get(url_for("auto_login"))

        # WHEN form is submitted by POST request
        resp = client.post(
            url_for(
                OVERVIEW_GENE_VARIANTS_ENDPOINT,
                institute_id=institute_obj["internal_id"],
            ),
            data=form_data,
        )
        # THEN response should be successful
        assert resp.status_code == 200

        # containing a text file
        assert resp.mimetype == "text/csv"


def test_events_timeline(app, user_obj, institute_obj, case_obj):
    """Test the wiew that returns the last 100 groups of events for a user"""

    # GIVEN an initialized app
    with app.test_client() as client:
        # GIVEN that the user could be logged in
        client.get(url_for("auto_login"))

        # GIVEN one user event present in the database
        store.assign(institute=institute_obj, case=case_obj, user=user_obj, link="test_link")
        assert store.event_collection.find_one({"verb": "assign"})

        resp = client.get(
            url_for(
                "overview.timeline",
            )
        )
        # THEN the page should not return error
        assert resp.status_code == 200

        # AND the event should be displayed on the timeline page
        assert "assigned" in str(resp.data)


def test_institute_settings(app, user_obj, institute_obj):
    """Test function that creates institute update form and updates an institute"""

    # GIVEN a gene panel
    test_panel = store.panel_collection.find_one()
    assert test_panel

    # AND 2 mock HPO terms in database
    mock_disease_terms = [
        {"_id": "HP:0001298", "description": "Encephalopathy", "hpo_id": "HP:0001298"},
        {"_id": "HP:0001250", "description": "Seizures", "hpo_id": "HP:0001250"},
    ]
    for term in mock_disease_terms:
        store.load_hpo_term(term)
        assert store.hpo_term(term["_id"])

    # GIVEN an initialized app
    # GIVEN a valid user and institute
    with app.test_client() as client:
        client.get(url_for("auto_login"))

        # WHEN accessing the cases page (GET method)
        resp = client.get(
            url_for("overview.institute_settings", institute_id=institute_obj["internal_id"])
        )

        # THEN it should return a page
        assert resp.status_code == 200

        # WHEN updating an institute using the following form
        form_data = {
            "display_name": "updated name",
            "sanger_emails": ["john@doe.com"],
            "coverage_cutoff": "15",
            "frequency_cutoff": "0.001",
            "cohorts": ["test cohort 1", "test cohort 2"],
            "institutes": ["cust111", "cust222"],
            "pheno_groups": [
                "HP:0001298 , Encephalopathy ( ENC )",
                "HP:0001250 , Seizures ( EP )",
            ],
            "gene_panels": [test_panel["panel_name"]],
            "alamut_key": "test_alamut_key",
            "variant_library": "on",
            "clinvar_key": "test_clinvar_key",
            "clinvar_emails": ["john@doe.com"],
            "soft_filters": ["in_normal"],
        }

        # via POST request
        resp = client.post(
            url_for("overview.institute_settings", institute_id=institute_obj["internal_id"]),
            data=form_data,
        )
        assert resp.status_code == 200

        # THEN the institute object should be updated with the provided form data
        updated_institute = store.institute_collection.find_one()
        assert updated_institute["display_name"] == form_data["display_name"]
        assert updated_institute["sanger_recipients"] == form_data["sanger_emails"]
        assert updated_institute["coverage_cutoff"] == int(form_data["coverage_cutoff"])
        assert updated_institute["frequency_cutoff"] == float(form_data["frequency_cutoff"])
        assert updated_institute["cohorts"] == form_data["cohorts"]
        assert updated_institute["collaborators"] == form_data["institutes"]
        assert len(updated_institute["phenotype_groups"]) == 2  # one for each HPO term
        assert updated_institute["gene_panels"] == {
            test_panel["panel_name"]: test_panel["display_name"]
        }
        assert updated_institute["alamut_key"] == form_data["alamut_key"]
        assert updated_institute["variant_library"] is True
        assert updated_institute["clinvar_key"] == form_data["clinvar_key"]
        assert updated_institute["clinvar_submitters"] == form_data["clinvar_emails"]
        assert updated_institute["soft_filters"] == ["in_normal"]


def test_institute_settings_non_admin_preserves_loqusdb_id(app, user_obj, institute_obj):
    """Ensure non-admin updates do not clear admin-only loqusdb settings."""

    # GIVEN an existing loqusdb setting
    loqusdb_ids = ["loqusdb_rd"]
    store.institute_collection.find_one_and_update(
        {"_id": institute_obj["internal_id"]},
        {"$set": {"loqusdb_id": loqusdb_ids, "variant_library": True}},
    )

    # AND a user without admin role
    user_obj["roles"] = ["mme_submitter"]

    # WHEN changing a non admin setting
    with app.test_client() as client:
        client.get(url_for("auto_login"))

        form_data = {
            "display_name": "non-admin update",
            "sanger_emails": ["bruce@banner.com"],
        }
        resp = client.post(
            url_for("overview.institute_settings", institute_id=institute_obj["internal_id"]),
            data=form_data,
        )
        assert resp.status_code == 200

    # THEN admin level settings shall not be unset
    updated_institute = store.institute_collection.find_one({"_id": institute_obj["internal_id"]})
    assert updated_institute["loqusdb_id"] == loqusdb_ids
    assert updated_institute["variant_library"] is True


def test_cases_export_samples(app, institute_obj):
    """Test the cases endpoint, providing a request to download cases samples to file."""

    # GIVEN a valid logged user
    with app.test_client() as client:
        # GIVEN that the user could be logged in
        resp = client.get(url_for("auto_login"))
        assert resp.status_code == 200

        # GIVEN a query to download institute's cases and samples to file
        request_data = {
            "export": "Filter and export",
        }
        resp = client.get(
            url_for(
                "overview.cases",
                institute_id=institute_obj["internal_id"],
                params=request_data,
            )
        )
        # THEN the response should be successful and contain text
        assert resp.status_code == 200
        assert resp.mimetype == "text/html"


def test_cases(app, institute_obj):
    # GIVEN an initialized app
    # GIVEN a valid user and institute

    with app.test_client() as client:
        # GIVEN that the user could be logged in
        resp = client.get(url_for("auto_login"))
        assert resp.status_code == 200

        # WHEN accessing the cases page
        resp = client.get(url_for("overview.cases", institute_id=institute_obj["internal_id"]))

        # THEN it should return a page
        assert resp.status_code == 200

        # test query passing parameters in search form
        request_data = {
            "limit": "100",
            "skip_assigned": "on",
            "is_research": "on",
            "query": "case_id",
        }
        resp = client.get(
            url_for(
                "overview.cases",
                institute_id=institute_obj["internal_id"],
                params=request_data,
            )
        )
        # response should return a page
        assert resp.status_code == 200

        sorting_options = ["analysis_date", "track", "status"]
        for option in sorting_options:
            # test query passing the sorting option to the cases view
            request_data = {"sort": option}
            resp = client.get(
                url_for(
                    "overview.cases",
                    institute_id=institute_obj["internal_id"],
                    params=request_data,
                )
            )
            # response should return a page
            assert resp.status_code == 200


def test_cases_query_case_name(app, case_obj, institute_obj):
    """Test cases filtering by case display name"""

    slice_query = f"case:{case_obj['display_name']}"

    with app.test_client() as client:
        # GIVEN that the user could be logged in
        resp = client.get(url_for("auto_login"))
        assert resp.status_code == 200

        # WHEN accessing the cases page with a query
        resp = client.get(
            url_for(
                "overview.cases",
                query=slice_query,
                institute_id=institute_obj["internal_id"],
            )
        )

        # THEN it should return a page with the case
        assert resp.status_code == 200
        assert case_obj["display_name"] in str(resp.data)


def test_cases_panel_query(app, case_obj, parsed_panel, institute_obj):
    """Test cases filtering by gene panel"""

    slice_query = f"panel:{parsed_panel['panel_id']}"

    with app.test_client() as client:
        # GIVEN that the user could be logged in
        resp = client.get(url_for("auto_login"))
        assert resp.status_code == 200

        # WHEN accessing the cases page with a query
        resp = client.get(
            url_for(
                "overview.cases",
                query=slice_query,
                institute_id=institute_obj["internal_id"],
            )
        )

        # THEN it should return a page with the case
        assert resp.status_code == 200
        assert case_obj["display_name"] in str(resp.data)


def test_cases_by_pinned_gene_query(app, case_obj, institute_obj):
    """Test cases filtering by providing the gene of one of its pinned variants"""

    # GIVEN a test variant hitting POT1 gene (hgnc_id:17284)
    suspects = []
    test_variant = store.variant_collection.find_one({"genes.hgnc_id": {"$in": [17284]}})
    assert test_variant

    with app.test_client() as client:
        resp = client.get(url_for("auto_login"))
        assert resp.status_code == 200

        # GIVEN a case with this variant pinned
        form = {
            "action": "ADD",
        }
        client.post(
            url_for(
                "cases.pin_variant",
                institute_id=institute_obj["internal_id"],
                case_name=case_obj["display_name"],
                variant_id=test_variant["_id"],
            ),
            data=form,
        )
        updated_case = store.case_collection.find_one({"suspects": {"$in": [test_variant["_id"]]}})
        assert updated_case

        # WHEN the case search is performed using the POT1 gene
        slice_query = f"pinned:POT1"

        resp = client.get(
            url_for(
                "overview.cases",
                query=slice_query,
                institute_id=institute_obj["internal_id"],
            )
        )

        # THEN it should return a page with the case
        assert resp.status_code == 200
        assert case_obj["display_name"] in str(resp.data)


def test_cases_exact_phenotype_query(app, case_obj, institute_obj, test_hpo_terms):
    """Test cases filtering by providing one HPO term"""

    # GIVEN a case with some HPO terms
    store.case_collection.find_one_and_update(
        {"_id": case_obj["_id"]},
        {"$set": {"phenotype_terms": test_hpo_terms}},
    )
    one_hpo_term = test_hpo_terms[0]["phenotype_id"]
    slice_query = f"exact_pheno:{one_hpo_term}"

    with app.test_client() as client:
        resp = client.get(url_for("auto_login"))
        assert resp.status_code == 200

        # WHEN accessing the cases page with the query
        resp = client.get(
            url_for(
                "overview.cases",
                query=slice_query,
                institute_id=institute_obj["internal_id"],
            )
        )

        # THEN it should return a page with the case
        assert resp.status_code == 200
        assert case_obj["display_name"] in str(resp.data)


def test_cases_similar_phenotype_query(app, case_obj, institute_obj, test_hpo_terms):
    """Test cases filtering by providing HPO terms that are related to case phenotype"""

    # GIVEN a case with some HPO terms
    store.case_collection.find_one_and_update(
        {"_id": case_obj["_id"]},
        {"$set": {"phenotype_terms": test_hpo_terms}},
    )

    # WHEN similar but distinct HPO terms are used in the query
    similar_hpo_terms = ["HP:0012047", "HP:0000618"]
    for term in test_hpo_terms:
        assert term["phenotype_id"] not in similar_hpo_terms

    similar_hpo_terms = ",".join(similar_hpo_terms)
    slice_query = f"similar_pheno:{similar_hpo_terms}"

    with app.test_client() as client:
        resp = client.get(url_for("auto_login"))
        assert resp.status_code == 200

        # WHEN accessing the cases page with the query
        resp = client.get(
            url_for(
                "overview.cases",
                query=slice_query,
                institute_id=institute_obj["internal_id"],
            )
        )

        # THEN it should return a page with the case
        assert resp.status_code == 200
        assert case_obj["display_name"] in str(resp.data)


def test_verified(app, institute_obj, case_obj, user_obj, variant_obj):
    """Test the endpoint that returns the list of verified variants for an institute"""
    # GIVEN an initialized app
    with app.test_client() as client:
        # GIVEN that the user could be logged in
        client.get(url_for("auto_login"))

        # GIVEN a verified variant:
        store.validate(
            institute=institute_obj,
            case=case_obj,
            user=user_obj,
            link="link",
            variant=variant_obj,
            validate_type="False positive",
        )

        # WHEN accessing the verified variants page
        resp = client.get(url_for("overview.verified", institute_id=institute_obj["internal_id"]))
        assert resp.status_code == 200

        # The variant should be found:
        assert variant_obj["_id"] in str(resp.data)


def test_causatives(app, user_obj, institute_obj, case_obj):
    # GIVEN an initialized app
    # GIVEN a valid user and institute
    # There should be no causative variants for test case:
    assert "causatives" not in case_obj
    var1_id = VARIANT_ID  # in POT1 gene
    var2_id = "e24b65bf27feacec6a81c8e9e19bd5f1"  # in TBX1 gene
    var_ids = [var1_id, var2_id]

    # for each variant
    for var_id in var_ids:
        # update case by marking variant as causative:
        variant_obj = store.variant(document_id=var_id)
        store.mark_causative(
            institute=institute_obj,
            case=case_obj,
            user=user_obj,
            link="causative_var_link/{}".format(variant_obj["_id"]),
            variant=variant_obj,
        )
    updated_case = store.case_collection.find_one({"_id": case_obj["_id"]})
    # The above variants should be registered as causatives in case object
    assert updated_case["causatives"] == var_ids

    # Call scout causatives view and check if the above causatives are displayed
    with app.test_client() as client:
        # GIVEN that the user could be logged in
        resp = client.get(url_for("auto_login"))
        assert resp.status_code == 200

        # WHEN accessing the case page
        resp = client.get(url_for("overview.causatives", institute_id=institute_obj["internal_id"]))

        # THEN it should return a page
        assert resp.status_code == 200
        # with variant 1
        assert var1_id in str(resp.data)
        # and variant 2
        assert var2_id in str(resp.data)

        # Filter causatives by gene (POT1)
        resp = client.get(
            url_for(
                "overview.causatives",
                institute_id=institute_obj["internal_id"],
                hgnc_symbols="POT1",
            )
        )
        # THEN it should return a page
        assert resp.status_code == 200
        # with variant 1
        assert var1_id in str(resp.data)
        # but NOT variant 2
        assert var2_id not in str(resp.data)


def test_get_managed_infile(app, user_obj, institute_obj, case_obj):
    """Test the endpoint that download causative variants into a managed variants infile."""

    # GIVEN a causative variant
    variant_obj = store.variant(document_id=VARIANT_ID)
    store.mark_causative(
        institute=institute_obj,
        case=case_obj,
        user=user_obj,
        link="causative_var_link/{}".format(variant_obj["_id"]),
        variant=variant_obj,
    )
    with app.test_client() as client:
        resp = client.get(url_for("auto_login"))
        assert resp.status_code == 200

        # WHEN causative variants are downloaded to a file
        resp = client.get(
            url_for(
                "overview.get_managed_infile",
                institute_id=institute_obj["internal_id"],
                type="causatives",
            )
        )
        # THEN response should be successful
        assert resp.status_code == 200
        content = resp.data.decode("utf-8").splitlines()

        # THEN header should first line of downloaded file
        assert content[0] == MANAGED_VARIANTS_INFILE_HEADER

        # THEN variant line should contain the expected values
        chrom = variant_obj["chromosome"]
        start = variant_obj["position"]
        end = variant_obj["end"]
        ref = variant_obj["reference"]
        alt = variant_obj["alternative"]
        category = variant_obj["category"]
        sub_category = variant_obj["sub_category"]
        build = case_obj["genome_build"]
        inst = institute_obj["_id"]
        variant_href = url_for(
            "variant.variant",
            institute_id=institute_obj["_id"],
            case_name=case_obj["display_name"],
            variant_id=variant_obj["_id"],
            _external=True,
        )
        pretty_variant_name = app.jinja_env.filters["pretty_variant"](variant_obj)
        link = f'<a target="blank" rel="noopener noreferrer" href="{variant_href}">{pretty_variant_name}</a>'

        assert (
            content[1]
            == f"{chrom};{start};{end};{ref};{alt};{category};{sub_category};{build};{link} (causatives,{inst},build{build});;{inst}"
        )


def _mark_causatives(institute_obj: dict, case_obj: dict, user_obj: dict, variant_ids: list):
    """Mark variants as causative in a case, in the given order."""
    for variant_id in variant_ids:
        variant_obj = store.variant(document_id=variant_id)
        store.mark_causative(
            institute=institute_obj,
            case=store.case(case_id=case_obj["_id"]),
            user=user_obj,
            link=f"causative_var_link/{variant_id}",
            variant=variant_obj,
        )


def test_institute_variants_pagination(app, user_obj, institute_obj, case_obj):
    """Test paginating causatives, latest marked first, with who marked them."""

    # GIVEN two variants marked causative, one after the other
    _mark_causatives(institute_obj, case_obj, user_obj, [VARIANT_ID, OTHER_VARIANT_ID])

    with app.test_request_context():
        # GIVEN a filter form with default values
        form = InstituteVariantsFilterForm(formdata=None)
        assert form.validate()

        # WHEN asking for the second page, with one variant per page
        data = institute_variants(
            store, "causatives", form, [institute_obj["_id"]], page=2, per_page=1
        )

    # THEN both variants are counted
    assert data["result_size"] == 2
    assert data["page"] == 2

    # THEN the second page holds the variant marked first
    assert [var["_id"] for var in data["variants"]] == [VARIANT_ID]

    # THEN the variant is shown with the user who marked it and its case
    variant = data["variants"][0]
    assert variant["listing_event"]["user_name"] == user_obj["name"]
    assert variant["case_obj"]["display_name"] == case_obj["display_name"]


def test_causatives_filters(app, user_obj, institute_obj, case_obj):
    """Test filtering causatives on the ClinVar status and the date they were marked."""

    # GIVEN a causative variant not included in any ClinVar submission
    _mark_causatives(institute_obj, case_obj, user_obj, [VARIANT_ID])

    with app.test_client() as client:
        client.get(url_for("auto_login"))
        causatives_url = partial(
            url_for, "overview.causatives", institute_id=institute_obj["internal_id"]
        )

        # WHEN asking for variants not in a ClinVar submission
        resp = client.get(causatives_url(clinvar="not_submitted"))
        # THEN the variant is shown, with its marking user
        assert resp.status_code == 200
        assert VARIANT_ID in resp.get_data(as_text=True)
        assert user_obj["name"] in resp.get_data(as_text=True)

        # WHEN asking for variants in a ClinVar submission
        resp = client.get(causatives_url(clinvar="submitted"))
        # THEN the variant is not shown
        assert resp.status_code == 200
        assert VARIANT_ID not in resp.get_data(as_text=True)

        # WHEN asking for variants in cases of an analysis type the case has
        case_analysis_type = case_obj["individuals"][0]["analysis_type"]
        resp = client.get(causatives_url(analysis_type=case_analysis_type))
        # THEN the variant is shown
        assert VARIANT_ID in resp.get_data(as_text=True)

        # WHEN asking for variants in cases of another analysis type
        other_type = "wgs-lr" if case_analysis_type != "wgs-lr" else "wes"
        resp = client.get(causatives_url(analysis_type=other_type))
        # THEN the variant is not shown
        assert VARIANT_ID not in resp.get_data(as_text=True)

        # WHEN asking for variants marked from tomorrow on
        tomorrow = datetime.date.today() + datetime.timedelta(days=1)
        resp = client.get(causatives_url(date_from=tomorrow.isoformat()))
        # THEN the variant is not shown
        assert VARIANT_ID not in resp.get_data(as_text=True)

        # WHEN giving the same date in the compact YYMMDD format
        resp = client.get(causatives_url(date_from=tomorrow.strftime("%y%m%d")))
        # THEN it is understood the same way
        assert resp.status_code == 200
        assert VARIANT_ID not in resp.get_data(as_text=True)
        assert "Not a valid date" not in resp.get_data(as_text=True)
        # THEN the date is shown in ISO 8601 format in the filter form
        assert f'value="{tomorrow.isoformat()}"' in resp.get_data(as_text=True)
        # THEN as a text input, not a browser date input showing the locale's format
        assert 'type="date"' not in resp.get_data(as_text=True)


def test_causatives_csv_export(app, user_obj, institute_obj, case_obj):
    """Test exporting the filtered causatives as CSV."""

    # GIVEN a causative variant with a URL-encoded protein change, as stored from VEP
    _mark_causatives(institute_obj, case_obj, user_obj, [VARIANT_ID])
    store.variant_collection.update_one(
        {"_id": VARIANT_ID},
        {
            "$set": {
                "genes": [
                    {
                        "hgnc_id": 1234,
                        "hgnc_symbol": "POT1",
                        "transcripts": [
                            {
                                "transcript_id": "ENST00000000001",
                                "is_canonical": True,
                                "coding_sequence_name": "c.1033T>C",
                                "protein_sequence_name": "p.Ter345%3D",
                            }
                        ],
                    }
                ]
            }
        },
    )

    with app.test_client() as client:
        client.get(url_for("auto_login"))

        # WHEN exporting the causatives as CSV
        resp = client.get(
            url_for(
                "overview.causatives",
                institute_id=institute_obj["internal_id"],
                export="csv",
            )
        )

    # THEN a CSV file is returned
    assert resp.status_code == 200
    assert resp.mimetype == "text/csv"
    rows = list(csv.reader(io.StringIO(resp.get_data(as_text=True))))

    # THEN it has a header and the causative, with who marked it
    assert rows[0][0] == "Institute"
    assert len(rows) == 2
    row = dict(zip(rows[0], rows[1]))
    assert row["Case"] == case_obj["display_name"]
    assert row["User"] == user_obj["name"]
    assert row["Link"].endswith(VARIANT_ID)
    # THEN the HGVS changes are decoded
    assert row["HGVS[c]"] == "c.1033T>C"
    assert row["HGVS[p]"] == "p.Ter345="


@pytest.mark.parametrize("date_input", ["2026-01-02", "260102", "20260102"])
def test_institute_variants_filter_form_dates(app, date_input):
    """Test that ISO and compact YYMMDD and YYYYMMDD dates are read as the same date."""
    with app.test_request_context():
        # WHEN the filter form is given a date
        form = InstituteVariantsFilterForm(formdata=MultiDict({"date_from": date_input}))
        # THEN it is read as that date
        assert form.date_from.data == datetime.date(2026, 1, 2)


def test_institute_variants_query_values(app):
    """Test that only the filters of the variant query are passed to it."""
    with app.test_request_context():
        # GIVEN a filter form with dates, a case name, a category and a sort order
        form = InstituteVariantsFilterForm(
            formdata=MultiDict(
                {
                    "date_from": "2026-01-02",
                    "date_to": "2026-02-03",
                    "case_name": "internal_id",
                    "category": "snv",
                    "sort": "rank_score",
                }
            )
        )
        query = _institute_variants_query_values(form)
        # THEN the category is a variant query value
        assert query["category"] == ["snv"]
        # THEN the dates, case name and sort order are not
        for key in ["date_from", "date_to", "case_name", "sort"]:
            assert key not in query


def test_verified_validation_filter(app, institute_obj, case_obj, user_obj):
    """Test filtering verified variants on their verification status."""

    # GIVEN a false positive variant
    variant_obj = store.variant(document_id=VARIANT_ID)
    store.validate(
        institute=institute_obj,
        case=case_obj,
        user=user_obj,
        link="link",
        variant=variant_obj,
        validate_type="False positive",
    )

    with app.test_client() as client:
        client.get(url_for("auto_login"))

        # WHEN asking for true positives only
        resp = client.get(
            url_for(
                "overview.verified",
                institute_id=institute_obj["internal_id"],
                validation="True positive",
            )
        )
        # THEN the false positive is not shown, but counted in the verification stats
        assert resp.status_code == 200
        assert VARIANT_ID not in resp.get_data(as_text=True)
        assert "FP:1" in resp.get_data(as_text=True)


def test_gene_variants_filter(app, institute_obj, case_obj):
    """Test the function that allows searching SNVs and INDELS using filters"""

    # GIVEN an initialized app
    # GIVEN a valid user and institute
    with app.test_client() as client:
        # GIVEN that the user could be logged in
        resp = client.get(url_for("auto_login"))
        assert resp.status_code == 200

        # When user submits a query for a variants in a specific gene and a rank score
        filter_query = {
            "hgnc_symbols": "POT1",
            "variant_type": ["clinical"],
            "rank_score": 11,
        }

        resp = client.post(
            url_for(OVERVIEW_GENE_VARIANTS_ENDPOINT, institute_id=institute_obj["internal_id"]),
            data=filter_query,
        )
        # THEN it should return a page
        assert resp.status_code == 200

        # containing  variants in that genes
        assert "POT1" in str(resp.data)


def test_institute_users(app, institute_obj, user_obj):
    """Test the link to all institute users"""
    # GIVEN an initialized app
    # GIVEN a valid user and institute
    with app.test_client() as client:
        # GIVEN that the user could be logged in
        resp = client.get(url_for("auto_login"))

        # WHEN accessing the cases page
        resp = client.get(
            url_for("overview.institute_users", institute_id=institute_obj["internal_id"])
        )

        # THEN it should return a page
        assert resp.status_code == 200

        # Containing the test user's name
        assert user_obj["name"] in str(resp.data)


def test_filters(app, institute_obj, user_obj, case_obj, filter_obj):
    """Test the link to all institute users"""
    # GIVEN an initialized app
    # GIVEN a valid user and institute
    with app.test_client() as client:
        # GIVEN that the user could be logged in
        resp = client.get(url_for("auto_login"))

        category = "snv"
        filter_id = store.stash_filter(filter_obj, institute_obj, case_obj, user_obj, category)
        store.lock_filter(filter_id, user_obj.get("email"))

        # WHEN accessing the cases page
        resp = client.get(url_for("overview.filters", institute_id=institute_obj["internal_id"]))

        # THEN it should return a page
        assert resp.status_code == 200

        # Containing the test user's name
        assert user_obj["name"] in str(resp.data)
