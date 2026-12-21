# CNV classification (Riggs et al. 2020) stored as ACMG evaluations

- **Status:** Accepted
- **Date:** 2026-12-04
- **References:** #4596, #4476

## Context

Labs asked to classify copy number losses and gains in Scout with the ACMG/ClinGen technical
standards for constitutional CNVs (Riggs et al. 2020), as they do SNVs with the ACMG criteria
(#4596). Until then the SV page offered the SNV form with a warning, and a link to the ClinGen CNV
Pathogenicity Calculator (#4476), which has no API.

The CNV rubrics give points per criterion, often within a range the user chooses, and the total
points give the class directly. The classes are the same as for SNVs: pathogenic, likely
pathogenic, uncertain significance, likely benign and benign.

The alternative was a separate collection and variant field, as for the ClinGen-CGC-VICC
oncogenicity classification (ADR 0005). That made sense for CCV because its classes differ from the
ACMG ones. For CNVs it would have duplicated the handling of the variant classification in
causatives, case reports, ClinVar submissions and filters.

## Decision

- CNV evaluations are stored in the `acmg` collection with
  `classification_type` set to `cnv_loss` or `cnv_gain`. SNV evaluations have no
  `classification_type`, so existing documents need no migration.
- CNV criteria store the points given (`points`) instead of a strength `modifier`. Criterion codes
  such as `2A` mean different things for losses and gains, so they are always read together with
  the `classification_type`.
- The result sets the variant's `acmg_classification`, like an SNV evaluation. Deleting the latest
  evaluation reverts it to the previous one, whatever its type.
- The rubrics are reimplemented in `scout/constants/cnv_acmg.py` and `scout/utils/cnv_acmg.py`,
  following the ClinGen calculator for points, ranges and which criteria may not be combined.
  One deviation: 4L, 4M, 4N and 4O exclude each other. The calculator only enforces 4L/4M, though
  its markup marks all four as exclusive. Revisit if several studies with differing results need
  to be scored together.
  Points outside a criterion's range are limited to it. The class is given by the rounded total:
  P ≥ 0.99, LP 0.90 to 0.98, VUS -0.89 to 0.89, LB -0.90 to -0.98, B ≤ -0.99.
- The form (`classify.variant_cnv_acmg`) shows hints but does not check criteria: the number of
  genes overlapping the interval, and ClinGen dosage sensitivity curated genes and regions.

## Consequences

- Code that reads evaluations from the `acmg` collection must check `classification_type` before
  interpreting criteria. The evaluation page, variant page list and case report do. Evaluations
  from other cases on the variants list show the classification only.
- A variant can carry SNV and CNV evaluations; its classification is the latest one.
- The rubrics are copied, not fetched. They need updating by hand if ClinGen revises them.
- ClinVar submissions use the variant's ACMG classification, but do not yet include the CNV
  criteria.
- Not implemented yet: a sandbox CNV form for variants outside Scout, and suggestions for section 2
  from breakpoint overlap with exons.
