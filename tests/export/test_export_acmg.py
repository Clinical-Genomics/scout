"""Tests for the export of ACMG classifications as classified-variant/1 JSON."""

import copy
import datetime

import pytest

from scout.export.acmg import (
    comment_body,
    cross_check,
    export_acmg_classifications,
    locus_sort_key,
)
from scout.server.blueprints.variant.utils import (
    update_representative_gene,
    update_transcripts_information,
)
from scout.utils.md5 import generate_md5_key

BRAF_ENSEMBL = "ENST00000646891"
BRAF_MANE = "NM_004333.6"


def add_case(adapter, case_id: str, genome_build: str = "38", owner: str = "cust000"):
    """Insert a minimal case."""
    adapter.case_collection.insert_one(
        {"_id": case_id, "owner": owner, "display_name": case_id, "genome_build": genome_build}
    )


def add_variant(
    adapter,
    case_id: str,
    chromosome: str = "7",
    position: int = 140753336,
    reference: str = "A",
    alternative: str = "T",
    category: str = "snv",
    variant_type: str = "clinical",
) -> dict:
    """Insert a minimal variant in a case, with a BRAF gene, and return it."""
    variant_obj = {
        "_id": f"{case_id}_{chromosome}_{position}_{reference}_{alternative}_{variant_type}",
        "variant_id": f"{chromosome}_{position}_{reference}_{alternative}_{variant_type}",
        "case_id": case_id,
        "chromosome": chromosome,
        "position": position,
        "reference": reference,
        "alternative": alternative,
        "category": category,
        "variant_type": variant_type,
        "genes": [
            {
                "hgnc_id": 1097,
                "hgnc_symbol": "BRAF",
                "functional_annotation": "missense_variant",
                "transcripts": [
                    {"transcript_id": "ENST00000288602", "coding_sequence_name": "c.1919T>A"},
                    {"transcript_id": BRAF_ENSEMBL, "coding_sequence_name": "c.1799T>A"},
                ],
            }
        ],
    }
    adapter.variant_collection.insert_one(variant_obj)
    return variant_obj


def add_evaluation(
    adapter,
    variant_obj: dict,
    classification: str,
    created_at: datetime.datetime,
    criteria: list | None = None,
    institute_id: str = "cust000",
    user_name: str = "Jane Doe",
    classification_type: str | None = None,
):
    """Insert an ACMG evaluation of a variant."""
    adapter.acmg_collection.insert_one(
        {
            "variant_specific": variant_obj["_id"],
            "variant_id": variant_obj["variant_id"],
            "institute_id": institute_id,
            "case_id": variant_obj["case_id"],
            "classification": classification,
            "user_id": "jane@example.com",
            "user_name": user_name,
            "created_at": created_at,
            "criteria": criteria or [],
            "classification_type": classification_type,
        }
    )


def add_braf_hgnc_gene(adapter):
    """Insert the GRCh38 BRAF gene, with a MANE Select transcript."""
    adapter.hgnc_collection.insert_one({"hgnc_id": 1097, "hgnc_symbol": "BRAF", "build": "38"})
    adapter.transcript_collection.insert_one(
        {
            "hgnc_id": 1097,
            "build": "38",
            "ensembl_transcript_id": BRAF_ENSEMBL,
            "mane_select": BRAF_MANE,
        }
    )


def test_comment_body_criteria_codes_only():
    """Criteria are listed as codes with modifiers, free-text comments are left out."""
    evaluation = {
        "classification": "likely_pathogenic",
        "criteria": [
            {"term": "PVS1", "modifier": "Moderate", "comment": "patient P1 has it"},
            {"term": "PM2"},
        ],
    }
    assert comment_body(evaluation) == (
        "classification likely_pathogenic. ACMG PVS1_Moderate, PM2 (Scout)"
    )


def test_comment_body_with_criterion_comments():
    """Free-text criterion comments are added on request, on a single line."""
    evaluation = {
        "classification": "pathogenic",
        "criteria": [{"term": "PS3", "comment": "functional\n study"}, {"term": "PM2"}],
    }
    assert comment_body(evaluation, with_criterion_comments=True) == (
        "classification pathogenic. ACMG PS3, PM2. PS3: functional study (Scout)"
    )


