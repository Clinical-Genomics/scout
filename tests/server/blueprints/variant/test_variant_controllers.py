import copy
import datetime
import json
import logging
import threading

import pytest
import responses
from flask import get_flashed_messages, url_for
from flask_login import current_user

from scout.constants import ACMG_MAP, CCV_MAP, IGV_TRACKS
from scout.server.app import create_app
from scout.server.blueprints.variant.controllers import (
    check_reset_variant_ccv_classification,
    check_reset_variant_classification,
    get_igv_tracks,
    get_loqusdb_obs_cases,
    observations,
    str_variant_reviewer,
    tx_overview,
    variant,
    variant_activity_events,
    variant_rank_scores,
)
from scout.server.blueprints.variant.utils import evaluation
from scout.server.extensions import config_igv_tracks, loqusdb, store
from scout.server.utils import case_has_rna_tracks

LOG = logging.getLogger(__name__)


def test_check_reset_variant_classification(app, case_obj, variant_obj):
    """Test the check_reset_variant_classification controller
    Assume we are in the situation when it will trigger to clear classifications,
    and make sure it does clear the classification."""

    # GIVEN an app with a current user
    with app.test_client() as client:
        client.get(url_for("auto_login"))

        # GIVEN a variant classified according to ACMG
        assert store.variant_collection.find_one_and_update(
            {"_id": variant_obj["_id"]},
            {"$set": {"acmg_classification": 1}},
        )

        # WHEN retrieving the variant again,
        current_variant = store.variant(variant_obj["_id"])
        # THEN the classification should be set
        assert current_variant.get("acmg_classification") is not None

        # GIVEN that there are no separate evaluations stored for the variant
        assert len(list(store.get_evaluations_case_specific(variant_obj["document_id"]))) == 0

        # GIVEN an evaluation object for this classification that is not stored
        deleted_evaluation = dict(
            variant_specific=variant_obj["document_id"],
            variant_id=variant_obj["variant_id"],
            institute_id=case_obj["owner"],
            case_id=case_obj["case_id"],
            classification="likely_pathogenic",
            criteria=[],
            user_id=current_user.email,
            user_name=current_user.name,
            created_at=datetime.datetime.now(),
        )
        deleted_evaluation_obj = evaluation(store, deleted_evaluation)

        # WHEN checking if variant evaluations have been removed,
        # THEN it returns true
        assert check_reset_variant_classification(store, deleted_evaluation_obj)

        # WHEN retrieving the variant again,
        current_variant = store.variant(variant_obj["_id"])
        # THEN the classification has now been cleared
        assert current_variant.get("acmg_classification") is None


def test_check_reset_variant_ccv_classification(app, case_obj, variant_obj):
    """Test the check_reset_variant_ccv_classification controller
    Assume we are in the situation when it will trigger to clear classifications,
    and make sure it does clear the classification."""

    # GIVEN an app with a current user
    with app.test_client() as client:
        client.get(url_for("auto_login"))

        # GIVEN a variant classified according to ClinGen-CGC-VIGG
        assert store.variant_collection.find_one_and_update(
            {"_id": variant_obj["_id"]},
            {"$set": {"ccv_classification": 1}},
        )

        # WHEN retrieving the variant again,
        current_variant = store.variant(variant_obj["_id"])
        # THEN the classification was acutally set
        assert current_variant.get("ccv_classification") is not None

        # GIVEN that there are no separate evaluations stored for the variant
        assert len(list(store.get_ccv_evaluations_case_specific(variant_obj["document_id"]))) == 0

        # GIVEN an evaluation object for this classification that is not stored
        deleted_evaluation = dict(
            variant_specific=variant_obj["document_id"],
            variant_id=variant_obj["variant_id"],
            institute_id=case_obj["owner"],
            case_id=case_obj["case_id"],
            classification="LO",
            criteria=[],
            user_id=current_user.email,
            user_name=current_user.name,
            created_at=datetime.datetime.now(),
        )
        deleted_evaluation_obj = evaluation(store, deleted_evaluation)

        # WHEN checking if variant evaluations have been removed,
        # THEN it returns true
        assert check_reset_variant_ccv_classification(store, deleted_evaluation_obj, "link")

        # WHEN retrieving the variant again,
        current_variant = store.variant(variant_obj["_id"])
        # THEN the classification has now been cleared
        assert current_variant.get("ccv_classification") is None


