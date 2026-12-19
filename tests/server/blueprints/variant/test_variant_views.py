# -*- coding: utf-8 -*-
import json
from urllib.parse import urlencode

import pytest
import requests
import responses
from flask import url_for

from scout.server.extensions import store, variant_library
from scout.utils.broad_liftover_client import LIFTOVER_URL


@responses.activate
def test_marrvel_link_38(app, case_obj):
    """Test the function that redirects to MARRVEL for a variant in build 37"""

    # GIVEN a variant in genome build 38:
    test_variant = {
        "_id": "a_variant",
        "case_id": case_obj["_id"],
        "chromosome": "X",
        "position": 1039265,
        "reference": "T",
        "alternative": "C",
    }
    store.variant_collection.insert_one(test_variant)

    # GIVEN a patched response from the liftover tool
    LIFTOVER_RESPONSE = {
        "hg": "hg38-to-hg19",
        "chrom": "chrX",
        "start": "1039265",
        "format": "interval",
        "end": "1039265",
        "pos": 1039266,
        "output_chrom": "chrX",
        "output_pos": 1000001,
        "output_start": 1000000,
        "output_end": 1000000,
        "output_strand": "+",
        "liftover_tool": "UCSC liftover tool",
    }
    url = f"{LIFTOVER_URL}/?hg=hg38-to-hg19&format=interval&chrom={test_variant['chromosome']}&start={test_variant['position']}"

    responses.add(
        responses.GET,
        url,
        json=LIFTOVER_RESPONSE,
        status=200,
    )

    # GIVEN an initialized app
    with app.test_client() as client:
        client.get(url_for("auto_login"))

        # WHEN user clicks on MARRVEL link for a variant in build 38
        resp = client.get(
            url_for(
                "variant.marrvel_link",
                build="38",
                variant_id=test_variant["_id"],
            )
        )
        # THEN page should redirect to MARRVEL
        assert resp.status_code == 302


def test_acmg(app):
    # GIVEN an initialized app
    with app.test_client() as client:
        # the acmg endpoint endpoint should return an acmg json file
        resp = client.get("/api/v1/acmg")
        assert resp.status_code == 200
        assert resp.data


def test_ccv(app):
    # GIVEN an initialized app
    with app.test_client() as client:
        # the ccv endpoint endpoint should return an ccv json file
        resp = client.get("/api/v1/ccv")
        assert resp.status_code == 200
        assert resp.data


def test_litvar_sensor_available(app, mocker):
    mock_response = mocker.Mock()
    mock_response.status_code = 200
    mock_response.json.return_value = {
        "rsid": "rs113488022",
        "link": "https://www.ncbi.nlm.nih.gov/research/litvar2/docsum?variant=litvar%40rs113488022%23%23&query=rs113488022",
        "pmids_count": 31859,
    }
    mocker.patch("scout.server.blueprints.variant.views.requests.get", return_value=mock_response)

    with app.test_client() as client:
        client.get(url_for("auto_login"))
        resp = client.get(url_for("variant.litvar_sensor", rsid="rs113488022"))

    assert resp.status_code == 200
    assert resp.json["rsid"] == "rs113488022"
    assert resp.json["pmids_count"] == 31859


def test_litvar_sensor_not_found(app, mocker):
    mock_response = mocker.Mock()
    mock_response.status_code = 404
    mocker.patch("scout.server.blueprints.variant.views.requests.get", return_value=mock_response)

    with app.test_client() as client:
        client.get(url_for("auto_login"))
        resp = client.get(url_for("variant.litvar_sensor", rsid="rs999999999"))

    assert resp.status_code == 200
    assert resp.json == {}


def test_litvar_sensor_invalid_rsid(app, mocker):
    get_mock = mocker.patch("scout.server.blueprints.variant.views.requests.get")

    with app.test_client() as client:
        client.get(url_for("auto_login"))
        resp = client.get(url_for("variant.litvar_sensor", rsid="not_an_rsid"))

    assert resp.status_code == 400
    assert resp.json == {}
    get_mock.assert_not_called()


def test_litvar_sensor_upstream_error(app, mocker):
    mocker.patch(
        "scout.server.blueprints.variant.views.requests.get",
        side_effect=requests.RequestException("network error"),
    )

    with app.test_client() as client:
        client.get(url_for("auto_login"))
        resp = client.get(url_for("variant.litvar_sensor", rsid="rs113488022"))

    assert resp.status_code == 503
    assert resp.json == {}


