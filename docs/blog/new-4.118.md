## What's new in 4.118?

*Posted: Dec 2026*

Scout 4.118 is here! This release adds a PanelApp Australia gene link, a faster caseS page, more flexible IGV reference and track settings, and some fixes for the IGV viewers.

### Highlights

* **PanelApp Australia link.** Genes link to PanelApp Australia, next to the PanelApp UK link.

* **Faster caseS page.** New indexes speed up the lookup of ClinVar submission variants for each case.

* **IGV settings.** Custom IGV tracks loaded from the config file keep their `displayMode`, `sourceType` and `visibilityWindow` settings. A `CUSTOM_REFERENCE` entry only needs to list the files it changes, e.g. a local cytoband file, and the defaults are kept for the rest.

* **Sturdier IGV.** The splice junction (sashimi) viewer loads when a common IGV track has a boolean setting, such as the gnomAD pext track's autoscale. The IGV remote file proxy answers with a 502 and a one-line warning, instead of a server error, when the remote host can't be reached. The variants list and managed variants filters no longer fail with a JavaScript error for MT, which has a single whole-chromosome cytoband.

### Also included

* Saved variantS filters no longer store the page and scroll position of the variantS form.
* Numerous genes or HPO terms of a diagnosis are folded away behind a "+N more" link on the Diagnoses page.
* The cancer SV variant page and variant lists no longer derive an STR repeat count for variants that are not STRs.
* Documentation blog posts are listed with the latest release first.

### For Scout admins

* Update the indexes after installing, to add the new indexes for ClinVar submission variants:
  ```
  scout index --update
  ```

### For developers

* The ACMG, CNV and ClinGen-CGC-VICC classification code has moved to a dedicated `classify` blueprint, out of the variant blueprint.
