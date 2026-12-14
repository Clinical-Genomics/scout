# Running the server

This document will explain how we like to run Scout in both development and production settings.

## Config

Scout loads exactly one Python configuration file, containing uppercase settings:

- With `scout --flask-config /path/to/config.py ...`, or `SCOUT_CONFIG=/path/to/config.py`
  for the WSGI entry point, only that file is loaded. It does **not** inherit settings from
  `scout/server/config.py`.
- Without an explicit configuration file, Scout loads `scout/server/config.py`.

Non-None CLI options override settings in the selected file. MongoDB environment variables
still override the corresponding connection settings. Flask and individual extensions also retain
their own built-in defaults; these do not come from another Scout configuration file.

YAML server configuration and the former `-c/--config` option are no longer supported.
To migrate, convert settings to uppercase Python assignments and use `-f/--flask-config`.
For example, YAML `mongodb: scout` becomes `MONGO_DBNAME = "scout"`; `host`, `port`, `username`,
`password` and `mongo_uri` become `MONGO_HOST`, `MONGO_PORT`, `MONGO_USERNAME`,
`MONGO_PASSWORD` and `MONGO_URI`. `omim_api_key` becomes `OMIM_API_KEY`.
Copy any settings you need from `scout/server/config.py` into your own file, including
`SECRET_KEY`, which is required for sessions. A missing or invalid explicit file fails startup;
Scout does not fall back to the bundled file.
Web-server startup outside debug or demo mode also rejects a missing `SECRET_KEY` or the
bundled development value (`"this is not secret..."`). Configure a unique secret in production.

To preserve existing remember-me cookies, copy your current `REMEMBER_COOKIE_NAME` into
the explicit configuration file (`"scout_remember_me"` in the bundled file). If omitted,
Flask-Login uses its default `"remember_token"` cookie name, which can require users to
log in again if the site previously used a different name.

YAML **case-loading** files passed to `scout load case` are unaffected and remain supported.

The following example configuration can be used for running the development server (read further down):

