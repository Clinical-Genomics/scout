"""Command group for exporting classifications, with one subcommand per kind of classification."""

import click

from .acmg import acmg


@click.group("classification", short_help="Export variant classifications")
def classification():
    """Export variant classifications, one kind of classification at a time."""


classification.add_command(acmg)
