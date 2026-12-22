import pytest

from scout.constants import DISMISS_VARIANT_OPTIONS
from scout.server.blueprints.variant.utils import (
    add_gene_info,
    add_panel_specific_gene_info,
    ccv_evaluation,
    clinsig_human,
    end_position,
    evaluation,
    frequencies,
    frequency,
    get_str_mc,
    get_str_mc_allele,
    is_affected,
    populate_dismiss_variant_choices,
    predictions,
    sort_compounds,
    transcript_str,
    update_inheritance_model,
    update_representative_gene,
    update_transcripts_information,
)


def test_update_inheritance_model_omim_only():
    """Test that only OMIM models end up as OMIM inheritance, whatever the disease term order."""
    # GIVEN ClinGen and ORPHA disease terms listed before an OMIM term for a gene
    disease_terms = [
        {"source": "MONDO", "inheritance": ["SD"]},
        {"source": "ORPHA", "inheritance": ["XL"]},
        {"source": "OMIM", "inheritance": ["AR"]},
    ]
    variant_gene = {}
    all_models = set()
    # WHEN updating the inheritance models
    update_inheritance_model(variant_gene, all_models, disease_terms)
    # THEN the OMIM inheritance holds only the OMIM model
    assert variant_gene["omim_inheritance"] == ["AR"]
    # THEN all models are kept for the variant
    assert all_models == {"SD", "XL", "AR"}


@pytest.mark.parametrize(
    "alternative, sample, str_ref, expected",
    [
        (".", {"genotype_call": "0/0", "ref_mc": 10}, None, 10),
        (".", {"genotype_call": "./.", "ref_mc": 10}, 10, None),
        (".", {"genotype_call": "0/.", "ref_mc": 10}, None, 10),
        (".", {"genotype_call": "0/."}, 12, 12),
        ("<STR25>", {"genotype_call": "0/1", "alt_mc": 0}, None, 0),
        ("<STR25>", {"genotype_call": "0/1"}, None, 25),
        ("<STR25>", {"genotype_call": "./."}, None, None),
        ("<STR25>", {"genotype_call": "./1", "alt_mc": 12}, None, 12),
        ("<STR25>", {"genotype_call": "1/.", "alt_mc": 12}, None, 12),
    ],
)
def test_get_str_mc_distinguishes_reference_alternate_and_missing(
    alternative, sample, str_ref, expected
):
    variant = {"alternative": alternative, "samples": [sample], "str_ref": str_ref}

    assert get_str_mc(variant) == expected


def test_get_str_mc_returns_largest_count_among_samples():
    """In a family, show the largest alt count, regardless of sample order."""
    variant = {
        "alternative": "<STR25>",
        "samples": [
            {"genotype_call": "0/1", "alt_mc": 60},
            {"genotype_call": "0/0", "ref_mc": 19},
            {"genotype_call": "0/1", "alt_mc": 30},
        ],
    }

    assert get_str_mc(variant) == 60


@pytest.mark.parametrize(
    "genotype_call, expected_mc, expected_allele",
    [
        ("0/0", 5, "CCCGCGGCTGCAGCC"),
        ("0/.", 5, "CCCGCGGCTGCAGCC"),
        ("0/1", 7, "CCCGCGGCTGCAGCCGCTGCGG"),
        ("./.", None, "CCCGCGGCTGCAGCCGCTGCGG"),
    ],
)
def test_get_str_mc_allele_follows_the_counted_allele(genotype_call, expected_mc, expected_allele):
    """The allele shown with the repeat count is REF when the count is a reference count."""
    # GIVEN a TRGT-like STR with REF and ALT sequences, and both repeat counts for the sample
    variant = {
        "reference": "CCCGCGGCTGCAGCC",
        "alternative": "CCCGCGGCTGCAGCCGCTGCGG",
        "samples": [{"genotype_call": genotype_call, "ref_mc": 5, "alt_mc": 7}],
    }

    # WHEN getting the repeat count and its allele
    mc, allele = get_str_mc_allele(variant)

    # THEN the count is the called one, and the allele is the one the count was taken from
    assert mc == expected_mc
    assert allele == expected_allele


