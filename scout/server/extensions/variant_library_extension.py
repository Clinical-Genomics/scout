"""Code for the Variant Library integration.

Variant Library is a GRCh38 variant classification app. This extension builds links from Scout
variants to its classification and variant pages.
"""

import logging
import re
from typing import Dict, Optional
from urllib.parse import quote

from scout.constants import CHROMOSOMES_38

LOG = logging.getLogger(__name__)

# Variant Library names a small variant chr{chromosome}-{position}-{ref}-{alt}. As in its
# IDENTIFIER_PATTERN, alleles are 1 to 50 bases of A, C, G or T only: no N, symbolic alleles
# (<DEL>), or spanning deletion (*).
ALLELE_PATTERN = re.compile(r"^[ACGT]{1,50}$")

# Variant categories that can be named in Variant Library: small variants, also in cancer cases
CATEGORIES = ("snv", "cancer")


def variant_identifier(variant_obj: dict, genome_build: str) -> Optional[str]:
    """Return the Variant Library identifier (chr7-140753336-A-T) of a variant.

    Variant Library is GRCh38 only, so no identifier is returned for other builds, for
    categories it cannot name, or for alleles it does not accept.

    Args:
        variant_obj: a variant from the database
        genome_build: the genome build of the variant's case, "37" or "38"

    Returns:
        the identifier, or None if the variant cannot be named in Variant Library
    """
    if genome_build != "38":
        return None
    return locus_identifier(variant_obj)


def locus_identifier(variant_obj: dict) -> Optional[str]:
    """Return the chr{chromosome}-{position}-{ref}-{alt} identifier of a small variant.

    The identifier has the same form in any genome build, with chr prefix and the mitochondrial
    chromosome as chrM. It is not returned for categories other than small variants, or for
    alleles other than 1 to 50 bases of A, C, G or T.

    Args:
        variant_obj: a variant from the database

    Returns:
        the identifier, or None if the variant cannot be named this way
    """
    if variant_obj.get("category") not in CATEGORIES:
        return None
    chromosome = str(variant_obj.get("chromosome", "")).removeprefix("chr")
    chromosome = "M" if chromosome == "MT" else chromosome
    reference = variant_obj.get("reference", "")
    alternative = variant_obj.get("alternative", "")
    position = variant_obj.get("position")
    if (
        chromosome not in CHROMOSOMES_38
        or not isinstance(position, int)
        or position < 1
        or not ALLELE_PATTERN.match(reference)
        or not ALLELE_PATTERN.match(alternative)
    ):
        return None
    return f"chr{chromosome}-{position}-{reference}-{alternative}"


class VariantLibrary:
    """Links to Variant Library, from the variant pages of institutes that use it."""

    def __init__(self):
        self.url: Optional[str] = None

    def init_app(self, app):
        """Setup Variant Library config."""
        LOG.info("Init Variant Library app")
        self.url = (app.config.get("VARIANT_LIBRARY_URL") or "").rstrip("/") or None

    def identifier(self, variant_obj: dict, genome_build: str) -> Optional[str]:
        """Return the Variant Library identifier (chr7-140753336-A-T) of a variant.

        See variant_identifier.
        """
        return variant_identifier(variant_obj, genome_build)

    def links(
        self, variant_obj: dict, institute_obj: dict, genome_build: str
    ) -> Optional[Dict[str, str]]:
        """Return the classification and variant page links of a variant in Variant Library.

        Links are returned only when the extension is configured, the institute has the
        Variant Library setting on, and the variant can be named in Variant Library.
        """
        if not self.url or not institute_obj or not institute_obj.get("variant_library"):
            return None
        identifier = self.identifier(variant_obj, genome_build)
        if not identifier:
            return None
        return {
            "classify": f"{self.url}/classify/{quote(identifier)}",
            "view": f"{self.url}/variants/{quote(identifier)}",
        }
