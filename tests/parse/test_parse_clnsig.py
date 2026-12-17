import pytest
from cyvcf2 import VCF

from scout.parse.variant import parse_variant
from scout.parse.variant.clnsig import (
    is_pathogenic,
    parse_clnsig,
    parse_clnsig_conflicts,
    parse_clnsig_onc,
)
from scout.parse.variant.headers import parse_vep_header
from scout.parse.variant.transcript import parse_transcripts


def test_parse_clnsig_onc(cyvcf2_variant):
    """Test the function that parses somatic oncogenicity ClinVar classifications from a variant."""

    acc_nr = "13961"
    onc = "Oncogenic"
    onc_revstat = "criteria_provided,_single_submitter"
    onc_dn = "Neoplasm|Thyroid_gland_undifferentiated_(anaplastic)_carcinoma"

    ## GIVEN a variant with somatic oncogenicity annotations
    cyvcf2_variant.INFO["CLNVID"] = acc_nr
    cyvcf2_variant.INFO["ONC"] = onc
    cyvcf2_variant.INFO["ONCREVSTAT"] = onc_revstat
    cyvcf2_variant.INFO["ONCDN"] = onc_dn

    ## WHEN parsing the annotations
    onc_clnsig_annotations = parse_clnsig_onc(cyvcf2_variant)

    ## THEN all the expected field should be parsed correctly
    assert onc_clnsig_annotations[0]["accession"] == int(acc_nr)
    assert onc_clnsig_annotations[0]["value"] == onc.lower()
    assert onc_clnsig_annotations[0]["revstat"] == "criteria_provided,single_submitter"
    assert onc_clnsig_annotations[0]["dn"] == onc_dn.replace("|", ",")


def test_parse_classic_clnsig(cyvcf2_variant):
    ## GIVEN a variant with classic clinvar annotations
    acc_nr = "RCV000014440.17|RCV000014441.25|RCV000014442.25|RCV000014443.17|RCV000184011.1|RCV000188658.1"
    clnsig = "5|4|3|2|1|0"
    revstat = "conf|single|single|single|conf|conf"

    cyvcf2_variant.INFO["CLNACC"] = acc_nr
    cyvcf2_variant.INFO["CLNSIG"] = clnsig
    cyvcf2_variant.INFO["CLNREVSTAT"] = revstat

    ## WHEN parsing the annotations
    clnsig_annotations = parse_clnsig(cyvcf2_variant)

    ## THEN assert that they where parsed correct
    assert len(clnsig_annotations) == len(clnsig.split("|"))

    ## THEN assert that all accessions are there
    assert {term["accession"] for term in clnsig_annotations} == set(acc_nr.split("|"))
    ## THEN assert that all have been parsed as expected
    for entry in clnsig_annotations:
        if entry["accession"] == "RCV000014440.17":
            assert entry["value"] == 5
            assert entry["revstat"] == "conf"

        if entry["accession"] == "RCV000014441.25":
            assert entry["value"] == 4
            assert entry["revstat"] == "single"

        if entry["accession"] == "RCV000014442.25":
            assert entry["value"] == 3
            assert entry["revstat"] == "single"

        if entry["accession"] == "RCV000014443.17":
            assert entry["value"] == 2
            assert entry["revstat"] == "single"

        if entry["accession"] == "RCV000184011.1":
            assert entry["value"] == 1
            assert entry["revstat"] == "conf"

        if entry["accession"] == "RCV000188658.1":
            assert entry["value"] == 0
            assert entry["revstat"] == "conf"


def test_parse_modern_clnsig(cyvcf2_variant):
    ## GIVEN a variant with classic clinvar annotations
    acc_nr = "265359"
    clnsig = "Pathogenic/Likely_pathogenic"
    revstat = "criteria_provided,_multiple_submitters,_no_conflicts"

    cyvcf2_variant.INFO["CLNACC"] = acc_nr
    cyvcf2_variant.INFO["CLNSIG"] = clnsig
    cyvcf2_variant.INFO["CLNREVSTAT"] = revstat

    ## WHEN parsing the annotations
    clnsig_annotations = parse_clnsig(cyvcf2_variant)

    ## THEN assert that the correct terms are parsed
    assert set(["pathogenic", "likely_pathogenic"]) == {
        term["value"] for term in clnsig_annotations
    }
    ## THEN assert that they where parsed correct
    assert len(clnsig_annotations) == len(clnsig.split("/"))