def test_litvar_autocomplete_available(app, mocker):
    mock_response = mocker.Mock()
    mock_response.status_code = 200
    mock_response.json.return_value = [
        {
            "rsid": "rs707577",
            "pmids_count": 34,
            "name": "rs707577",
        }
    ]
    mocker.patch("scout.server.blueprints.variant.views.requests.get", return_value=mock_response)

    with app.test_client() as client:
        client.get(url_for("auto_login"))
        resp = client.get(url_for("variant.litvar_autocomplete", query="PIGT"))

    assert resp.status_code == 200
    assert resp.json["query"] == "PIGT"
    assert resp.json["rsid"] == "rs707577"
    assert resp.json["link"].endswith("variant=litvar%40rs707577%23%23&query=PIGT")
    assert "available" not in resp.json


def test_litvar_autocomplete_no_match(app, mocker):
    mock_response = mocker.Mock()
    mock_response.status_code = 200
    mock_response.json.return_value = [{"name": "c.1342C>T"}]
    mocker.patch("scout.server.blueprints.variant.views.requests.get", return_value=mock_response)

    with app.test_client() as client:
        client.get(url_for("auto_login"))
        resp = client.get(url_for("variant.litvar_autocomplete", query="PIGT"))

    assert resp.status_code == 200
    assert resp.json == {"query": "PIGT"}


def test_litvar_autocomplete_missing_query(app, mocker):
    get_mock = mocker.patch("scout.server.blueprints.variant.views.requests.get")

    with app.test_client() as client:
        client.get(url_for("auto_login"))
        resp = client.get(url_for("variant.litvar_autocomplete"))

    assert resp.status_code == 400
    assert resp.json == {}
    get_mock.assert_not_called()


def test_litvar_autocomplete_upstream_error(app, mocker):
    mocker.patch(
        "scout.server.blueprints.variant.views.requests.get",
        side_effect=requests.RequestException("network error"),
    )

    with app.test_client() as client:
        client.get(url_for("auto_login"))
        resp = client.get(url_for("variant.litvar_autocomplete", query="PIGT"))

    assert resp.status_code == 503
    assert resp.json == {}


def test_variant(app, institute_obj, case_obj, variant_obj):
    # GIVEN an initialized app
    # GIVEN a valid user and institute

    with app.test_client() as client:
        # GIVEN that the user could be logged in
        resp = client.get(url_for("auto_login"))
        assert resp.status_code == 200

        # WHEN sending a request (GET) to the variant page
        resp = client.get(
            url_for(
                "variant.variant",
                institute_id=institute_obj["internal_id"],
                case_name=case_obj["display_name"],
                variant_id=variant_obj["_id"],
            )
        )
        # THEN it should return a page
        assert resp.status_code == 200


def test_variant_summary_hgvs(app, institute_obj, case_obj):
    """Test that the variant page summary shows transcript HGVS for the representative transcript."""

    # GIVEN a database with an SNV variant with an annotated transcript
    variant = store.variant_collection.find_one(
        {"case_id": case_obj["_id"], "category": "snv", "genes.transcripts.0": {"$exists": True}}
    )
    assert variant

    # GIVEN that the transcript is a MANE Select transcript with a coding HGVS
    store.variant_collection.update_one(
        {"_id": variant["_id"]},
        {
            "$set": {
                "genes.0.transcripts.0.mane_select_transcript": "NM_000059.4",
                "genes.0.transcripts.0.coding_sequence_name": "c.29_31del",
            }
        },
    )

    with app.test_client() as client:
        # GIVEN that the user could be logged in
        resp = client.get(url_for("auto_login"))
        assert resp.status_code == 200

        # WHEN sending a request (GET) to the variant page
        resp = client.get(
            url_for(
                "variant.variant",
                institute_id=institute_obj["internal_id"],
                case_name=case_obj["display_name"],
                variant_id=variant["_id"],
            )
        )
        # THEN it should return a page
        assert resp.status_code == 200
        # THEN the summary shows a copyable transcript HGVS on the MANE RefSeq transcript
        assert 'data-copy="NM_000059.4:c.29_31del"' in resp.data.decode()