def test_variant_rank_scores(case_obj, variant_obj):
    """Test the function that retrieves variant rank scores and info regrding the rank score model applied"""

    # GIVEN a case with SNV variants with rank score model
    assert case_obj["rank_model_version"]
    # GIVEN a snv variant
    assert variant_obj["category"] == "snv"
    # GIVEN that the variant has rank scores:
    variant_obj["rank_score_results"] = [
        {"category": "Splicing", "score": 0},
        {"category": "Inheritance_Models", "score": -12},
        {"category": "Consequence", "score": 1},
    ]

    # GIVEN a test app containing config params to retrieve a genetic model
    test_app = create_app(
        config=dict(
            TESTING=True,
            DEBUG=True,
            MONGO_DBNAME="TEST_DB",
            DEBUG_TB_ENABLED=False,
            LOGIN_DISABLED=True,
            RANK_MODEL_LINK_PREFIX="https://raw.githubusercontent.com/Clinical-Genomics/reference-files/master/rare-disease/rank_model/rank_model_-v",
            RANK_MODEL_LINK_POSTFIX="-.ini",
        )
    )
    with test_app.app_context():
        # THEN the rank score results of the variant should be returned by the function
        rank_score_results = variant_rank_scores(store, case_obj, variant_obj)
        assert isinstance(rank_score_results, list)
        # WITH the relative model ranges values
        assert rank_score_results[0]["model_ranges"]


def test_tx_overview(app):
    """Tests function that collects RefSeq or canonical transcripts to show in the variant view"""
    # GIVEN a variant populated with genes having more than 1 transcripts:
    test_variant = store.variant_collection.find_one({"hgnc_symbols": "POT1"})
    assert len(test_variant["genes"][0]["transcripts"]) > 1

    # WHEN the variant is used to prepare the transcript overview table using the controllers function
    tx_overview(variant_obj=test_variant, genome_build="37")
    # THEN variant should be populated with overview_transcripts
    # Overview transcripts should contain the expected keys
    for tx in test_variant["overview_transcripts"]:
        for key in [
            "hgnc_symbol",
            "hgnc_id",
            "decorated_refseq_ids",
            "muted_refseq_ids",
            "transcript_id",
            "is_primary",
            "is_canonical",
            "coding_sequence_name",
            "protein_sequence_name",
            "varsome_link",
            "tp53_link",
            "cbioportal_link",
            "mycancergenome_link",
            "mane",
            "mane_plus",
        ]:
            assert key in tx


def test_has_rna_tracks(case_obj, tmpdir):
    """Test the function that returns True if any individual of a case has RNA tracks available"""

    # GIVEN an individual with splice junctions bed file and rna coverage track
    splicej_bed = tmpdir.join("test.bed")
    rna_cov_bw = tmpdir.join("test.BigWig")
    splicej_bed.write("content")
    rna_cov_bw.write("content")

    for ind in case_obj["individuals"]:
        if ind["phenotype"] == 1:  # Lets's assume only the affected individuals has RNA data
            continue

        ind["splice_junctions_bed"] = str(splicej_bed)
        ind["rna_coverage_bigwig"] = str(rna_cov_bw)

    # THEN case should result having RNA tracks
    assert case_has_rna_tracks(case_obj) is True


def test_get_igv_tracks():
    """Test function that collects IGV tracks to be used for customising user tracks"""

    # GIVEN an app with public cloud tracks initialized
    patched_track = {"37": [{"name": "test track"}]}
    config_igv_tracks.tracks = patched_track

    # THEN the get_igv_tracks controller should return the default tracks
    igv_tracks = get_igv_tracks()
    for track in IGV_TRACKS["37"]:
        assert track["name"] in igv_tracks

    # and the name of the public cloud track
    assert "test track" in igv_tracks