def test_parse_modern_clnsig_clnvid(cyvcf2_variant):
    ## GIVEN a variant with classic clinvar annotations
    acc_nr = "10"
    clnsig = "conflicting_interpretations_of_pathogenicity&_other"
    revstat = "criteria_provided&_conflicting_interpretations"

    cyvcf2_variant.INFO["CLNVID"] = acc_nr
    cyvcf2_variant.INFO["CLNSIG"] = clnsig
    cyvcf2_variant.INFO["CLNREVSTAT"] = revstat

    ## WHEN parsing the annotations
    clnsig_annotations = parse_clnsig(cyvcf2_variant)

    ## THEN assert that the correct terms are parsed
    assert set(["conflicting_interpretations_of_pathogenicity", "other"]) == {
        term["value"] for term in clnsig_annotations
    }
    ## THEN assert that they where parsed correct
    assert len(clnsig_annotations) == 2


def test_parse_clnsig_low_penetrance(cyvcf2_variant):
    """Testing parsing a variant with has a low penetrance clnsig (pathogenic or likely pathogenic)"""

    ## GIVEN a variant with the following ClinVar annotations
    acc_nr = "7888"
    clnsig = "Pathogenic/Likely_pathogenic/Pathogenic&_low_penetrance"
    revstat = "criteria_provided&_multiple_submitters&_no_conflicts"

    cyvcf2_variant.INFO["CLNVID"] = acc_nr
    cyvcf2_variant.INFO["CLNSIG"] = clnsig
    cyvcf2_variant.INFO["CLNREVSTAT"] = revstat

    ## WHEN parsing the annotations
    clnsig_annotations = parse_clnsig(cyvcf2_variant)

    ## THEN assert that clnsig is parsed correctly
    assert set(["pathogenic", "likely_pathogenic", "pathogenic,low_penetrance"]) == {
        term["value"] for term in clnsig_annotations
    }
    for term in clnsig_annotations:
        assert term["revstat"] == revstat.replace("&_", ",")
        assert term["accession"] == int(acc_nr)


def test_parse_semi_modern_clnsig(cyvcf2_variant):
    ## GIVEN a variant with semi modern clinvar annotations
    # This means that there can be spaces between words
    acc_nr = "265359"
    clnsig = "Pathogenic/Likely pathogenic"
    revstat = "criteria_provided,_multiple_submitters,_no_conflicts"

    cyvcf2_variant.INFO["CLNACC"] = acc_nr
    cyvcf2_variant.INFO["CLNSIG"] = clnsig
    cyvcf2_variant.INFO["CLNREVSTAT"] = revstat

    ## WHEN parsing the annotations
    clnsig_annotations = parse_clnsig(cyvcf2_variant)

    ## THEN assert that the correct terms are parsed
    assert set(["pathogenic", "likely_pathogenic"]) == {
        term["value"] for term in clnsig_annotations
    }
    ## THEN assert that they where parsed correct
    assert len(clnsig_annotations) == len(clnsig.split("/"))
    for annotation in clnsig_annotations:
        assert annotation["accession"] == int(acc_nr)
        assert set(annotation["revstat"].split(",")) == set(
            ["criteria_provided", "multiple_submitters", "no_conflicts"]
        )


def test_parse_clnsig_all(cyvcf2_variant):
    ## GIVEN a variant with classic clinvar annotations
    acc_nr = "265359"
    clnsig = "Pathogenic/Likely pathogenic"
    revstat = "criteria_provided,_multiple_submitters,_no_conflicts"

    cyvcf2_variant.INFO["CLNACC"] = acc_nr
    cyvcf2_variant.INFO["CLNSIG"] = clnsig
    cyvcf2_variant.INFO["CLNREVSTAT"] = revstat

    revstat_groups = [rev.lstrip("_") for rev in revstat.split(",")]

    clnsig_annotations = parse_clnsig(cyvcf2_variant)

    ## assert that they where parsed correct
    assert len(clnsig_annotations) == 2

    for entry in clnsig_annotations:
        assert entry["accession"] == int(acc_nr)
        assert entry["value"] in ["pathogenic", "likely_pathogenic"]
        assert entry["revstat"] == ",".join(revstat_groups)


def test_parse_complex_clnsig(cyvcf2_variant):
    ## GIVEN a variant with classic clinvar annotations
    acc_nr = "265359"
    clnsig = "Benign/Likely_benign,_other"
    revstat = "criteria_provided,_multiple_submitters,_no_conflicts"

    cyvcf2_variant.INFO["CLNACC"] = acc_nr
    cyvcf2_variant.INFO["CLNSIG"] = clnsig
    cyvcf2_variant.INFO["CLNREVSTAT"] = revstat

    ## WHEN parsing the annotations
    clnsig_annotations = parse_clnsig(cyvcf2_variant)

    ## THEN assert that they where parsed correct
    assert len(clnsig_annotations) == 3


