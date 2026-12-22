# Variant loading

This document will describe the process of variant loading, how it is done and why.

## Loading

Variants are loaded as part of the case load process. The location of variant call format files (VCF) is given in
the case load config. With the default Python backend, Scout parses VCFs using CyVCF. Variants can be annotated to
display a lot more useful information beyond genomics nucleotide change. See [Annotations](./annotations.md).

## Variant loading backends

Scout uses its built-in Python loader by default; it requires no additional loader setup and is the
recommended option. An optional Rust-based loader, [`scout_loader`](https://github.com/Clinical-Genomics/scout_loader),
is an alternative for evaluation when faster loading is needed; it has been observed to be about
4–5× faster. Actual performance may vary with the data and environment. It requires a separate
executable and is a beta feature, not fully tested or recommended for production use.

To try it, download the binary for your server's operating system and architecture from the
[`scout_loader` releases](https://github.com/Clinical-Genomics/scout_loader) for the operating
system and architecture of the machine running Scout. On Linux or macOS, make the downloaded file
executable with `chmod`:

```bash
chmod +x /path/to/scout_loader
```

On macOS, if Gatekeeper blocks the downloaded binary, remove its quarantine attribute:

```bash
xattr -d com.apple.quarantine /path/to/scout_loader
```

Then set `VARIANTS_LOADER` in the Scout server's Python config to the executable's absolute path,
for example `VARIANTS_LOADER = "/path/to/scout_loader"`. See
[Server configuration](./server.md#config) for the setting. When configured, case loads from a
YAML config and research variant loads are delegated to the external loader instead of Scout's
built-in Python variant loading. The setting is global to the Scout configuration and applies to
all such loads.

## Rank Score

In Scout rank score is a central theme. Rank Scores is a estimation on how potentially dangerous a variant is, similar to the CADD score with the intention of work with all types of variation.
The uploading of variants is based on a rank score threshold, this is to avoid to clog the database with millions of variants that we at the moment have a hard time to say anything about.
All variants with rank score above `rank_threshold` are loaded. All mitochondrial variants (found on MT or M), all variants annotated pathogenic/likely pathogenic or with conflicting interpretations in ClinVar,
and all variants matching the collection of managed variants or marked causative in other cases are also loaded. All STR variants are loaded regardless of rank score.

The rank score is a summary of the annotations of a variant. Rank scores are calculated and annotated by [GENMOD][genmod]

## Clinical and Research variants

The system is designed to accept `clinical` and `research` level variants in separate files. Clinical variants are accompanied with
clinical gene panels defined on the case. This separation further lowers the risk of incidental findings, and clarifies when genetic research
is performed in contrast to clinical testing or screening.

## Variant category

A variant belongs to a category, and is displayed in distinct variantS and variant views accordingly. Categories include "snv", "sv", "mei", "str", "cancer" and "cancer_sv".
Variants of different category are loaded from different VCF files.

## OMICS variants

Scout can load OMICS variants, similar to variants but from other sources than genomic DNA sequencing, e.g. DROP WTS expression outliers.
These are displayed in a different view, similar to the DNA variants.

## Loading variants for a preexisting case without a load config

Note that the files have to be linked with the case - if they are not use `scout update case`.

```bash
scout update case -n case_name -i institue --vcf-str /my_pipeline/my_case/my_case.str.vcf.gz
scout load variants --str-clinical
```

## Loading OMICS variants for a preexisting case without a load config

Note that the files have to be linked with the case - if they are not use `scout update case`.
If the sample IDs in your OMICS files do not correspond to your DNA sample IDs, and they are not provided in the
case config, use `scout update individual` to set the `omics_sample_id` for each of the individuals.

```bash
scout update individual -c case_id -n individual_display_name omics_sample_id my_rna_sample_id
scout update case -n case_name -i institue --fraser /my_pipeline/my_case/my_rna_sample.drop.fraser.tsv --outrider /my_pipeline/my_case/my_rna_sample.drop.outrider.tsv
scout load variants --outlier
```


[genmod]: https://github.com/moonso/genmod