@pytest.mark.parametrize("sample", [{"genotype_call": None}, {}])
def test_get_str_mc_allele_handles_missing_genotype_call(sample):
    """Samples of non-STR variants, such as cancer SVs, may have no or a null genotype call."""
    # GIVEN a variant with a sample lacking a genotype call
    variant = {"alternative": "<DEL>", "samples": [sample]}

    # WHEN getting the repeat count and its allele
    mc, allele = get_str_mc_allele(variant)

    # THEN no count is found, nothing is raised, and the allele is the ALT
    assert mc is None
    assert allele == "<DEL>"


def test_sort_compounds_for_sv_uses_compound_variant_rank_score():
    compounds = [
        {"variant": "lower-rank", "rank_score": 5, "combined_score": 100},
        {"variant": "same-rank-first", "rank_score": 10, "combined_score": 50},
        {"variant": "same-rank-second", "rank_score": 10, "combined_score": 100},
        {"variant": "unranked", "combined_score": 75},
        {"variant": "higher-rank", "rank_score": 20, "combined_score": 30},
    ]

    sorted_compounds = sort_compounds(compounds, "sv")

    assert [compound["variant"] for compound in sorted_compounds] == [
        "higher-rank",
        "same-rank-first",
        "same-rank-second",
        "lower-rank",
        "unranked",
    ]


def test_sort_compounds_for_snv_uses_combined_score():
    compounds = [
        {"variant": "lower-combined", "rank_score": 20, "combined_score": 30},
        {"variant": "higher-combined", "rank_score": 5, "combined_score": 100},
    ]

    sorted_compounds = sort_compounds(compounds, "snv")

    assert [compound["variant"] for compound in sorted_compounds] == [
        "higher-combined",
        "lower-combined",
    ]


def test_clinsig_human():
    ## GIVEN a variant with clinsig info
    var_obj = {
        "clnsig": [
            {
                "value": "Likely benign",
                "accession": 335067,
                "revstat": "criteria_provided, single submitter",
            }
        ]
    }
    ## WHEN getting the clinsig
    clinsigs = clinsig_human(variant_obj=var_obj, clnsig_key="clnsig")
    ## THEN assert there where no objects returned
    clinsig_obj = next(clinsigs)
    assert clinsig_obj["human"] == "Likely benign"
    assert clinsig_obj["link"] == "https://www.ncbi.nlm.nih.gov/clinvar/variation/335067"


def test_clinsig_human_conflicts():
    """Test that the classifications behind a ClinVar conflict are added to the conflicting entry."""
    ## GIVEN a variant with a conflicting ClinVar classification and the conflicting submissions
    var_obj = {
        "clnsig": [
            {
                "value": 8,
                "accession": 12345,
                "revstat": "criteria_provided,conflicting_classifications",
            },
            {"value": 255, "accession": 12345},
        ],
        "clnsig_conflicts": [{"value": 0, "count": 1}, {"value": 2, "count": 2}],
    }
    ## WHEN getting the readable clinsig
    clinsigs = list(clinsig_human(variant_obj=var_obj, clnsig_key="clnsig"))

    ## THEN the conflicting entry lists the submitted classifications, with short forms
    assert clinsigs[0]["human"] == "Conflicting classifications of pathogenicity"
    assert clinsigs[0]["conflicts"] == [
        {"value": 0, "count": 1, "human": "Uncertain significance", "abbreviation": "VUS"},
        {"value": 2, "count": 2, "human": "Benign", "abbreviation": "B"},
    ]
    ## THEN other entries don't
    assert "conflicts" not in clinsigs[1]


def test_clinsig_human_no_accession():
    ## GIVEN a variant with clinsig info wothout accession number
    var_obj = {
        "clnsig": [{"value": "Likely benign", "revstat": "criteria_provided, single submitter"}]
    }
    ## WHEN getting the clinsig
    clinsigs = clinsig_human(variant_obj=var_obj, clnsig_key="clnsig")
    ## THEN assert there where no objects returned since we skip those wothout accession
    i = 0
    for i, obj in enumerate(clinsigs, 1):
        pass
    assert i == 0


def test_clinsig_human_no_clnsig():
    ## GIVEN a variant with clinsig info
    var_obj = {}
    ## WHEN getting the clinsig
    clinsigs = clinsig_human(variant_obj=var_obj, clnsig_key="clnsig")
    ## THEN assert there where no objects returned
    i = 0
    for i, obj in enumerate(clinsigs, 1):
        pass
    assert i == 0


