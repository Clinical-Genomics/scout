# -*- coding: utf-8 -*-
import logging
from http.cookiejar import DefaultCookiePolicy

import requests
from flask import (
    Blueprint,
    Response,
    abort,
    render_template,
    request,
)
from flask_login import current_user
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

from scout import __version__
from scout.server.extensions import store
from scout.server.utils import institute_and_case

from . import controllers
from .partial import send_file_partial

alignviewers_bp = Blueprint(
    "alignviewers",
    __name__,
    template_folder="templates",
    static_folder="static",
    static_url_path="/alignviewers/static",
)

LOG = logging.getLogger(__name__)

# Case fields used to authorize the files that remote_static serves
REMOTE_STATIC_CASE_PROJECTION = {"individuals": 1, "group": 1}

# Seconds to wait for a remote IGV resource to connect, and then between bytes of its response
REMOTE_CORS_TIMEOUT = (10, 60)
# Connections kept open per remote host and worker process. Each thread uses at most one at a time,
# so this covers up to 20 gunicorn threads per worker; beyond that, extra connections are closed after use
REMOTE_CORS_POOL_SIZE = 20
# Seconds that browsers and shared proxies may cache successful responses for remote IGV resources
REMOTE_CORS_CACHE_SECONDS = 86400
# Request headers that igv.js needs passed on to the remote host: byte ranges and cache validation.
# Nothing else, in particular not the Scout session cookie or any Authorization header
REMOTE_CORS_FORWARDED_HEADERS = ("Range", "If-Range", "If-None-Match", "If-Modified-Since")
# Response headers not passed back to the browser.
# Set-Cookie would set the remote host's cookies on Scout's domain
REMOTE_CORS_EXCLUDED_RESPONSE_HEADERS = (
    "content-encoding",
    "content-length",
    "transfer-encoding",
    "connection",
    "set-cookie",
)


def _remote_cors_session() -> requests.Session:
    """A session shared by all proxied requests, reusing connections to the remote hosts.
    It keeps no cookies, so that nothing a remote host sets is sent on behalf of another user.
    It retries a GET once if the connection fails, e.g. when a host refuses one connection of many
    or closes an idle kept-alive connection as it is reused.
    It names Scout as the client, and asks for files as they are: decompressing a gzip encoded
    response would break byte ranges.
    """
    session = requests.Session()
    session.cookies.set_policy(DefaultCookiePolicy(allowed_domains=[]))
    session.headers.update(
        {
            "User-Agent": f"Scout/{__version__} (+https://github.com/Clinical-Genomics/scout)",
            "Accept-Encoding": "identity",
        }
    )
    retries = Retry(total=1, connect=1, read=1, status=0, other=0)
    adapter = HTTPAdapter(max_retries=retries, pool_maxsize=REMOTE_CORS_POOL_SIZE)
    session.mount("https://", adapter)
    session.mount("http://", adapter)
    return session


REMOTE_CORS_SESSION = _remote_cors_session()


@alignviewers_bp.route("/remote/cors/<path:remote_url>", methods=["GET"])
def remote_cors(remote_url):
    """Proxy a remote URL.
    Useful to e.g. eliminate CORS issues when the remote site does not
        communicate CORS headers well, as in cloud tracks on figshare for IGV.js.

    Only common and admin configured tracks and references are proxied, and they are the same for
    all users. Successful responses are therefore sent with a public Cache-Control header, so that
    browsers and shared proxies may cache them. "public" is intended: shared proxies may serve
    these without a login, as they are not case or user specific.

    Based on code from answers to this thread:
        https://stackoverflow.com/questions/6656363/proxying-to-another-web-service-with-flask/
    """
    # Check that user is logged in
    if current_user.is_authenticated is False:
        LOG.warning("Unauthenticated user requesting resource via remote_static")
        return abort(401)

    # And that the remote resource is among user tracks
    if (
        controllers.authorize_common_tracks(remote_url) is False
        and controllers.authorize_config_custom_tracks(remote_url) is False
        and controllers.authorize_config_custom_reference(remote_url) is False
    ):
        LOG.warning("Unauthorized file requested for authenticated user via remote_static")
        return abort(403)

    try:
        resp = REMOTE_CORS_SESSION.request(
            method=request.method,
            url=remote_url,
            headers={
                name: value
                for name in REMOTE_CORS_FORWARDED_HEADERS
                if (value := request.headers.get(name)) is not None
            },
            allow_redirects=True,
            timeout=REMOTE_CORS_TIMEOUT,
        )
    except requests.RequestException as error:
        LOG.warning(f"Could not fetch remote IGV resource {remote_url}: {type(error).__name__}")
        return abort(502)

    headers = [
        (name, value)
        for (name, value) in resp.raw.headers.items()
        if name.lower() not in REMOTE_CORS_EXCLUDED_RESPONSE_HEADERS
    ]

    if resp.status_code in (200, 206):
        headers = [(name, value) for (name, value) in headers if name.lower() != "cache-control"]
        headers.append(("Cache-Control", f"public, max-age={REMOTE_CORS_CACHE_SECONDS}"))

    response = Response(resp.content, resp.status_code, headers)
    return response