def test_comment_body_without_criteria():
    """A classification set without criteria has only the classification."""
    assert comment_body({"classification": "benign"}) == "classification benign (Scout)"


def test_cross_check_prefers_mane_select():
    """The MANE Select transcript from the HGNC gene is used, with its RefSeq accession."""
    variant_gene = {
        "transcripts": [
            {"transcript_id": "ENST00000288602", "coding_sequence_name": "c.1919T>A"},
            {"transcript_id": BRAF_ENSEMBL, "coding_sequence_name": "c.1799T>A"},
        ]
    }
    hgnc_gene = {"transcripts": [{"ensembl_transcript_id": BRAF_ENSEMBL, "mane_select": BRAF_MANE}]}
    assert cross_check(variant_gene, hgnc_gene, "38") == "NM_004333.6:c.1799T>A"


def test_cross_check_primary_transcript():
    """Without MANE, the HGNC primary transcript is preferred over the first transcript."""
    variant_gene = {
        "transcripts": [
            {"transcript_id": "ENST1", "coding_sequence_name": "c.1A>G"},
            {"transcript_id": "ENST2", "coding_sequence_name": "c.2A>G"},
        ]
    }
    hgnc_gene = {"transcripts": [{"ensembl_transcript_id": "ENST2", "is_primary": True}]}
    assert cross_check(variant_gene, hgnc_gene, "38") == "ENST2:c.2A>G"


def test_cross_check_without_hgnc_gene():
    """Without HGNC information, the first annotated transcript is used, with its Ensembl id."""
    variant_gene = {"transcripts": [{"transcript_id": "ENST1", "coding_sequence_name": "c.1A>G"}]}
    assert cross_check(variant_gene, None, "38") == "ENST1:c.1A>G"


@pytest.mark.parametrize(
    "build,transcripts,hgnc_gene",
    [
        # RefSeq annotated, primary only known from the gene
        (
            "37",
            [("NM_1.2", {"is_canonical": True}), ("NM_2.3", {})],
            {"primary_transcripts": ["NM_2"], "transcripts": []},
        ),
        # MANE from VEP that the HGNC transcript does not have
        (
            "38",
            [("ENST1", {"is_canonical": True}), ("ENST2", {"mane_select_transcript": "NM_9.1"})],
            {"transcripts": [{"ensembl_transcript_id": "ENST2"}]},
        ),
        # HGNC MANE is not used on GRCh37
        (
            "37",
            [("ENST1", {"is_canonical": True}), ("ENST2", {})],
            {"transcripts": [{"ensembl_transcript_id": "ENST2", "mane_select": "NM_9.1"}]},
        ),
    ],
)
def test_cross_check_same_transcript_as_variant_page(build, transcripts, hgnc_gene):
    """The export picks the same transcript as the variant page."""
    variant_gene = {
        "transcripts": [
            {
                "transcript_id": transcript_id,
                "coding_sequence_name": f"c.{number}A>G",
                "functional_annotations": [],
                "is_canonical": False,
                **extra,
            }
            for number, (transcript_id, extra) in enumerate(transcripts, start=1)
        ]
    }
    hgnc_gene = {"hgnc_symbol": "GENE", **hgnc_gene}

    page_gene = copy.deepcopy(variant_gene)
    update_transcripts_information(page_gene, hgnc_gene, {}, build)
    update_representative_gene(page_obj := {}, [page_gene])
    expected = page_obj["first_rep_gene"]["representative_transcript"]["hgvs_c_full"]

    assert cross_check(variant_gene, hgnc_gene, build) == expected


def test_locus_sort_key_orders_chromosomes_naturally():
    """Loci are sorted by chromosome number, then position."""
    identifiers = ["chrX-5-A-T", "chr10-2-A-T", "chr2-30-A-T", "chr2-4-A-T", "chrM-1-A-G"]
    assert sorted(identifiers, key=locus_sort_key) == [
        "chr2-4-A-T",
        "chr2-30-A-T",
        "chr10-2-A-T",
        "chrX-5-A-T",
        "chrM-1-A-G",
    ]