def test_variant_clnsig_conflicts(app, institute_obj, case_obj):
    """Test that the variant page lists the classifications behind a ClinVar conflict."""

    # GIVEN an SNV with a conflicting ClinVar classification and its CLNSIGCONF breakdown
    variant = store.variant_collection.find_one({"case_id": case_obj["_id"], "category": "snv"})
    store.variant_collection.update_one(
        {"_id": variant["_id"]},
        {
            "$set": {
                "clnsig": [{"value": 8, "accession": 12345, "revstat": "criteria_provided"}],
                "clnsig_conflicts": [{"value": 5, "count": 1}, {"value": 0, "count": 3}],
            }
        },
    )

    with app.test_client() as client:
        # GIVEN that the user could be logged in
        resp = client.get(url_for("auto_login"))
        assert resp.status_code == 200

        # WHEN sending a request (GET) to the variant page
        resp = client.get(
            url_for(
                "variant.variant",
                institute_id=institute_obj["internal_id"],
                case_name=case_obj["display_name"],
                variant_id=variant["_id"],
            )
        )
        # THEN the ClinVar table lists the conflicting classifications with their counts
        assert resp.status_code == 200
        assert "Pathogenic (1), Uncertain significance (3)" in resp.data.decode()


def test_variant_library_buttons(app, institute_obj, case_obj, monkeypatch):
    """Test that the variant page has Variant Library buttons for a listed institute on GRCh38."""

    # GIVEN an SNV in a GRCh38 case, and an institute listed for Variant Library
    variant = store.variant_collection.find_one({"case_id": case_obj["_id"], "category": "snv"})
    store.case_collection.update_one({"_id": case_obj["_id"]}, {"$set": {"genome_build": "38"}})
    store.institute_collection.update_one(
        {"_id": institute_obj["_id"]}, {"$set": {"variant_library": True}}
    )
    monkeypatch.setattr(variant_library, "url", "https://vl.example.com")
    identifier = (
        f"chr{variant['chromosome']}-{variant['position']}-"
        f"{variant['reference']}-{variant['alternative']}"
    )

    try:
        with app.test_client() as client:
            client.get(url_for("auto_login"))
            # WHEN opening the variant page
            resp = client.get(
                url_for(
                    "variant.variant",
                    institute_id=institute_obj["internal_id"],
                    case_name=case_obj["display_name"],
                    variant_id=variant["_id"],
                )
            )
            # THEN it links to classify and view the variant in Variant Library
            page = resp.data.decode()
            assert f"https://vl.example.com/classify/{identifier}" in page
            assert f"https://vl.example.com/variants/{identifier}" in page
    finally:
        store.case_collection.update_one(
            {"_id": case_obj["_id"]}, {"$set": {"genome_build": case_obj.get("genome_build")}}
        )
        store.institute_collection.update_one(
            {"_id": institute_obj["_id"]}, {"$unset": {"variant_library": ""}}
        )


def test_variant_by_document_id(app, variant_obj):
    # GIVEN an initialized app
    # GIVEN a valid user

    with app.test_client() as client:
        # GIVEN that the user could be logged in
        resp = client.get(url_for("auto_login"))
        assert resp.status_code == 200

        # WHEN sending a request (GET) to the variant page with only a variant ID
        resp = client.get(
            url_for(
                "variant.variant_by_id",
                variant_id=variant_obj["_id"],
            )
        )
        # THEN it should return a page
        assert resp.status_code == 200


def test_cancer_variant(app, cancer_case_obj, cancer_variant_obj):
    # GIVEN a cancer case object with a variant saved in database
    assert store.case_collection.insert_one(cancer_case_obj)
    assert store.variant_collection.insert_one(cancer_variant_obj)

    # GIVEN an initialized app
    with app.test_client() as client:
        # GIVEN that the user could be logged in
        resp = client.get(url_for("auto_login"))
        assert resp.status_code == 200

        # WHEN sending a request (GET) to the cancer variant page
        resp = client.get(
            url_for(
                "variant.cancer_variant",
                institute_id=cancer_case_obj["owner"],
                case_name=cancer_case_obj["display_name"],
                variant_id=cancer_variant_obj["_id"],
            )
        )
        # THEN it should return a successful response
        assert resp.status_code == 200


def test_sv_variant(app, institute_obj, case_obj, variant_obj):
    # GIVEN an initialized app
    # GIVEN a valid user and institute

    with app.test_client() as client:
        # GIVEN that the user could be logged in
        resp = client.get(url_for("auto_login"))
        assert resp.status_code == 200

        # WHEN sending a request (GET) to the sv_variant page
        resp = client.get(
            url_for(
                "variant.sv_variant",
                institute_id=institute_obj["internal_id"],
                case_name=case_obj["display_name"],
                variant_id=variant_obj["_id"],
            )
        )
        # THEN it should return a page
        assert resp.status_code == 200


