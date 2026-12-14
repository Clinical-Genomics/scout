from werkzeug.datastructures import ImmutableMultiDict

from scout.server.blueprints.clinvar.controllers import (
    _parse_assertion,
    _parse_citations,
    _parse_variant_set,
    parse_chromosome_coordinates,
)


def test_parse_chromosome_coordinates():
    """Test parsing precise SNV chromosome coordinates and optional variant fields."""
    form = ImmutableMultiDict(
        {
            "assembly": "GRCh38",
            "chromosome": "1",
            "start": "100",
            "stop": "200",
            "outer_start": "90",
            "inner_start": "95",
            "inner_stop": "205",
            "outer_stop": "210",
            "length": "101",
            "category": "snv",
            "alt": "A",
        }
    )

    result = parse_chromosome_coordinates(form)

    assert result == {
        "assembly": "GRCh38",
        "chromosome": "1",
        "start": 100,
        "stop": 200,
        "variantLength": 101,
        "alternateAllele": "A",
    }


def test_parse_chromosome_coordinates_uses_breakpoints():
    """Test using breakpoints and converting mitochondrial chromosome notation."""
    form = ImmutableMultiDict(
        {
            "assembly": "GRCh37",
            "chromosome": "M",
            "breakpoint1": "1000",
            "breakpoint2": "2000",
            "category": "sv",
            "coordinate_type": "precise",
            "length": "1001",
        }
    )

    result = parse_chromosome_coordinates(form)

    assert result == {
        "assembly": "GRCh37",
        "chromosome": "MT",
        "start": 1000,
        "stop": 2000,
        "variantLength": 1001,
    }


def test_parse_chromosome_coordinates_uses_approximate_coordinates():
    """Test parsing approximate SV chromosome coordinates."""
    form = ImmutableMultiDict(
        {
            "assembly": "GRCh37",
            "chromosome": "20",
            "outer_start": "54963140",
            "inner_start": "54963189",
            "inner_stop": "54963200",
            "outer_stop": "54963300",
            "category": "sv",
            "coordinate_type": "approximate",
            "length": "61",
        }
    )

    result = parse_chromosome_coordinates(form)

    assert result == {
        "assembly": "GRCh37",
        "chromosome": "20",
        "outerStart": 54963140,
        "innerStart": 54963189,
        "innerStop": 54963200,
        "outerStop": 54963300,
        "variantLength": 61,
    }


def test_parse_variant_set_multiple_gene_symbols():
    """Parse multiple comma-separated gene symbols into a gene array."""
    subm_item = {}
    form = ImmutableMultiDict(
        {
            "tx_hgvs": "NM_000059.4:c.1A>G",
            "assembly": "GRCh38",
            "gene_symbol": "BRCA1, BRCA2, TP53",
        }
    )

    _parse_variant_set(subm_item, form)

    assert subm_item["variantSet"]["variant"][0]["gene"] == [
        {"symbol": "BRCA1"},
        {"symbol": "BRCA2"},
        {"symbol": "TP53"},
    ]


def test_parse_citations_single():
    """Test parsing a single citation identifier row."""
    form = ImmutableMultiDict(
        {
            "assertion_method_cit_db": "PubMed",
            "assertion_method_cit_id": "12345678",
        }
    )

    assert _parse_citations(form) == [{"db": "PubMed", "id": "12345678"}]


def test_parse_citations_mixed_databases():
    """Test parsing citation rows that reference different databases."""
    form = ImmutableMultiDict(
        {
            "assertion_method_cit_db": ["PubMed", "DOI"],
            "assertion_method_cit_id": ["20301617", "10.1016/j.ajhg.2012.05.002"],
        }
    )

    assert _parse_citations(form) == [
        {"db": "PubMed", "id": "20301617"},
        {"db": "DOI", "id": "10.1016/j.ajhg.2012.05.002"},
    ]


def test_parse_citations_empty():
    """Test parsing an empty citation field returns no citations."""
    form = ImmutableMultiDict({"assertion_method_cit_db": "PubMed", "assertion_method_cit_id": ""})

    assert _parse_citations(form) == []


def test_parse_assertion_sets_multiple_citations():
    """Test that _parse_assertion adds a list of citations to the submission item."""
    subm_item = {"germlineClassification": {}}
    form = ImmutableMultiDict(
        {
            "assertion_method_cit_db": ["PubMed", "PubMed"],
            "assertion_method_cit_id": ["20301617", "21931115"],
        }
    )

    _parse_assertion(subm_item, form, "germlineClassification")

    assert subm_item["germlineClassification"]["citation"] == [
        {"db": "PubMed", "id": "20301617"},
        {"db": "PubMed", "id": "21931115"},
    ]


def test_parse_assertion_no_citation():
    """Test that _parse_assertion doesn't add a citation key when no citation was provided."""
    subm_item = {"germlineClassification": {}}
    form = ImmutableMultiDict({"assertion_method_cit_db": "PubMed", "assertion_method_cit_id": ""})

    _parse_assertion(subm_item, form, "germlineClassification")

    assert "citation" not in subm_item["germlineClassification"]
