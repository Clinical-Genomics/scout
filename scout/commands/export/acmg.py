"""Command to export ACMG classifications as JSON, for a local variant library."""

import json
import logging
from pathlib import Path
from uuid import uuid4

import click
from flask.cli import with_appcontext

from scout.export.acmg import export_acmg_classifications
from scout.server.extensions import store

LOG = logging.getLogger(__name__)


def write_atomically(text: str, outpath: Path) -> None:
    """Write a text file so that a reader never sees it half written.

    The text is written to a temporary file next to the output file, which then replaces it.
    The temporary file has a unique name, so that concurrent runs do not share it, and is removed
    if the write fails.

    Args:
        text: the file content
        outpath: path to the output file
    """
    tmp_path = outpath.with_name(f"{outpath.name}.{uuid4().hex}.tmp")
    try:
        tmp_path.write_text(text, encoding="utf-8")
        tmp_path.replace(outpath)
    finally:
        tmp_path.unlink(missing_ok=True)


@click.command("acmg", short_help="Export ACMG classifications as JSON")
@click.option(
    "-t",
    "--type",
    "variant_type",
    type=click.Choice(["snv"]),
    default="snv",
    show_default=True,
    help="Type of variants to export. snv is SNVs and indels, also in cancer cases.",
)
@click.option("-i", "--institute", help="Only export classifications made in this institute")
@click.option(
    "-b",
    "--build",
    type=click.Choice(["37", "38"]),
    default="38",
    show_default=True,
    help="Genome build to export. Classifications in cases on the other build are skipped.",
)
@click.option(
    "--outpath",
    type=click.Path(dir_okay=False, path_type=Path),
    help="Write the JSON to this file instead of to stdout",
)
@click.option(
    "--criterion-comments",
    is_flag=True,
    help="Include the free-text comments of ACMG criteria. They may hold patient information.",
)
@with_appcontext
def acmg(
    variant_type: str,
    institute: str | None,
    build: str,
    outpath: Path | None,
    criterion_comments: bool,
):
    """Export all ACMG classifications of one variant type and genome build as JSON.

    There is one entry per variant locus, with the newest classification and one comment per
    evaluation with its date, author and ACMG criteria. Case and sample ids are not exported.
    The same data gives the same variant entries, so the export can be run at regular intervals.
    """
    if institute and not store.institute(institute):
        LOG.warning("Institute %s does not exist", institute)
        raise click.Abort()

    document = export_acmg_classifications(
        store,
        institute_id=institute,
        build=build,
        with_criterion_comments=criterion_comments,
    )
    text = json.dumps(document, indent=2, ensure_ascii=False) + "\n"

    if outpath:
        write_atomically(text, outpath)
        LOG.info("Wrote %s classified variants to %s", len(document["variants"]), outpath)
        return
    click.echo(text, nl=False)