def test_update_transcripts_information_disease_associated(variant_gene, hgnc_gene):
    ## GIVEN a variants gene with info about disease associated tx

    assert variant_gene["transcripts"][0].get("is_disease_associated") is None
    variant_obj = {}
    variant_gene["disease_associated_no_version"] = ["NM_022089"]
    ## WHEN updating the transcripts information
    update_transcripts_information(variant_gene, hgnc_gene, variant_obj, genome_build=None)
    ## THEN assert that the tx on variant gene has is disease associated
    assert variant_gene["transcripts"][0].get("is_disease_associated") is True


def test_update_transcripts_information_refseq_id(variant_gene, hgnc_gene):
    ## GIVEN a variants gene with no primary transcript
    variant_obj = {}
    ## WHEN updating the transcripts information
    update_transcripts_information(variant_gene, hgnc_gene, variant_obj, genome_build=None)
    ## THEN assert that the tx on variant gene has been given a ref seq id
    assert variant_gene["transcripts"][0].get("refseq_id") == "NM_022089"


def test_update_transcripts_information_refseq_id_no_primary(variant_gene, hgnc_gene):
    ## GIVEN a variants gene with no primary transcript
    assert variant_gene["transcripts"][0].get("refseq_id") is None

    variant_obj = {}
    ## WHEN updating the transcripts information
    update_transcripts_information(variant_gene, hgnc_gene, variant_obj, genome_build=None)
    ## THEN assert that the tx on variant gene has been given a ref seq id
    assert variant_gene["transcripts"][0].get("refseq_id") == "NM_022089"


def test_update_transcripts_information_is_primary(variant_gene, hgnc_gene):
    ## GIVEN a variants gene with no primary transcript

    assert variant_gene["transcripts"][0].get("is_primary") is None

    variant_obj = {}
    ## WHEN updating the transcripts information
    update_transcripts_information(variant_gene, hgnc_gene, variant_obj, genome_build=None)
    ## THEN assert that the tx on variant gene has been labeled primary transcript
    assert variant_gene["transcripts"][0].get("is_primary") is True


def test_add_panel_specific_gene_info_disease_tx():
    ## GIVEN some panel genes and a gene object
    panel_info = [{"hgnc_id": 100, "symbol": "AAA", "disease_associated_transcripts": ["NM001.1"]}]
    ## WHEN parsing the info
    panel_info = add_panel_specific_gene_info(panel_info)
    ## THEN assert no info is returned
    assert panel_info.get("mosaicism") is False
    assert panel_info.get("disease_associated_no_version") == set(["NM001"])
    assert panel_info.get("disease_associated_transcripts") == ["NM001.1"]


def test_add_panel_specific_gene_info_mosaic():
    ## GIVEN some panel genes and a gene object
    panel_info = [{"hgnc_id": 100, "symbol": "AAA", "mosaicism": True}]
    ## WHEN parsing the info
    panel_info = add_panel_specific_gene_info(panel_info)
    ## THEN assert no info is returned
    assert panel_info["mosaicism"] is True


def test_add_panel_specific_gene_info_empty():
    ## GIVEN some panel genes and a gene object
    panel_info = []
    ## WHEN fetching the panel specific info
    panel_info = add_panel_specific_gene_info(panel_info)
    ## THEN assert no info is returned
    for entry in panel_info:
        assert not panel_info[entry]


def test_add_panel_specific_gene_info():
    ## GIVEN some panel genes and a gene object
    panel_info = [{"hgnc_id": 100, "symbol": "AAA"}]
    ## WHEN parsing the info
    panel_info = add_panel_specific_gene_info(panel_info)
    ## THEN assert no info is returned
    for entry in panel_info:
        assert not panel_info[entry]


def test_end_position_old_indel():
    ## GIVEN a small indel
    var = {"alternative": "TCTC", "reference": "AGAG", "position": 100}
    ## WHEN getting the end position
    end = end_position(var)
    ## THEN assert that the end position is 10 bases
    assert end == 103


