# -*- coding: utf-8 -*-
import json
import re

import requests
import responses
from bson.objectid import ObjectId
from flask import url_for
from flask_login import login_user

from scout.constants import HUMAN_REFERENCE
from scout.constants.igv_tracks import HG38CYTOBAND_URL, PEXT_MEAN_TRACK_NAME
from scout.resources import cytobands_38_path
from scout.server.app import create_app
from scout.server.blueprints.alignviewers.views import REMOTE_CORS_CACHE_SECONDS
from scout.server.blueprints.login.models import LoginUser
from scout.server.extensions import config_igv_tracks, store
from scout.utils.broad_liftover_client import LIFTOVER_URL


def test_remote_static_no_auth(app, case_obj, institute_obj):
    """Test endpoint that serves alignment files as non-logged user"""
    # GIVEN a running demo app
    with app.test_client() as client:
        # GIVEN that user is not logged in
        resp = client.get(
            url_for(
                "alignviewers.remote_static",
                file="../demo/ACC5963A1_lanes_1234_star_sorted_sj_filtered_sorted.bed.gz",
                case_name=case_obj["display_name"],
                institute_id=institute_obj["_id"],
            )
        )
        # THEN endpoint should return unauthorized (401)
        assert resp.status_code == 401


def test_remote_static_not_in_session(app, case_obj, institute_obj):
    """Test endpoint that serves alignment files that are not saved in the session"""

    # GIVEN a running demo app
    with app.test_client() as client:
        # GIVEN that user is logged in
        client.get(url_for("auto_login"))
        # If requested file is not authorized
        resp = client.get(
            url_for(
                "alignviewers.remote_static",
                file="config.py",
                case_name=case_obj["display_name"],
                institute_id=institute_obj["_id"],
            )
        )
        # THEN endpoint should return forbidden (401)
        assert resp.status_code == 403


def test_remote_static(app, institute_obj):
    """Test endpoint that serves files as a logged user"""
    # GIVEN a file on a case

    # GIVEN a running demo app
    with app.test_client() as client:
        # GIVEN that user is logged in
        client.get(url_for("auto_login"))
        case_obj = store.case_collection.find_one()
        institute_id = case_obj["owner"]
        file = case_obj["individuals"][0]["splice_junctions_bed"]

        # THEN the resource should be available to the user
        resp = client.get(
            url_for(
                "alignviewers.remote_static",
                file=file,
                case_name=case_obj["display_name"],
                institute_id=institute_id,
            )
        )
        assert resp.status_code == 200


def test_remote_static_group_case_file(app):
    """Test that an alignment file of another case in the same case group is served,
    and not served when the cases are not grouped."""

    with app.test_client() as client:
        # GIVEN a logged in user
        client.get(url_for("auto_login"))
        case_obj = store.case_collection.find_one()
        file = case_obj["individuals"][0]["splice_junctions_bed"]

        # GIVEN another case with the file as an individual track
        other_case = {
            "_id": "other_case",
            "display_name": "other_case",
            "owner": case_obj["owner"],
            "collaborators": case_obj["collaborators"],
            "individuals": [{"individual_id": "other_ind", "rhocall_bed": file}],
        }
        store.case_collection.insert_one(other_case)
        # GIVEN that the case's own tracks don't include the file
        store.case_collection.update_one(
            {"_id": case_obj["_id"]},
            {"$unset": {"individuals.$[].splice_junctions_bed": ""}},
        )
        url = url_for(
            "alignviewers.remote_static",
            file=file,
            case_name=case_obj["display_name"],
            institute_id=case_obj["owner"],
        )

        # WHEN the cases are not grouped, THEN the file is forbidden
        assert client.get(url).status_code == 403

        # WHEN the cases are in the same group, THEN the file is served
        group_id = ObjectId()
        store.case_collection.update_many(
            {"_id": {"$in": [case_obj["_id"], "other_case"]}}, {"$set": {"group": [group_id]}}
        )
        assert client.get(url).status_code == 200