def test_parse_clnsig_transcripts(cyvcf2_variant):
    ## GIVEN a variant with slash-separated values or values that start with underscore
    transcripts = [
        {
            "clnsig": [
                "pathogenic/likely_pathogenic",
                "likely_pathogenic",
                "pathogenic",
                "_other",
            ]
        }
    ]

    ## WHEN parsing the annotations
    clnsig_annotations = parse_clnsig(cyvcf2_variant, transcripts=transcripts)

    ## THEN assert that they where parsed correct
    assert len(clnsig_annotations) == 3
    for clnsig in ["pathogenic", "likely_pathogenic", "other"]:
        clnsig_dict = {"value": clnsig}
        assert clnsig_dict in clnsig_annotations


def test_is_pathogenic_pathogenic(cyvcf2_variant):
    ## GIVEN a variant with classic clinvar annotations
    acc_nr = "265359"
    clnsig = "Pathogenic"
    revstat = "criteria_provided,_multiple_submitters,_no_conflicts"

    cyvcf2_variant.INFO["CLNVID"] = acc_nr
    cyvcf2_variant.INFO["CLNSIG"] = clnsig
    cyvcf2_variant.INFO["CLNREVSTAT"] = revstat

    ## WHEN checking if variants should be loaded
    pathogenic = is_pathogenic(cyvcf2_variant)

    ## THEN assert that The variant should be loaded
    assert pathogenic is True


def test_is_pathogenic_classic_pathogenic(cyvcf2_variant):
    ## GIVEN a variant with classic clinvar annotations
    acc_nr = "RCV000014440.17|RCV000014441.25|RCV000014442.25|RCV000014443.17|RCV000184011.1|RCV000188658.1"
    clnsig = "5|4|3|2|1|0"
    revstat = "conf|single|single|single|conf|conf"

    cyvcf2_variant.INFO["CLNVID"] = acc_nr
    cyvcf2_variant.INFO["CLNSIG"] = clnsig
    cyvcf2_variant.INFO["CLNREVSTAT"] = revstat

    ## WHEN checking if variants should be loaded
    pathogenic = is_pathogenic(cyvcf2_variant)

    ## THEN assert that The variant should be loaded
    assert pathogenic is True


def test_is_pathogenic_benign(cyvcf2_variant):
    ## GIVEN a variant with classic clinvar annotations
    acc_nr = "265359"
    clnsig = "Likely_benign"
    revstat = "criteria_provided,_multiple_submitters,_no_conflicts"

    cyvcf2_variant.INFO["CLNVID"] = acc_nr
    cyvcf2_variant.INFO["CLNSIG"] = clnsig
    cyvcf2_variant.INFO["CLNREVSTAT"] = revstat

    ## WHEN checking if variants should be loaded
    pathogenic = is_pathogenic(cyvcf2_variant)

    ## THEN assert that The variant should be loaded
    assert pathogenic is False


def test_is_pathogenic_no_annotation(cyvcf2_variant):
    ## GIVEN a variant without clinvar annotations

    ## WHEN checking if variants should be loaded
    pathogenic = is_pathogenic(cyvcf2_variant)

    ## THEN assert that The variant should be loaded
    assert pathogenic is False


def test_is_pathogenic_VEP97_conflicting(one_vep97_annotated_variant):
    ## WHEN checking if variants should be loaded
    pathogenic = is_pathogenic(one_vep97_annotated_variant)

    ## THEN assert that the variant should be loaded
    assert pathogenic is True


def test_is_pathogenic_VEP97_conflicting_vep_header(
    one_vep97_annotated_variant, vep_97_annotated_variant_clinical_file
):
    """Test the load rule on a VEP 97 conflicting variant without CLNSIGCONF, reading the CSQ fields."""
    ## GIVEN the VEP header of the file
    vep_header = parse_vep_header(VCF(vep_97_annotated_variant_clinical_file))

    ## WHEN checking if the conflicting variant should be loaded
    ## THEN it is, since there is no breakdown of the conflict to tell otherwise
    assert is_pathogenic(one_vep97_annotated_variant, vep_header=vep_header) is True


