import runpy
from pathlib import Path

import pytest
from flask import Flask
from werkzeug.middleware.proxy_fix import ProxyFix

from scout.server.app import (
    CHANJO_REPORT_PUBLIC_ENDPOINTS,
    create_app,
    register_request_hooks,
    validate_server_secret_key,
)


def test_app_explicit_config_replaces_defaults(tmp_path: Path, mocker) -> None:
    """The factory uses only the supplied file, preserving explicit None settings."""
    config_path = tmp_path / "config.py"
    config_path.write_text(
        "MONGO_DBNAME = 'custom'\nREMEMBER_COOKIE_NAME = None\nSESSION_TIMEOUT_MINUTES = 5\n"
    )
    mocker.patch("scout.server.app.configure_extensions")

    app = create_app(config_file=config_path, config={"TESTING": True, "MONGO_DBNAME": None})

    assert app.config["MONGO_DBNAME"] == "custom"
    assert app.config["REMEMBER_COOKIE_NAME"] is None
    assert "PHENOPACKET_API_URL" not in app.config
    assert "BOOTSTRAP_SERVE_LOCAL" not in app.config
    assert app.config["PERMANENT_SESSION_LIFETIME"].total_seconds() == 300


def test_app_no_config_uses_defaults(mocker) -> None:
    """Dictionary overrides do not prevent loading the bundled fallback file."""
    mocker.patch("scout.server.app.configure_extensions")

    app = create_app(config={"TESTING": True, "MONGO_DBNAME": "override"})

    assert app.config["MONGO_DBNAME"] == "override"
    assert app.config["REMEMBER_COOKIE_NAME"] == "scout_remember_me"
    assert [hook.__name__ for hook in app.before_request_funcs[None]] == [
        "check_user",
        "log_users_activity",
    ]


@pytest.mark.parametrize("secret_key", [None, "this is not secret..."])
def test_validate_server_secret_key_rejects_missing_or_default(secret_key: str | None) -> None:
    """Production web startup must not use a missing or bundled session secret."""
    with pytest.raises(ValueError, match="Set a unique SECRET_KEY"):
        validate_server_secret_key({"SECRET_KEY": secret_key})


@pytest.mark.parametrize("mode", ["DEBUG", "TESTING", "SCOUT_DEMO"])
def test_validate_server_secret_key_allows_nonproduction_modes(mode: str) -> None:
    """Debug, test, and demo instances may use the bundled development key."""
    validate_server_secret_key({"SECRET_KEY": "this is not secret...", mode: True})


def test_create_app_checks_secret_before_configuring_extensions(mocker) -> None:
    """Validate the key before initializing extensions or registering routes."""
    configure_extensions = mocker.patch("scout.server.app.configure_extensions")

    with pytest.raises(ValueError, match="Set a unique SECRET_KEY"):
        create_app(config={"SECRET_KEY": "this is not secret..."}, validate_secret_key=True)

    configure_extensions.assert_not_called()


@pytest.mark.parametrize(
    ("endpoint", "is_public", "login_disabled", "authenticated", "redirected"),
    [
        ("protected", False, False, False, True),
        ("protected", False, False, True, False),
        ("protected", False, True, False, False),
        ("public.index", True, False, False, False),
        ("static", False, False, False, False),
        ("report.report_body", False, False, False, False),
    ],
)
def test_request_hooks_authentication(
    mocker,
    endpoint: str,
    is_public: bool,
    login_disabled: bool,
    authenticated: bool,
    redirected: bool,
) -> None:
    """Keep redirects and public endpoint exemptions unchanged after extracting hooks."""
    app = Flask("test-hooks", static_folder=None)
    app.config["LOGIN_DISABLED"] = login_disabled

    def view() -> str:
        return "OK"

    view.is_public = is_public
    app.add_url_rule("/target", endpoint=endpoint, view_func=view)
    if endpoint != "public.index":
        app.add_url_rule("/", endpoint="public.index", view_func=view)
    mocker.patch("scout.server.app.current_user").is_authenticated = authenticated
    register_request_hooks(app)

    response = app.test_client().get("/target")

    assert response.status_code == (302 if redirected else 200)
    if redirected:
        assert response.location == "/"


@pytest.mark.parametrize("config_path", [None, "/example/config.py"])
def test_auto_config_selection(config_path: str | None, monkeypatch, mocker) -> None:
    """WSGI startup supports both an explicit SCOUT_CONFIG and the bundled fallback."""
    if config_path is None:
        monkeypatch.delenv("SCOUT_CONFIG", raising=False)
    else:
        monkeypatch.setenv("SCOUT_CONFIG", config_path)
    app = Flask("test-auto")
    factory = mocker.patch("scout.server.app.create_app", return_value=app)

    result = runpy.run_module("scout.server.auto")

    factory.assert_called_once_with(config_file=config_path, validate_secret_key=True)
    assert result["app"] is app
    assert isinstance(app.wsgi_app, ProxyFix)


def test_app_human_longint_filter_non_numeric_str(mock_app):
    """Test template filter human_longint when the provided string is 'inf'."""
    assert "human_longint" in mock_app.jinja_env.filters.keys()
    assert mock_app.jinja_env.filters["human_longint"]("inf") == "inf"


def test_app_human_longint_filter_str(mock_app):
    """Test template filter human_longint when the provided string represents a long number."""
    assert "human_longint" in mock_app.jinja_env.filters.keys()
    assert mock_app.jinja_env.filters["human_longint"]("100000") == "100&thinsp;000"


def test_app_human_longint_filter_number(mock_app):
    """Test template filter human_longint with a long integer."""
    assert "human_longint" in mock_app.jinja_env.filters.keys()
    assert mock_app.jinja_env.filters["human_longint"](100000) == "100&thinsp;000"


def test_app_url_args_filter(mock_app):
    """Test the template filter with a URL to parse."""
    # GIVEN a URL as it would be saved in events collection
    url = "/cust000/643594/sv/variants?category=sv&display_name=SVs_clinical&page=1&variant_type=clinical&gene_panels=panel1&_id=65645ef376be6591e1f72cf3"

    # THEN url_args filter should parse and return the link query arguments as a dictionary:
    parsed_url: dict = mock_app.jinja_env.filters["url_args"](url)
    assert isinstance(parsed_url, dict)
    assert parsed_url["category"]
    assert parsed_url["variant_type"]


def test_app_chanjo_report_body_endpoint_is_public():
    """Test that the coverage report body can be requested without a user session, as Scout does
    when it builds the case PDF report. Otherwise the login page is pasted into the PDF."""
    # GIVEN the endpoints of chanjo-report that Scout is allowed to call without logging in
    # THEN the body endpoint used for the PDF report is one of them, next to the report endpoint
    assert "report.report_body" in CHANJO_REPORT_PUBLIC_ENDPOINTS
    assert "report.report" in CHANJO_REPORT_PUBLIC_ENDPOINTS
