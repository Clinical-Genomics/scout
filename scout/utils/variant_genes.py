"""Selection and preparation of variant genes and transcripts.

Shared by the variant page and the ACMG export, so that both pick the same gene and transcript.
"""

from typing import List, Optional

from scout.constants import SO_TERMS


def get_most_severe_gene(variant_genes: List[dict]) -> Optional[dict]:
    """Return the variant gene with the most severe consequence.

    Args:
        variant_genes: the genes of a variant

    Returns:
        the gene, or None if there are no genes
    """
    if not variant_genes:
        return None
    return min(
        variant_genes,
        key=lambda gene: SO_TERMS.get(gene.get("functional_annotation"), {"rank": 999})["rank"],
    )


def is_primary_transcript(
    hgnc_transcript: dict, refseq_id_no_version: str, hgnc_gene: dict
) -> bool:
    """Check if a transcript is primary for its gene.

    Args:
        hgnc_transcript(dict): HGNC transcript info, empty if the transcript is unknown to HGNC
        refseq_id_no_version(str): The transcript RefSeq id, without version
        hgnc_gene(dict): HGNC gene info, with optional "primary_transcripts"

    Returns:
        bool: True if HGNC marks it as primary, or its RefSeq id is among the gene primary transcripts
    """
    if hgnc_transcript.get("is_primary"):
        return True
    return refseq_id_no_version in hgnc_gene.get("primary_transcripts", [])


def update_transcript_mane(hgnc_transcript: dict, transcript: dict, variant_gene: dict):
    """Updates MANE key/values for a transcript in genome build 38. Updates variant gene with functional annotation derived from MANE transcripts."""
    for key in ["mane_select", "mane_plus_clinical"]:
        if hgnc_transcript.get(key):
            transcript[f"{key}_transcript"] = hgnc_transcript[key]
            variant_gene[f"{key}_functional_annotation"] = transcript.get("functional_annotations")
        else:
            transcript.pop(f"{key}_transcript", None)


def add_hgnc_transcript_info(
    transcript: dict,
    hgnc_transcript: dict,
    variant_gene: dict,
    hgnc_gene: dict,
    genome_build: str,
) -> str:
    """Add the HGNC information used to select the representative transcript.

    Sets the MANE (GRCh38 only), primary and RefSeq keys of a variant transcript. RefSeq
    transcripts annotated directly (e.g. by VEP --merged or --refseq) carry a version, so the
    RefSeq id is compared without version against the primary transcripts.

    Args:
        transcript: the variant transcript to update
        hgnc_transcript: HGNC transcript info, empty if the transcript is unknown to HGNC
        variant_gene: the variant gene the transcript belongs to
        hgnc_gene: HGNC gene info
        genome_build: "37" or "38"

    Returns:
        the RefSeq id of the transcript (or its transcript id), without version
    """
    refseq_id = (
        hgnc_transcript.get("refseq_id")
        or transcript.get("refseq_id")
        or transcript.get("transcript_id")
        or ""
    )

    if genome_build == "38":
        update_transcript_mane(
            hgnc_transcript=hgnc_transcript or transcript,
            transcript=transcript,
            variant_gene=variant_gene,
        )

    refseq_id_no_version = refseq_id.split(".")[0]

    if is_primary_transcript(hgnc_transcript, refseq_id_no_version, hgnc_gene):
        transcript["is_primary"] = True

    transcript["refseq_id"] = refseq_id
    return refseq_id_no_version