def test_fusion_variant(app, institute_obj, fusion_case_obj, one_fusion_variant):
    """Test the variant page when a fusion variant is requested."""

    # GIVEN an initialized app
    with app.test_client() as client:
        # GIVEN that the user could be logged in
        client.get(url_for("auto_login"))

        # GIVEN a RNA fusion case present in the database
        assert store.case_collection.insert_one(fusion_case_obj)

        # GIVEN that the case has a variant
        store.variant_collection.insert_one(one_fusion_variant)

        # WHEN sending a request (GET) to the fusion variant page
        resp = client.get(
            url_for(
                "variant.variant",
                institute_id=institute_obj["internal_id"],
                case_name=fusion_case_obj["display_name"],
                variant_id=one_fusion_variant["_id"],
            )
        )
        # THEN it should return a page
        assert resp.status_code == 200


def test_str_reviewer_variant(app, institute_obj, case_obj, str_variant_obj):
    # GIVEN an initialized app
    # GIVEN a valid user and institute

    # GIVEN an STR variant with a REPID
    assert str_variant_obj.get("str_repid")

    # WHEN inserting a STR variant
    assert store.variant_collection.insert_one(str_variant_obj)

    with app.test_client() as client:
        # GIVEN that the user could be logged in
        resp = client.get(url_for("auto_login"))
        assert resp.status_code == 200

        # WHEN sending a request (GET) to the sv_variant page
        resp = client.get(
            url_for(
                "variant.reviewer_aln",
                institute_id=institute_obj["internal_id"],
                case_name=case_obj["display_name"],
                variant_id=str_variant_obj["document_id"],
            )
        )
        # THEN the REViewer page should return a page
        assert resp.status_code == 200


@responses.activate
def test_str_reviewer_variant_trgt_waterfall(
    app, institute_obj, case_obj, str_variant_obj, monkeypatch
):
    # GIVEN a configured REViewer service that answers with a plot per plot type
    reviewer_url = "http://reviewer.test"
    monkeypatch.setitem(app.config, "SCOUT_REVIEWER_URL", reviewer_url)

    def plot(request):
        plot_type = json.loads(request.body).get("plot_type", "allele")
        return 200, {}, f"<svg><text>{plot_type}-plot</text></svg>"

    responses.add_callback(responses.POST, f"{reviewer_url}/trgt", callback=plot)

    # GIVEN a case individual with TRGT data, and an STR variant
    store.case_collection.update_one(
        {"_id": case_obj["_id"]},
        {
            "$set": {
                "individuals.0.reviewer": {
                    "alignment": "/data/lr.bam",
                    "alignment_index": "/data/lr.bam.bai",
                    "vcf": "/data/lr.vcf.gz",
                    "trgt": True,
                }
            }
        },
    )
    assert store.variant_collection.insert_one(str_variant_obj)

    with app.test_client() as client:
        client.get(url_for("auto_login"))

        # WHEN opening the STR reviewer page
        resp = client.get(
            url_for(
                "variant.reviewer_aln",
                institute_id=institute_obj["internal_id"],
                case_name=case_obj["display_name"],
                variant_id=str_variant_obj["document_id"],
            )
        )
        stylesheet_url = url_for("variant.static", filename="str_variant_reviewer.css")
        stylesheet = client.get(stylesheet_url)

    # THEN the page shows the allele plot followed by the waterfall plot
    assert resp.status_code == 200
    page = resp.data.decode()
    assert "Waterfall plot" in page
    assert page.index("allele-plot") < page.index("waterfall-plot")

    # THEN the page links the plot stylesheet of the variant blueprint, which is served
    assert stylesheet_url in page
    assert stylesheet.status_code == 200
    assert b".trgt-plots" in stylesheet.data
    stylesheet.close()


def test_variant_update_manual_rank(
    app, case_obj, variant_obj, institute_obj, mocker, mock_redirect
):
    mocker.patch("scout.server.blueprints.variant.views.redirect", return_value=mock_redirect)

    # GIVEN an initialized app
    # GIVEN a valid user and institute

    with app.test_client() as client:
        # GIVEN that the user could be logged in
        resp = client.get(url_for("auto_login"))
        assert resp.status_code == 200

        # When a manual Rank is assigned to the variant via POST request
        data = urlencode({"manual_rank": "7"})  # pathogenic
        resp = client.post(
            url_for(
                "variant.variant_update",
                institute_id=institute_obj["internal_id"],
                case_name=case_obj["display_name"],
                variant_id=variant_obj["_id"],
                data=data,
                content_type="application/x-www-form-urlencoded",
            )
        )
        # THEN request should be a redirection
        assert resp.status_code == 302


