from scout.commands import cli
from scout.server.extensions import store


def test_update_str_genes(mock_app, case_obj):
    """Test the CLI that adds genes to STR variants loaded with hgnc_ids only."""
    runner = mock_app.test_cli_runner()

    # GIVEN STR variants with hgnc_ids but without genes, as loaded before Scout 4.105
    store.load_variants(
        case_obj, variant_type="clinical", category="str", rank_threshold=None, build="37"
    )
    query = {"category": "str", "hgnc_ids.0": {"$exists": True}}
    nr_variants = store.variant_collection.count_documents(query)
    assert nr_variants
    store.variant_collection.update_many(query, {"$unset": {"genes": ""}})

    # WHEN running a dry run
    result = runner.invoke(cli, ["update", "str-genes", "--dry-run"])
    # THEN the variants are counted but not updated
    assert result.exit_code == 0
    assert f"Found {nr_variants} STR variants without genes in 1 cases" in result.output
    assert "Added genes" not in result.output
    assert store.variant_collection.count_documents(dict(query, genes={"$exists": True})) == 0

    # WHEN adding the genes for the case
    result = runner.invoke(cli, ["update", "str-genes", "--case-id", case_obj["_id"]])
    # THEN all variants get genes
    assert result.exit_code == 0
    assert f"Added genes to {nr_variants} STR variants" in result.output
    assert store.variant_collection.count_documents(dict(query, genes={"$ne": []})) == nr_variants


def test_update_str_genes_unknown_case(mock_app):
    """Test the CLI with a case that is not in the database."""
    runner = mock_app.test_cli_runner()

    # WHEN running the command for a case that does not exist
    result = runner.invoke(cli, ["update", "str-genes", "--case-id", "unknown_case_id"])
    # THEN the command is aborted
    assert result.exit_code == 1
    assert "Case unknown_case_id could not be found" in result.output
