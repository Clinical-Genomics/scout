# Clicking a classification again removes the latest evaluation

- **Status:** Accepted
- **Date:** 2026-12-14
- **References:** #6793, #6574, #4923

## Context

Clicking the active ACMG or ClinGen-CGC-VIGG (CCV) classification button on the variant page a
second time cleared the classification on the variant, but left its evaluation in the evaluations
list. The variant and the list then disagreed. Deleting an evaluation from the list instead
removes it and resets the variant to the previous evaluation of the case, or to no
classification.

Alternatives considered: keep the evaluations as a history and flag the current one, adding a
"classification reset" entry; or only clear the variant and mark the case's evaluations as no
longer current.

## Decision

A second click works like deleting the latest evaluation of the variant in that case. The
evaluation is deleted, the variant falls back to the classification of the previous evaluation
(or none), and an `acmg` or `ccv` event is still recorded in the case activity. See
`delete_evaluation_and_reset_classification` (shared with the evaluation delete button) and
`check_reset_variant_ccv_classification` in `scout/server/blueprints/variant/controllers.py`.
The CCV reset now also falls back to the previous evaluation when an evaluation is deleted from
the list.

## Consequences

The variant classification and the evaluations list agree after both ways of removing a
classification. The evaluation itself is not kept, only the activity event. If a history of
classification changes is wanted later, it needs a separate decision, which also applies to
other variant statuses.