def test_remote_static_custom_reference_file(app, monkeypatch):
    """Test that a local reference file from the CUSTOM_REFERENCE config is served to a logged user"""

    # GIVEN a custom reference with a local cytoband file
    references = dict(
        HUMAN_REFERENCE, **{"38": dict(HUMAN_REFERENCE["38"], cytobandURL=cytobands_38_path)}
    )
    monkeypatch.setattr(config_igv_tracks, "custom_reference", references, raising=False)

    with app.test_client() as client:
        # GIVEN a logged in user
        client.get(url_for("auto_login"))
        case_obj = store.case_collection.find_one()

        # WHEN requesting the cytoband file
        resp = client.get(
            url_for(
                "alignviewers.remote_static",
                file=cytobands_38_path,
                case_name=case_obj["display_name"],
                institute_id=case_obj["owner"],
            )
        )

        # THEN it should be served as it is on disk
        assert resp.status_code == 200
        with open(cytobands_38_path, "rb") as cytoband_file:
            assert resp.data == cytoband_file.read()


def test_remote_cors_wrong_resource(app):
    """Test endpoint that serves as a proxy to the actual remote track on the cloud"""
    # GIVEN a resource not authorized
    an_url = "http://google.com"

    # GIVEN a running demo app
    with app.test_client() as client:
        # GIVEN that the user could be logged in
        resp = client.get(url_for("auto_login"))

        # WHEN the remote cors endpoint is invoked with an url
        resp = client.get(url_for("alignviewers.remote_cors", remote_url=an_url))

        # THEN it should return forbidden (403)
        assert resp.status_code == 403


@responses.activate
def test_remote_cors_remote_unavailable(app):
    """Test that the proxy answers with a bad gateway error when the remote host can't be reached"""

    # GIVEN a default reference file whose host refuses the connection
    responses.add(
        responses.GET,
        HG38CYTOBAND_URL,
        body=requests.exceptions.ConnectionError("Connection refused"),
    )

    with app.test_client() as client:
        # GIVEN a logged in user
        client.get(url_for("auto_login"))

        # WHEN the remote cors endpoint is invoked with that file
        resp = client.get(url_for("alignviewers.remote_cors", remote_url=HG38CYTOBAND_URL))

        # THEN it should return bad gateway (502) rather than fail with a server error
        assert resp.status_code == 502


@responses.activate
def test_remote_cors_forwarded_headers(app):
    """Test that the proxy passes on only the byte range and cache headers, and no cookies, either way"""

    # GIVEN a default reference file whose host answers a range request and sets a cookie
    responses.add(
        responses.GET,
        HG38CYTOBAND_URL,
        body=b"chr1",
        status=206,
        headers={"Content-Range": "bytes 0-3/100", "Set-Cookie": "remote_session=abc"},
    )

    with app.test_client() as client:
        # GIVEN a logged in user, with a Scout session cookie
        client.get(url_for("auto_login"))

        # WHEN the remote cors endpoint is invoked twice with that file, a range and credentials
        for _ in range(2):
            resp = client.get(
                url_for("alignviewers.remote_cors", remote_url=HG38CYTOBAND_URL),
                headers={"Range": "bytes=0-3", "Authorization": "Bearer a-token"},
            )

    # THEN the remote host gets the range
    for call in responses.calls:
        sent_headers = call.request.headers
        assert sent_headers["Range"] == "bytes=0-3"
        # BUT no credentials: neither the Scout cookies, the remote host's own cookie nor Authorization
        assert "Cookie" not in sent_headers
        assert "Authorization" not in sent_headers
        # AND it is asked for the file as it is, by a client named Scout
        assert sent_headers["Accept-Encoding"] == "identity"
        assert sent_headers["User-Agent"].startswith("Scout/")

    # THEN the browser gets the partial content, without the remote host's cookie
    assert resp.status_code == 206
    assert resp.data == b"chr1"
    assert resp.headers["Content-Range"] == "bytes 0-3/100"
    assert "Set-Cookie" not in resp.headers


@responses.activate
def test_remote_cors_options_answered_locally(app):
    """Test that an OPTIONS request to the proxy is answered by Scout, not passed on to the remote host"""

    with app.test_client() as client:
        # GIVEN a logged in user
        client.get(url_for("auto_login"))

        # WHEN the remote cors endpoint gets an OPTIONS request for a default reference file
        resp = client.options(url_for("alignviewers.remote_cors", remote_url=HG38CYTOBAND_URL))

    # THEN Scout answers it
    assert resp.status_code == 200
    assert "GET" in resp.headers["Allow"]
    # AND the remote host is not contacted
    assert len(responses.calls) == 0


