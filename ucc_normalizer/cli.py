"""Command line interface for the ucc-normalizer package.

This module defines a Click command ``ucc-normalizer normalize`` which reads
a CSV file of UCC filings, normalizes and deduplicates the records and
writes the results to an output CSV.  A JSON report of merged pairs can
optionally be generated.
"""

import click
from .normalize import normalize_csv


@click.group()
def cli() -> None:
    """UCC normalizer command line interface."""


@cli.command('normalize')
@click.argument('input', type=click.Path(exists=True, dir_okay=False, readable=True))
@click.option('--out', 'out_path', required=True, type=click.Path(dir_okay=False, writable=True), help='Path to write the normalized CSV')
@click.option('--report', 'report_path', required=False, type=click.Path(dir_okay=False, writable=True), help='Optional path to write a deduplication report as JSON')
@click.option('--threshold', default=90, show_default=True, type=int, help='Similarity threshold (0-100) for deduplication')
def normalize_command(input: str, out_path: str, report_path: str | None, threshold: int) -> None:
    """Normalize and dedupe the records in INPUT CSV and write the results."""
    try:
        normalize_csv(input, out_path, report_path, threshold)
        click.echo(f'Normalized CSV written to {out_path}')
        if report_path:
            click.echo(f'Report written to {report_path}')
    except Exception as exc:
        raise click.ClickException(str(exc))