# Findings: pinnable items that are not variants

- **Status:** Proposed
- **Date:** 2026-12-01
- **References:** discussion #5285 (pin button for SMN copy number and other non-variant entries)

## Context

Pinning, commenting, and reporting are built on variant documents. `pin_variant` stores variant ids
in `case.suspects`, and the case page, the case report, the dashboard and the commands that delete
variants all read that list. Results from SMNCopyNumberCaller (a TSV) and Paraphase (a JSON) are
stored as attributes of the case and its individuals, not as variants, so they could not be pinned
although users treat them as concrete calls.

The alternatives were:

- **Convert the output to VCF upstream** and load it as variants. This is the preferred long term
  direction, since it gives every variant feature for free and keeps Scout generic. It needs the
  pipelines to change, every case to be rerun, and the output is an awkward fit for VCF: copy number
  across paralogs, phased haplotypes and gene conversion.
- **Create variant documents in Scout** when loading. It works at once, but puts domain knowledge of
  each caller into Scout, and requires choices of id, category, ranking and representation, and of
  whether normal regions become variants.
- **Pinned case tags** only. This is the existing workaround, but it is case level, without
  comments or a history per item.

Other kinds of results are likely to have the same problem, for instance optical mapping and manual
copy number calls, so the solution should not be specific to dark regions.

## Decision

Add *findings*: items that can be pinned, commented and reported, and are not variants. They do not
replace converting to variants, and can be used until that exists.

- A finding has a stable id built from what it is, `type|key`, for instance `paraphase|PMS2` or
  `smn|cn` (`scout/build/finding.py`). Because the id does not depend on where the data is stored,
  it survives a case reload.
- A finding is pinned at case level, like a variant. A result that concerns several samples is one
  finding: the values of each sample are part of its snapshot, not of its identity. There is no way
  to pin a result for one sample only, so there is one level of pinning, not two.
- Pinned findings are embedded in the case document as `pinned_findings`, apart from `suspects`,
  which only holds variant ids. Each holds the identity, a label, a snapshot of its data when it was
  pinned, and who pinned it and when. No migration is needed.
- Events use a new `finding` category with a `finding_id`, so finding comments are not shown among
  the case comments. Pin and unpin are also saved as `case` events, for the activity panel
  (`scout/adapter/mongo/finding_events.py`).
- Pinning is idempotent. Pinning a pinned finding, or unpinning one that is not pinned, changes
  nothing and creates no events.
- A *finding type* (`scout/utils/findings/`) describes a kind of finding with two pure functions
  that read the case dictionary: `resolve`, which returns label, status, summary and snapshot, and
  `keys`, which lists what the case offers. The finding type is an open string. Storage, events and
  the generic parts of the interface do not depend on the set of types.
- The server never builds a finding from request data. It builds the finding from the case data
  (`finding_from_case`), so only findings the case contains can be pinned, and label and snapshot
  come from the data.
- A pin is compared to the case data (`finding_state`) and shown as *current*, *changed*, *missing*
  or *unknown type*. Pins that are missing or of an unknown type can still be commented and
  unpinned.

SMN copy number is one finding for the case, with the copy numbers and SMA calls of each sample,
and the most severe status of any sample (SMA, then carrier, then normal). Paraphase is one finding
per region, with the most severe status among the affected individuals, as on the dark regions
page. Pinning per sample was considered for SMN, since the caller writes one row per sample, but
was rejected: it gave two levels of pinning on the same page, and a pin per individual is unlike
how variants are pinned.

### Other kinds of findings

SMN and Paraphase are the first types, not the only ones. The same model is meant for other
results that are not variants, for instance OMICS outliers (expression or methylation), UPD, and
manual SVs from GENS or vcf2cytosure. To make them fit, a finding describes what it is with more
than its id. These fields are part of the stored finding, but not of its identity, so a pin keeps
its id when they change:

- `type` is the category (`paraphase`, `smn`, later e.g. `omics_outlier`). An optional `subtype`
  refines it, e.g. `expression` or `methylation`.
- `hgnc_ids` is an optional list of the genes the finding concerns, as HGNC ids like elsewhere in
  Scout. Paraphase regions and SMN have such genes. It is used to find cases by pinned gene, and
  later to connect a finding to overlapping variants.
- An optional position (genome build, chromosome, start, end) for findings that are a region, such
  as an SV or UPD segment.

Each finding type fills these in from the case data in `resolve`, as it does for label and snapshot.
The server still never takes them from the request. Cases are found by pinned gene by searching
`pinned_findings.hgnc_ids` as well as the genes of pinned variants, with an index on that field.

The snapshot keeps what was true when the finding was pinned, including whether each sample was
affected, since it is what decides the case level status of a Paraphase region and how the samples
are read. A later change of phenotype then shows the pin as *changed*.

Findings are pinned at case level, but a result can belong to a single sample, an expression
outlier for instance. For such a type the sample is part of the key (the key can hold anything but
`|`), so it is still `type|key`, one finding per outlier. This is a choice of that type, not a
second level of pinning.

### Adding a finding type

1. Define a `FindingType` in `scout/utils/findings/`, see `smn.py` and `paraphase.py`, and register
   it in `scout/utils/findings/__init__.py`. Give it an `endpoint` if there is a page that shows it.
2. Add `pin_finding_button` (`scout/server/blueprints/findings/templates/findings/macros.html`) to
   that page, with the finding id. Use `standalone=False` inside an existing form.
3. Add tests for `resolve` and `keys` on plain case dictionaries.

The routes, the case page panel, and the case report need no change.

## Consequences

- Pins and comments work for the results that were missing them, without waiting for upstream
  changes or rerunning cases.
- Findings are deliberately weaker than variants. They can not be marked causative, classified, or
  used in ClinVar, Matchmaker Exchange or Beacon submissions. A kind of result that needs those is
  better loaded as variants.
- `resolve` and `keys` only read the case document. Data that lives elsewhere has to be in the case
  document first.
- A finding is identified by type and key. A key can not contain `|`, and findings with such keys
  are left out of the lists. An id has no separate sample part, `type|key|sample` is not valid. A
  type whose results belong to one sample puts the sample in the key.
- The case level status of a Paraphase region is decided in one place,
  `case_level_status` in `scout/utils/findings/paraphase.py`, which both findings and the dark
  regions page use, so they can not disagree. A test compares them on the demo case.
- If the pipelines start to provide VCF for these results, the findings of those types can be
  replaced by variants. Existing pins would not carry over, as they are not variants.
