"""Tests for the Variant Library extension."""

import pytest
from flask import Flask

from scout.server.extensions.variant_library_extension import VariantLibrary

SNV = {
    "category": "snv",
    "chromosome": "7",
    "position": 140753336,
    "reference": "A",
    "alternative": "T",
}
INSTITUTE = {"_id": "cust002", "variant_library": True}


@pytest.fixture(name="variant_library")
def fixture_variant_library():
    """A Variant Library extension configured with a URL ending in a slash."""
    app = Flask(__name__)
    app.config["VARIANT_LIBRARY_URL"] = "https://vl.example.com/"
    extension = VariantLibrary()
    extension.init_app(app)
    return extension


def test_identifier(variant_library):
    """Test canonical Variant Library identifiers from variants."""
    # GIVEN a GRCh38 SNV, THEN its identifier names chromosome, position and alleles
    assert variant_library.identifier(SNV, "38") == "chr7-140753336-A-T"
    # GIVEN a cancer variant, or a mitochondrial one however named, THEN chromosome M
    assert variant_library.identifier({**SNV, "category": "cancer"}, "38")
    assert variant_library.identifier({**SNV, "chromosome": "MT"}, "38") == "chrM-140753336-A-T"
    assert variant_library.identifier({**SNV, "chromosome": "chrM"}, "38") == "chrM-140753336-A-T"


@pytest.mark.parametrize(
    "build, changes",
    [
        ("37", {}),
        ("38", {"category": "sv"}),
        ("38", {"alternative": "<DEL>"}),
        ("38", {"alternative": "N"}),
        ("38", {"reference": "A" * 51}),
        ("38", {"chromosome": "GL000"}),
    ],
)
def test_identifier_unsupported(variant_library, build, changes):
    """Test that variants Variant Library cannot name get no identifier."""
    assert variant_library.identifier({**SNV, **changes}, build) is None


def test_links(variant_library):
    """Test that links need a URL, the institute setting and a nameable variant."""
    # GIVEN a configured URL and an institute with the setting on, THEN classify and view links
    assert variant_library.links(SNV, INSTITUTE, "38") == {
        "classify": "https://vl.example.com/classify/chr7-140753336-A-T",
        "view": "https://vl.example.com/variants/chr7-140753336-A-T",
    }
    # THEN no links without the institute setting, for GRCh37, or without a URL
    assert variant_library.links(SNV, {"_id": "cust000"}, "38") is None
    assert variant_library.links(SNV, {**INSTITUTE, "variant_library": False}, "38") is None
    assert variant_library.links(SNV, INSTITUTE, "37") is None
    assert VariantLibrary().links(SNV, INSTITUTE, "38") is None
