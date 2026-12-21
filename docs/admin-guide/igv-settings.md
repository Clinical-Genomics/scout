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

Two more tracks support the interpretation of missense variants. They are not shown by default; users can turn them on in their IGV track settings on the variant page:

- **gnomAD missense constraint**: regions of a gene's transcript with their missense observed/expected (O/E) ratio. GRCh38 shows the [gnomAD v4.1.1 missense constraint regions][gnomad_mcr], GRCh37 the older gnomAD v2.1.1 regional missense constraint. Regions are coloured by the O/E cut-offs that the gnomAD authors calibrated against the ClinGen framework for ACMG PP2 and BP1: dark red for PP2 moderate (O/E ≤ 0.36), orange for PP2 supporting (O/E ≤ 0.59), grey for no evidence, light blue for BP1 supporting (O/E > 0.97) and blue for BP1 moderate (O/E > 1.23). The cut-offs were calibrated on the v4.1.1 regions, so the GRCh37 colours are an approximation. Click a region for its gene, transcript, observed and expected counts, and gnomAD coverage. Constraint is weaker in genes for recessive and adult-onset disease, so a region without constraint is not evidence against pathogenicity in those genes. The files are built from the gnomAD release tables and hosted in the [Clinical-Genomics reference-files][reference_files] repository.
- **UniProt domains**: protein domains from UniProt, mapped to the genome by UCSC, without the motif and region annotations. Shown together with the constraint track, it helps tell whether a variant lies in a constrained functional domain (ACMG PM1).

### Local copies of the default tracks

The browser fetches the default tracks straight from their hosts, so a track goes missing in IGV while its host is down. To serve a track from the Scout server instead, download its file and add a `COMMON_IGV_TRACKS` dictionary to the Scout configuration file. It is keyed by genome build and the track name that users see, and gives the track's new `url`, and `indexURL` if it has one. Each can be a URL or the path to a local file on the Scout server. For example, for the gnomAD pext mean tracks:

```python
COMMON_IGV_TRACKS = {
    "37": {"gnomAD pext mean": {"url": "/home/proj/production/scout_igv_tracks/pext/hg19_mean_proportion.bw"}},
    "38": {"gnomAD pext mean": {"url": "/home/proj/production/scout_igv_tracks/pext/hg38_exp_prop_mean.bw"}},
}
```

These are the default tracks, with the names to use in `COMMON_IGV_TRACKS` and the files they load by default:

