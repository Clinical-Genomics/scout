## IGV browser settings

### Default tracks

The default file formats for viewing alignments in Scout is [BAM][bam] or [CRAM][cram]. Scout utilizes the embeddable interactive genome visualization tool [igv.js][igv] to display sample tracks and the following default tracks, available in the IGV browser by default for both genome builds GRCh37 (hg19) and GRCh38 (hg38):

- Reference genome track
- Genes track
- ClinVar SNVs track
- ClinVar CNVs track
- gnomAD pext mean track

Reference genome and genes track are collected from the [Broad Institute Amazon S3 storage][amazon_s3], with the exception of old hg19 1kg references, which are served from a Japanese National Institute of Genetics mirror. The ClinVar and gnomAD pext tracks are available from the UCSC Genomics Institute [Sequence and Annotation Downloads][ucsc_downloads]

The gnomAD pext track shows the [proportion expressed across transcripts][pext] in coding regions, as the mean over GTEx tissues: from GTEx v7 for GRCh37, and GTEx v10 (gnomAD v4.1) for GRCh38. Regions with low pext are rarely included in expressed transcripts, so loss-of-function variants there are less likely to be damaging. Users can turn the track off in their IGV track settings on the variant page.

### Custom reference tracks

It is possible to add custom reference tracks to the IGV browser in Scout. This is done by adding a `CUSTOM_REFERENCE` dictionary to the Scout configuration file, with the following structure:

```python
# Custom IGV.js reference tracks: use a local mirror for the most part
CUSTOM_REFERENCE = {
    "37": {
        "id": "hg19",
        "name": "GRCh37 1kg decoy",
        "fastaURL": "/home/proj/production/scout_igv_tracks/seq/grch37_homo_sapiens_-d5-.fasta",
        "indexURL": "/home/proj/production/scout_igv_tracks/seq/grch37_homo_sapiens_-d5-.fasta.fai",
        "cytobandURL": "/home/proj/production/scout_igv_tracks/seq/cytoBand.txt.gz",
        "aliasURL": "https://raw.githubusercontent.com/igvteam/igv-data/refs/heads/main/data/hg19/hg19_alias.tab",
    },
    "38": {
        "id": "hg38",
        "name": "GRCh38",
        "fastaURL": "/home/proj/production/scout_igv_tracks/seq/grch38_homo_sapiens_-assembly-.fasta",
        "indexURL": "/home/proj/production/scout_igv_tracks/seq/grch38_homo_sapiens_-assembly-.fasta.fai",
        "cytobandURL": "/home/proj/production/scout_igv_tracks/seq/cytoBand.txt.gz",
        "aliasURL": "https://raw.githubusercontent.com/igvteam/igv-data/refs/heads/main/data/hg38/hg38_alias.tab",
        "chromosomeOrder": "chr1, chr2, chr3, chr4, chr5, chr6, chr7, chr8, chr9, chr10, chr11, chr12, chr13, chr14, chr15, chr16, chr17, chr18, chr19, chr20, chr21, chr22, chrX, chrY, chrM",
    },
}
```
It is possible to locally mirror only some of the files, and give URLs for others, but if you do add any `CUSTOM_REFERENCE` you will need to supply locations for all the keys as the default references will no longer be configured.

### Custom tracks

One or more custom tracks could be additionally loaded and visualized in the Scout IGV browser by including them in the general Scout configuration file.
Tracks can be given as URLs or as paths to local files on the Scout server.

`CUSTOM_IGV_TRACKS` and `CLOUD_IGV_TRACKS` are two names for the same setting: `CLOUD_IGV_TRACKS` is the older name, from before local files were supported, and is still read. Scout reads only one of them, and `CUSTOM_IGV_TRACKS` takes precedence, so if both are set the tracks in `CLOUD_IGV_TRACKS` are ignored. Use one of them, and add more groups of tracks to its list.

To add a public track of [type "variant"][igv_variant_track] to Scout use the following example line:
```
CUSTOM_IGV_TRACKS = [
    {
        "name": "custom_public_bucket",
        "access": "public",
        "tracks": [
            {
                "name": "Display name of track",
                "type": "variant",
                "format": "vcf",
                "build": "37", # or "38"
                "url": "url_to_resource",
                "indexURL": "url_to_resource_index",
            }
        ],
    },
]
```

Custom tracks are 70 pixels high unless they set a `height`. Tracks of type "wig" can also set `min`, `max`, `autoscale` and `color`. For example, to let users choose gnomAD pext tracks for single tissues, which UCSC provides for 50 GTEx tissues in `https://hgdownload.soe.ucsc.edu/gbdb/hg38/gnomAD/pext/` (and `.../gbdb/hg19/...`), add a group like this to your existing list:
```
CUSTOM_IGV_TRACKS = [
    {
        "name": "pext_tissues",
        "access": "public",
        "tracks": [
            {
                "name": "gnomAD pext Muscle - Skeletal",
                "type": "wig",
                "format": "bigwig",
                "build": "38",
                "url": "https://hgdownload.soe.ucsc.edu/gbdb/hg38/gnomAD/pext/Muscle_Skeletal.bw",
                "min": 0,
                "max": 1,
                "autoscale": False,
                "height": 40,
            },
        ],
    },
]
```

[bam]: https://software.broadinstitute.org/software/igv/BAM
[cram]: https://software.broadinstitute.org/software/igv/FileFormats/CRAM
[igv]: https://github.com/igvteam/igv.js
[amazon_s3]: https://s3.amazonaws.com/igv.broadinstitute.org
[ucsc_downloads]: https://hgdownload.soe.ucsc.edu/downloads.html
[igv_variant_track]: https://github.com/igvteam/igv.js/wiki/Variant-Track
[pext]: https://gnomad.broadinstitute.org/help/pext