@pytest.mark.parametrize(
    "clnsigconf, loaded",
    [
        ("Pathogenic(1)|Benign(2)", True),
        ("Likely_pathogenic(1)|Uncertain_significance(2)", True),
        ("Uncertain_significance(1)|Benign(2)|Likely_benign(2)", True),
        ("Benign(1)|Likely_benign(2)", False),
        (None, True),
    ],
)
def test_is_pathogenic_info_conflicts(cyvcf2_variant, clnsigconf, loaded):
    """Test that ClinVar conflicts load only when a submission is P, LP or VUS."""
    ## GIVEN a variant with a conflicting ClinVar classification in INFO
    cyvcf2_variant.INFO["CLNVID"] = "12345"
    cyvcf2_variant.INFO["CLNSIG"] = "Conflicting_classifications_of_pathogenicity"
    if clnsigconf:
        cyvcf2_variant.INFO["CLNSIGCONF"] = clnsigconf

    ## WHEN checking if the variant should be loaded
    ## THEN it is loaded only for conflicts including P, LP or VUS, or without a breakdown
    assert is_pathogenic(cyvcf2_variant) is loaded


CLINVAR_CSQ_HEADER = [
    "CONSEQUENCE",
    "AM_CLASS",
    "CLINVAR",
    "CLINVAR_CLNSIG",
    "CLINVAR_CLNVID",
    "CLINVAR_CLNREVSTAT",
    "CLINVAR_CLNSIGCONF",
]


@pytest.mark.parametrize(
    "clinvar_fields, loaded",
    [
        ("12345|Pathogenic|12345|criteria_provided&_single_submitter|", True),
        (
            "12345|Conflicting_classifications_of_pathogenicity|12345|"
            "criteria_provided&_conflicting_classifications|"
            "Likely_pathogenic_(1)&Uncertain_significance_(2)",
            True,
        ),
        (
            "12345|Conflicting_classifications_of_pathogenicity|12345|"
            "criteria_provided&_conflicting_classifications|Benign_(1)&Likely_benign_(2)",
            False,
        ),
        ("12345|Likely_benign|12345|criteria_provided&_single_submitter|", False),
        ("||||", False),
    ],
)
def test_is_pathogenic_vep_csq(cyvcf2_variant, clinvar_fields, loaded):
    """Test the load rule on VEP CSQ ClinVar fields, not on other CSQ fields such as AlphaMissense."""
    ## GIVEN a variant with VEP ClinVar annotations and an AlphaMissense likely_pathogenic class
    cyvcf2_variant.INFO["CSQ"] = f"missense_variant|likely_pathogenic|{clinvar_fields}"

    ## WHEN checking if the variant should be loaded, with the VEP header
    ## THEN only the ClinVar fields decide
    assert is_pathogenic(cyvcf2_variant, vep_header=CLINVAR_CSQ_HEADER) is loaded


def test_is_pathogenic_csq_without_vep_header(cyvcf2_variant):
    """Test that without a VEP header, any CSQ mentioning pathogenic loads the variant, as before."""
    ## GIVEN a variant with a CSQ mentioning pathogenic outside of ClinVar
    cyvcf2_variant.INFO["CSQ"] = "missense_variant|likely_pathogenic|||||"

    ## WHEN checking without a VEP header
    ## THEN the variant is loaded, since the fields can't be told apart
    assert is_pathogenic(cyvcf2_variant) is True


