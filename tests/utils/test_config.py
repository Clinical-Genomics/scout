from pathlib import Path

import pytest
from flask.config import Config

from scout.utils.config import load_config


def test_load_config_defaults() -> None:
    """Use the bundled config when no Python config file is provided."""
    config = load_config()

    assert config["MONGO_DBNAME"] == "scout"
    assert config["REMEMBER_COOKIE_NAME"] == "scout_remember_me"


def test_load_config_explicit_file_only(tmp_path: Path, mocker) -> None:
    """Read an explicit file once, without inheriting any bundled settings."""
    config_path = tmp_path / "config.py"
    config_path.write_text(
        "MONGO_DBNAME = 'custom'\nOPTIONAL_SETTING = None\nlowercase_setting = 'ignored'\n"
    )
    read_config = mocker.spy(Config, "from_pyfile")

    config = load_config(flask_conf=config_path)

    assert config == {"MONGO_DBNAME": "custom", "OPTIONAL_SETTING": None}
    assert read_config.call_count == 1
    assert read_config.call_args.args[1] == "config.py"


def test_load_config_overrides(tmp_path: Path) -> None:
    """Only non-None CLI values override settings from the chosen file."""
    config_path = tmp_path / "config.py"
    config_path.write_text("MONGO_DBNAME = 'custom'\nMONGO_HOST = 'config-host'\n")

    config = load_config(
        flask_conf=config_path,
        cli_options={"mongo_dbname": "cli-db", "MONGO_HOST": None, "TESTING": False},
    )

    assert config == {
        "MONGO_DBNAME": "cli-db",
        "MONGO_HOST": "config-host",
        "TESTING": False,
    }


@pytest.mark.parametrize("filename", ["config.yaml", "config.yml"])
def test_load_config_rejects_yaml(tmp_path: Path, filename: str) -> None:
    """Reject YAML server configs explicitly, even when they contain valid Python."""
    config_path = tmp_path / filename
    config_path.write_text("MONGO_DBNAME = 'custom'\n")

    with pytest.raises(ValueError, match="YAML server configuration is no longer supported"):
        load_config(flask_conf=config_path)


def test_load_config_missing_file(tmp_path: Path) -> None:
    """Do not fall back to bundled settings when an explicit file is missing."""
    with pytest.raises(FileNotFoundError):
        load_config(flask_conf=tmp_path / "missing.py")


def test_load_config_invalid_python(tmp_path: Path) -> None:
    """Surface syntax errors instead of falling back to bundled settings."""
    config_path = tmp_path / "invalid.py"
    config_path.write_text("MONGO_DBNAME =\n")

    with pytest.raises(SyntaxError):
        load_config(flask_conf=config_path)