```python
# -*- coding: utf-8 -*-
SECRET_KEY = "this is not secret..."
REMEMBER_COOKIE_NAME = "scout_remember_me"  # Prevent session timeout when user closes browser
# INSTANCE_NAME = "Development"  # Name will be displayed on the top navigation menu
# INSTANCE_COLOR = "#800000"  # Color of the top navigation menu
# SESSION_TIMEOUT_MINUTES = 60  # Minutes of inactivity before session times out

# MONGO_URI = "mongodb://127.0.0.1:27011,127.0.0.1:27012,127.0.0.1:27013/?replicaSet=rs0&readPreference=primary"
MONGO_DBNAME = "scout"

BOOTSTRAP_SERVE_LOCAL = True
TEMPLATES_AUTO_RELOAD = True

DEBUG_TB_INTERCEPT_REDIRECTS = False

# Flask-mail: http://pythonhosted.org/flask-mail/
# see: https://bitbucket.org/danjac/flask-mail/issue/3
MAIL_SERVER = "smtp.gmail.com"
MAIL_PORT = 587
MAIL_USE_TLS = True
MAIL_USE_SSL = False

# Filename of accrediation bagde image in server/bluprints/public/static
# If null no badge is displayed in scout
ACCREDITATION_BADGE = "swedac-1926-iso17025.png"

# LDAP login Settings
# Complete list of accepted parameters available here: https://github.com/rroemhild/flask-ldapconn
# LDAP_HOST = "localhost" # Can also be named LDAP_SERVER
# LDAP_PORT = 389
# LDAP_BASE_DN = 'cn=admin,dc=example,dc=com # Can also be named LDAP_BINDDN
# LDAP_USER_LOGIN_ATTR = "mail" # Can also be named LDAP_SEARCH_ATTR
# LDAP_USE_SSL = False
# LDAP_USE_TLS = True

# Parameters required for Google Oauth 2.0 login
# GOOGLE = dict(
#    client_id="client.apps.googleusercontent.com",
#    client_secret="secret",
#    discovery_url="https://accounts.google.com/.well-known/openid-configuration",
# )

# Chanjo database connection string - used by chanjo report to create coverage reports
# SQLALCHEMY_DATABASE_URI = "mysql+pymysql://test_user:test_passwordw@127.0.0.1:3306/chanjo"

# Optional external Rust-based variant loader. See the variant loading guide before enabling.
# VARIANTS_LOADER = "/opt/scout_loader/scout_loader-v0.2.1-linux-x86_64"

# Configure gens service
# GENS_HOST = "127.0.0.1"
# GENS_PORT = 5000

# Connection details for communicating with a rerunner service
# RERUNNER_API_ENTRYPOINT = "http://rerunner:5001/v1.0/rerun"
# RERUNNER_TIMEOUT = 10
# RERUNNER_API_KEY = "I am the Keymaster of Gozer"

# Matchmaker connection parameters
# - Tested with PatientMatcher (https://github.com/Clinical-Genomics/patientMatcher) -
# MME_ACCEPTS = "application/vnd.ga4gh.matchmaker.v1.0+json"
# MME_URL = "http://localhost:9020"
# MME_TOKEN = "DEMO"

# Beacon connection settings
# - Tested with cgbeacon2 (https://github.com/Clinical-Genomics/cgbeacon2) -
# BEACON_URL = "http://localhost:6000/apiv1.0"
# BEACON_TOKEN = "DEMO"

# Variant Library (GRCh38 variant classification app)
# When set, variant pages of institutes that have the Variant Library setting on (admin institute settings)
# get links to the Variant Library classification and variant pages
# VARIANT_LIBRARY_URL = "https://variant-library.example.com"

# ClinVar API URL
# The test endpoint is used by default.
# For a production server, comment out the test endpoint below
# and uncomment the production endpoint.
# Documentation: https://www.ncbi.nlm.nih.gov/clinvar/docs/api_http/
# CLINVAR_API_URL = "https://submit.ncbi.nlm.nih.gov/api/v1/submissions/"
CLINVAR_API_URL = "https://submit.ncbi.nlm.nih.gov/apitest/v1/submissions/"

# connection details for LoqusDB MongoDB database
# Example with 2 instances of LoqusDB, one using a binary file and one instance connected via REST API
# When multiple instances are available, admin users can modify which one is in use for a given institute from the admin settings page
# LOQUSDB_SETTINGS = {
#    "default": {
#        "binary_path": "/opt/homebrew/Caskroom/miniconda/base/envs/loqusdb/bin/loqusdb",
#        "config_path": "/home/user/settings/loqus_default.yaml",
#        "description": "This is a CLI LoqusDB instance",
#    },
#    "loqus_api": {
#        "api_url": "http://127.0.0.1:9000",
#        "description": "This is an API LoqusDB instance",
#    },
# }

# Connection details for Scout REViewer service
# URL
# SCOUT_REVIEWER_URL = "http://127.0.0.1:8000/reviewer"

#
# Custom IGV tracks, from URLs or local files, can be configured here to allow users to enable them on their IGV views.
# CLOUD_IGV_TRACKS is an older name for the same setting. Only one is read, CUSTOM_IGV_TRACKS if both are set.
# CUSTOM_IGV_TRACKS = [
#    {
#        "name": "custom_public_bucket",
#        "access": "public",
#        "tracks": [
#            {
#                "name": "dbVar Pathogenic or Likely Pathogenic",
#                "type": "variant",
#                "format": "vcf",
#                "build": "37",
#                "url": "https://s3-eu-west-1.amazonaws.com/pfigshare-u-files/25777457/GRCh37.variant_call.clinical.pathogenic_or_likely_pathogenic.vcf.gz",
#                "indexURL": "https://s3-eu-west-1.amazonaws.com/pfigshare-u-files/25777460/GRCh37.variant_call.clinical.pathogenic_or_likely_pathogenic.vcf.gz.tbi",
#            }
#        ],
#    },
# ]

# Chanjo-Report
REPORT_LANGUAGE = "en"
ACCEPT_LANGUAGES = ["en", "sv"]

# FEATURE FLAGS
SHOW_CAUSATIVES = True
SHOW_OBSERVED_VARIANT_ARCHIVE = True
HIDE_ALAMUT_LINK = True

# URL of a general web page where users can place orders for analyses or reruns
# RERUN_URL = "https://clinical.scilifelab.se/"
# Display case rerun monitoring toggle
RERUN_MONITOR = True

# OMIM API KEY: Required for downloading definitions from OMIM (https://www.omim.org/api)
# OMIM_API_KEY = 'valid_omim_api_key'

# Parameters for enabling Phenomizer queries
# PHENOMIZER_USERNAME = "test_user"
# PHENOMIZER_PASSWORD = "test_password"

# Rank model link
RANK_MODEL_LINK_PREFIX = "https://raw.githubusercontent.com/Clinical-Genomics/reference-files/master/rare-disease/rank_model/rank_model_-v"
RANK_MODEL_LINK_POSTFIX = "-.ini"
SV_RANK_MODEL_LINK_PREFIX = "https://raw.githubusercontent.com/Clinical-Genomics/reference-files/master/rare-disease/rank_model/svrank_model_-v"
SV_RANK_MODEL_LINK_POSTFIX = "-.ini"
```