@responses.activate
def test_observations_controller_non_existing(app, institute_obj, case_obj, loqusdburl):
    # GIVEN an app with a connected loqusdb instance
    loqus_id = "test"
    assert app.config["LOQUSDB_SETTINGS"][loqus_id]

    var_obj = store.variant_collection.find_one()
    assert var_obj

    ## GIVEN patched request to the loqusdbapi instance
    n_cases = 102
    var_name = f"{var_obj['chromosome']}_{var_obj['position']}_{var_obj['reference']}_{var_obj['alternative']}"
    responses.add(
        responses.GET,
        f"{loqusdburl}/variants/{var_name}",
        json={"total": n_cases, "cases": []},
        status=200,
    )

    # GIVEN that the institute is associated to the same loqusdb instance
    store.institute_collection.find_one_and_update(
        {"_id": institute_obj["_id"]}, {"$set": {"loqusdb_id": loqus_id}}
    )

    ## WHEN updating the case_id for the variant
    var_obj["case_id"] = "internal_id2"

    with app.test_client() as client:
        client.get(url_for("auto_login"))
        data = observations(store, loqusdb, var_obj)

    ## THEN assert that the number of cases is still returned
    assert data[loqus_id]["total"] == n_cases
    ## THEN assert the cases variable is in data but it's an empty list
    assert data[loqus_id]["cases"] == []


@responses.activate
def test_observations_controller_not_found_with_description(app, institute_obj, loqusdburl, mocker):
    """Test that a variant missing from a loqusdb instance with a description has 0 observations."""

    # GIVEN a loqusdb instance with a description, linked to the institute
    loqus_id = "test"
    mocker.patch.dict(loqusdb.loqusdb_settings[loqus_id], {"description": "Rare disease"})
    store.institute_collection.find_one_and_update(
        {"_id": institute_obj["_id"]}, {"$set": {"loqusdb_id": loqus_id}}
    )

    # GIVEN that loqusdb doesn't know the variant
    var_obj = store.variant_collection.find_one({"category": "snv"})
    var_name = f"{var_obj['chromosome']}_{var_obj['position']}_{var_obj['reference']}_{var_obj['alternative']}"
    responses.add(responses.GET, f"{loqusdburl}/variants/{var_name}", json={}, status=200)

    with app.test_client() as client:
        client.get(url_for("auto_login"))
        data = observations(store, loqusdb, var_obj)

    # THEN the variant has 0 observations, with the instance description
    assert data[loqus_id] == {"observations": 0, "instance_description": "Rare disease"}


def test_get_loqusdb_obs_cases(adapter, case_obj, variant_obj):
    """Test that loqusdb observations link only to accessible cases, in loqusdb family order."""

    # GIVEN cases in loqusdb family order: the variant's own case, one from another institute,
    # one shared with the user's institute, one owned by it and one that no longer exists
    adapter.case_collection.insert_many(
        [
            dict(case_obj, _id="other_inst", owner="cust002", collaborators=["cust002"]),
            dict(case_obj, _id="shared", owner="cust002", collaborators=["cust000"]),
            dict(case_obj, _id="owned", owner="cust000", collaborators=[]),
        ]
    )
    families = [variant_obj["case_id"], "other_inst", "shared", "removed", "owned"]
    # GIVEN that the variant is only present in the owned case
    adapter.variant_collection.insert_one(
        dict(
            variant_obj, _id="owned_variant", case_id="owned", variant_id=variant_obj["variant_id"]
        )
    )

    # WHEN collecting the cases where the variant was observed, for a user of cust000
    obs_cases = get_loqusdb_obs_cases(
        store=adapter,
        variant_obj=variant_obj,
        category="snv",
        obs_families=families,
        user_institute_ids=["cust000"],
    )

    # THEN the accessible cases are returned in family order, with only the fields needed for links
    assert [obs["case"]["_id"] for obs in obs_cases] == ["shared", "owned"]
    assert set(obs_cases[0]["case"]) == {"_id", "display_name", "owner"}
    # THEN the variant is linked where it exists in the other case
    assert obs_cases[0]["variant"] is None
    assert obs_cases[1]["variant"]["_id"] == "owned_variant"
    assert obs_cases[1]["variant"]["category"] == variant_obj["category"]