def test_end_position_indel():
    ## GIVEN a single nucleotide variant
    var = {"alternative": "TCTCTCTCACA", "reference": "t", "position": 100}
    ## WHEN getting the end position
    end = end_position(var)
    ## THEN assert that the end position is 10 bases
    assert end == 110


def test_end_position_snv():
    ## GIVEN a single nucleotide variant
    var = {"alternative": "A", "reference": "C", "position": 100}
    ## WHEN getting the end position
    end = end_position(var)
    ## THEN assert that the end position is correct
    assert end == 100


def test_frequency_rare():
    ## GIVEN a variant which is uncommon gnomad frequency
    var = {"gnomad_frequency": 0.001}
    ## WHEN converting frequencies to string
    freq_str = frequency(var)
    ## THEN assert that the variant is common
    assert freq_str == "rare"


def test_frequency_uncommon():
    ## GIVEN a variant which is uncommon gnomad frequency
    var = {"gnomad_frequency": 0.03}
    ## WHEN converting frequencies to string
    freq_str = frequency(var)
    ## THEN assert that the variant is common
    assert freq_str == "uncommon"


def test_frequency_common():
    ## GIVEN a variant with a common gnomad frequency
    var = {"gnomad_frequency": 0.5}
    ## WHEN converting frequencies to string
    freq_str = frequency(var)
    ## THEN assert that the variant is common
    assert freq_str == "common"


def test_mitochondrial_gnomad_frequencies():
    variant = {
        "category": "snv",
        "chromosome": "MT",
        "gnomad_mt_homoplasmic_frequency": 0.001,
        "gnomad_mt_heteroplasmic_frequency": 0,
        "gnomad_mt_homoplasmic_ac": 0,
        "gnomad_mt_heteroplasmic_ac": 4,
        "gnomad_mt_an": 5000,
    }

    displayed_frequencies = frequencies(variant)

    assert [entry[0] for entry in displayed_frequencies] == [
        "GnomAD MT, homoplasmic",
        "GnomAD MT, heteroplasmic",
        "GnomAD MT, homoplasmic AC",
        "GnomAD MT, heteroplasmic AC",
        "GnomAD MT, AN",
    ]
    assert [entry[1] for entry in displayed_frequencies] == [
        0.001,
        0,
        0,
        4,
        5000,
    ]


def test_tx_str():
    ## GIVEN a transcript object with an exon change and a gene name
    gene_name = "NCDN"
    tx_obj = {
        "exon": "8/8",
        "refseq_id": "NM_001014839",
        "coding_sequence_name": "c.*156C>T",
    }
    ## WHEN Converting the information to a string for the template
    change_str = transcript_str(tx_obj, gene_name)

    ## THEN assert the string is on expected format
    assert change_str == "NCDN:NM_001014839:exon8:c.*156C>T:NA"


def test_evaluation(real_variant_database):
    ## GIVEN a populated database
    store = real_variant_database
    var = store.variant_collection.find_one()
    user = store.user_collection.find_one()
    institute = store.institute_collection.find_one()
    case = store.case_collection.find_one()
    link = "a link"
    classification = "pathogenic"

    ## WHEN adding an evaluation to the database
    store.submit_evaluation(var, user, institute, case, link, classification=classification)

    eval_obj = store.acmg_collection.find_one()
    assert eval_obj["institute_id"] == institute["_id"]
    assert "institute" not in eval_obj

    updated_eval = evaluation(store, eval_obj)
    ## THEN assert that the correct information was added to display evaluation
    assert updated_eval["institute"] == institute


def test_evaluation_cnv(real_variant_database):
    """Test that a CNV evaluation is decorated with its points rather than a SNV temperature."""
    ## GIVEN a populated database
    store = real_variant_database
    var = store.variant_collection.find_one()
    user = store.user_collection.find_one()
    institute = store.institute_collection.find_one()
    case = store.case_collection.find_one()

    ## WHEN adding a CNV loss evaluation
    store.submit_evaluation(
        var,
        user,
        institute,
        case,
        "a link",
        criteria=[{"term": "2A", "points": 1.0}, {"term": "5B", "points": -0.45}],
        classification_type="cnv_loss",
    )
    eval_obj = store.acmg_collection.find_one({"classification_type": "cnv_loss"})

    ## THEN the classification is given by the points
    assert eval_obj["classification"] == "uncertain_significance"

    ## THEN the evaluation is shown with its CNV points
    updated_eval = evaluation(store, eval_obj)
    assert updated_eval["cnv_acmg"]["points"] == 0.55
    assert "bayesian_acmg" not in updated_eval
    assert updated_eval["classification"]["short"] == "VUS"