def test_edit_variants_comments(
    app, institute_obj, case_obj, user_obj, variant_obj, mocker, mock_redirect
):
    """Test the functionality to modify a variants comment"""

    mocker.patch("scout.server.blueprints.cases.views.redirect", return_value=mock_redirect)

    # GIVEN an initialized app
    with app.test_client() as client:
        # GIVEN that the user could be logged in
        client.get(url_for("auto_login"))

        ## GIVEN a variant with a specific comment
        store.create_event(
            institute=institute_obj,
            case=case_obj,
            user=user_obj,
            variant=variant_obj,
            link="a link",
            category="variant",
            verb="comment",
            content="a specific comment",
            subject=variant_obj["display_name"],
            level="specific",
        )
        comment = store.event_collection.find_one({"verb": "comment"})
        assert comment["level"] == "specific"

        # WHEN a user updates the comment via the modal form
        form_data = {
            "event_id": comment["_id"],
            "updatedContent": "a global comment",
            "edit": "",
            "level": "global",
        }
        resp = client.post(
            url_for(
                "cases.events",
                institute_id=institute_obj["_id"],
                case_name=case_obj["display_name"],
                event_id=comment["_id"],
            ),
            data=form_data,
        )
        # THEN it should redirect to case page
        assert resp.status_code == 302

        # And the comment should be updated
        updated_comment = store.event_collection.find_one({"verb": "comment"})
        assert updated_comment["content"] == "a global comment"
        assert updated_comment["level"] == "global"


@pytest.mark.parametrize(
    "tier_field, tier_value",
    [
        ("escat_tier", "2C"),
        ("cancer_tier", "2C"),
    ],
)
def test_variant_update_cancer_tier(
    app, case_obj, variant_obj, institute_obj, mocker, mock_redirect, tier_field, tier_value
):
    mocker.patch("scout.server.blueprints.variant.views.redirect", return_value=mock_redirect)
    # GIVEN an initialized app
    # GIVEN a valid user and institute

    with app.test_client() as client:
        # GIVEN that the user could be logged in
        resp = client.get(url_for("auto_login"))
        assert resp.status_code == 200

        # When a cancer tier is assigned to the variant via POST request
        data = urlencode({tier_field: tier_value})
        resp = client.post(
            url_for(
                "variant.variant_update",
                institute_id=institute_obj["internal_id"],
                case_name=case_obj["display_name"],
                variant_id=variant_obj["_id"],  # let's assume this is a cancer variant
                data=data,
                content_type="application/x-www-form-urlencoded",
            )
        )
        # THEN request should be a redirection
        assert resp.status_code == 302


def test_update_tracks_settings(app, user_obj, mocker, mock_redirect):
    """Test the endpoint that updates the IGV track preferences for a user"""

    mocker.patch("scout.server.blueprints.variant.views.redirect", return_value=mock_redirect)

    preferred_tracks = ["Genes", "ClinVar"]
    # GIVEN an initialized app
    with app.test_client() as client:
        # GIVEN that the user could be logged in
        client.get(url_for("auto_login"))

        # GIVEN that the user wants to see only Genes and ClinVar SNVs tracks
        form_data = {
            "user_tracks": preferred_tracks,
        }

        # WHEN sending a POST request to the update
        client.post(
            url_for(
                "variant.update_tracks_settings",
            ),
            data=form_data,
        )

        # THEN the user object in the database should be updated with the right track info
        store.user(email=user_obj["email"])
        for track in preferred_tracks:
            assert track in preferred_tracks


@responses.activate
def test_variant_page_loads_observations_later(app, institute_obj, case_obj, variant_obj):
    """Test that the variant page doesn't wait for loqusdb, but links to the observations table."""

    # GIVEN an institute linked to a loqusdb instance
    store.institute_collection.update_one(
        {"_id": institute_obj["_id"]}, {"$set": {"loqusdb_id": "test"}}
    )

    with app.test_client() as client:
        client.get(url_for("auto_login"))

        # WHEN opening the variant page
        resp = client.get(
            url_for(
                "variant.variant",
                institute_id=institute_obj["_id"],
                case_name=case_obj["display_name"],
                variant_id=variant_obj["_id"],
            )
        )

    # THEN the page is shown without any request to loqusdb
    assert resp.status_code == 200
    assert len(responses.calls) == 0
    # THEN the observations panel links to the observations table
    observations_url = url_for(
        "variant.variant_observations",
        institute_id=institute_obj["_id"],
        case_name=case_obj["display_name"],
        variant_id=variant_obj["_id"],
    )
    assert f'data-observations-url="{observations_url}"' in resp.data.decode()