def test_get_loqusdb_obs_cases_limit(adapter, case_obj, variant_obj):
    """Test that at most 50 observed cases are collected."""

    # GIVEN more accessible observed cases than the limit
    case_ids = [f"case_{i}" for i in range(60)]
    adapter.case_collection.insert_many(
        [dict(case_obj, _id=case_id, owner="cust000") for case_id in case_ids]
    )

    # WHEN collecting the cases where the variant was observed
    obs_cases = get_loqusdb_obs_cases(
        store=adapter,
        variant_obj=variant_obj,
        category="snv",
        obs_families=case_ids,
        user_institute_ids=["cust000"],
    )

    # THEN the first 50 cases in family order are returned
    assert [obs["case"]["_id"] for obs in obs_cases] == case_ids[:50]


@responses.activate
def test_observations_controller_snv(app, institute_obj, loqusdburl):
    """Testing observation controller to retrieve observations for one SNV variant"""

    case_obj = store.case_collection.find_one()

    # GIVEN an app with a connected loqusdb instance
    loqus_id = "test"
    assert app.config["LOQUSDB_SETTINGS"][loqus_id]

    var_obj = store.variant_collection.find_one()
    assert var_obj["category"] == "snv"
    assert var_obj

    ## GIVEN patched request to the loqusdbapi instance
    var_name = f"{var_obj['chromosome']}_{var_obj['position']}_{var_obj['reference']}_{var_obj['alternative']}"

    responses.add(
        responses.GET,
        f"{loqusdburl}/variants/{var_name}",
        json={"families": [var_obj["case_id"]], "observations": 1},
        status=200,
    )

    # GIVEN that the institute is associated to the same loqusdb instance
    store.institute_collection.find_one_and_update(
        {"_id": institute_obj["_id"]}, {"$set": {"loqusdb_id": loqus_id}}
    )

    ## WHEN updating the case_id for the variant
    var_obj["case_id"] = "internal_id2"

    with app.test_client() as client:
        client.get(url_for("auto_login"))
        data = observations(store, loqusdb, var_obj)

    ## THEN loqus should return the occurrence from the first case
    assert case_obj["_id"] in data[loqus_id]["families"]
    assert data[loqus_id]["cases"][0]["case"] == {
        key: case_obj[key] for key in ["_id", "display_name", "owner"]
    }
    assert data[loqus_id]["cases"][0]["variant"]["_id"] == var_obj["_id"]


@responses.activate
def test_observations_controller_sv(app, sv_variant_obj, institute_obj, loqusdburl):
    """Testing observations controller to retrieve observations for one SV variant.
    Test that SV variant similar to a given one from another case is returned
    """
    case_obj = store.case_collection.find_one()

    # GIVEN an app with a connected loqusdb instance
    loqus_id = "test"
    assert app.config["LOQUSDB_SETTINGS"][loqus_id]

    # GIVEN that the institute is associated to the same loqusdb instance
    store.institute_collection.find_one_and_update(
        {"_id": institute_obj["_id"]}, {"$set": {"loqusdb_id": loqus_id}}
    )

    # GIVEN a database with a case with a specific SV variant
    store.variant_collection.insert_one(sv_variant_obj)

    ## GIVEN patched request to the loqusdbapi instance
    req_url = f"{loqusdburl}/svs/?chrom={sv_variant_obj['chromosome']}&end_chrom={sv_variant_obj['end_chrom']}&pos={sv_variant_obj['position']}&end={sv_variant_obj['end']}&sv_type={sv_variant_obj['sub_category'].upper()}"
    responses.add(
        responses.GET,
        req_url,
        json={"families": [sv_variant_obj["case_id"]], "observations": 1},
        status=200,
    )

    # WHEN the same variant is in another case
    sv_variant_obj["case_id"] = "internal_id2"
    # And has a different variant_id
    sv_variant_obj["variant_id"] = "someOtherVarID"

    with app.test_client() as client:
        client.get(url_for("auto_login"))
        # THEN the observation of the original case should be found
        data = observations(store, loqusdb, sv_variant_obj)

    ## THEN loqus should return the occurrence from the first case
    assert case_obj["_id"] in data[loqus_id]["families"]
    assert data[loqus_id]["cases"][0]["case"] == {
        key: case_obj[key] for key in ["_id", "display_name", "owner"]
    }
    assert data[loqus_id]["cases"][0]["variant"]["_id"] == sv_variant_obj["_id"]


