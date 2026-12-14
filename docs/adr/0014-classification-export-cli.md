# CLI structure for exporting classifications

- **Status:** Accepted
- **Date:** 2026-12-14
- **References:** #6809, #6813, #6821

## Context

Scout has several kinds of classification, on different kinds of variants: ACMG, ClinGen-CGC-VICC
oncogenicity (see [0005](0005-ccv-oncogenicity.md)), manual rank, and to some extent the reasons for
dismissing a variant. Only ACMG classifications of small variants can be exported so far. A
`scout export` subcommand for each kind would repeat similar options next to unrelated exports.

## Decision

- Classifications are exported with `scout export classification <kind> --type <variant type>`,
  e.g. `scout export classification acmg --type snv`.
- The kind is a subcommand of the `classification` group in
  `scout/commands/export/classification.py`, since kinds differ in classification values, stored
  data and options.
- The variant type is the `--type` option. `snv` covers SNVs and indels, also in cancer cases.

## Consequences

- A new kind of classification is a new subcommand, e.g. `scout export classification ccv`.
- A new variant type is a new `--type` choice, e.g. `sv`.
- Each export holds one kind, since a locus has one `classification` in the `classified-variant/1`
  format.