@alignviewers_bp.route("/remote/static", methods=["OPTIONS", "GET"])
def remote_static():
    """Stream *large* static files with special requirements.

    IGV requests alignment files in many byte ranges, so only the case fields needed to
    authorize the file are fetched.
    """
    file_path = request.args.get("file", default=".", type=str)
    institute_id = request.args.get("institute_id", default=".", type=str)
    case_name = request.args.get("case_name", default=".", type=str)

    # Check that user is logged in
    if current_user.is_authenticated is False:
        LOG.warning("Unauthenticated user requesting resource via remote_static")
        return abort(401)

    # Ensure the user really has access to this case's tracks by
    # retrieving case (only allowed if user has access)
    _, case_obj = institute_and_case(
        store, institute_id, case_name, case_projection=REMOTE_STATIC_CASE_PROJECTION
    )

    if controllers.authorize_case_tracks(file_path, case_obj) is False:
        return abort(403)

    range_header = request.headers.get("Range", None)
    if not range_header and (file_path.endswith(".bam") or file_path.endswith(".cram")):
        return abort(500)

    new_resp = send_file_partial(file_path)
    return new_resp


@alignviewers_bp.route(
    "/<institute_id>/<case_name>/igv-splice-junctions", methods=["GET"]
)  # from case page
@alignviewers_bp.route(
    "/<institute_id>/<case_name>/<variant_id>/igv-splice-junctions", methods=["GET"]
)
@alignviewers_bp.route(
    "/<institute_id>/<case_name>/outliers/<omics_variant_id>/igv-splice-junctions", methods=["GET"]
)
def sashimi_igv(
    institute_id: str,
    case_name: str,
    variant_id: str | None = None,
    omics_variant_id: str | None = None,
):
    """Visualize splice junctions on igv.js sashimi-like viewer for one or more individuals of a case.
    wiki: https://github.com/igvteam/igv.js/wiki/Splice-Junctions
    """
    _, case_obj = institute_and_case(
        store, institute_id, case_name
    )  # This function takes care of checking if user is authorized to see resource

    display_obj = controllers.make_sashimi_tracks(case_obj, variant_id, omics_variant_id)

    response = Response(render_template("alignviewers/igv_sashimi_viewer.html", **display_obj))

    return response


@alignviewers_bp.route("/<institute_id>/<case_name>/igv", methods=["GET"])  # from case page
@alignviewers_bp.route(
    "/<institute_id>/<case_name>/<variant_id>/igv", methods=["GET"]
)  # from SNV and STR variant page
@alignviewers_bp.route(
    "/<institute_id>/<case_name>/outliers/<omics_variant_id>/igv", methods=["GET"]
)  # from omics outliers variant page
@alignviewers_bp.route(
    "/<institute_id>/<case_name>/<variant_id>/<chrom>/<start>/<stop>/igv", methods=["GET"]
)  # from SV variant page, where you have to pass breakpoints coordinates
@alignviewers_bp.route(
    "/<institute_id>/<case_name>/<variant_id>/<chrom>/<start>/<end_chrom>/<stop>/igv",
    methods=["GET"],
)  # from SV variant page BND, where you have to pass breakpoints coordinates and end chromosome
@alignviewers_bp.route(
    "/<institute_id>/<case_name>/<chrom>/<start>/<stop>/igv", methods=["GET"]
)  # from SMN variant page
def igv(
    institute_id: str,
    case_name: str,
    variant_id: str | None = None,
    omics_variant_id: str | None = None,
    chrom: str | None = None,
    end_chrom: str | None = None,
    start: int | None = None,
    stop: int | None = None,
) -> Response:
    """Visualize BAM alignments using igv.js (https://github.com/igvteam/igv.js)."""
    _, case_obj = institute_and_case(
        store, institute_id, case_name
    )  # This function takes care of checking if user is authorized to see resource

    display_obj = controllers.make_igv_tracks(
        case_obj,
        variant_id,
        chrom,
        start,
        stop,
        end_chrom=end_chrom,
        omics_variant_id=omics_variant_id,
    )

    response = Response(render_template("alignviewers/igv_viewer.html", **display_obj))
    return response