def test_parse_clinsig_vep97(one_vep97_annotated_variant, real_populated_database, case_obj):
    """Test Clinsig parsing in a VEP97 formatted VCF"""

    # GIVEN a variant annotated using the following CSQ entry fields
    csq_header = "Allele|Consequence|IMPACT|SYMBOL|Gene|Feature_type|Feature|BIOTYPE|EXON|INTRON|HGVSc|HGVSp|cDNA_position|CDS_position|Protein_position|Amino_acids|Codons|Existing_variation|DISTANCE|STRAND|FLAGS|SYMBOL_SOURCE|HGNC_ID|CANONICAL|TSL|APPRIS|CCDS|ENSP|SWISSPROT|TREMBL|UNIPARC|REFSEQ_MATCH|SOURCE|GIVEN_REF|USED_REF|BAM_EDIT|SIFT|PolyPhen|DOMAINS|HGVS_OFFSET|MOTIF_NAME|MOTIF_POS|HIGH_INF_POS|MOTIF_SCORE_CHANGE|MES-NCSS_downstream_acceptor|MES-NCSS_downstream_donor|MES-NCSS_upstream_acceptor|MES-NCSS_upstream_donor|MES-SWA_acceptor_alt|MES-SWA_acceptor_diff|MES-SWA_acceptor_ref|MES-SWA_acceptor_ref_comp|MES-SWA_donor_alt|MES-SWA_donor_diff|MES-SWA_donor_ref|MES-SWA_donor_ref_comp|MaxEntScan_alt|MaxEntScan_diff|MaxEntScan_ref|GERP++_NR|GERP++_RS|REVEL_rankscore|phastCons100way_vertebrate|phyloP100way_vertebrate|LoFtool|ExACpLI|CLINVAR|CLINVAR_CLNSIG|CLINVAR_CLNVID|CLINVAR_CLNREVSTAT|genomic_superdups_frac_match"

    header = [word.upper() for word in csq_header.split("|")]

    # WHEN parsed using the parse_variant method
    parsed_vep97_annotated_variant = parse_variant(
        variant=one_vep97_annotated_variant, vep_header=header, case=case_obj
    )

    # GIVEN a database without any variants
    adapter = real_populated_database
    assert adapter.variant_collection.find_one() is None

    # WHEN loading the variant into the database
    adapter.load_variant(variant_obj=parsed_vep97_annotated_variant)

    # THEN the variant is loaded with the fields correctly parsed
    variant = adapter.variant_collection.find_one()

    # Clinvar fields shoud be correctly parsed:
    first_clnsig = variant["clnsig"][0]
    assert first_clnsig

    # Clinvar accession should be a numberical value
    assert isinstance(first_clnsig["accession"], int)

    # Value field should be a string (i.e. pathogenic, benign,..)
    assert isinstance(first_clnsig["value"], str)

    # Revstat field should be also a string (i.e. criteria_provided, ..)
    assert isinstance(first_clnsig["revstat"], str)


def test_parse_clinsig_vep113_existing_variation(one_vep113_existing_variation_variant, case_obj):
    """Test clnsig parsing of a variant that has been annotated with VEP113 with `--existing_variation`
    and an unaltered ClinVar VCF file."""

    csq_header = "Allele|Consequence|IMPACT|SYMBOL|Gene|Feature_type|Feature|BIOTYPE|EXON|INTRON|HGVSc|HGVSp|cDNA_position|CDS_position|Protein_position|Amino_acids|Codons|Existing_variation|DISTANCE|STRAND|FLAGS|SYMBOL_SOURCE|HGNC_ID|CANONICAL|TSL|APPRIS|CCDS|ENSP|SWISSPROT|TREMBL|UNIPARC|UNIPROT_ISOFORM|REFSEQ_MATCH|SOURCE|REFSEQ_OFFSET|GIVEN_REF|USED_REF|BAM_EDIT|SIFT|PolyPhen|DOMAINS|HGVS_OFFSET|CLIN_SIG|SOMATIC|PHENO|MOTIF_NAME|MOTIF_POS|HIGH_INF_POS|MOTIF_SCORE_CHANGE|TRANSCRIPTION_FACTORS|GERP++_RS|REVEL_rankscore|REVEL_score|phastCons100way_vertebrate|phyloP100way_vertebrate|rs_dbSNP|LoFtool|MES-SWA_acceptor_alt|MES-SWA_acceptor_diff|MES-SWA_acceptor_ref|MES-SWA_acceptor_ref_comp|MES-SWA_donor_alt|MES-SWA_donor_diff|MES-SWA_donor_ref|MES-SWA_donor_ref_comp|MaxEntScan_alt|MaxEntScan_diff|MaxEntScan_ref|pLI_gene_value|REVEL|SpliceAI_pred_DP_AG|SpliceAI_pred_DP_AL|SpliceAI_pred_DP_DG|SpliceAI_pred_DP_DL|SpliceAI_pred_DS_AG|SpliceAI_pred_DS_AL|SpliceAI_pred_DS_DG|SpliceAI_pred_DS_DL|SpliceAI_pred_SYMBOL|CLINVAR|CLINVAR_CLNSIG|CLINVAR_CLNREVSTAT"

    header = [w.upper() for w in csq_header.split("|")]

    variant = parse_variant(
        variant=one_vep113_existing_variation_variant, vep_header=header, case=case_obj
    )

    # At least one of the clinvar annotations should have an accession number
    assert any([clnsig.get("accession") for clnsig in variant["clnsig"]]), "no accession found"

    # At least one of the clinvar annotations should have a review status
    assert any([clnsig.get("revstat") for clnsig in variant["clnsig"]]), "no revstat found"


