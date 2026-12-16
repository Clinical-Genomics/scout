# igv.js track settings common for all users and all cases
HG19REF_URL = "https://ddbj.nig.ac.jp/public/public-human-genomes/GRCh38/fasta_old/hs37d5.fa"
HG19REF_INDEX_URL = (
    "https://ddbj.nig.ac.jp/public/public-human-genomes/GRCh38/fasta_old/hs37d5.fa.fai"
)
HG19CYTOBAND_URL = "https://raw.githubusercontent.com/Clinical-Genomics/reference-files/refs/heads/master/rare-disease/region/grch37_cytoband.bed"
HG19ALIAS_URL = (
    "https://raw.githubusercontent.com/igvteam/igv-data/refs/heads/main/data/hg19/hg19_alias.tab"
)

HG38REF_URL = "https://s3.amazonaws.com/igv.broadinstitute.org/genomes/seq/hg38/hg38.fa"
HG38REF_INDEX_URL = "https://s3.amazonaws.com/igv.broadinstitute.org/genomes/seq/hg38/hg38.fa.fai"
HG38ALIAS_URL = (
    "https://raw.githubusercontent.com/igvteam/igv-data/refs/heads/main/data/hg38/hg38_alias.tab"
)
HG38CYTOBAND_URL = "https://igv-genepattern-org.s3.amazonaws.com/genomes/hg38/cytoBandIdeo.txt.gz"

HG38GENES_URL = "https://hgdownload.soe.ucsc.edu/goldenPath/hg38/database/ncbiRefSeq.txt.gz"
HG38GENES_FORMAT = "refgene"

HG19GENES_URL = "https://s3.amazonaws.com/igv.org.genomes/hg19/ncbiRefSeq.sorted.txt.gz"
HG19GENES_INDEX_URL = "https://s3.amazonaws.com/igv.org.genomes/hg19/ncbiRefSeq.sorted.txt.gz.tbi"
HG19GENES_FORMAT = "refgene"

HG38CLINVAR_URL = "https://hgdownload.soe.ucsc.edu/gbdb/hg38/bbi/clinvar/clinvarMain.bb"
HG19CLINVAR_URL = "https://hgdownload.soe.ucsc.edu/gbdb/hg19/bbi/clinvar/clinvarMain.bb"

HG38CLINVAR_SVS_URL = (
    "https://ftp.ncbi.nlm.nih.gov/pub/dbVar/sandbox/dbvarhub/hg38/clinvar_pathogenic.bb"
)

HG19CLINVAR_SVS_URL = (
    "https://ftp.ncbi.nlm.nih.gov/pub/dbVar/sandbox/dbvarhub/hg19/clinvar_pathogenic.bb"
)

HG19PEXT_MEAN_URL = "https://hgdownload.soe.ucsc.edu/gbdb/hg19/gnomAD/pext/mean_proportion.bw"
HG38PEXT_MEAN_URL = "https://hgdownload.soe.ucsc.edu/gbdb/hg38/gnomAD/pext/exp_prop_mean.bw"

REFERENCE_FILES_REGION_URL = "https://raw.githubusercontent.com/Clinical-Genomics/reference-files/refs/heads/master/rare-disease/region"
HG19MISSENSE_CONSTRAINT_URL = (
    f"{REFERENCE_FILES_REGION_URL}/grch37_gnomad_v2.1.1_regional_missense_constraint.bb"
)
HG38MISSENSE_CONSTRAINT_URL = (
    f"{REFERENCE_FILES_REGION_URL}/grch38_gnomad_v4.1.1_missense_constraint_regions.bb"
)

HG19UNIPROT_DOMAINS_URL = "https://hgdownload.soe.ucsc.edu/gbdb/hg19/uniprot/unipDomain.bb"
HG38UNIPROT_DOMAINS_URL = "https://hgdownload.soe.ucsc.edu/gbdb/hg38/uniprot/unipDomain.bb"

# Human genome reference genome build 37. Always displayed
HUMAN_REFERENCE_37 = {
    "name": "Human GRCh37/hg19",
    "ucscID": "hg19",
    "id": "hg19",
    "fastaURL": HG19REF_URL,
    "indexURL": HG19REF_INDEX_URL,
    "cytobandURL": HG19CYTOBAND_URL,
    "aliasURL": HG19ALIAS_URL,
}

# Human genome reference genome build 38. Always displayed
HUMAN_REFERENCE_38 = {
    "name": "Human GRCh38/hg38",
    "ucscID": "hg38",
    "id": "hg38",
    "fastaURL": HG38REF_URL,
    "indexURL": HG38REF_INDEX_URL,
    "cytobandURL": HG38CYTOBAND_URL,
    "aliasURL": HG38ALIAS_URL,
    "chromosomeOrder": "chr1, chr2, chr3, chr4, chr5, chr6, chr7, chr8, chr9, chr10, chr11, chr12, chr13, chr14, chr15, chr16, chr17, chr18, chr19, chr20, chr21, chr22, chrX, chrY, chrM",
}