@responses.activate
def test_remote_cors_common_track_cacheable(app):
    """Test that a successful response for a common reference file may be cached"""

    # GIVEN a default reference file that can be fetched
    responses.add(
        responses.GET,
        HG38CYTOBAND_URL,
        body=b"cytobands",
        status=200,
        headers={"Cache-Control": "no-cache"},
    )

    with app.test_client() as client:
        client.get(url_for("auto_login"))

        # WHEN the remote cors endpoint is invoked with that file
        resp = client.get(url_for("alignviewers.remote_cors", remote_url=HG38CYTOBAND_URL))

        # THEN it should be successful, with a single public Cache-Control header
        assert resp.status_code == 200
        assert resp.headers.getlist("Cache-Control") == [
            f"public, max-age={REMOTE_CORS_CACHE_SECONDS}"
        ]


@responses.activate
def test_remote_cors_error_not_cacheable(app):
    """Test that an error response for a common reference file is not marked as cacheable"""

    # GIVEN a default reference file that the remote host answers with an error for
    responses.add(responses.GET, HG38CYTOBAND_URL, body=b"", status=503)

    with app.test_client() as client:
        client.get(url_for("auto_login"))

        # WHEN the remote cors endpoint is invoked with that file
        resp = client.get(url_for("alignviewers.remote_cors", remote_url=HG38CYTOBAND_URL))

        # THEN the error is passed on without a public Cache-Control header
        assert resp.status_code == 503
        assert "public" not in resp.headers.get("Cache-Control", "")


def test_remote_cors(real_database_name, user_obj):
    """Test endpoint that serves as a proxy to the actual remote track on the cloud"""

    # GIVEN an igv track on the cloud
    # GIVEN app config settings with this custom remote track
    TRACK_NAME = "A custom remote track"
    TRACK_URL = "https://s3-eu-west-1.amazonaws.com/pfigshare-u-files/25777460/GRCh37.variant_call.clinical.pathogenic_or_likely_pathogenic.vcf.gz.tbi"
    TRACK_BUILD = "37"
    track = {
        "name": TRACK_NAME,
        "type": "annotation",
        "format": "bigbed",
        "build": TRACK_BUILD,
        "url": TRACK_URL,
    }

    config = {
        "CUSTOM_IGV_TRACKS": [{"tracks": [track]}],
        "TESTING": True,
        "SERVER_NAME": "test",
        "DEBUG": True,
        "MONGO_DBNAME": real_database_name,
        "DEBUG_TB_ENABLED": False,
        "LOGIN_DISABLED": True,
        "WTF_CSRF_ENABLED": False,
    }

    # THEN the initialized app should create a config_igv_tracks extension
    igv_track_app = create_app(config=config)

    @igv_track_app.route("/auto_login")
    def auto_login():
        user_inst = LoginUser(user_obj)
        assert login_user(user_inst, remember=True)
        return "ok"

    with igv_track_app.test_client() as client:
        # GIVEN that the user could be logged in
        with igv_track_app.app_context():
            client.get(url_for("auto_login"))

            # WHEN a given track is configured for remote CORS
            assert config_igv_tracks.tracks[TRACK_BUILD][0]["url"] == TRACK_URL

            # WHEN the remote cors endpoint is invoked with that track
            resp = client.get(
                url_for(
                    "alignviewers.remote_cors",
                    remote_url=TRACK_URL,
                )
            )

            # THEN response should be successful
            assert resp.status_code == 200

            # THEN the configured track may be cached, as it is the same for all users
            assert resp.headers["Cache-Control"] == f"public, max-age={REMOTE_CORS_CACHE_SECONDS}"


def test_igv_not_authorized(app, user_obj, case_obj, variant_obj):
    """Test view requests and produces igv alignments, when the user dosn't have access to the case"""

    # GIVEN an initialized app
    with app.test_client() as client:
        # GIVEN that the user is logged in but not authorized to see the page
        client.get(url_for("auto_login_not_authorized"))

        # WHEN the igv endpoint is invoked with the right parameters
        resp = client.get(
            url_for(
                "alignviewers.igv",
                institute_id=case_obj["owner"],
                case_name=case_obj["display_name"],
                variant_id=variant_obj["_id"],
            )
        )

        # THEN the response should be "not authorized" (403)
        assert resp.status_code == 403