def test_export_acmg(adapter):
    """Evaluations of the same locus in different cases are one entry, without case ids."""
    # GIVEN a locus evaluated in two GRCh38 cases, at different times
    add_braf_hgnc_gene(adapter)
    add_case(adapter, "case_a")
    add_case(adapter, "case_b")
    variant_a = add_variant(adapter, "case_a")
    variant_b = add_variant(adapter, "case_b", variant_type="research")
    add_evaluation(
        adapter,
        variant_b,
        "likely_pathogenic",
        datetime.datetime(2024, 3, 1, 9, 0),
        criteria=[{"term": "PVS1", "comment": "seen in case_b"}, {"term": "PM2"}],
        user_name="John Roe",
    )
    add_evaluation(
        adapter,
        variant_a,
        "uncertain_significance",
        datetime.datetime(2023, 8, 15, 12, 0),
        criteria=[{"term": "PM2"}, {"term": "PP3"}],
    )

    # WHEN exporting
    document = export_acmg_classifications(adapter, export_date=datetime.date(2026, 12, 10))

    # THEN the document has the classified-variant/1 header
    assert document["format"] == "classified-variant/1"
    assert document["source"] == {
        "system": "scout",
        "export": "scout exported 2026-12-10",
        "assembly": "GRCh38",
    }
    # AND one entry with the newest classification and the comments oldest first
    assert document["variants"] == [
        {
            "ref": generate_md5_key(["7", "140753336", "A", "T", "clinical"]),
            "variant": "chr7-140753336-A-T",
            "crossCheck": "NM_004333.6:c.1799T>A",
            "gene": "BRAF",
            "classification": "likely_pathogenic",
            "comments": [
                {
                    "body": "classification uncertain_significance. ACMG PM2, PP3 (Scout)",
                    "author": "Jane Doe",
                    "date": "2023-08-15",
                },
                {
                    "body": "classification likely_pathogenic. ACMG PVS1, PM2 (Scout)",
                    "author": "John Roe",
                    "date": "2024-03-01",
                },
            ],
        }
    ]
    # AND no case ids or free-text criterion comments are in the export
    assert "case_a" not in str(document)
    assert "case_b" not in str(document)


def test_export_acmg_is_deterministic(adapter):
    """Exporting the same data twice gives the same document, sorted by locus."""
    add_case(adapter, "case_a")
    for position in (300, 100, 200):
        variant_obj = add_variant(adapter, "case_a", chromosome="1", position=position)
        add_evaluation(adapter, variant_obj, "benign", datetime.datetime(2025, 1, 1))

    export_date = datetime.date(2026, 12, 10)
    first = export_acmg_classifications(adapter, export_date=export_date)
    second = export_acmg_classifications(adapter, export_date=export_date)

    assert first == second
    assert [entry["variant"] for entry in first["variants"]] == [
        "chr1-100-A-T",
        "chr1-200-A-T",
        "chr1-300-A-T",
    ]