# igv.js track settings common for all users and all cases. Selectable by users
# Clinvar SNVs track genome build 37
CLINVAR_SNV_37 = {
    "name": "ClinVar",
    "track_name": "clinvar_snvs",
    "type": "annotation",
    "sourceType": "file",
    "displayMode": "EXPANDED",
    "visibilityWindow": 300000,
    "format": "bigBed",
    "maxRows": 30,
    "url": HG19CLINVAR_URL,
}

# Clinvar SNVs track genome build 38
CLINVAR_SNV_38 = {
    "name": "ClinVar",
    "track_name": "clinvar_snvs",
    "type": "annotation",
    "sourceType": "file",
    "displayMode": "EXPANDED",
    "visibilityWindow": 300000,
    "format": "bigBed",
    "maxRows": 30,
    "url": HG38CLINVAR_URL,
}

# ClinVar CNVs track genome build 37
CLINVAR_SV_37 = {
    "name": "ClinVar SVs",
    "track_name": "clinvar_svs",
    "type": "annotation",
    "sourceType": "file",
    "displayMode": "SQUISHED",
    "visibilityWindow": 3000000000,
    "format": "bigBed",
    "height": 100,
    "url": HG19CLINVAR_SVS_URL,
}

# ClinVar CNVs track genome build 38
CLINVAR_SV_38 = {
    "name": "ClinVar SVs",
    "track_name": "clinvar_svs",
    "type": "annotation",
    "sourceType": "file",
    "displayMode": "SQUISHED",
    "visibilityWindow": 3000000000,
    "format": "bigBed",
    "height": 100,
    "url": HG38CLINVAR_SVS_URL,
}

# Human genes track, build 37
HUMAN_GENES_37 = {
    "name": "Genes",
    "type": "annotation",
    "sourceType": "file",
    "displayMode": "EXPANDED",
    "visibilityWindow": 300000000,
    "format": HG19GENES_FORMAT,
    "url": HG19GENES_URL,
    "indexURL": HG19GENES_INDEX_URL,
    "height": 150,
}

# Human genes track, build 38
HUMAN_GENES_38 = {
    "name": "Genes",
    "type": "annotation",
    "sourceType": "file",
    "displayMode": "EXPANDED",
    "visibilityWindow": 300000000,
    "format": HG38GENES_FORMAT,
    "url": HG38GENES_URL,
    "order": 1000000,
    "height": 150,
}

MANE_TRANSCRIPTS = {
    "name": "MANE Transcripts",
    "type": "annotation",
    "visibilityWindow": 300000000,
    "format": "bigbed",
    "height": 40,
    "url": "https://ftp.ncbi.nlm.nih.gov/refseq/MANE/trackhub/data/release_1.5/MANE.GRCh38.v1.5.ensembl.bb",
    "order": 1000000,
}

NMD_ESCAPE_MANE = {
    "name": "Predicted NMD escape",
    "type": "annotation",
    "visibilityWindow": 300000000,
    "format": "bigbed",
    "height": 40,
    "url": "https://hgdownload.soe.ucsc.edu/gbdb/hg38/nmd/nmdEscMane.bb",
    "order": 1000000,
}

# gnomAD pext, the mean over GTEx tissues of the proportion expressed across transcripts.
# Shown for coding regions. GRCh37 is computed from GTEx v7, GRCh38 from GTEx v10 (gnomAD v4.1).
PEXT_MEAN_TRACK_NAME = "gnomAD pext mean"
PEXT_MEAN_WIG_SETTINGS = {
    "name": PEXT_MEAN_TRACK_NAME,
    "type": "wig",
    "format": "bigwig",
    "visibilityWindow": 1000000,
    "height": 40,
    "min": 0,
    "max": 1,
    "autoscale": False,
    "color": "rgb(0, 90, 160)",
}
PEXT_MEAN_37 = dict(PEXT_MEAN_WIG_SETTINGS, url=HG19PEXT_MEAN_URL)
PEXT_MEAN_38 = dict(PEXT_MEAN_WIG_SETTINGS, url=HG38PEXT_MEAN_URL)