def test_igv_authorized(app, user_obj, case_obj, variant_obj):
    """Test view requests and produces igv alignments, when the user has access to the case"""

    # GIVEN an initialized app
    with app.test_client() as client:
        # GIVEN that the user is logged in
        client.get(url_for("auto_login"))

        # WHEN the igv endpoint is invoked with the right parameters
        resp = client.get(
            url_for(
                "alignviewers.igv",
                institute_id=case_obj["owner"],
                case_name=case_obj["display_name"],
                variant_id=variant_obj["_id"],
            )
        )

        # THEN the response should be a valid HTML page
        assert resp.status_code == 200

        # AND the gnomAD pext mean track is shown on a fixed 0-1 scale
        html = resp.data.decode()
        assert "gnomAD pext mean" in html
        assert "autoscale: false" in html
        assert 'color: "rgb(0, 90, 160)"' in html


def test_igv_config_track_replaces_built_in(app, case_obj, variant_obj, monkeypatch):
    """Test that a config track replacing a built-in track keeps its display settings and place"""

    # GIVEN a config custom track named like the built-in pext mean track, with display settings
    local_pext = {
        "name": PEXT_MEAN_TRACK_NAME,
        "type": "wig",
        "format": "bigwig",
        "url": "/local/path/mean_proportion.bw",
        "sourceType": "file",
        "displayMode": "SQUISHED",
        "visibilityWindow": 300000,
    }
    monkeypatch.setattr(
        config_igv_tracks, "tracks", {"37": [local_pext], "38": [local_pext]}, raising=False
    )

    with app.test_client() as client:
        # GIVEN a logged in user
        client.get(url_for("auto_login"))

        # WHEN the igv page is shown
        resp = client.get(
            url_for(
                "alignviewers.igv",
                institute_id=case_obj["owner"],
                case_name=case_obj["display_name"],
                variant_id=variant_obj["_id"],
            )
        )

    # THEN the track is shown once, from the local file
    assert resp.status_code == 200
    html = resp.data.decode()
    assert html.count(f'name: "{PEXT_MEAN_TRACK_NAME}"') == 1
    track = html[html.index(f'name: "{PEXT_MEAN_TRACK_NAME}"') :].split("},", 1)[0]
    assert "remote/static" in track
    # THEN with its display settings, among the built-in tracks
    assert 'sourceType: "file"' in track
    assert 'displayMode: "SQUISHED"' in track
    assert "visibilityWindow: 300000" in track
    assert "order: Number.MIN_VALUE" in track


@responses.activate
def test_sashimi_igv(app, user_obj, case_obj, variant_obj, broad_ucsc_liftover_response):
    """Test view requests and produces igv alignments, when the user has access to the case"""

    # GIVEN a mocked response from the Ensembl liftover service
    chromosome = variant_obj["chromosome"]
    position = variant_obj["position"]
    # GIVEN a patched response from the liftover tool
    url = f"{LIFTOVER_URL}/?hg=hg19-to-hg38&format=interval&chrom={chromosome}&start={position}&end={position}"
    responses.add(
        responses.GET,
        url,
        json=broad_ucsc_liftover_response,
        status=200,
    )

    # GIVEN an initialized app
    with app.test_client() as client:
        # GIVEN that the user is logged in
        client.get(url_for("auto_login"))

        # WHEN the igv endpoint is invoked with the right parameters
        resp = client.get(
            url_for(
                "alignviewers.sashimi_igv",
                institute_id=case_obj["owner"],
                case_name=case_obj["display_name"],
                variant_id=variant_obj["_id"],
            )
        )

        # THEN the response should be a valid HTML page
        assert resp.status_code == 200


def test_sashimi_igv_gene_tracks_are_json(app, case_obj):
    """Test that the splice junction viewer passes the common tracks to JavaScript as JSON, so that
    boolean track settings such as autoscale do not break the page"""

    # GIVEN an initialized app
    with app.test_client() as client:
        # GIVEN that the user is logged in, with the default tracks, which include the gnomAD pext
        # track with autoscale set to False
        client.get(url_for("auto_login"))

        # WHEN the splice junction viewer is opened from the case page
        resp = client.get(
            url_for(
                "alignviewers.sashimi_igv",
                institute_id=case_obj["owner"],
                case_name=case_obj["display_name"],
            )
        )
        assert resp.status_code == 200

        # THEN the tracks given to getGeneTrack should be valid JSON, not Python literals
        tracks_arg = re.search(r"getGeneTrack\((.*)\);", resp.get_data(as_text=True)).group(1)
        tracks = json.loads(tracks_arg)
        pext_track = next(track for track in tracks if track["name"] == PEXT_MEAN_TRACK_NAME)
        assert pext_track["autoscale"] is False