def test_parse_clnsig_conflicts_info(cyvcf2_variant):
    """Test parsing the classifications behind a ClinVar conflict from the CLNSIGCONF INFO field."""

    ## GIVEN a variant with a conflicting ClinVar classification, annotated in INFO
    cyvcf2_variant.INFO["CLNSIG"] = "Conflicting_classifications_of_pathogenicity|other"
    cyvcf2_variant.INFO["CLNSIGCONF"] = "Uncertain_significance(1)|Benign(2)|Likely_benign(2)"

    ## WHEN parsing the conflicts
    conflicts = parse_clnsig_conflicts(cyvcf2_variant)

    ## THEN each submitted classification is stored with its count, coded as clnsig values
    assert conflicts == [
        {"value": 0, "count": 1},
        {"value": 2, "count": 2},
        {"value": 3, "count": 2},
    ]


def test_parse_clnsig_conflicts_low_penetrance(cyvcf2_variant):
    """Test that low penetrance classifications count towards their main classification."""

    ## GIVEN a conflict with both pathogenic and pathogenic, low penetrance submissions
    cyvcf2_variant.INFO["CLNSIGCONF"] = (
        "Pathogenic(2)|Pathogenic%2C_low_penetrance(1)|Uncertain_significance(1)"
    )

    ## WHEN parsing the conflicts
    conflicts = parse_clnsig_conflicts(cyvcf2_variant)

    ## THEN the pathogenic submissions are summed
    assert conflicts == [{"value": 5, "count": 3}, {"value": 0, "count": 1}]


def test_parse_clnsig_conflicts_vep_csq(cyvcf2_variant):
    """Test parsing CLNSIGCONF from a VEP --custom ClinVar annotation in the CSQ field."""

    ## GIVEN a CSQ entry with ClinVar annotated by VEP, as from nf-core/raredisease.
    ## VEP turns both "|" and "," of the ClinVar values into "&".
    csq_header = (
        "Consequence|CLINVAR|CLINVAR_CLNSIG|CLINVAR_CLNVID|CLINVAR_CLNREVSTAT|CLINVAR_CLNSIGCONF"
    )
    csq_entry = (
        "missense_variant|12345|Conflicting_classifications_of_pathogenicity|12345|"
        "criteria_provided&_conflicting_classifications|"
        "Likely_pathogenic&_low_penetrance_(1)&Uncertain_significance_(1)&Benign_(2)"
    )
    header = [word.upper() for word in csq_header.split("|")]
    raw_transcripts = [dict(zip(header, entry.split("|"))) for entry in csq_entry.split(",")]

    ## WHEN parsing the transcripts and then the conflicts
    transcripts = list(parse_transcripts(raw_transcripts))
    conflicts = parse_clnsig_conflicts(variant=cyvcf2_variant, transcripts=transcripts)

    ## THEN the classifications are parsed, also the one split up by VEP
    assert conflicts == [
        {"value": 4, "count": 1},
        {"value": 0, "count": 1},
        {"value": 2, "count": 2},
    ]


def test_parse_clnsig_conflicts_missing(cyvcf2_variant):
    """Test that variants without CLNSIGCONF get no conflicts."""

    ## GIVEN a variant with a ClinVar classification but no CLNSIGCONF
    cyvcf2_variant.INFO["CLNSIG"] = "Pathogenic"

    ## WHEN parsing the conflicts
    ## THEN nothing is returned
    assert parse_clnsig_conflicts(cyvcf2_variant) == []


def test_parse_variant_clnsig_conflicts(cyvcf2_variant, case_obj):
    """Test that parse_variant adds the ClinVar conflicts to the parsed variant."""

    ## GIVEN a variant with a conflicting ClinVar classification
    cyvcf2_variant.INFO["CLNVID"] = "12345"
    cyvcf2_variant.INFO["CLNSIG"] = "Conflicting_classifications_of_pathogenicity"
    cyvcf2_variant.INFO["CLNSIGCONF"] = "Pathogenic(1)|Uncertain_significance(3)"

    ## WHEN parsing the variant
    parsed_variant = parse_variant(cyvcf2_variant, case_obj)

    ## THEN the conflicts are stored next to the clnsig
    assert parsed_variant["clnsig"][0]["value"] == "conflicting_classifications_of_pathogenicity"
    assert parsed_variant["clnsig_conflicts"] == [
        {"value": 5, "count": 1},
        {"value": 0, "count": 3},
    ]
