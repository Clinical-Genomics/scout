# Exporting Data from Scout

There are many scenarios where users may want to export information from Scout.
This document outlines the available export options and how to use them via the command line.

## Main `export` command:

```
scout export
```

## Available Export Commands

Scout provides the following subcommands for data export:

```
Options:
  --help  Show this message and exit.

Commands:
  cases           Export case data
  classification  Export variant classifications
  database        Export the Scout MongoDB database
  exons           Export exon regions
  genes           Export genes
  hpo_genes       Export HPO-associated genes
  managed         Export managed variants
  mt_report       Export a mitochondrial variants report
  panel           Export gene panels
  transcripts     Export transcripts
  variants        Export variants
  verified        Export verified variants
```

Each command is described in detail below.

---

## Exporting Cases (`cases`)

Export case information based on institute, status, or various filters. When exporting cases, it is possible to restrict the list of he exported data by adding optional parameters:

```
Options:
  --case-id TEXT                  Case ID to search for
  -i, --institute TEXT            Institute ID
  -r, --reruns                    Include rerun-requested cases
  -f, --finished                  Include archived or solved cases
  --causatives                    Include cases with causative variants
  --research-requested            Include cases with research requested
  --rerun-monitor                 Include cases with continuous rerun monitoring
  --is-research                   Include cases in research mode
  -s, --status [prioritized|inactive|active|solved|archived|ignored]
                                  Filter by case status
  --within-days INTEGER           Filter by event date (days ago)
  --json                          Output result in JSON format
```

The command's output is a list of case documents in the same format as they are saved into the database (dictionaries). By specifying the `--json`, documents are printed in json format.

---

## Exporting Classifications (`classification`)

Classifications are exported with one subcommand per kind of classification:

```
scout export classification <kind> --type <variant type>
```

The only kind so far is `acmg`, and the only variant type `snv`.

### ACMG classifications (`classification acmg`)

Export all ACMG classifications made in Scout as one JSON document, for example to load them into a local
variant library. The command is only available to users with server access. ClinGen-CGC-VICC oncogenicity
classifications are not included.

```
Options:
  -t, --type [snv]      Type of variants to export. snv is SNVs and indels,
                        also in cancer cases.  [default: snv]
  -i, --institute TEXT  Only export classifications made in this institute
  -b, --build [37|38]   Genome build to export. Classifications in cases on the
                        other build are skipped.  [default: 38]
  --outpath FILE        Write the JSON to this file instead of to stdout
  --criterion-comments  Include the free-text comments of ACMG criteria. They may hold patient information.
```

Each export holds the classifications of one genome build, given with `--build` and named in the `assembly` of the
header. There is one entry per variant locus, named `chr{chromosome}-{position}-{ref}-{alt}` as in the
[Variant Library integration](variant_library_integration.md), in both builds with `chr` prefix and the
mitochondrial chromosome as `chrM`. Each entry has the newest classification and one
comment per ACMG evaluation, oldest first, with the evaluation date, the name of the user and the ACMG criteria
codes, e.g. `classification likely_pathogenic. ACMG PM2, PP3 (Scout)`. The free-text comments of the criteria are
only added with `--criterion-comments`. Case ids, sample ids and other patient-linked information are not
exported.

```json
{
  "format": "classified-variant/1",
  "source": {"system": "scout", "export": "scout exported 2026-12-10", "assembly": "GRCh38"},
  "variants": [
    {
      "ref": "<Scout clinical variant_id of the locus>",
      "variant": "chr7-140753336-A-T",
      "crossCheck": "NM_004333.6:c.1799T>A",
      "gene": "BRAF",
      "classification": "likely_pathogenic",
      "comments": [
        {"body": "classification likely_pathogenic. ACMG PM2, PP3 (Scout)", "author": "Jane Doe", "date": "2023-08-15"}
      ]
    }
  ]
}
```

- `classification` is one of `pathogenic`, `likely_pathogenic`, `uncertain_significance`, `likely_benign` and
  `benign`. Dates are `YYYY-MM-DD`, from the creation time of the evaluation.
- `crossCheck` is the HGVS c. of the representative transcript of the gene with the most severe consequence
  (MANE Select first; gene panel transcripts are not used since they depend on the case). `crossCheck` and `gene`
  are left out when the variant has no gene or transcript annotation.
- Only small variants (SNVs and indels, also in cancer cases) are exported. Evaluations of cases on the other genome
  build, of structural variants, of deleted cases and CNV classifications (Riggs et al. 2020) are skipped; the counts
  are logged. When an evaluated variant
  has been removed, for example from an archived case, the locus is taken from another case on the same build with
  the same variant.
