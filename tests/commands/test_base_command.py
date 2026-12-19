from pathlib import Path

import pytest
from click.testing import CliRunner

from scout import __version__
from scout.commands import base, cli


# Coherence check for cli
def test_base_cmd():
    # Create a test CLI runner
    runner = CliRunner()
    assert runner

    # test the CLI base, no arguments provided
    result = runner.invoke(cli)
    assert result.exit_code == 0
    # Info level should be LOG:ed by default
    assert "Running scout version" in result.output

    # test the cli with a different loglevel that DEBUG
    result = runner.invoke(cli, ["--loglevel", "WARNING"])
    assert result.exit_code == 0
    # debug message should NOT be printed
    assert "Debug logging enabled." not in result.output

    # test the cli with -v (version) option
    result = runner.invoke(cli, ["--version"])
    assert result.exit_code == 0
    assert __version__ in result.output

    # test the cli with --demo option
    result = runner.invoke(cli, ["--demo"])
    assert result.exit_code == 0
    assert "Demo mode - database name is: scout-demo" in result.output


@pytest.mark.parametrize("option", ["-f", "--flask-config"])
@pytest.mark.parametrize("override", [[], ["--mongodb", "cli-db"], ["--demo"]])
def test_base_cmd_python_config(tmp_path: Path, mocker, option: str, override: list[str]) -> None:
    """CLI startup reads one Python file and retains database and demo overrides."""
    config_path = tmp_path / "config.py"
    config_path.write_text("MONGO_DBNAME = 'custom'\nOMIM_API_KEY = 'test-key'\n")
    mocker.patch("scout.server.app.configure_extensions")
    factory = mocker.spy(base, "create_app")

    result = CliRunner().invoke(cli, [option, str(config_path), *override])

    assert result.exit_code == 0, result.output
    assert factory.call_count == 1
    app = factory.spy_return
    expected_database = "scout-demo" if "--demo" in override else "cli-db" if override else "custom"
    assert app.config["MONGO_DBNAME"] == expected_database
    assert app.config["SCOUT_DEMO"] is ("--demo" in override)
    assert app.config["OMIM_API_KEY"] == "test-key"
    assert "PHENOPACKET_API_URL" not in app.config


def test_base_cmd_rejects_legacy_config(tmp_path: Path) -> None:
    """Remove the old YAML config option from CLI startup."""
    config_path = tmp_path / "config.yaml"
    config_path.write_text("mongodb: custom\n")

    result = CliRunner().invoke(cli, ["--config", str(config_path)])

    assert result.exit_code != 0
    assert "No such option" in result.output
    assert "--config" in result.output


@pytest.mark.parametrize(
    ("filename", "content", "message"),
    [
        ("config.yaml", "mongodb: custom\n", "YAML server configuration is no longer supported"),
        ("config.py", "MONGO_DBNAME =\n", "invalid syntax"),
    ],
)
def test_base_cmd_invalid_config(tmp_path: Path, filename: str, content: str, message: str) -> None:
    """Invalid startup configs fail with a visible CLI error, without a fallback."""
    config_path = tmp_path / filename
    config_path.write_text(content)

    result = CliRunner().invoke(cli, ["--flask-config", str(config_path)])

    assert result.exit_code != 0
    assert "Error: " in result.output
    assert message in result.output
