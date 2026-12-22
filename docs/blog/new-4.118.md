## What's new in 4.118?

*Posted: Dec 2026*

Scout 4.118 is here! This release adds a PanelApp Australia gene link, a faster caseS page, local copies of IGV tracks, a safer IGV file proxy, and some fixes for the IGV viewers.

### Highlights

* **PanelApp Australia link.** Genes link to PanelApp Australia, next to the PanelApp UK link.

* **Faster caseS page.** New indexes speed up the lookup of ClinVar submission variants for each case.

* **Local copies of IGV tracks.** A custom track in `CUSTOM_IGV_TRACKS` with the same name as a built-in track, such as gnomAD pext mean, replaces it, so a site can serve its own copy of the file and keep working if the remote host is down or blocks the server. A `CUSTOM_REFERENCE` entry only needs to list the files it changes, e.g. a local cytoband file, and the defaults are kept for the rest. The [download resources](../admin-guide/download-resources.md) page lists which files the Scout server fetches and which the user's browser fetches. Custom tracks also pass their `displayMode`, `visibilityWindow` and `sourceType` settings on to the IGV viewer.

* **Safer IGV file proxy.** The proxy no longer passes the Scout session cookie or other browser headers on to the remote hosts, only the byte range and cache headers, and it no longer passes remote cookies back. It reuses connections and retries a failed connection once. Successful responses for common and configured tracks can be cached by browsers and shared proxies for a day.

* **Sturdier IGV.** The splice junction (sashimi) viewer loads when a common IGV track has a boolean setting, such as the gnomAD pext track's autoscale. The IGV remote file proxy answers with a 502 and a one-line warning, instead of a server error, when the remote host can't be reached. The variants list and managed variants filters no longer fail with a JavaScript error for MT, which has a single whole-chromosome cytoband.

### Also included

* Saved variantS filters no longer store the page and scroll position of the variantS form.
* Numerous genes or HPO terms of a diagnosis are folded away behind a "+N more" link on the Diagnoses page.
* The cancer SV variant page and variant lists no longer derive an STR repeat count for variants that are not STRs.
* Documentation blog posts are listed with the latest release first.
* The default GRCh38 cytoband file now comes from UCSC, since the old location returned 403.

### For Scout admins

* Update the indexes after installing, to add the new indexes for ClinVar submission variants:
  ```
  scout index --update
  ```
* If you serve a local cytoband file, its chromosome names must match the reference FASTA (`1` for hs37d5, `chr1` for GRCh38). Otherwise the ideogram stays blank, without an error.

### For developers

* The ACMG, CNV and ClinGen-CGC-VICC classification code has moved to a dedicated `classify` blueprint, out of the variant blueprint.
