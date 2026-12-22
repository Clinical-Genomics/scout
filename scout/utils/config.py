import pathlib

from flask.config import Config


def load_config(
    cli_options: dict | None = None, flask_conf: str | pathlib.Path | None = None
) -> dict:
    """Load one Python configuration file, then apply non-None CLI overrides.

    An explicit file replaces, rather than extends, scout/server/config.py.
    Without an explicit file, scout/server/config.py is used.
    """
    config_path = (
        pathlib.Path(flask_conf).absolute()
        if flask_conf
        else pathlib.Path(__file__).resolve().parents[1] / "server" / "config.py"
    )
    if config_path.suffix.lower() in {".yaml", ".yml"}:
        raise ValueError(
            "YAML server configuration is no longer supported. Use a Python (.py) config file."
        )

    config = Config(str(config_path.parent))
    config.from_pyfile(config_path.name)

    if cli_options:
        config.update({k.upper(): v for k, v in cli_options.items() if v is not None})

    return dict(config)