@responses.activate
def test_variant_observations(app, institute_obj, case_obj, loqusdburl, variant_obj):
    """Test the loqusdb observations table loaded by the variant page."""

    # GIVEN an institute linked to a loqusdb instance that has seen the variant 7 times
    store.institute_collection.update_one(
        {"_id": institute_obj["_id"]}, {"$set": {"loqusdb_id": "test"}}
    )
    loqus_id = "_".join(
        str(variant_obj[key]) for key in ["chromosome", "position", "reference", "alternative"]
    )
    responses.add(
        responses.GET,
        f"{loqusdburl}/variants/{loqus_id}",
        json={"families": [case_obj["_id"]], "observations": 7, "homozygote": 1, "total": 9},
        status=200,
    )

    with app.test_client() as client:
        client.get(url_for("auto_login"))

        # WHEN loading the observations table
        resp = client.get(
            url_for(
                "variant.variant_observations",
                institute_id=institute_obj["_id"],
                case_name=case_obj["display_name"],
                variant_id=variant_obj["_id"],
            )
        )

    # THEN the table shows the observation counts, without the rest of the page
    html = resp.data.decode()
    assert resp.status_code == 200
    assert "Nr obs." in html
    assert ">7<" in html.replace(" ", "").replace("\n", "")
    assert "<html" not in html


def test_variant_observations_other_case(app, institute_obj, case_obj, variant_obj):
    """Test that observations can't be loaded for a variant through another case."""

    # GIVEN a variant that belongs to another case
    other_case_variant = dict(variant_obj, _id="other_case_variant", case_id="other_case")
    store.variant_collection.insert_one(other_case_variant)

    with app.test_client() as client:
        client.get(url_for("auto_login"))

        # WHEN requesting its observations through a case the user has access to
        resp = client.get(
            url_for(
                "variant.variant_observations",
                institute_id=institute_obj["_id"],
                case_name=case_obj["display_name"],
                variant_id=other_case_variant["_id"],
            )
        )

    # THEN it is not found
    assert resp.status_code == 404


def test_variant_observations_error_in_table(app, institute_obj, case_obj, variant_obj):
    """Test that loqusdb errors are shown in the observations table instead of flashed later."""

    # GIVEN an institute linked to a loqusdb instance that is not configured
    store.institute_collection.update_one(
        {"_id": institute_obj["_id"]}, {"$set": {"loqusdb_id": "missing_instance"}}
    )

    with app.test_client() as client:
        client.get(url_for("auto_login"))

        # WHEN loading the observations table
        resp = client.get(
            url_for(
                "variant.variant_observations",
                institute_id=institute_obj["_id"],
                case_name=case_obj["display_name"],
                variant_id=variant_obj["_id"],
            )
        )
        # THEN the error is part of the table
        assert "Could not find a Loqus instance with id:missing_instance" in resp.data.decode()

        # THEN it is not flashed again on the next page
        with client.session_transaction() as session:
            assert not session.get("_flashes")


def _variant_update_url(institute_obj: dict, case_obj: dict, variant_id: str) -> str:
    return url_for(
        "variant.variant_update",
        institute_id=institute_obj["_id"],
        case_name=case_obj["display_name"],
        variant_id=variant_id,
    )


def test_variant_update_without_reload(app, institute_obj, case_obj, variant_obj):
    """Test that the variant page scripts get the messages and the activity panel as JSON."""

    with app.test_client() as client:
        client.get(url_for("auto_login"))

        # WHEN saving a variant tag from the page scripts, which ask for JSON
        resp = client.post(
            _variant_update_url(institute_obj, case_obj, variant_obj["_id"]),
            data={"manual_rank": "7"},
            headers={"Accept": "application/json"},
        )

        # THEN the change is saved
        assert store.variant_collection.find_one({"_id": variant_obj["_id"]})["manual_rank"] == 7
        # THEN the response has the message and the activity panel with the new event
        assert resp.status_code == 200
        assert resp.json["messages"] == [["info", "Variant tag was updated"]]
        assert "updated manual rank for" in resp.json["activity_html"]
        # THEN the message is not flashed again on the next page
        with client.session_transaction() as session:
            assert not session.get("_flashes")