def test_case_matching_causatives(app, real_variant_database):
    """Testing the case_matching_causatives function, that returns variants for a case that
    were found causatives in other cases from the same institutet.
    - given that the variant is found in an affected individual of the case
    """
    # GIVEN a populated database
    adapter = real_variant_database
    case_obj = adapter.case_collection.find_one()
    assert case_obj
    institute_obj = adapter.institute_collection.find_one()
    assert institute_obj
    user_obj = adapter.user_collection.find_one()
    assert user_obj
    variant_obj = adapter.variant_collection.find_one()
    assert variant_obj

    # WHEN inserting another case into the database,
    other_case = copy.deepcopy(case_obj)
    other_case["_id"] = "other_case"
    other_case["internal_id"] = "other_case"
    other_case["display_name"] = "other_case"
    # GIVEN that the other case contains the variant in one affected individual
    for ind in other_case["individuals"]:
        ind["phenotype"] = 2  # affected

    adapter.case_collection.insert_one(other_case)

    # GIVEN that the other case shares a variant with the original case,
    other_variant = copy.deepcopy(variant_obj)
    other_variant["case_id"] = "other_case"
    other_variant["_id"] = "other_variant"
    adapter.variant_collection.insert_one(other_variant)

    assert sum(1 for _ in adapter.event_collection.find({"verb": "mark_causative"})) == 0

    # WHEN the original case has a causative variant flagged,
    link = "junk/{}".format(variant_obj["_id"])
    updated_case = adapter.mark_causative(
        institute=institute_obj,
        case=case_obj,
        user=user_obj,
        link=link,
        variant=variant_obj,
    )

    # THEN an event object should have been created linking the variant
    event_obj = adapter.event_collection.find_one({"verb": "mark_causative"})
    assert event_obj["link"] == link

    # THEN an function will find the matching causative
    with app.test_client() as client:
        resp = client.get(url_for("auto_login"))
        other_causatives = adapter.case_matching_causatives(
            case_obj=other_case,
        )
        assert sum(1 for _ in other_causatives) == 1


def test_case_matching_causatives_carrier(app, real_variant_database):
    """Testing the case_matching_causatives function, which should NOT return matching causatives
    when the the case has not affected individuals with the variant"""

    # GIVEN a populated database
    adapter = real_variant_database
    case_obj = adapter.case_collection.find_one()
    assert case_obj
    institute_obj = adapter.institute_collection.find_one()
    assert institute_obj
    user_obj = adapter.user_collection.find_one()
    assert user_obj
    variant_obj = adapter.variant_collection.find_one()
    assert variant_obj

    # WHEN inserting another case into the database,
    other_case = copy.deepcopy(case_obj)
    other_case["_id"] = "other_case"
    other_case["internal_id"] = "other_case"
    other_case["display_name"] = "other_case"

    # GIVEN that the another case has the variant in an unaffected individual
    for ind in other_case["individuals"]:
        ind["phenotype"] = 1  # unaffected

    # insert this case into database
    adapter.case_collection.insert_one(other_case)

    # GIVEN that the other case shares a variant with the original case,
    other_variant = copy.deepcopy(variant_obj)
    other_variant["case_id"] = "other_case"
    other_variant["_id"] = "other_variant"
    adapter.variant_collection.insert_one(other_variant)

    # WHEN the original case has a causative variant flagged,
    link = "junk/{}".format(variant_obj["_id"])
    updated_case = adapter.mark_causative(
        institute=institute_obj,
        case=case_obj,
        user=user_obj,
        link=link,
        variant=variant_obj,
    )

    # THEN the function will NOT return the matching causative from the first case
    with app.test_client() as client:
        resp = client.get(url_for("auto_login"))
        other_causatives = adapter.case_matching_causatives(
            case_obj=other_case,
        )
        assert sum(1 for _ in other_causatives) == 0


