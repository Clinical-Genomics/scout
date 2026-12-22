# Some variants are always loaded, whatever the rank score threshold

- **Status:** Accepted
- **Date:** 2019-10-11 (ClinVar); managed variants 2020-10-01; causatives in other cases 2023-10-04;
  ClinVar conflicts by submitted classification 2026-12-17
- **References:** #1105, #1317, #1379, #2065, #4087, #4090, #5922, #5924, #5133

## Context

Variants are only loaded above a rank score threshold, to avoid clogging the database with
millions of variants. Known pathogenic variants with a low rank score, such as founder,
reduced-penetrance or non-exonic variants, would then be missed.

ClinVar "Conflicting classifications of pathogenicity" covers very different variants: P/LP
against VUS or benign, but also e.g. VUS against benign. ClinVar's `CLNSIGCONF` lists the
classifications behind a conflict with their number of submissions, e.g.
`Uncertain_significance(1)|Benign(2)|Likely_benign(2)`. The pipelines annotate it via VEP as
`CLINVAR_CLNSIGCONF` (Clinical-Genomics/raredisease#42, Clinical-Genomics/servers#2079), and Scout
stores it on the variant as `clnsig_conflicts`.

## Decision

`MongoAdapter._load_variants` (`scout/adapter/mongo/variant_loader.py`) loads a variant when any
of these holds, checked lazily in this order:

- it has no rank score, or its rank score is above the threshold
- it is mitochondrial
- it is an STR
- it is ClinVar pathogenic or likely pathogenic, or ClinVar conflicting with at least one P, LP or
  VUS submission (`is_pathogenic` in `scout/parse/variant/clnsig.py`)
- it matches a managed variant (`_is_managed`)
- it is causative in another case (`_is_causative_other_cases`)

For ClinVar conflicts, a conflict only between benign and likely benign submissions is not a
reason to load. A conflict without a `CLNSIGCONF` breakdown is loaded, so that older annotations
lose nothing. `is_pathogenic` reads ClinVar from `INFO` (`CLNSIG`, `CLNSIGCONF`) and from the VEP
CSQ fields `CLINVAR_CLNSIG`, `CLIN_SIG` and `CLINVAR_CLNSIGCONF`, by name using the VEP header.
Without a VEP header, any CSQ string mentioning "pathogenic" or "conflicting" loads the variant.

## Consequences

- The ClinVar rule ensures that odd pathogenic variants are not overlooked on load, and frees the
  rank model from having to catch them (#1317). The terms were limited to P, LP and conflicting,
  not "everything except benign".
- Conflicts are narrowed by their submitted classifications rather than dropped, since a single
  P/LP or VUS submission is worth a look in rare disease analysis (#5133).
- Reading the CSQ fields by name also stopped other CSQ fields from loading variants: the earlier
  substring check on the whole CSQ string matched e.g. AlphaMissense `likely_pathogenic` (#5133).
- The SNV clinical filter, through "Include conflicts", returns conflicts with a P/LP submission
  alongside ClinVar P/LP variants (#5133; see the [variants user guide](../user-guide/variants.md)).
- Managed variants (#1105) were chosen as an editable list in Scout over pushing the problem
  upstream to the rank models.
- Causatives from other cases overlap with ClinVar, but are kept because of the delay before
  ClinVar annotates a new causative (#4087).
- Managed and causative lookups are cached once per load, which cut load time about 8–10 times
  (#5924).
- MT variants are of interest to the metabolic labs and always loaded, even if the rank model is not trained for them.
- STR variants are always loaded, as they are currently few and essentially all of clinical interest, and the rank model is not trained for them.
- scout_loader follows the same rules, and needs to be kept in step.
- Described for admins in [Loading variants](../admin-guide/loading-variants.md).

## History

Earlier versions of this record are in the git history of this file.

- 2019-10-11: ClinVar P, LP and conflicting variants always loaded (#1317, #1379).
- 2020-10-01: managed variants always loaded (#2065).
- 2023-10-04: causatives in other cases always loaded (#4090).
- 2026-12-17: ClinVar conflicts loaded only with a P, LP or VUS submission, or without
  `CLNSIGCONF`; CSQ ClinVar fields read by name (#5133).
