from collections.abc import Iterable

from .drop import parse_omics_tsv

OMICS_CATEGORY_PARSER = {"tsv": parse_omics_tsv}


def parse_omics_file(omics_lines: Iterable[str], omics_file_type: dict) -> list[dict[str, str]]:
    """Call appropriate parser for omics variants file, depending on the file format anticipated."""
    parser = OMICS_CATEGORY_PARSER[omics_file_type.get("format")]
    return parser(omics_lines)