def test_ccv_evaluation(real_variant_database):
    ## GIVEN a populated database
    store = real_variant_database
    var = store.variant_collection.find_one()
    user = store.user_collection.find_one()
    institute = store.institute_collection.find_one()
    case = store.case_collection.find_one()
    link = "a link"
    classification = "oncogenic"

    ## WHEN adding an evaluation to the database
    store.submit_ccv_evaluation(var, user, institute, case, link, classification=classification)

    eval_obj = store.ccv_collection.find_one()
    assert eval_obj["institute_id"] == institute["_id"]
    assert "institute" not in eval_obj

    # update eval_obj
    ccv_evaluation(store, eval_obj)
    ## THEN assert that the correct information was added to display evaluation

    assert eval_obj["institute"] == institute


def test_is_affected_healthy():
    ## GIVEN a variant and a case
    case_obj = {"individuals": [{"individual_id": "1", "phenotype": 1}]}
    variant_obj = {"samples": [{"sample_id": "1"}]}
    ## WHEN converting affection status to string
    is_affected(variant_obj, case_obj)
    ## THEN assert that affection status is healthy
    updated_sample = variant_obj["samples"][0]
    assert "is_affected" in updated_sample
    assert updated_sample["is_affected"] is False


def test_is_affected_affected():
    ## GIVEN a variant and a case
    case_obj = {"individuals": [{"individual_id": "1", "phenotype": 2}]}
    variant_obj = {"samples": [{"sample_id": "1"}]}
    ## WHEN converting affection status to string
    is_affected(variant_obj, case_obj)
    ## THEN assert that affection status is healthy
    updated_sample = variant_obj["samples"][0]
    assert updated_sample["is_affected"] is True


def test_gene_predictions_no_info():
    ## GIVEN a empty list of genes
    genes = []

    ## WHEN parsing the gene predictions
    res = predictions(genes)
    ## THEN assert the result is not filled
    assert res == {
        "sift_predictions": [],
        "polyphen_predictions": [],
        "region_annotations": [],
        "functional_annotations": [],
        "spliceai_scores": [],
        "spliceai_positions": [],
        "spliceai_predictions": [],
    }


def test_gene_predictions_one_gene():
    ## GIVEN a list with one gene
    gene = {
        "sift_prediction": "deleterious",
        "polyphen_prediction": "probably_damaging",
        "region_annotation": "exonic",
        "functional_annotation": "missense_variant",
        "spliceai_score": 0.17,
        "spliceai_position": -4,
        "spliceai_prediction": ["ds 0.17 dp -4"],
    }
    genes = [gene]

    ## WHEN parsing the gene predictions
    res = predictions(genes)
    ## THEN assert the result is filled
    assert res == {
        "sift_predictions": ["deleterious"],
        "polyphen_predictions": ["probably_damaging"],
        "region_annotations": ["exonic"],
        "functional_annotations": ["missense_variant"],
        "spliceai_scores": [0.17],
        "spliceai_positions": [-4],
        "spliceai_predictions": [["ds 0.17 dp -4"]],
    }


def test_gene_predictions_zero_value():
    ## GIVEN a list with one gene with splice ai score 0.0
    gene = {
        "sift_prediction": "deleterious",
        "polyphen_prediction": "probably_damaging",
        "region_annotation": "exonic",
        "functional_annotation": "missense_variant",
        "spliceai_score": 0.0,
        "spliceai_position": -4,
        "spliceai_prediction": ["ds 0.0 dp -4"],
    }
    genes = [gene]

    ## WHEN parsing the gene predictions
    res = predictions(genes)
    ## THEN assert the result is filled with a 0.0 value properly set
    assert res == {
        "sift_predictions": ["deleterious"],
        "polyphen_predictions": ["probably_damaging"],
        "region_annotations": ["exonic"],
        "functional_annotations": ["missense_variant"],
        "spliceai_scores": [0.0],
        "spliceai_positions": [-4],
        "spliceai_predictions": [["ds 0.0 dp -4"]],
    }


