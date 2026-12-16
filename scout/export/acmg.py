"""Export of ACMG classifications, for loading into a local variant library.

The export is a single JSON document in the classified-variant/1 format, with one entry per
small variant locus of one genome build. Each entry has the newest classification and one comment per ACMG
evaluation. Case and sample ids and other patient-linked information are left out.

The export is stateless and deterministic: the same evaluations give the same variant entries in
the same order, so a consumer can recognise what it has already loaded.
"""

import datetime
import logging
from collections import Counter

from scout.constants import CHROMOSOMES_38
from scout.constants.acmg import ACMG_MAP
from scout.parse.variant.ids import parse_variant_id
from scout.server.extensions.variant_library_extension import locus_identifier
from scout.server.utils import get_case_genome_build
from scout.utils.cnv_acmg import is_cnv_classification_type
from scout.utils.hgvs import get_representative_transcript, transcript_hgvs
from scout.utils.variant_genes import add_hgnc_transcript_info, get_most_severe_gene

LOG = logging.getLogger(__name__)

FORMAT = "classified-variant/1"
ASSEMBLIES = {"37": "GRCh37", "38": "GRCh38"}
CLASSIFICATIONS = set(ACMG_MAP.values())
DATE_FORMAT = "%Y-%m-%d"


def criterion_term(criterion: dict) -> str:
    """Return the ACMG criterion code, with its strength modifier, e.g. PP3 or PVS1_Moderate.

    Args:
        criterion: an ACMG evaluation criterion, with "term" and optional "modifier"

    Returns:
        the criterion code
    """
    if criterion.get("modifier"):
        return f"{criterion['term']}_{criterion['modifier']}"
    return criterion["term"]


def comment_body(evaluation: dict, with_criterion_comments: bool = False) -> str:
    """Return the comment text for an ACMG evaluation.

    For example "classification likely_pathogenic. ACMG PM2, PP3 (Scout)". The free-text
    comments of the criteria are only added on request, since they may hold patient information.

    Args:
        evaluation: an ACMG evaluation from the database
        with_criterion_comments: add the free-text comments of the criteria

    Returns:
        the comment text
    """
    criteria = [
        criterion for criterion in evaluation.get("criteria") or [] if criterion.get("term")
    ]
    parts = [f"classification {evaluation['classification']}"]
    if criteria:
        parts.append("ACMG " + ", ".join(criterion_term(criterion) for criterion in criteria))
    if with_criterion_comments:
        for criterion in criteria:
            comment = " ".join((criterion.get("comment") or "").split())
            if comment:
                parts.append(f"{criterion_term(criterion)}: {comment}")
    return ". ".join(parts) + " (Scout)"


CANDIDATE_PROJECTION = {
    field: 1
    for field in (
        "case_id",
        "category",
        "chromosome",
        "position",
        "reference",
        "alternative",
        "genes",
    )
}


def cross_check(variant_gene: dict, hgnc_gene: dict | None, build: str) -> str | None:
    """Return the HGVS c. of the representative transcript, e.g. NM_004333.6:c.1799T>A.

    The transcript is prepared and selected as on the variant page, but without gene panel
    information, which depends on the case.

    Args:
        variant_gene: a gene of the variant, with its transcripts
        hgnc_gene: the HGNC gene of the export's genome build with its transcripts, if found
        build: the genome build, "37" or "38"

    Returns:
        the HGVS c. descriptor, or None if there is no transcript with a c. change
    """
    hgnc_transcripts = {
        transcript["ensembl_transcript_id"]: transcript
        for transcript in (hgnc_gene or {}).get("transcripts", [])
    }
    transcripts = []
    for transcript in variant_gene.get("transcripts") or []:
        transcript = dict(transcript)
        transcript.pop("is_disease_associated", None)
        if hgnc_gene:
            add_hgnc_transcript_info(
                transcript=transcript,
                hgnc_transcript=hgnc_transcripts.get(transcript.get("transcript_id"), {}),
                variant_gene={},
                hgnc_gene=hgnc_gene,
                genome_build=build,
            )
        transcripts.append(transcript)

    transcript = get_representative_transcript({"transcripts": transcripts})
    return transcript_hgvs(transcript)["hgvs_c_full"] if transcript else None


def locus_sort_key(identifier: str) -> tuple:
    """Sort key for a Variant Library identifier, in chromosome and position order.

    Args:
        identifier: a variant identifier, e.g. chr7-140753336-A-T

    Returns:
        a tuple of chromosome index, position, reference and alternative allele
    """
    chromosome, position, reference, alternative = identifier.split("-")
    return (CHROMOSOMES_38.index(chromosome[3:]), int(position), reference, alternative)


