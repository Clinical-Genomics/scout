<p align="center">
	<a href="https://Clinical-Genomics.github.io/scout/">
		<img height="165" width="637" src="artwork/logo-display.png">
	</a>
	<h3 align="center">Analyze VCFs and collaborate on solving rare diseases quicker</h3>
</p>

![Build Status - GitHub][actions-build-status]
[![PyPI Version][pypi-img]][pypi-url]
![GitHub Release Date][github-release-date]
[![GitHub commits latest](https://img.shields.io/github/commits-since/Clinical-Genomics/scout/latest)](https://GitHub.com/Clinical-Genomics/scout/commit/)
[![GitHub commit rate](https://img.shields.io/github/commit-activity/w/Clinical-Genomics/scout)](https://GitHub.com/Clinical-Genomics/scout/pulse/)
[![GitHub commits](https://img.shields.io/github/commits-since/Clinical-Genomics/scout/v4.0.0.svg)](https://GitHub.com/Clinical-Genomics/scout/commit/)
[![GitHub issues-closed][closed-issues-img]][closed-issues-url]
[![Average time to resolve an issue][ismaintained-resolve-img]][ismaintained-resolve-url]
[![Percentage of issues still open][ismaintained-open-rate-img]][ismaintained-open-rate-url]
[![Coverage Status][codecov-img]][codecov-url]
[![CodeFactor](https://www.codefactor.io/repository/github/clinical-genomics/scout/badge)](https://www.codefactor.io/repository/github/clinical-genomics/scout)
[![Code style: black][black-image]][black-url]
[![Woke][woke-image]][woke-url]


## What is Scout?

- **Simple** - Analyze variants in a simple to use web interface.
- **Aggregation** - Combine results from multiple analyses, analysis modalities and VCFs into a centralized database.
- **Collaboration** - Write comments and share cases between users and institutes.

## Why use Scout?

- **Clinically relevant** - Scout is a variant triage system used in clinical practice at several hospitals and clinics in Sweden, and is being adopted internationally.
- **Open source** - Scout is open source and free to use, maintained by an active community.
- **Research ready** - Scout is used in research projects and is being developed to support research use cases.

## Multiomics

Data from multiple sequencing modalities and caller types can be loaded into Scout and analyzed together. This includes among others:
- Short read sequencing (SRS) WGS, WES, gene panels
- RNA-seq: isoform changes, RNA fusion, RNA expression
- Long read sequencing (LRS) WGS, WES, gene panels
- Optical mapping data from BioNano Genomics
- Somatic variant calling from tumor-normal pairs, or tumor-only samples
- Structural variant calling, including copy number variants
- Short tandem repeat expansions
- Mobile element insertions
- Mitochondrial variant calling reports
- Methylation data and outliers from long read sequencing data
- Dark region variant and copy number calling

## Multiple pipelines

Scout is compatible with a range of genomics pipelines, and open to support new pipelines. For a list of supported pipelines, see the [FAQ](docs/faq.md).

## Documentation

This README only gives a brief overview of Scout, for a more complete reference, please check out our docs: https://clinical-genomics.github.io/scout .
This is divided into a user guide, and an admin guide. For some common questions and answers, please see our [FAQ](docs/faq.md) or the discussions on GitHub.

Setting up Scout at a new site? [Setting up Scout at a new site](docs/new-site.md) gives an overview of the steps, API keys, integrations and related tools, with links to the relevant parts of the docs.

## Runnable demo image - does not require installing of software and database

A simple demo instance of Scout requires the installation of Docker and can be launched either by using the command:
`docker-compose up -d` or `make up`.

The repository includes a Makefile with common shortcuts to simplify setting up and working with Scout. To see a full list and description of these shortcuts run: `make help`. To run the test suite in containers, run `make test` (see [Running the tests](CONTRIBUTING.md#running-the-tests)).

This demo is consisting of 3 containers:
- a MongoDB instance, on the default port 27017 in the container, mapped to host port 27013
- scout-cli --> the Scout command line, connected to the database. Populates the database with demo data
- scout-web --> the Scout web app, that serves the app on localhost, port 8000.

Once the server has started you and open the app in the web browser at the following address: http://localhost:8000/

The command to stop the demo are either `docker-compose down` or `make down`.

Instructions on how to run a Scout image connected to your local database or a custom database are present [on this page](docs/admin-guide/containers/container-deploy.md).

## Installation

Here is a quick start. Please see e.g. the [Installation instructions](docs/install.md) or the [Admin guide - setup](docs/admin-guide/setup-scout.md) for more details.

```bash
git clone https://github.com/Clinical-Genomics/scout
cd scout
```

Scout is configured to use `uv`; either run, install, or install as a tool.

```bash
uv sync --frozen
uv run scout
```

You can also install using pip:

```
pip install --editable .
```

<b>NB</b>: in order to convert HTML reports into PDF reports, we have recently switched from the WeasyPrint lib to [python-pdfkit](https://github.com/JazzCore/python-pdfkit). For this reason, when upgrading to a Scout version >4.47, you need to install an additional [wkhtmltopdf system library](https://wkhtmltopdf.org/).

You also need to have an instance of MongoDB running. I've found that it's easiest to do using the official Docker image:

```bash
docker run --name mongo -p 27017:27017 mongo
```

## Usage

### Demo - requires pip-installing the app in a container and a running instance of mongodb

Once installed, you can setup Scout by running a few commands using the included command line interface. Given you have a MongoDB server listening on the default port (27017), this is how you would setup a fully working Scout demo:

```bash
scout setup demo
```

This will setup an instance of scout with a database called `scout-demo`. Now run

```bash
scout --demo serve
```
And play around with the interface. A user has been created with email clark.kent@mail.com so use that address to get access

### Initialize scout

To initialize a working instance with all genes, diseases etc run

```bash
scout setup database
```

for more info, run `scout --help`

The previous command initializes the database with a curated collection of gene definitions with links to OMIM along with HPO phenotype terms. Now we will load some example data. Scout expects the analysis to be accomplished using various gene panels so let's load one and then our first analysis case:

```bash
scout load panel scout/demo/panel_1.txt
scout load case scout/demo/643594.config.yaml
```

## Integration with chanjo and chanjo2 for coverage report visualization

Scout may be configured to visualize coverage reports produced by [Chanjo][chanjo] or [chanjo2][chanjo2]. Instructions on
how to enable this feature can be found in the document [chanjo_coverage_integration][chanjo-scout].

## Integration with loqusdb for integrating local variant frequencies

Scout may be configured to visualize local variant frequencies monitored by [Loqusdb][loqusdb].
Instructions on how to enable this feature can be found in the document
[loqusdb integration][loqusdb-scout].

## Integration with Gens for displaying copy number profiles for variants

Scout may be configured to link to a local [Gens][gens] installation.
Instructions on how to enable this feature can be found in the document
[Gens integration][gens-scout].

## Server setup

Scout accepts Python startup configuration only. For CLI startup, `--flask-config` selects
a file; for WSGI startup, `SCOUT_CONFIG` selects a file. In both cases, the selected file
replaces `scout/server/config.py`; without one, the bundled file is used.
Non-None Scout CLI options override file settings. MongoDB environment variables override
the corresponding connection settings for both CLI and WSGI startup.
YAML server configuration (`--config`) is no longer supported.
YAML case-loading files are unchanged. See [server configuration](docs/admin-guide/server.md#config)
for migration instructions and configuration precedence.

Scout needs a server config to know which databases to connect to etc. Depending on which
information you provide you activate different parts of the interface automatically,
including user authentication, coverage, and local observations.

This is an example of the config file:

```python
# scoutconfig.py

# list of email addresses to send errors to in production
ADMINS = ['paul.anderson@magnolia.com']

MONGO_HOST = 'localhost'
MONGO_PORT = 27017
MONGO_DBNAME = 'scout'
MONGO_USERNAME = 'testUser'
MONGO_PASSWORD = 'testPass'

# enable user authentication using Google OAuth 2.0
GOOGLE = dict(
   client_id="client_id_string.apps.googleusercontent.com",
   client_secret="client_secret_string",
   discovery_url="https://accounts.google.com/.well-known/openid-configuration"
)

# enable Phenomizer gene predictions from phenotype terms
PHENOMIZER_USERNAME = '???'
PHENOMIZER_PASSWORD = '???'

# enable Chanjo coverage integration
SQLALCHEMY_DATABASE_URI = '???'
REPORT_LANGUAGE = 'en'  # or 'sv'

# other interesting settings
SQLALCHEMY_TRACK_MODIFICATIONS = False  # this is essential in production
TEMPLATES_AUTO_RELOAD = False  			# consider turning off in production
SECRET_KEY = 'secret key'               # override in production!
```

Most of the config settings are optional. A minimal config would consist of SECRET_KEY and MONGO_DBNAME.

Scout uses its built-in Python variant loader by default. An optional Rust-based
[`scout_loader`](https://github.com/Clinical-Genomics/scout_loader) binary can be enabled for
evaluation using the `VARIANTS_LOADER` server setting; it has been observed to be about 4–5×
faster. See the
[variant loading guide](docs/admin-guide/loading-variants.md#variant-loading-backends) for the
trade-offs, [binary downloads](https://github.com/Clinical-Genomics/scout_loader/releases), and
setup instructions.

Starting the server in now really easy, for the demo and local development we will use the CLI:

```bash
scout --flask-config config.py serve
```

![Scout Interface demo](artwork/scout-variant-demo.png)

### Hosting a production server

When running the server in production you will likely want to use a proper Python server solution
such as Gunicorn.
This is also how we can multiprocess the server and use encrypted HTTPS connections.

```bash
SCOUT_CONFIG=./config.py gunicorn --workers 4 --bind 0.0.0.0:8080 scout.server.auto:app
```

For added security and flexibility, we recommend a reverse proxy solution like NGINX.

### Setting up a user login system
Scout currently supports 3 mutually exclusive types of login:
- Google authentication via OpenID Connect (OAuth 2.0)
- LDAP authentication
- Simple authentication using userid and password

The first 2 solutions are both suitable for a production server. A description on how to set up an advanced login system is available in the [admin guide](docs/admin-guide/login-system.md)


### Integration with Matchmaker Exchange

Starting from release 4.4, Scout offers integration for patient data sharing via Matchmaker
Exchange.
General info about Matchmaker and patient matching could be found in [this paper][matchmaker-pub].
For a technical guideline of our implementation of Matchmaker Exchange at Clinical Genomics and its
integration with Scout check scouts [matchmaker docs][matchmaker-scout].
A user-oriented guide describing how to share case and variant data to Matchmaker using Scout can
be found [here][matchmaker-scout-sharing].


## Development

To keep the code base consistent, formatting with [Black](https://github.com/psf/black) is always applied as part of the PR submission process via GitHub Actions. While not strictly required, to avoid confusion, it is suggested that developers apply Black locally.
Black defaults to 88 characters per line, we use 100.

To format all the files in the project run:

```bash
black --line-length 100 .
```

We recommend using Black with [pre-commit](https://github.com/pre-commit/pre-commit).
In `.pre-commit-config.yaml` you can find the pre-commit configuration.
To enable this configuration run:

```bash
pre-commit install
```

### Test

To run unit tests:

```bash
pytest
```


### Citations

Please cite this website and the Scout software in your publications if you use it for your research.

See the following for a selection of publications that have done so:
[Stranneheim et al, Genome Medicine, 2021](https://doi.org/10.1186/s13073-021-00855-5)
[Ek et al, Frontiers Neurology, 2023](https://pmc.ncbi.nlm.nih.gov/articles/PMC10234573/)
[Delgado-Vega et al, Nature Genetics, 2024](https://pmc.ncbi.nlm.nih.gov/articles/PMC12198426/)
[Lindstrand et al, Genome Medicine, 2026](https://doi.org/10.1186/s13073-026-01611-3)

### Contributing to Scout

If you want to contribute and make Scout better, your help is most appreciated! Bug reports or
feature requests are really helpful and can be submitted via GitHub issues.
Feel free to open a pull request to add a new functionality or fixing a bug. We welcome any help,
regardless of the amount of code provided or your skills as a programmer. LLM refactors and code suggestions are also welcome,
as long as they are tested and verified to work, but please try to stick to code you understand and could reasonably maintain.
More info on how to contribute to the project and a description of the Scout branching workflow can
be found in [CONTRIBUTING](CONTRIBUTING.md).



[chanjo]: https://github.com/Clinical-Genomics/chanjo
[chanjo2]: https://github.com/Clinical-Genomics/chanjo2
[chanjo-scout]: docs/admin-guide/chanjo_coverage_integration.md
[loqusdb]: https://github.com/moonso/loqusdb
[loqusdb-scout]: docs/admin-guide/loqusdb_integration.md
[gens]: https://github.com/Clinical-Genomics-Lund/gens
[gens-scout]: docs/admin-guide/gens_integration.md
[github-release-date]: https://img.shields.io/github/release-date/Clinical-Genomics/scout
[matchmaker-pub]: https://www.ncbi.nlm.nih.gov/pmc/articles/PMC6016856/
[matchmaker-scout]: docs/admin-guide/matchmaker_exchange_integration.md
[matchmaker-scout-sharing]: docs/user-guide/cases.md#matchmaker-exchange-integration
[travis-img]: https://img.shields.io/travis/Clinical-Genomics/scout/develop.svg?style=flat-square
[travis-url]: https://travis-ci.org/Clinical-Genomics/scout
[pypi-img]: https://img.shields.io/pypi/v/scout-browser.svg?style=flat-square
[pypi-url]: https://pypi.python.org/pypi/scout-browser/
[ismaintained-resolve-img]: http://isitmaintained.com/badge/resolution/Clinical-Genomics/scout.svg
[ismaintained-resolve-url]: http://isitmaintained.com/project/Clinical-Genomics/scout
[ismaintained-open-rate-img]: http://isitmaintained.com/badge/open/Clinical-Genomics/scout.svg
[ismaintained-open-rate-url]: http://isitmaintained.com/project/Clinical-Genomics/scout
[closed-issues-img]: https://img.shields.io/github/issues-closed/Clinical-Genomics/scout.svg
[closed-issues-url]: https://GitHub.com/Clinical-Genomics/scout/issues?q=is%3Aissue+is%3Aclosed
[codecov-img]: https://codecov.io/gh/Clinical-Genomics/scout/branch/main/graph/badge.svg?token=BOhMTZ4T3c
[codecov-url]: https://codecov.io/gh/Clinical-Genomics/scout
[actions-build-status]: https://github.com/Clinical-Genomics/scout/actions/workflows/build_and_publish.yml/badge.svg
[black-image]: https://img.shields.io/badge/code%20style-black-000000.svg
[black-url]: https://github.com/psf/black
[woke-image]: https://github.com/Clinical-Genomics/scout/actions/workflows/woke.yml/badge.svg
[woke-url]: https://github.com/Clinical-Genomics/scout/actions/workflows/woke.yml