def test_variant_controller_with_compounds(app, institute_obj, case_obj):
    ## GIVEN a populated database with a variant that have compounds
    variant_obj = store.variant_collection.find_one({"compounds": {"$exists": True}})
    assert variant_obj
    assert isinstance(variant_obj["compounds"], list)
    assert len(variant_obj["compounds"]) > 0

    category = "snv"
    with app.test_client() as client:
        resp = client.get(url_for("auto_login"))

        institute_id = institute_obj["_id"]
        case_name = case_obj["display_name"]

        var_id = variant_obj["_id"]

        ## WHEN fetching the variant from the controller
        data = variant(
            store,
            institute_id=institute_id,
            case_name=case_name,
            variant_id=var_id,
            add_other=True,
            get_overlapping=True,
            variant_type=category,
        )

    ## THEN assert that the compounds are sorted
    combined_score = None
    prev_score = None
    for compound in data["variant"]["compounds"]:
        combined_score = compound["combined_score"]
        if prev_score is None:
            prev_score = combined_score
            continue
        assert combined_score <= prev_score
        prev_score = combined_score


def test_variant_controller_with_clnsig(app, institute_obj, case_obj):
    ## GIVEN a populated database with a variant
    variant_obj = store.variant_collection.find_one({"clnsig": {"$exists": True}})
    assert variant_obj
    assert "clinsig_human" not in variant_obj
    category = "snv"
    with app.test_client() as client:
        resp = client.get(url_for("auto_login"))

        institute_id = institute_obj["_id"]
        case_name = case_obj["display_name"]

        var_id = variant_obj["_id"]

        ## WHEN fetching the variant from the controller
        data = variant(
            store,
            variant_id=var_id,
            institute_id=institute_id,
            case_name=case_name,
            add_other=True,
            get_overlapping=True,
            variant_type=category,
        )

    ## THEN assert the data is on correct format

    assert "clinsig_human" in data["variant"]
    assert data["variant"]["clinsig_human"] is not None


def test_variant_controller(app, institute_obj, case_obj, variant_obj):
    ## GIVEN a populated database with a variant
    category = "snv"
    with app.test_client() as client:
        resp = client.get(url_for("auto_login"))

        institute_id = institute_obj["_id"]
        case_name = case_obj["display_name"]

        var_id = variant_obj["_id"]

        ## WHEN fetching the variant from the controller
        data = variant(
            store,
            variant_id=var_id,
            institute_id=institute_id,
            case_name=case_name,
            add_other=True,
            get_overlapping=True,
            variant_type=category,
        )

    ## THEN assert the data is on correct format

    assert "overlapping_vars" in data


REVIEWER_URL = "http://reviewer.test"
STR_REPID = "HD_HTT"


class StrVariantStore:
    """Stand-in store that only knows the STR variant shown on the reviewer page."""

    def variant(self, variant_id):
        return {"_id": variant_id, "str_trid": STR_REPID}


def reviewer_case(*reviewers) -> dict:
    """Return a case with one individual per given reviewer dict (None for no reviewer data)."""
    individuals = []
    for number, reviewer in enumerate(reviewers):
        individual = {"individual_id": f"ind{number}", "display_name": f"Individual {number}"}
        if reviewer:
            individual["reviewer"] = reviewer
        individuals.append(individual)
    return {"individuals": individuals}


def reviewer_data(name: str, trgt: bool = False) -> dict:
    reviewer = {
        "alignment": f"/data/{name}.bam",
        "alignment_index": f"/data/{name}.bam.bai",
        "vcf": f"/data/{name}.vcf.gz",
        "catalog": "/data/catalog",
        "reference": "/data/reference.fasta",
    }
    if trgt:
        reviewer["trgt"] = True
    return reviewer


def echo_plot_request(request):
    """Answer a REViewer service request with an svg naming the endpoint, reads and plot type."""
    body = json.loads(request.body)
    endpoint = request.url.rsplit("/", 1)[-1]
    plot_type = body.get("plot_type", "default")
    return 200, {}, f"<svg>{endpoint} {body['reads']} {plot_type}</svg>"