class AcmgExport:
    """Collects ACMG evaluations into a classified-variant/1 document."""

    def __init__(self, adapter, build: str = "38", with_criterion_comments: bool = False):
        """Set up the export.

        Args:
            adapter: a MongoAdapter
            build: the genome build to export, "37" or "38"
            with_criterion_comments: add the free-text comments of the criteria
        """
        self.adapter = adapter
        self.build = build
        self.with_criterion_comments = with_criterion_comments
        self._case_builds: dict[str, str | None] = {}
        self._hgnc_genes: dict[int, dict | None] = {}

    def case_build(self, case_id: str) -> str | None:
        """Return the genome build ("37" or "38") of a case, or None if the case is not found."""
        if case_id not in self._case_builds:
            case_obj = self.adapter.case(case_id=case_id, projection={"genome_build": 1})
            self._case_builds[case_id] = get_case_genome_build(case_obj) if case_obj else None
        return self._case_builds[case_id]

    def hgnc_gene(self, hgnc_id: int | None) -> dict | None:
        """Return the HGNC gene of the export's build, with transcripts, for an HGNC id."""
        if hgnc_id is None:
            return None
        if hgnc_id not in self._hgnc_genes:
            self._hgnc_genes[hgnc_id] = self.adapter.hgnc_gene(hgnc_id, build=self.build)
        return self._hgnc_genes[hgnc_id]

    def evaluated_variant(self, evaluation: dict) -> dict | None:
        """Return the variant of an evaluation.

        The variant itself may have been removed, for example when the case was archived or
        rerun. The same locus is then looked up in another case of the same genome build.
        """
        variant_obj = self.adapter.variant(
            document_id=evaluation.get("variant_specific"), with_gene_info=False
        )
        if variant_obj:
            return variant_obj
        for candidate in self.adapter.variants_by_variant_id(
            evaluation.get("variant_id"), projection=CANDIDATE_PROJECTION
        ):
            if self.case_build(candidate.get("case_id")) == self.build:
                return candidate
        return None

    def variant_entry(self, identifier: str, variant_obj: dict, evaluations: list[dict]) -> dict:
        """Return the export entry for a variant locus and its evaluations, oldest first."""
        entry = {
            "ref": parse_variant_id(
                str(variant_obj["chromosome"]),
                str(variant_obj["position"]),
                variant_obj["reference"],
                variant_obj["alternative"],
                "clinical",
            ),
            "variant": identifier,
        }
        variant_gene = get_most_severe_gene(variant_obj.get("genes"))
        if variant_gene:
            hgnc_gene = self.hgnc_gene(variant_gene.get("hgnc_id"))
            hgvs = cross_check(variant_gene, hgnc_gene, self.build)
            if hgvs:
                entry["crossCheck"] = hgvs
            symbol = (hgnc_gene or {}).get("hgnc_symbol") or variant_gene.get("hgnc_symbol")
            if symbol:
                entry["gene"] = symbol
        entry["classification"] = evaluations[-1]["classification"]
        entry["comments"] = [
            {
                "body": comment_body(evaluation, self.with_criterion_comments),
                "author": evaluation.get("user_name") or evaluation.get("user_id"),
                "date": evaluation["created_at"].strftime(DATE_FORMAT),
            }
            for evaluation in evaluations
        ]
        return entry

    def variants(self, institute_id: str | None = None) -> list[dict]:
        """Return the export entries for all exportable evaluations, in locus order.

        Args:
            institute_id: only export evaluations made in this institute

        Returns:
            one entry per variant locus
        """
        loci: dict[str, dict] = {}
        skipped: Counter = Counter()
        for evaluation in self.adapter.evaluations(institute_id=institute_id):
            reason = self._add_evaluation(loci, evaluation)
            if reason:
                skipped[reason] += 1

        for reason, count in sorted(skipped.items()):
            LOG.info("Skipped %s ACMG evaluations: %s", count, reason)
        LOG.info("Exporting %s classified variants", len(loci))

        return [
            self.variant_entry(identifier, loci[identifier]["variant"], loci[identifier]["evals"])
            for identifier in sorted(loci, key=locus_sort_key)
        ]

    def _add_evaluation(self, loci: dict[str, dict], evaluation: dict) -> str | None:
        """Add an evaluation to its variant locus, or return why it is not exported."""
        if is_cnv_classification_type(evaluation.get("classification_type")):
            return "CNV classification (Riggs et al. 2020), not ACMG small variant criteria"
        if evaluation.get("classification") not in CLASSIFICATIONS:
            return "no ACMG classification"
        if not isinstance(evaluation.get("created_at"), datetime.datetime):
            return "no creation date"
        case_build = self.case_build(evaluation.get("case_id"))
        if case_build is None:
            return "case not found"
        if case_build != self.build:
            return f"case not on genome build {ASSEMBLIES[self.build]}"
        variant_obj = self.evaluated_variant(evaluation)
        if variant_obj is None:
            return "variant not found"
        identifier = locus_identifier(variant_obj)
        if identifier is None:
            return "not a small variant that can be named chr-pos-ref-alt"
        locus = loci.setdefault(identifier, {"variant": variant_obj, "evals": []})
        locus["evals"].append(evaluation)
        return None


def export_acmg_classifications(
    adapter,
    institute_id: str | None = None,
    build: str = "38",
    with_criterion_comments: bool = False,
    export_date: datetime.date | None = None,
) -> dict:
    """Return all ACMG classifications as one classified-variant/1 document.

    Args:
        adapter: a MongoAdapter
        institute_id: only export evaluations made in this institute
        build: the genome build to export, "37" or "38"; evaluations of cases on the other
            build are skipped
        with_criterion_comments: add the free-text comments of the ACMG criteria
        export_date: the date of the export, default today

    Returns:
        the export document
    """
    export_date = export_date or datetime.date.today()
    exporter = AcmgExport(adapter, build=build, with_criterion_comments=with_criterion_comments)
    return {
        "format": FORMAT,
        "source": {
            "system": "scout",
            "export": f"scout exported {export_date.strftime(DATE_FORMAT)}",
            "assembly": ASSEMBLIES[build],
        },
        "variants": exporter.variants(institute_id=institute_id),
    }