def test_gene_predictions_one_gene_no_sift():
    ## GIVEN a list with one gene and some missing values
    gene = {
        "hgnc_symbol": "AAA",
        "polyphen_prediction": "probably_damaging",
        "region_annotation": "exonic",
        "functional_annotation": "missense_variant",
        "spliceai_score": 0.17,
        "spliceai_prediction": ["ds 0.17"],
    }
    genes = [gene]

    ## WHEN parsing the gene predictions
    res = predictions(genes)
    ## THEN assert the result is correctly filled
    assert res == {
        "sift_predictions": ["-"],
        "polyphen_predictions": ["probably_damaging"],
        "region_annotations": ["exonic"],
        "functional_annotations": ["missense_variant"],
        "spliceai_scores": [0.17],
        "spliceai_positions": ["-"],
        "spliceai_predictions": [["ds 0.17"]],
    }


def test_gene_predictions_two_genes():
    ## GIVEN a empty list of genes
    gene = {
        "hgnc_symbol": "AAA",
        "sift_prediction": "deleterious",
        "polyphen_prediction": "probably_damaging",
        "region_annotation": "exonic",
        "functional_annotation": "missense_variant",
        "spliceai_score": 0.17,
        "spliceai_position": -4,
        "spliceai_prediction": ["ds 0.17 dp -4"],
    }
    gene2 = {
        "hgnc_symbol": "BBB",
        "sift_prediction": "tolerated",
        "polyphen_prediction": "unknown",
        "region_annotation": "exonic",
        "functional_annotation": "synonymous_variant",
        "spliceai_score": 0.9,
        "spliceai_position": 5,
        "spliceai_prediction": ["ds 0.9 dp 5"],
    }
    genes = [gene, gene2]

    ## WHEN parsing the gene predictions
    res = predictions(genes)
    ## THEN assert the result is not filled
    assert set(res["sift_predictions"]) == set(["AAA:deleterious", "BBB:tolerated"])


def test_sv_frequencies_empty():
    ## GIVEN a variant object with gnomad annotation
    var = {"category": "sv"}
    ## WHEN parsing the sv frequencies
    freq = frequencies(var)
    ## THEN assert the correct tuple is returned
    assert len(freq) == 1
    assert freq[0] == ("GnomAD", var.get("gnomad_frequency", "NA"), None)


def test_sv_frequencies_gnomad():
    ## GIVEN a variant object with gnomad annotation
    var = {"gnomad_frequency": 0.01, "category": "sv"}
    ## WHEN parsing the sv frequencies
    freq = frequencies(var)
    ## THEN assert the correct tuple is returned
    assert len(freq) == 1
    assert freq[0] == ("GnomAD", var.get("gnomad_frequency"), None)


def test_sv_frequencies_gnomad_exac():
    ## GIVEN a variant object with gnomad annotation
    var = {"exac_frequency": 0.01, "category": "sv"}
    ## WHEN parsing the sv frequencies
    freq = frequencies(var)
    ## THEN assert the correct tuple is returned
    assert len(freq) == 1
    assert freq[0] == ("GnomAD", var.get("exac_frequency"), None)


def test_sv_frequencies_all():
    ## GIVEN a variant object with gnomad annotation
    var = {
        "gnomad_frequency": 0.02,
        "clingen_cgh_benign": 0.02,
        "clingen_cgh_pathogenic": 0.02,
        "clingen_ngi": 0.02,
        "clingen_mip": 0.02,
        "swegen": 0.02,
        "decipher": 0.02,
        "thousand_genomes_frequency": 0.02,
        "category": "sv",
    }
    ## WHEN parsing the sv frequencies
    freq = frequencies(var)
    ## THEN assert the correct tuple is returned
    assert len(freq) == 8
    for annotation in freq:
        assert annotation[1] == 0.02


