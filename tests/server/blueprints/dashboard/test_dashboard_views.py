# -*- coding: utf-8 -*-
import logging

from flask import url_for
from flask_login import current_user

from scout.server.blueprints.login.models import LoginUser

# from urllib.request import urlopen


log = logging.getLogger(__name__)


def test_dashboard(app, user_obj, institute_obj):
    # GIVEN an initialized client
    # GIVEN a valid user and institute

    with app.test_client() as client:
        # GIVEN that the user could be logged in
        resp = client.get(url_for("auto_login"))
        assert resp.status_code == 200

        our_current_user = current_user.name
        log.debug("Current user %s", our_current_user)
        log.debug("Current user institutes {}".format(current_user.institutes))

        # WHEN accessing the dashboard page
        resp = client.get(url_for("dashboard.index", institute_id=institute_obj["internal_id"]))

        # THEN it should return a page
        assert resp.status_code == 200


def test_dashboard_case_flow(app, institute_obj):
    """Test the dashboard page with statistics for a time period."""

    # GIVEN an initialized client with a logged user
    with app.test_client() as client:
        client.get(url_for("auto_login"))

        # WHEN searching the cases of an institute loaded during the last 12 months
        resp = client.post(
            url_for("dashboard.index"),
            data={"search_institute": institute_obj["internal_id"], "search_period": "12"},
        )

        # THEN the page shows the case flow and the case statistics
        assert resp.status_code == 200
        html = resp.data.decode()
        assert "Case flow" in html
        assert "last 12 months" in html
        assert 'id="ngsType"' in html


def test_dashboard_forbidden_institute(app):
    """Test that the dashboard doesn't show statistics of institutes the user can't access."""

    # GIVEN an initialized client with a logged user
    with app.test_client() as client:
        client.get(url_for("auto_login"))

        # WHEN searching the cases of another institute
        resp = client.post(url_for("dashboard.index"), data={"search_institute": "cust999"})

        # THEN no statistics are shown
        assert resp.status_code == 200
        assert "Case flow" not in resp.data.decode()
        assert 'id="ngsType"' not in resp.data.decode()