- The `export` date in the header is the day the export was made. The dates of the classifications are in their
  comments.
- The export is stateless and deterministic: the same evaluations give the same entries in the same order, so it
  can be run at regular intervals and the consumer can recognise what it has already loaded. Deleted evaluations
  leave no trace, so the export reflects the current data only. With `--outpath`, the file is replaced in one step,
  so a reader never sees a half written file.

---

## Exporting the Database (`database`)

Dump the entire Scout MongoDB database (or subsets).

```
Options:
  -o, --out PATH       Output directory for the dump [default: ./dump]
  --uri TEXT           MongoDB connection URI
  --all-collections    Include variant collections
  --help               Show this message and exit
```

---

## Exporting Exons (`exons`)

Export all exons or limit to a specific gene. Default format is a .bed file, but they can be exported as a json file by using the `--json` option.

```
Options:
  -b, --build [37|38]             Genome build version
  -hgnc, --hgnc-id INTEGER        Filter by HGNC ID
  --json                          Output in JSON format
```

**Output Format:**
A tab-delimited list with the following header:

```
#Chrom	Start	End	ExonId	Transcripts	HgncIDs	HgncSymbols
```

---

## Exporting Genes (`genes`)

Export all genes from the database. Default format is a .bed file, but they can be exported as a json file by using the `--json` option.
`--build GRCh38` will add `chr` prefix to output.

```
Options:
  -b, --build [37|38|GRCh38]      Genome build version [default: 37]
  --json                          Output in JSON format
```

**Output Format:**
A tab-delimited list with the following header:

```
#Chromosome	Start	End	Hgnc_id	Hgnc_symbol
```

---

## Exporting HPO-Associated Genes (`hpo_genes`)

Export HGNC IDs for all genes associated with a given HPO term.

**Example Usage:**

```
scout export hpo_genes HP:0000371
```

Result:

```
#Gene_id	Count
9986	1
9987	1
9988	1
6193	1
7067	1
```

---

## Exporting Managed Variants (`managed`)

Export managed variants in VCF format.
`--build GRCh38` will add `chr` prefix to output.

**Example Output (VCF):**

```
##fileformat=VCFv4.2
##INFO=<ID=END,Number=1,Type=Integer,Description="End position of the variant">
##INFO=<ID=TYPE,Number=1,Type=String,Description="Type of variant">
#CHROM	POS	ID	REF	ALT	QUAL	FILTER	INFO
1	1295250	.	C	T	.	.	END=1295250;TYPE=SNV
..
```

---

## Exporting Mitochondrial Reports (`mt_report`)

Export a mitochondrial report for a given case.

```
Options:
  --case_id TEXT    Required case ID
  --outpath TEXT    Path to the output file
  --test            Run in test mode
```

---

## Exporting Gene Panels (`panel`)

Export gene panels with clinical annotation in BED format.
`--build GRCh38` will add `chr` prefix to output.

```
Options:
  -b, --build [37|38|GRCh38]      Genome build version [default: 37]
  --version FLOAT                 Specify panel version
  --bed                           Export in BED-like format
```

**Output Header (default format):**

```
#hgnc_id	symbol	disease_associated_transcripts	reduced_penetrance	mosaicism	database_entry_version	inheritance_models	custom_inheritance_models	proxy_region	comment
```

---

## Exporting Transcripts (`transcripts`)

Export a list of transcripts in BED format. Use the following command: `scout export transcripts`
`--build GRCh38` will add `chr` prefix to output.

```
Options:
  -b, --build [37|38|GRCh38]      Genome build version [default: 37]
```
---

## Exporting Causative Variants (`causatives`, alias: `variants`)

Export causative variants for a case or an institute. Output is VCF by default, or JSON if specified.

```
Options:
  -c, --collaborator TEXT         Collaborator ID [default: cust000]
  -d, --document-id TEXT          Search for a specific variant
  --case-id TEXT                  Case ID to search for
  --json                          Output in JSON format
```

---

## Exporting Verified Variants (`verified`)

Similar to the `variants` export, but limited to verified variants. Output is VCF by default, or JSON if specified.

```
Options:
  -c, --collaborator TEXT         Collaborator ID [default: cust000]
  -d, --document-id TEXT          Search for a specific variant
  --case-id TEXT                  Case ID to search for
  --json                          Output in JSON format
```
