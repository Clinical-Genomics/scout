## What's new in 4.117?

*Posted: Dec 2026*

❄️ Scout 4.117 is here! ❄️ This release makes variant pages and variant lists faster, adds new evidence for variant interpretation such as ClinGen gene-disease validity and gnomAD pext, and brings TRGT waterfall plots to the STR reviewer.

### Highlights

* **Faster variant pages and lists.** The variant page looks up observations, manual ranks and tiers from other cases in bulk, and loads the loqusdb observations table after the page is shown, so a slow loqusdb no longer holds up the page. Tags, tiers, dismissals and mosaic tags save without reloading the page. Variants list pages need far fewer database lookups per page.

* **gnomAD pext in the IGV browser.** A new **gnomAD pext mean** track is shown by default. pext, the [proportion expressed across transcripts](https://gnomad.broadinstitute.org/help/pext), is the share of a gene's expression that comes from transcripts including a given position. Scout shows the mean over GTEx tissues for coding regions, the same values as on the gene pages in the [gnomAD browser](https://gnomad.broadinstitute.org/news/2024-11-gnomad-v4-pext/). A region with low pext is rarely part of the expressed transcripts. A loss-of-function variant there is less likely to be damaging, and could point to a transcript annotation error. The track is read from the UCSC Genome Browser downloads: GTEx v7 for GRCh37 and GTEx v10 (gnomAD v4.1) for GRCh38.
  *Already have IGV track settings saved?* New tracks are not added to them, so tick **gnomAD pext mean** under the IGV track settings on the variant page to see it.

* **ClinGen gene-disease validity.** ClinGen curations are loaded as MONDO disease terms, and shown with mode of inheritance and classification on the variant and disease pages.

* **TRGT waterfall plots on the STR reviewer.** TRGT waterfall plots are shown next to the allele plots, and all plots on the page are requested in parallel. A failed plot now shows the service's error message as a warning, naming the individual and plot.

* **SpliceAI instead of SPIDEX.** The SPIDEX variant filter is replaced by a SpliceAI score threshold. Saved filters with search terms that are no longer available, such as SPIDEX, now show a warning when loaded or audited. Filter thresholds of 0 are now applied instead of ignored.

* **More variant details.** gnomAD mitochondrial homoplasmic and heteroplasmic frequencies are shown. The variant page summary has a copyable transcript HGVS for the representative transcript, also used on the cancer variant summary, and variant events in the case activity panel show gene and HGVS.

* **"Under verification" status.** Labs can mark that an ordered verification is in progress.

### Also included

* Consistent tab navigation: links from variant and case lists, the case page and the variant page open in a new tab, while sidebar menu entries stay in the same tab.
* Gene panels: saving or auditing a panel updates its audit date without changing its version, pending changes are sorted by gene symbol, disease-associated transcripts are kept when updating panels from text files, and panel maintainers are documented.
* The coverage report in the case PDF report fits the page, with no clipped tables.
* Mosaicism assessments are shown as color-coded badges.
* STR fixes: zero motif counts, `PathologicStruc` in the newer Stranger format, decoded catalog annotations, and short variant names in Sanger orders.
* Exact matching of caller names when parsing filtered callers.
* SpliceAI scores, including zero and multi-gene scores, are shown in the variants list tooltips.
* Variant updates are refused for a variant that doesn't belong to the case in the URL, and the variant activity panel shows the event name for events without a description.
* The variant OMIM inheritance column no longer picks up models from ORPHA terms, and cancer SNV gene information uses the case genome build.
* Restored the BLAT visible sequence view in IGV browsers with default references.

### For Scout admins

* Update the indexes after installing, to add new indexes for ACMG and ClinGen-CGC-VIGG classifications:
  ```
  scout index --update
  ```
* The case report coverage needs `chanjo-report` 4.13.0, and TRGT waterfall plots need Scout-REViewer-service 0.3.
* UCSC also has pext tracks for 50 single GTEx tissues. The [IGV settings](../admin-guide/igv-settings.md) page shows how to offer some of them, e.g. skeletal muscle or brain cortex, as custom tracks on a fixed 0-1 scale.
* `scout serve` handles requests in threads, so an idle browser connection no longer delays page loads.
* Flask-Bootstrap is replaced by a local macro, and all dependencies now ship wheels, so `uv sync --no-build` works.
* A new [page for setting up Scout at a new site](../new-site.md) links to the relevant docs and related repositories.
* The documentation is built with Zensical instead of MkDocs.

### For developers

* `make test` runs the tests in a container, in parallel by default, starting from database snapshots.
* A [decision log (ADR)](https://github.com/Clinical-Genomics/scout/tree/main/docs/adr) records design decisions, including some earlier ones.

### More to come for pext

GTEx is post-mortem adult tissue, so exons used mainly during development can look poorly expressed. The original pext paper ([Cummings et al., Nature 2020](https://doi.org/10.1038/s41586-020-2329-2)) also computed pext from fetal brain RNA-seq. We hope to add more tissues in the future, such as developmental data from Developmental GTEx or BrainVar, and perhaps aggregated tracks for disease-relevant tissues.
