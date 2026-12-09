from flask import Flask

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
    is_affected,
    populate_dismiss_variant_choices,
    predictions,
    sort_compounds,
    transcript_str,
    update_inheritance_model,
    update_representative_gene,
    update_transcripts_information,
    variant_library_identifier,
    variant_library_links,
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


def test_get_str_mc_preserves_zero_motif_count():
    variant = {
        "alternative": "CAG",
        "samples": [{"genotype_call": "0/1", "alt_mc": 0}],
    }

    assert get_str_mc(variant) == 0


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


SNV = {
    "category": "snv",
    "chromosome": "7",
    "position": 140753336,
    "reference": "A",
    "alternative": "T",
}


def test_variant_library_identifier():
    """Test canonical Variant Library identifiers from variants."""
    # GIVEN a GRCh38 SNV, THEN its identifier names chromosome, position and alleles
    assert variant_library_identifier(SNV, "38") == "chr7-140753336-A-T"
    # GIVEN a mitochondrial variant, THEN the chromosome is M, however it is named
    assert variant_library_identifier({**SNV, "chromosome": "MT"}, "38") == "chrM-140753336-A-T"
    assert variant_library_identifier({**SNV, "chromosome": "chrM"}, "38") == "chrM-140753336-A-T"


def test_variant_library_identifier_unsupported():
    """Test that variants Variant Library cannot name get no identifier."""
    # GIVEN a GRCh37 variant, THEN there is none: Variant Library is GRCh38 only
    assert variant_library_identifier(SNV, "37") is None
    # GIVEN other categories, symbolic or too long alleles or unknown chromosomes, THEN none
    assert variant_library_identifier({**SNV, "category": "sv"}, "38") is None
    assert variant_library_identifier({**SNV, "alternative": "<DEL>"}, "38") is None
    assert variant_library_identifier({**SNV, "reference": "A" * 51}, "38") is None
    assert variant_library_identifier({**SNV, "chromosome": "GL000"}, "38") is None


def test_variant_library_links():
    """Test that links need a configured URL, a listed institute and a nameable variant."""
    institute = {"_id": "cust002"}
    app = Flask(__name__)
    with app.app_context():
        # GIVEN an institute and URL that are configured, THEN classify and view links
        app.config["VARIANT_LIBRARY_URL"] = "https://vl.example.com/"
        app.config["VARIANT_LIBRARY_INSTITUTES"] = ["cust002"]
        assert variant_library_links(SNV, institute, "38") == {
            "classify": "https://vl.example.com/classify/chr7-140753336-A-T",
            "view": "https://vl.example.com/variants/chr7-140753336-A-T",
        }
        # THEN no links for another institute, a GRCh37 case or without a URL
        assert variant_library_links(SNV, {"_id": "cust000"}, "38") is None
        assert variant_library_links(SNV, institute, "37") is None
        app.config["VARIANT_LIBRARY_URL"] = None
        assert variant_library_links(SNV, institute, "38") is None
