# Load one Python startup configuration file

- **Status:** Accepted
- **Date:** 2026-12-02
- **References:** `scout/utils/config.py`, `scout/commands/base.py`, `scout/server/app.py`

## Context

Startup previously combined the bundled server configuration, an optional Python file,
deprecated YAML configuration and CLI overrides. An explicit configuration could therefore
inherit unwanted settings or enable integrations from the bundled file.

## Decision

`load_config` reads exactly one file: an explicit Python file, or `scout/server/config.py`
when no file is supplied. `create_app` uses this loader for CLI and WSGI startup.
The CLI accepts `-f/--flask-config`; WSGI accepts `SCOUT_CONFIG`.
YAML startup configuration and the former `-c/--config` option are removed.

Non-None CLI options still override file settings. MongoDB environment overrides and
Flask's and extensions' own defaults remain unchanged. YAML case-loading files are unaffected.

## Consequences

Existing YAML startup configurations must be migrated to uppercase Python settings.
Explicit Python files must include all needed settings, including a session secret:
they no longer inherit the bundled configuration. Invalid explicit files fail startup
instead of falling back. WSGI startup can omit `SCOUT_CONFIG` to use the bundled file.
