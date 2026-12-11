"""Tests for the scout export classified command."""

import datetime
import json

from scout.commands import cli
from scout.server.extensions import store


def add_classified_variant(adapter):
    """Insert a GRCh38 case with an ACMG classified variant, with a criterion comment."""
    adapter.institute_collection.insert_one({"_id": "cust000", "display_name": "test institute"})
    adapter.case_collection.insert_one(
        {"_id": "case_38", "owner": "cust000", "display_name": "case_38", "genome_build": "38"}
    )
    adapter.variant_collection.insert_one(
        {
            "_id": "doc_id",
            "variant_id": "variant_id",
            "case_id": "case_38",
            "chromosome": "7",
            "position": 140753336,
            "reference": "A",
            "alternative": "T",
            "category": "snv",
            "variant_type": "clinical",
        }
    )
    adapter.acmg_collection.insert_one(
        {
            "variant_specific": "doc_id",
            "variant_id": "variant_id",
            "institute_id": "cust000",
            "case_id": "case_38",
            "classification": "likely_pathogenic",
            "user_id": "jane@example.com",
            "user_name": "Jane Doe",
            "created_at": datetime.datetime(2023, 8, 15, 12, 0),
            "criteria": [{"term": "PM2", "comment": "absent in gnomAD"}],
        }
    )


def test_export_classified_stdout(empty_mock_app):
    """The export is printed as JSON, with criteria codes only."""
    add_classified_variant(store)
    runner = empty_mock_app.test_cli_runner()

    result = runner.invoke(cli, ["export", "classified"])

    assert result.exit_code == 0, result.output
    document = json.loads(result.stdout)
    assert document["format"] == "classified-variant/1"
    [entry] = document["variants"]
    assert entry["variant"] == "chr7-140753336-A-T"
    assert entry["comments"] == [
        {
            "body": "classification likely_pathogenic. ACMG PM2 (Scout)",
            "author": "Jane Doe",
            "date": "2023-08-15",
        }
    ]


def test_export_classified_criterion_comments_to_file(empty_mock_app, tmp_path):
    """With --criterion-comments and --outpath, the comments are written to the file."""
    add_classified_variant(store)
    outpath = tmp_path / "classified.json"
    runner = empty_mock_app.test_cli_runner()

    result = runner.invoke(
        cli,
        ["export", "classified", "-i", "cust000", "--criterion-comments", "--outpath", outpath],
    )

    assert result.exit_code == 0, result.output
    document = json.loads(outpath.read_text(encoding="utf-8"))
    assert document["variants"][0]["comments"][0]["body"] == (
        "classification likely_pathogenic. ACMG PM2. PM2: absent in gnomAD (Scout)"
    )
    assert not (tmp_path / "classified.json.tmp").exists()


def test_export_classified_build_37(empty_mock_app):
    """With --build 37, GRCh38 classifications are not exported."""
    add_classified_variant(store)
    runner = empty_mock_app.test_cli_runner()

    result = runner.invoke(cli, ["export", "classified", "--build", "37"])

    assert result.exit_code == 0, result.output
    document = json.loads(result.stdout)
    assert document["source"]["assembly"] == "GRCh37"
    assert document["variants"] == []


def test_export_classified_unknown_institute(empty_mock_app):
    """An unknown institute aborts the export."""
    runner = empty_mock_app.test_cli_runner()

    result = runner.invoke(cli, ["export", "classified", "-i", "nonexistent"])

    assert result.exit_code != 0