| Track name | GRCh37 file | GRCh38 file |
|---|---|---|
| `Genes` | [ncbiRefSeq.sorted.txt.gz](https://s3.amazonaws.com/igv.org.genomes/hg19/ncbiRefSeq.sorted.txt.gz) and its [index](https://s3.amazonaws.com/igv.org.genomes/hg19/ncbiRefSeq.sorted.txt.gz.tbi) (IGV, S3) | [ncbiRefSeq.txt.gz](https://hgdownload.soe.ucsc.edu/goldenPath/hg38/database/ncbiRefSeq.txt.gz) (UCSC) |
| `MANE Transcripts` | - | [MANE.GRCh38.v1.5.ensembl.bb](https://ftp.ncbi.nlm.nih.gov/refseq/MANE/trackhub/data/release_1.5/MANE.GRCh38.v1.5.ensembl.bb) (NCBI) |
| `gnomAD pext mean` | [mean_proportion.bw](https://hgdownload.soe.ucsc.edu/gbdb/hg19/gnomAD/pext/mean_proportion.bw) (UCSC) | [exp_prop_mean.bw](https://hgdownload.soe.ucsc.edu/gbdb/hg38/gnomAD/pext/exp_prop_mean.bw) (UCSC) |
| `gnomAD missense constraint` | [grch37_gnomad_v2.1.1_regional_missense_constraint.bb][reference_files] (Clinical-Genomics reference-files) | [grch38_gnomad_v4.1.1_missense_constraint_regions.bb][reference_files] (Clinical-Genomics reference-files) |
| `UniProt domains` | [unipDomain.bb](https://hgdownload.soe.ucsc.edu/gbdb/hg19/uniprot/unipDomain.bb) (UCSC) | [unipDomain.bb](https://hgdownload.soe.ucsc.edu/gbdb/hg38/uniprot/unipDomain.bb) (UCSC) |
| `ClinVar` | [clinvarMain.bb](https://hgdownload.soe.ucsc.edu/gbdb/hg19/bbi/clinvar/clinvarMain.bb) (UCSC) | [clinvarMain.bb](https://hgdownload.soe.ucsc.edu/gbdb/hg38/bbi/clinvar/clinvarMain.bb) (UCSC) |
| `ClinVar SVs` | [clinvar_pathogenic.bb](https://ftp.ncbi.nlm.nih.gov/pub/dbVar/sandbox/dbvarhub/hg19/clinvar_pathogenic.bb) (NCBI dbVar) | [clinvar_pathogenic.bb](https://ftp.ncbi.nlm.nih.gov/pub/dbVar/sandbox/dbvarhub/hg38/clinvar_pathogenic.bb) (NCBI dbVar) |
| `Predicted NMD escape` | - | [nmdEscMane.bb](https://hgdownload.soe.ucsc.edu/gbdb/hg38/nmd/nmdEscMane.bb) (UCSC) |

Files that are updated with new releases, such as ClinVar, need refreshing now and then when served from a local copy. The pext files are about 3 MB each.

A track keeps its other default settings. A new `url` drops the default `indexURL`, so give the new file's index too when the track has one, as the GRCh37 Genes track does. A track can also change other display settings, such as `height` or `color`, but not its `name`. Scout checks that local files exist when it starts, and logs a warning for track names it doesn't know.

### Custom reference tracks

The reference genome track is made of four files per genome build: the FASTA sequence (`fastaURL`) and its index (`indexURL`), the cytoband ideogram (`cytobandURL`) and the chromosome alias table (`aliasURL`). Each can be a URL or the path to a local file on the Scout server. Scout serves local files to IGV itself, and fetches URLs through its server-side proxy, so a host that is down or slow makes the reference fail to load.

To use other files than the defaults, for example a local mirror that doesn't depend on a remote host, add a `CUSTOM_REFERENCE` dictionary to the Scout configuration file. A build only needs the keys it changes, and keeps Scout's default for the rest. For example, to read the cytoband files from local disk:

```python
CUSTOM_REFERENCE = {
    "37": {"cytobandURL": "/home/proj/production/scout_igv_tracks/seq/hg19_cytoBand.txt.gz"},
    "38": {"cytobandURL": "/home/proj/production/scout_igv_tracks/seq/hg38_cytoBand.txt.gz"},
}
```

The cytoband files are small and change rarely. Download them from UCSC, at `https://hgdownload.soe.ucsc.edu/goldenPath/hg19/database/cytoBand.txt.gz` and `https://hgdownload.soe.ucsc.edu/goldenPath/hg38/database/cytoBand.txt.gz`, and give them names that keep the two builds apart. Scout checks that local files exist when it starts.

A local mirror of the whole reference sets all the keys, and the name and id that IGV shows:

```python
CUSTOM_REFERENCE = {
    "37": {
        "id": "hg19",
        "name": "GRCh37 1kg decoy",
        "fastaURL": "/home/proj/production/scout_igv_tracks/seq/grch37_homo_sapiens_-d5-.fasta",
        "indexURL": "/home/proj/production/scout_igv_tracks/seq/grch37_homo_sapiens_-d5-.fasta.fai",
        "cytobandURL": "/home/proj/production/scout_igv_tracks/seq/hg19_cytoBand.txt.gz",
        "aliasURL": "https://raw.githubusercontent.com/igvteam/igv-data/refs/heads/main/data/hg19/hg19_alias.tab",
    },
    "38": {
        "id": "hg38",
        "name": "GRCh38",
        "fastaURL": "/home/proj/production/scout_igv_tracks/seq/grch38_homo_sapiens_-assembly-.fasta",
        "indexURL": "/home/proj/production/scout_igv_tracks/seq/grch38_homo_sapiens_-assembly-.fasta.fai",
        "cytobandURL": "/home/proj/production/scout_igv_tracks/seq/hg38_cytoBand.txt.gz",
        "aliasURL": "https://raw.githubusercontent.com/igvteam/igv-data/refs/heads/main/data/hg38/hg38_alias.tab",
        "chromosomeOrder": "chr1, chr2, chr3, chr4, chr5, chr6, chr7, chr8, chr9, chr10, chr11, chr12, chr13, chr14, chr15, chr16, chr17, chr18, chr19, chr20, chr21, chr22, chrX, chrY, chrM",
    },
}
```

When you replace the FASTA file, check that the cytoband and alias files still match its chromosome names, and set `name` so that IGV doesn't show the default reference's name for your own.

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

Custom tracks can also set IGV display options such as `displayMode` and `visibilityWindow`, as well as `sourceType`. For example, annotation tracks can use `"displayMode": "EXPANDED"` and `"visibilityWindow": 300000` to show expanded features when zoomed in to 300 kb or closer. Add these keys to an individual track; Scout passes them through to the IGV browser:
```
{
    "name": "Display name of track",
    "type": "annotation",
    "format": "bigbed",
    "build": "38",
    "url": "https://example.org/track.bb",
    "sourceType": "file",
    "displayMode": "EXPANDED",
    "visibilityWindow": 300000,
}
```

[bam]: https://software.broadinstitute.org/software/igv/BAM
[cram]: https://software.broadinstitute.org/software/igv/FileFormats/CRAM
[igv]: https://github.com/igvteam/igv.js
[amazon_s3]: https://s3.amazonaws.com/igv.broadinstitute.org
[ucsc_downloads]: https://hgdownload.soe.ucsc.edu/downloads.html
[igv_variant_track]: https://github.com/igvteam/igv.js/wiki/Variant-Track
[gnomad_mcr]: https://www.biorxiv.org/content/10.1101/2024.04.11.588920
[reference_files]: https://github.com/Clinical-Genomics/reference-files/tree/master/rare-disease/region/missense_constraint
[pext]: https://gnomad.broadinstitute.org/help/pext