# gnomAD regional missense constraint: regions of a transcript with their missense observed/expected
# ratio, coloured by the O/E cut-offs Wang et al. (2026) calibrated for ACMG PP2/BP1
# (bioRxiv 10.1101/2024.04.11.588920).
# GRCh38 holds the gnomAD v4.1.1 missense constraint regions, GRCh37 the older gnomAD v2.1.1 regions.
# Built and hosted in the Clinical-Genomics/reference-files repository.
MISSENSE_CONSTRAINT_TRACK_NAME = "gnomAD missense constraint"
MISSENSE_CONSTRAINT_SETTINGS = {
    "name": MISSENSE_CONSTRAINT_TRACK_NAME,
    "type": "annotation",
    "format": "bigbed",
    "displayMode": "EXPANDED",
    "visibilityWindow": 10000000,
    "height": 40,
}
MISSENSE_CONSTRAINT_37 = dict(MISSENSE_CONSTRAINT_SETTINGS, url=HG19MISSENSE_CONSTRAINT_URL)
MISSENSE_CONSTRAINT_38 = dict(MISSENSE_CONSTRAINT_SETTINGS, url=HG38MISSENSE_CONSTRAINT_URL)

# UniProt protein domains mapped to the genome by UCSC. Only the domain subtrack, not motifs or regions.
# Collapsed, since UCSC maps each domain once per isoform.
UNIPROT_DOMAINS_TRACK_NAME = "UniProt domains"
UNIPROT_DOMAINS_SETTINGS = {
    "name": UNIPROT_DOMAINS_TRACK_NAME,
    "type": "annotation",
    "format": "bigbed",
    "displayMode": "COLLAPSED",
    "visibilityWindow": 10000000,
    "height": 40,
}
UNIPROT_DOMAINS_37 = dict(UNIPROT_DOMAINS_SETTINGS, url=HG19UNIPROT_DOMAINS_URL)
UNIPROT_DOMAINS_38 = dict(UNIPROT_DOMAINS_SETTINGS, url=HG38UNIPROT_DOMAINS_URL)

CASE_SPECIFIC_TRACKS = {
    "paraphase_alignments": "Paraphase Alignment",
    "phase_blocks": "Phase Blocks",
    "assembly_alignments": "de novo Assembly Alignment",
    "minor_allele_frequency_wigs": "SV Caller Minor Allele Frequency",
    "rhocall_beds": "Rhocall Zygosity",
    "rhocall_wigs": "Rhocall Regions",
    "tiddit_coverage_wigs": "SV Caller Coverage",
    "upd_regions_beds": "UPD Regions",
    "upd_sites_beds": "UPD Sites",
}

HUMAN_REFERENCE = {"37": HUMAN_REFERENCE_37, "38": HUMAN_REFERENCE_38}

USER_DEFAULT_TRACKS = ["Genes", "ClinVar", "ClinVar CNVs", PEXT_MEAN_TRACK_NAME]

# Export selectable custom tracks into lists
IGV_TRACKS = {
    "37": [
        HUMAN_GENES_37,
        PEXT_MEAN_37,
        MISSENSE_CONSTRAINT_37,
        UNIPROT_DOMAINS_37,
        CLINVAR_SNV_37,
        CLINVAR_SV_37,
    ],
    "38": [
        HUMAN_GENES_38,
        MANE_TRANSCRIPTS,
        PEXT_MEAN_38,
        MISSENSE_CONSTRAINT_38,
        UNIPROT_DOMAINS_38,
        CLINVAR_SNV_38,
        CLINVAR_SV_38,
        NMD_ESCAPE_MANE,
    ],
}

DEFAULT_TRACK_NAMES = [
    "Genes",
    "MANE Transcripts",
    "ClinVar",
    "ClinVar CNVs",
    "Predicted NMD escape",
    PEXT_MEAN_TRACK_NAME,
]

CASE_INDIVIDUAL_DISPLAY_OBJECT_MAP = [
    {"path": "bam_file", "append_to": "bam_files", "index": "bai_files"},
    {"path": "assembly_alignment_path", "append_to": "assembly_alignments", "index": None},
    {"path": "mt_bam", "append_to": "mt_bams", "index": "mt_bais"},
    {
        "path": "paraphase_alignment_path",
        "append_to": "paraphase_alignments",
        "index": None,
    },
    {"path": "phase_blocks", "append_to": "phase_blocks", "index": None},
    {"path": "rhocall_bed", "append_to": "rhocall_beds", "index": None},
    {"path": "rhocall_wig", "append_to": "rhocall_wigs", "index": None},
    {"path": "upd_regions_bed", "append_to": "upd_regions_beds", "index": None},
    {"path": "upd_sites_bed", "append_to": "upd_sites_beds", "index": None},
    {
        "path": "minor_allele_frequency_wig",
        "append_to": "minor_allele_frequency_wigs",
        "index": None,
    },
    {"path": "tiddit_coverage_wig", "append_to": "tiddit_coverage_wigs", "index": None},
]