def test_variant_update_reset_dismiss_without_reload(app, institute_obj, case_obj, variant_obj):
    """Test that a dismissal is reset when the dismiss form is saved with nothing selected."""

    # GIVEN a dismissed variant of the case
    store.variant_collection.update_one(
        {"_id": variant_obj["_id"]}, {"$set": {"dismiss_variant": ["2"]}}
    )

    with app.test_client() as client:
        client.get(url_for("auto_login"))

        # WHEN saving the dismiss form with nothing selected, which sends only the Save button
        resp = client.post(
            _variant_update_url(institute_obj, case_obj, variant_obj["_id"]),
            data={"dismiss": ""},
            headers={"Accept": "application/json"},
        )

    # THEN the dismissal is reset
    assert resp.status_code == 200
    assert not store.variant_collection.find_one({"_id": variant_obj["_id"]}).get("dismiss_variant")
    assert resp.json["messages"][0][1].startswith("Reset variant dismissal")


def test_variant_update_variant_of_other_case(app, institute_obj, case_obj, variant_obj):
    """Test that a variant can't be updated through a case it doesn't belong to."""

    # GIVEN a variant that belongs to another case
    other_case_variant = dict(variant_obj, _id="other_case_variant", case_id="other_case")
    store.variant_collection.insert_one(other_case_variant)

    with app.test_client() as client:
        client.get(url_for("auto_login"))

        # WHEN updating it through a case the user has access to
        resp = client.post(
            _variant_update_url(institute_obj, case_obj, other_case_variant["_id"]),
            data={"manual_rank": "7"},
        )

    # THEN it is not found, and not updated
    assert resp.status_code == 404
    assert "manual_rank" not in store.variant_collection.find_one(
        {"_id": other_case_variant["_id"]}
    )


def test_cnv_acmg_api(app):
    """Test the CNV classification endpoint."""
    with app.test_client() as client:
        # WHEN asking for a classification without a CNV type
        resp = client.get("/api/v1/cnv_acmg?criterion=2A")
        # THEN the request is refused
        assert resp.status_code == 400

        # WHEN asking for a loss classification with suggested and given points
        resp = client.get(
            "/api/v1/cnv_acmg?type=cnv_loss&criterion=1A&criterion=3C:0.5&criterion=PVS1"
        )
        # THEN the points are summed, unknown criteria ignored, and the CNV classified
        assert resp.status_code == 200
        assert resp.json["points"] == 0.5
        assert resp.json["criteria_points"] == {"1A": 0, "3C": 0.5}
        assert resp.json["classification"] == "uncertain_significance"
        assert resp.json["conflicts"] == []

        # WHEN combining criteria that should not be combined
        resp = client.get("/api/v1/cnv_acmg?type=cnv_gain&criterion=1B&criterion=2C")
        # THEN a conflict is reported
        assert resp.json["classification"] == "benign"
        assert resp.json["conflicts"]


def _insert_cnv(sv_variant_obj: dict, sub_category: str = "del") -> dict:
    """Insert a CNV with a known interval and return it."""
    sv_variant_obj.update(
        {
            "sub_category": sub_category,
            "chromosome": "1",
            "end_chrom": "1",
            "position": 1000000,
            "end": 2000000,
        }
    )
    sv_variant_obj.pop("acmg_classification", None)
    store.variant_collection.insert_one(sv_variant_obj)
    return sv_variant_obj


def test_variant_cnv_acmg_get(app, institute_obj, case_obj, sv_variant_obj):
    """Test the CNV classification form, with hints."""
    # GIVEN a deletion in the database
    variant = _insert_cnv(sv_variant_obj)
    # GIVEN an established HI gene that it overlaps completely
    store.hgnc_collection.insert_one(
        {
            "hgnc_id": 999999,
            "hgnc_symbol": "HIGENE",
            "build": "37",
            "chromosome": "1",
            "start": 1500000,
            "end": 1600000,
            "haploinsufficiency": "Sufficient Evidence for Haploinsufficiency",
            "triplosensitivity": "No Evidence for Triplosensitivity",
        }
    )

    with app.test_client() as client:
        client.get(url_for("auto_login"))
        # WHEN opening the CNV classification form
        resp = client.get(
            url_for(
                "variant.variant_cnv_acmg",
                institute_id=institute_obj["internal_id"],
                case_name=case_obj["display_name"],
                variant_id=variant["_id"],
            )
        )
        # THEN the loss rubric is shown, with the HI gene as a hint
        assert resp.status_code == 200
        html = resp.data.decode()
        assert 'name="classification_type" value="cnv_loss"' in html
        assert "HIGENE" in html
        assert "2D-4" in html

        # WHEN asking for the gain rubric
        resp = client.get(
            url_for(
                "variant.variant_cnv_acmg",
                institute_id=institute_obj["internal_id"],
                case_name=case_obj["display_name"],
                variant_id=variant["_id"],
                type="cnv_gain",
            )
        )
        # THEN the gain rubric is shown
        html = resp.data.decode()
        assert 'name="classification_type" value="cnv_gain"' in html
        assert "2L" in html