Scout uses its built-in Python variant loader unless `VARIANTS_LOADER` is set to the absolute path
of an executable `scout_loader` binary. The optional Rust loader is a beta feature, not fully tested
or recommended for production. See
[Variant loading backends](./loading-variants.md#variant-loading-backends) for details and download
links.

### Minimal config

Unless you aim to install all subsystems that Scout can interact with, you are well advised to start by commenting out anything more than what you use. Try the default one in scout/scout/server/config.py - or start from the following:

```python
# minimal.flask.conf.py

# to encrypt cookie data
SECRET_KEY = 'makeThisSomethingNonGuessable'  # required

# connection details for MongoDB
MONGO_DBNAME = 'scout'                        # required
MONGO_PORT = 27017
```


## Development

Flask includes a decent server which works great for development. After you [install Scout](../install.md) you can start the server with some relevant settings:

```bash
# this line will help Flask find the server
FLASK_APP=scout.server.auto \
# this will enable debug mode of Flask and reload the server on code changes
FLASK_DEBUG=1 \
# this is a Scout specific variable that should point to the server config
SCOUT_CONFIG="/full/path/to/flask.conf.py" \
flask run
```
The server can also be started from the Scout CLI with the deprecated command `scout serve`.
To use a different Python config, use `-f/--flask-config`, for example:
`scout -f path/to/flask.conf.py serve`. This file replaces `scout/server/config.py`.
Both CLI and WSGI startup use the bundled file when no explicit file is provided.


## Production

Now the built-in Flask server won't cut it anymore. We are a fan of using [Gunicorn][gunicorn] for running Python services. It's easy to setup and configure and handles things like multi-processing and SSL/HTTPS without problems. You can setup the server accordingly:

```bash
SCOUT_CONFIG="/full/path/to/flask.conf.py" \
gunicorn \
    --workers=4 \
    --bind="HOST:PORT" \
    --keyfile="/path/to/myserver.key" \
    --certfile="/path/to/server.crt" \
    scout.server.auto:app
```

`SCOUT_CONFIG` is optional; omit it to use `scout/server/config.py`. MongoDB connection
parameters (`MONGO_HOST`, `MONGO_DBNAME`, `MONGO_PORT`, `MONGO_USERNAME`, `MONGO_PASSWORD`,
`MONGO_URI`) can also be passed as environment variables. They take precedence over the
corresponding connection settings in the config file or CLI.

If you are running a larger environment, where this is one component, we encourage a reverse proxy configuration where Scout is served by Gunicorn, and reverse proxied by [NGINX](https://nginx.org/en/). Then NGINX will handle the secure communication.

[gunicorn]: http://gunicorn.org/