@responses.activate
def test_str_variant_reviewer_trgt_waterfall(app, monkeypatch):
    # GIVEN a configured REViewer service
    monkeypatch.setitem(app.config, "SCOUT_REVIEWER_URL", REVIEWER_URL)
    for endpoint in ["trgt", "reviewer"]:
        responses.add_callback(
            responses.POST, f"{REVIEWER_URL}/{endpoint}", callback=echo_plot_request
        )

    # GIVEN a case with a TRGT individual, an ExpansionHunter individual and one without data
    case_obj = reviewer_case(reviewer_data("lr", trgt=True), reviewer_data("sr"), None)

    # WHEN collecting the STR reviewer page data
    with app.test_request_context():
        data = str_variant_reviewer(StrVariantStore(), case_obj, "variant_id")

    # THEN the TRGT individual gets an allele plot and a waterfall plot
    trgt_individual, reviewer_individual, no_data_individual = data["individuals"]
    assert str(trgt_individual["svg"]) == "<svg>trgt /data/lr.bam default</svg>"
    assert str(trgt_individual["waterfall_svg"]) == "<svg>trgt /data/lr.bam waterfall</svg>"

    # THEN the ExpansionHunter individual gets a REViewer plot, without a waterfall plot
    assert str(reviewer_individual["svg"]) == "<svg>reviewer /data/sr.bam default</svg>"
    assert "waterfall_svg" not in reviewer_individual

    # THEN the individual without reviewer data gets an empty plot
    assert str(no_data_individual["svg"]) == "<SVG></SVG>"
    assert "waterfall_svg" not in no_data_individual

    # THEN only the waterfall request asks for a plot type, and the requests are otherwise equal
    bodies = [json.loads(call.request.body) for call in responses.calls]
    assert len(bodies) == 3
    trgt_bodies = [body for body in bodies if body["reads"] == "/data/lr.bam"]
    waterfall_body = next(body for body in trgt_bodies if "plot_type" in body)
    allele_body = next(body for body in trgt_bodies if "plot_type" not in body)
    assert waterfall_body == {**allele_body, "plot_type": "waterfall"}
    assert allele_body == {
        "reads": "/data/lr.bam",
        "reads_index": "/data/lr.bam.bai",
        "vcf": "/data/lr.vcf.gz",
        "catalog": "/data/catalog",
        "reference": "/data/reference.fasta",
        "locus": STR_REPID,
    }


@responses.activate
def test_str_variant_reviewer_requests_plots_in_parallel(app, monkeypatch):
    # GIVEN a REViewer service that only answers once both plots of a TRGT individual are requested
    monkeypatch.setitem(app.config, "SCOUT_REVIEWER_URL", REVIEWER_URL)
    both_requested = threading.Barrier(2, timeout=5)

    def answer_when_both_requested(request):
        both_requested.wait()
        return echo_plot_request(request)

    responses.add_callback(
        responses.POST, f"{REVIEWER_URL}/trgt", callback=answer_when_both_requested
    )
    case_obj = reviewer_case(reviewer_data("lr", trgt=True))

    # WHEN collecting the STR reviewer page data
    with app.test_request_context():
        data = str_variant_reviewer(StrVariantStore(), case_obj, "variant_id")
        flashed = get_flashed_messages()

    # THEN both plots were returned, which only happens if the requests ran concurrently
    individual = data["individuals"][0]
    assert str(individual["svg"]) == "<svg>trgt /data/lr.bam default</svg>"
    assert str(individual["waterfall_svg"]) == "<svg>trgt /data/lr.bam waterfall</svg>"
    assert flashed == []


@responses.activate
def test_str_variant_reviewer_service_error(app, monkeypatch):
    # GIVEN a REViewer service that can't be reached
    monkeypatch.setitem(app.config, "SCOUT_REVIEWER_URL", REVIEWER_URL)
    responses.add(responses.POST, f"{REVIEWER_URL}/trgt", body=ConnectionError("service down"))
    case_obj = reviewer_case(reviewer_data("lr", trgt=True))

    # WHEN collecting the STR reviewer page data
    with app.test_request_context():
        data = str_variant_reviewer(StrVariantStore(), case_obj, "variant_id")
        flashed = get_flashed_messages()

    # THEN both plots are empty, and the error is shown to the user for each failed plot
    individual = data["individuals"][0]
    assert str(individual["svg"]) == "<SVG></SVG>"
    assert str(individual["waterfall_svg"]) == "<SVG></SVG>"
    assert flashed == [
        "Individual 0 plot: An error occurred while connecting to Scout-REViewer-Service: service down",
        "Individual 0 waterfall plot: An error occurred while connecting to Scout-REViewer-Service: service down",
    ]