def test_variant_cnv_acmg_post(app, institute_obj, case_obj, sv_variant_obj):
    """Test saving, showing and deleting a CNV classification."""
    # GIVEN a deletion in the database without evaluations
    variant = _insert_cnv(sv_variant_obj)
    store.acmg_collection.delete_many({})

    with app.test_client() as client:
        client.get(url_for("auto_login"))
        # WHEN posting a CNV loss classification, with points outside the allowed range for 2C-1
        resp = client.post(
            url_for(
                "variant.variant_cnv_acmg",
                institute_id=institute_obj["internal_id"],
                case_name=case_obj["display_name"],
                variant_id=variant["_id"],
            ),
            data={
                "classification_type": "cnv_loss",
                "criteria": ["1A", "2C-1", "3A"],
                "points-2C-1": "5",
                "comment-2C-1": "Covers the 5' end of an HI gene",
                "action": "stay",
            },
        )
        # THEN the user is sent to the saved evaluation
        assert resp.status_code == 302

        # THEN the evaluation is stored as a CNV loss evaluation, with points limited to the range
        evaluation_obj = store.acmg_collection.find_one()
        assert evaluation_obj["classification_type"] == "cnv_loss"
        assert evaluation_obj["classification"] == "pathogenic"
        points = {
            criterion["term"]: criterion["points"] for criterion in evaluation_obj["criteria"]
        }
        assert points == {"1A": 0, "2C-1": 1.0, "3A": 0}

        # THEN the variant gets the ACMG classification
        assert store.variant_collection.find_one({"_id": variant["_id"]})["acmg_classification"]

        # THEN the SV variant page lists the evaluation with its CNV points
        resp = client.get(
            url_for(
                "variant.sv_variant",
                institute_id=institute_obj["internal_id"],
                case_name=case_obj["display_name"],
                variant_id=variant["_id"],
            )
        )
        assert resp.status_code == 200
        assert "CNV loss score 1.00" in resp.data.decode()

        # WHEN showing the evaluation
        resp = client.get(url_for("variant.evaluation", evaluation_id=evaluation_obj["_id"]))
        # THEN it is shown on the CNV form
        assert resp.status_code == 200
        assert "Covers the 5&#39; end of an HI gene" in resp.data.decode()

        # WHEN editing the evaluation
        resp = client.get(
            url_for("variant.evaluation", evaluation_id=evaluation_obj["_id"], edit=True)
        )
        # THEN the form has a live summary and can reclassify, staying or returning to the variant
        html = resp.data.decode()
        assert 'id="classification_summary"' in html
        assert 'value="stay" class="btn btn-primary btn-lg flex-fill">Reclassify<' in html
        assert (
            'value="return" class="btn btn-primary btn-lg flex-fill">Reclassify and return<' in html
        )

        # WHEN reclassifying and returning
        resp = client.post(
            url_for(
                "variant.variant_cnv_acmg",
                institute_id=institute_obj["internal_id"],
                case_name=case_obj["display_name"],
                variant_id=variant["_id"],
            ),
            data={"classification_type": "cnv_loss", "criteria": ["1A", "2A"], "action": "return"},
        )
        # THEN the user is sent back to the variant page
        assert resp.status_code == 302
        assert resp.headers["Location"].endswith(f"/sv/variants/{variant['_id']}")
        store.acmg_collection.delete_many({"_id": {"$ne": evaluation_obj["_id"]}})

        # WHEN deleting the evaluation
        client.post(url_for("variant.evaluation", evaluation_id=evaluation_obj["_id"]))
        # THEN the variant classification is reset
        assert store.acmg_collection.find_one() is None
        assert "acmg_classification" not in store.variant_collection.find_one(
            {"_id": variant["_id"]}
        )


def test_variant_cnv_acmg_post_unknown_type(app, institute_obj, case_obj, sv_variant_obj):
    """Test that a CNV classification with an unknown type is not saved."""
    variant = _insert_cnv(sv_variant_obj)
    store.acmg_collection.delete_many({})

    with app.test_client() as client:
        client.get(url_for("auto_login"))
        client.post(
            url_for(
                "variant.variant_cnv_acmg",
                institute_id=institute_obj["internal_id"],
                case_name=case_obj["display_name"],
                variant_id=variant["_id"],
            ),
            data={"classification_type": "snv", "criteria": ["2A"]},
        )
        assert store.acmg_collection.find_one() is None
