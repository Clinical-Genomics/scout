import logging
from typing import Optional

import click
from flask.cli import with_appcontext

from scout.server.extensions import store

LOG = logging.getLogger(__name__)


@click.command("str-genes", short_help="Add genes to STR variants loaded without them")
@click.option("--case-id", help="Only update the STR variants of this case")
@click.option("--dry-run", is_flag=True, help="Count the STR variants without genes, don't update")
@with_appcontext
def str_genes(case_id: Optional[str], dry_run: bool):
    """Add genes to STR variants that have HGNC ids but no genes.

    STR variants loaded before Scout 4.105 only got HGNC ids. The genes are built from the HGNC ids
    and the case genome build, as when loading a case today. Safe to run more than once.
    """
    if case_id and not store.case(case_id=case_id, projection={"_id": 1}):
        LOG.warning("Case %s could not be found", case_id)
        raise click.Abort()

    result = store.add_missing_str_genes(case_id=case_id, dry_run=dry_run)
    click.echo(f"Found {result['variants']} STR variants without genes in {result['cases']} cases")
    if not dry_run:
        click.echo(f"Added genes to {result['updated']} STR variants")