def test_populate_dismiss_variant_choices(institute_obj):
    """Test the function that populates the dismissed variant tags according to the available institute settings."""

    # GIVEN an institute with no "variant_dismiss_tags" key/values
    assert "variant_dismiss_tags" not in institute_obj
    # THEN the dismiss tags should be equal to DISMISS_VARIANT_OPTIONS
    dismiss_tag_choices = populate_dismiss_variant_choices(institute_obj=institute_obj)
    assert len(dismiss_tag_choices) == len(DISMISS_VARIANT_OPTIONS)

    # GIVEN an institute with a few dismissed tags saved in settings
    INSTITUTE_DISMISSED_TAGS = ["2", "3", "5", "7"]
    institute_obj["variant_dismiss_tags"] = INSTITUTE_DISMISSED_TAGS

    # THEN the dismiss tags should be equal to the tags saved in institute settings
    assert len(populate_dismiss_variant_choices(institute_obj=institute_obj)) == len(
        INSTITUTE_DISMISSED_TAGS
    )


def test_update_representative_gene_transcript():
    """Test that the representative gene gets HGVS from its representative transcript."""
    # GIVEN a variant gene with a canonical and a MANE Select transcript
    gene = {
        "hgnc_id": 1,
        "hgnc_symbol": "POT1",
        "functional_annotation": "missense_variant",
        "transcripts": [
            {"transcript_id": "ENST1", "is_canonical": True, "coding_sequence_name": "c.1A>G"},
            {
                "transcript_id": "ENST2",
                "is_canonical": False,
                "mane_select_transcript": "NM_003002.4",
                "coding_sequence_name": "c.274G>T",
                "protein_sequence_name": "p.Asp92Tyr",
                "functional_annotations": ["missense_variant"],
            },
        ],
    }
    variant_obj = {}

    # WHEN updating the representative gene
    update_representative_gene(variant_obj, [gene])

    # THEN the MANE Select transcript is the representative transcript
    rep_tx = variant_obj["first_rep_gene"]["representative_transcript"]
    assert rep_tx["hgvs_c_full"] == "NM_003002.4:c.274G>T"
    assert rep_tx["hgvs_brief"] == "p.Asp92Tyr"


def test_update_transcripts_information_versioned_refseq_transcript(variant_gene, hgnc_gene):
    """Test that a RefSeq transcript annotated directly by VEP, with a version, is matched to
    HGNC primary and panel disease associated transcripts."""
    # GIVEN a variant gene with a versioned RefSeq transcript, not among the Ensembl hgnc transcripts
    variant_gene["transcripts"] = [{"transcript_id": "NM_000001.4"}]
    # GIVEN that it is a HGNC primary transcript and disease associated in a panel
    hgnc_gene["primary_transcripts"] = ["NM_000001"]
    variant_gene["disease_associated_no_version"] = {"NM_000001"}

    # WHEN updating the transcripts information
    update_transcripts_information(variant_gene, hgnc_gene, {}, genome_build="37")

    # THEN the RefSeq transcript is flagged as primary and disease associated
    transcript = variant_gene["transcripts"][0]
    assert transcript["refseq_id"] == "NM_000001.4"
    assert transcript["is_primary"] is True
    assert transcript["is_disease_associated"] is True


def test_add_gene_info_disease_terms(app, adapter, institute_obj):
    """Test that add_gene_info adds the gene disease terms shown on the variant page."""

    # GIVEN a database with an HGNC gene and a disease term for it
    adapter.institute_collection.insert_one(institute_obj)
    adapter.hgnc_collection.insert_one({"hgnc_id": 61, "hgnc_symbol": "ABCD1", "build": "37"})
    adapter.disease_term_collection.insert_one(
        {
            "_id": "OMIM:300100",
            "source": "OMIM",
            "description": "Adrenoleukodystrophy",
            "inheritance": ["XR"],
            "genes": [61],
            "hpo_terms": ["HP:0000001"],
        }
    )
    # GIVEN a variant in that gene
    variant = {"institute": institute_obj["_id"], "genes": [{"hgnc_id": 61, "transcripts": []}]}

    # WHEN adding gene information
    with app.app_context():
        add_gene_info(store=adapter, variant_obj=variant, genome_build="37")

    # THEN the gene has its disease terms, with description but without HPO terms
    gene = variant["genes"][0]
    assert gene["disease_terms"] == [
        {
            "_id": "OMIM:300100",
            "source": "OMIM",
            "description": "Adrenoleukodystrophy",
            "inheritance": ["XR"],
        }
    ]
    # THEN the inheritance models from the disease term are used
    assert gene["omim_inheritance"] == ["XR"]
    assert variant["all_models"] == {"XR"}