def test_export_acmg_skips_unexportable(adapter):
    """Evaluations that cannot be exported are skipped, the others are still exported."""
    created_at = datetime.datetime(2025, 1, 1)
    # GIVEN an exportable evaluation
    add_case(adapter, "case_ok")
    add_evaluation(adapter, add_variant(adapter, "case_ok", position=1), "benign", created_at)
    # AND evaluations without classification, without creation date, of a removed variant,
    # of a GRCh37 case, of a structural variant, of a deleted case
    add_evaluation(adapter, add_variant(adapter, "case_ok", position=2), "", created_at)
    add_evaluation(adapter, add_variant(adapter, "case_ok", position=3), "benign", None)
    removed = add_variant(adapter, "case_ok", position=4)
    adapter.variant_collection.delete_one({"_id": removed["_id"]})
    add_evaluation(adapter, removed, "benign", created_at)
    add_case(adapter, "case_37", genome_build="37")
    add_evaluation(adapter, add_variant(adapter, "case_37"), "pathogenic", created_at)
    add_case(adapter, "case_38")
    sv = add_variant(adapter, "case_38", alternative="<DEL>", category="sv")
    add_evaluation(adapter, sv, "pathogenic", created_at)
    orphan = {"_id": "gone", "variant_id": "gone", "case_id": "deleted_case"}
    add_evaluation(adapter, orphan, "pathogenic", created_at)
    # AND a CNV classification (Riggs et al. 2020) saved on a small variant
    add_evaluation(
        adapter,
        add_variant(adapter, "case_ok", position=5),
        "pathogenic",
        created_at,
        criteria=[{"term": "1A", "points": 0}],
        classification_type="cnv_loss",
    )

    # THEN only the exportable evaluation is exported
    variants = export_acmg_classifications(adapter)["variants"]
    assert [entry["variant"] for entry in variants] == ["chr7-1-A-T"]


def test_export_acmg_gene_without_hgnc_id(adapter):
    """A gene without HGNC id is exported with its stored symbol and transcripts."""
    add_case(adapter, "case_a")
    variant_obj = add_variant(adapter, "case_a")
    adapter.variant_collection.update_one(
        {"_id": variant_obj["_id"]}, {"$unset": {"genes.0.hgnc_id": ""}}
    )
    add_evaluation(adapter, variant_obj, "benign", datetime.datetime(2025, 1, 1))

    [entry] = export_acmg_classifications(adapter)["variants"]
    assert entry["gene"] == "BRAF"
    assert entry["crossCheck"] == "ENST00000288602:c.1919T>A"


def test_export_acmg_removed_variant(adapter):
    """When the evaluated variant was removed, the locus is found in another GRCh38 case."""
    created_at = datetime.datetime(2025, 1, 1)
    # GIVEN an evaluation whose variant is gone, but the locus is in another case
    add_case(adapter, "archived")
    archived_variant = add_variant(adapter, "archived")
    add_evaluation(adapter, archived_variant, "pathogenic", created_at)
    adapter.variant_collection.delete_one({"_id": archived_variant["_id"]})
    add_case(adapter, "other")
    add_variant(adapter, "other")

    # THEN the evaluation is still exported
    variants = export_acmg_classifications(adapter)["variants"]
    assert [entry["variant"] for entry in variants] == ["chr7-140753336-A-T"]


def test_export_acmg_institute(adapter):
    """Only evaluations made in the given institute are exported."""
    created_at = datetime.datetime(2025, 1, 1)
    add_case(adapter, "case_a")
    variant_obj = add_variant(adapter, "case_a")
    add_evaluation(adapter, variant_obj, "pathogenic", created_at, institute_id="cust000")

    assert len(export_acmg_classifications(adapter, institute_id="cust000")["variants"]) == 1
    assert export_acmg_classifications(adapter, institute_id="cust001")["variants"] == []


def test_export_acmg_build_37(adapter):
    """With build 37, only evaluations of GRCh37 cases are exported, with a GRCh37 header."""
    created_at = datetime.datetime(2025, 1, 1)
    # GIVEN an evaluated variant in a GRCh37 case, on MT, and one in a GRCh38 case
    add_case(adapter, "case_37", genome_build="37")
    variant_37 = add_variant(
        adapter, "case_37", chromosome="MT", position=3243, reference="A", alternative="G"
    )
    add_evaluation(adapter, variant_37, "pathogenic", created_at)
    add_case(adapter, "case_38")
    add_evaluation(adapter, add_variant(adapter, "case_38"), "benign", created_at)

    # WHEN exporting GRCh37
    document = export_acmg_classifications(adapter, build="37")

    # THEN the header says GRCh37 and only the GRCh37 variant is exported, named chrM
    assert document["source"]["assembly"] == "GRCh37"
    assert [entry["variant"] for entry in document["variants"]] == ["chrM-3243-A-G"]
    assert document["variants"][0]["classification"] == "pathogenic"