@pytest.mark.parametrize(
    "status, body, message",
    [
        (
            500,
            {"detail": "trgt failed with exit code 1:\n[ERROR] - Unable to find locus HD_HTT"},
            "trgt failed with exit code 1:\n[ERROR] - Unable to find locus HD_HTT",
        ),
        (
            422,
            {"detail": [{"loc": ["body", "locus"], "msg": "Field required", "type": "missing"}]},
            "body.locus: Field required",
        ),
        (502, "<html>Bad Gateway</html>", "502 Bad Gateway"),
    ],
)
@responses.activate
def test_str_variant_reviewer_service_error_message(app, monkeypatch, status, body, message):
    # GIVEN a REViewer service that fails to make the plot, with an error message
    monkeypatch.setitem(app.config, "SCOUT_REVIEWER_URL", REVIEWER_URL)
    if isinstance(body, dict):
        responses.add(responses.POST, f"{REVIEWER_URL}/reviewer", json=body, status=status)
    else:
        responses.add(responses.POST, f"{REVIEWER_URL}/reviewer", body=body, status=status)
    case_obj = reviewer_case(reviewer_data("sr"))

    # WHEN collecting the STR reviewer page data
    with app.test_request_context():
        data = str_variant_reviewer(StrVariantStore(), case_obj, "variant_id")
        flashed = get_flashed_messages(with_categories=True)

    # THEN the plot is empty rather than the error response, and the service's message is shown
    assert str(data["individuals"][0]["svg"]) == "<SVG></SVG>"
    assert flashed == [
        ("warning", f"Individual 0 plot: Scout-REViewer-Service could not make the plot: {message}")
    ]


def test_variant_activity_events(adapter, institute_obj, case_obj):
    """Test that variant events get readable verbs, also for verbs without a description."""

    # GIVEN events for a variant, one with a known verb and one with an unknown verb
    for verb in ["manual_rank", "new_verb"]:
        adapter.event_collection.insert_one(
            {
                "institute": institute_obj["_id"],
                "case": case_obj["_id"],
                "variant_id": "a_variant_id",
                "category": "variant",
                "verb": verb,
                "created_at": datetime.datetime.now(),
            }
        )

    # WHEN collecting the variant activity
    events = variant_activity_events(adapter, institute_obj, case_obj, "a_variant_id")

    # THEN the verbs are readable
    assert sorted(event["verb"] for event in events) == [
        "did new_verb for",
        "updated manual rank for",
    ]


@pytest.mark.parametrize(
    "prefix, get_evaluations, class_map, key",
    [
        ("acmg", "get_evaluations_case_specific", ACMG_MAP, "acmg_classification"),
        ("ccv", "get_ccv_evaluations_case_specific", CCV_MAP, "ccv_classification"),
    ],
)
def test_clicking_classification_twice_removes_latest_evaluation(
    app, institute_obj, case_obj, variant_obj, prefix, get_evaluations, class_map, key
):
    """Clicking the same classification again removes its evaluation, and falls back on the
    previous evaluation if there is one, as deleting from the evaluations list does."""

    first, second = list(class_map.values())[:2]
    document_id = variant_obj["document_id"]
    update_url = url_for(
        "variant.variant_update",
        institute_id=institute_obj["internal_id"],
        case_name=case_obj["display_name"],
        variant_id=document_id,
    )

    with app.test_client() as client:
        client.get(url_for("auto_login"))

        # GIVEN a variant classified twice, so that it has two evaluations
        for classification in (first, second):
            client.post(update_url, data={key: classification})
        assert len(list(getattr(store, get_evaluations)(document_id))) == 2
        assert class_map[store.variant(document_id)[key]] == second

        # WHEN the latest classification is clicked again
        client.post(update_url, data={key: second})

        # THEN its evaluation is gone, and the variant is back at the previous classification
        assert len(list(getattr(store, get_evaluations)(document_id))) == 1
        assert class_map[store.variant(document_id)[key]] == first

        # WHEN the remaining classification is clicked again
        client.post(update_url, data={key: first})

        # THEN no evaluation is left, and the variant is not classified
        assert len(list(getattr(store, get_evaluations)(document_id))) == 0
        assert store.variant(document_id).get(key) is None

        # AND each removal was recorded in the case activity
        verb = prefix
        events = list(
            store.event_collection.find({"verb": verb, "variant_id": variant_obj["variant_id"]})
        )
        assert len(events) == 4
