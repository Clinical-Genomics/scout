## What's new in 4.117?

*Posted: Dec 2026*

❄️ Scout 4.117 is here! ❄️ This release makes variant pages and variant lists noticeably faster, adds new evidence for variant interpretation, brings TRGT waterfall plots to the STR reviewer, and replaces the SPIDEX filter with a SpliceAI threshold.

### Highlights

* **Faster variant pages and lists.** Observations, manual ranks and tiers from other cases are looked up in bulk, and the loqusdb observations table loads after the page is shown, so a slow loqusdb no longer holds up the page. Variant lists need far fewer database lookups per page.

* **Variant forms save without reloading.** Tags, AMP and ESCAT tiers, dismissal and mosaic tags on the variant page are saved in place, confirmed with a message and an updated activity panel.

* **More evidence for variant interpretation.**
  * A new **gnomAD pext mean** IGV track, shown by default. Already have IGV track settings saved? Tick **gnomAD pext mean** under the IGV track settings on the variant page.
  * **ClinGen gene-disease validity** curations, shown with mode of inheritance and classification on the variant and disease pages.
  * gnomAD **mitochondrial** homoplasmic and heteroplasmic AF, AC and AN.
  * A copyable transcript HGVS in the variant page summary, and gene and HGVS next to the coordinates for variant events in the case activity panel.

* **Better STR review.** TRGT waterfall plots are shown next to the allele plots on the STR reviewer page. STR motif counts of zero are now displayed as valid sizes, and `PathologicStruc` is parsed in the newer Stranger format.

* **SpliceAI replaces SPIDEX in the variants filter.** Saved filters containing search terms that are no longer available now show a warning when loaded or audited. Filter thresholds of 0 are now applied instead of being ignored.

* **"Under verification" status** for variants with a verification ordered, so the lab can mark that it is in progress.

### Also included

* Links from hub pages to genes, panels, cases and variants open in a new tab, while sidebar entries stay in the same tab.
* Gene panels: saving or auditing a panel updates its audit date without changing its version or creation date, and pending changes are sorted by gene symbol.
* The coverage report in the case PDF report fits the page.
* Mosaicism assessments are shown as color-coded badges.
* Compounds for structural variants are sorted by rank score.
* Several fixes: SpliceAI shown in variants list tooltips, variant updates refused for variants outside the case in the URL, OMIM inheritance models no longer taken from ORPHA terms, and BLAT sequence view restored in IGV.

### For Scout admins

* After installing, add the new ACMG and ClinGen-CGC-VIGG indexes:
  ```
  scout index --update
  ```
* The case report coverage needs `chanjo-report` 4.13.0, and TRGT waterfall plots need Scout-REViewer-service 0.3.
* Custom IGV tracks can set `height`, `min`, `max`, `autoscale` and `color`, e.g. to offer single-tissue pext tracks on a fixed 0-1 scale. See the [IGV settings](../admin-guide/igv-settings.md) page.
* A new [page for setting up Scout at a new site](../new-site.md) links to the relevant docs and repositories.
* `scout serve` handles requests in threads, so an idle browser connection no longer delays page loads.
* The documentation is built with Zensical instead of MkDocs.

### For developers

* `make test` runs the tests in a container, in parallel, starting from database snapshots.
* A [decision log (ADR)](https://github.com/Clinical-Genomics/scout/tree/main/docs/adr) records design decisions.
