## gnomAD pext in the IGV browser

*Posted: Dec 10 2026*

The IGV browser in Scout now has a **gnomAD pext mean** track, shown by default.

pext, the [proportion expressed across transcripts](https://gnomad.broadinstitute.org/help/pext), is the share of a gene's expression that comes from transcripts including a given position. Scout shows the mean over GTEx tissues for coding regions, the same values as on the gene pages in the [gnomAD browser](https://gnomad.broadinstitute.org/news/2024-11-gnomad-v4-pext/). A region with low pext is rarely part of the expressed transcripts. A loss-of-function variant there is less likely to be damaging, and could point to a transcript annotation error. The track is read from the UCSC Genome Browser downloads: GTEx v7 for GRCh37 and GTEx v10 (gnomAD v4.1) for GRCh38.

*Already have IGV track settings saved?* New tracks are not added to them, so tick **gnomAD pext mean** under the IGV track settings on the variant page to see it.

*Scout admins!* UCSC also has pext tracks for 50 single GTEx tissues. The [IGV settings](../admin-guide/igv-settings.md) page shows how to offer some of them, e.g. skeletal muscle or brain cortex, as custom tracks on a fixed 0-1 scale.

### More to come

GTEx is post-mortem adult tissue, so exons used mainly during development can look poorly expressed. The original [pext preprint](https://www.biorxiv.org/content/10.1101/554444v2.full) already discusses fetal brain expression. We hope to add more tissues in the future, such as developmental data from Developmental GTEx or BrainVar, and perhaps aggregated tracks for disease-relevant tissues.
