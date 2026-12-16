# -*- coding: utf-8 -*-
import datetime
import logging
import os
from collections.abc import Iterable
from pathlib import PosixPath

import pymongo
import pytest
import yaml
from cyvcf2 import VCF
from flask import jsonify

# Adapter stuff
from mongomock import MongoClient
from werkzeug.datastructures import MultiDict

from scout.adapter.mongo import MongoAdapter as PymongoAdapter
from scout.build import build_case, build_institute, build_panel
from scout.build.genes.hgnc_gene import build_hgnc_gene
from scout.build.genes.transcript import build_transcript
from scout.build.user import build_user
from scout.build.variant import build_variant
from scout.demo import (
    cancer_load_path,
    cancer_snv_path,
    cancer_sv_path,
    clinical_fusion_path,
    clinical_snv_path,
    clinical_str_path,
    clinical_sv_path,
    customannotation_snv_path,
    empty_sv_clinical_path,
    load_path,
    panel_path,
    ped_path,
    rnafusion_load_path,
    str_trgt_path,
    vep_97_annotated_path,
    vep_104_annotated_path,
    vep_113_existing_variation_path,
    vep_116_existing_variation_path,
)

# These are the reduced data files
from scout.demo.resources import genes38_reduced_path  # noqa
from scout.demo.resources import transcripts38_reduced_path  # noqa
from scout.demo.resources import (
    clingen_disease_reduced_path,
    constraint_reduced_path,
    exons37_reduced_path,
    exons38_reduced_path,
    genemap2_reduced_path,
    genes37_reduced_path,
    genes_to_phenotype_reduced_path,
    hgnc_reduced_path,
    hpo_phenotype_annotation_reduced_path,
    hpoterms_reduced_path,
    mim2gene_reduced_path,
    orpha_inheritance_reduced_path,
    orpha_to_genes_reduced_path,
    orpha_to_hpo_reduced_path,
    phenotype_to_genes_reduced_path,
    transcripts37_reduced_path,
)
from scout.load import load_hgnc_genes
from scout.load.disease import load_disease_terms
from scout.load.hpo import load_hpo_terms
from scout.load.transcript import load_transcripts
from scout.models.hgnc_map import HgncGene
from scout.parse.case import add_paraphrase_info, add_smn_info, parse_case_config
from scout.parse.ensembl import parse_ensembl_exons, parse_ensembl_transcripts, parse_transcripts
from scout.parse.exac import parse_constraint_genes
from scout.parse.hgnc import parse_hgnc_genes
from scout.parse.panel import parse_gene_panel
from scout.parse.variant import parse_variant
from scout.parse.variant.headers import parse_rank_results_header
from scout.server.app import create_app
from scout.utils.handle import get_file_handle
from scout.utils.link import link_genes

# With pytest-xdist each worker gets its own database, so parallel workers don't
# drop or overwrite each other's data. Without xdist the names are unchanged.
_WORKER = os.environ.get("PYTEST_XDIST_WORKER")
_SUFFIX = f"_{_WORKER}" if _WORKER else ""
DATABASE = f"testdb{_SUFFIX}"
REAL_DATABASE = f"realtestdb{_SUFFIX}"
# Read by test modules that pass the database name to the CLI
os.environ["SCOUT_TEST_REAL_DATABASE"] = REAL_DATABASE

LOG = logging.getLogger(__name__)

# The test apps run with DEBUG=True, which turns on pymongo's internal debug logging.
# Keep pymongo at WARNING so its heartbeat and connection chatter doesn't flood the output.
logging.getLogger("pymongo").setLevel(logging.WARNING)

##################### App fixtures #####################


def _mock_an_app():
    _mock_app = create_app(
        config=dict(
            TESTING=True,
            DEBUG=True,
            MONGO_DBNAME=REAL_DATABASE,
            DEBUG_TB_ENABLED=False,
            LOGIN_DISABLED=True,
        )
    )
    return _mock_app


@pytest.fixture
def mock_app(real_populated_database):
    """Return the path to a mocked app object with data"""
    return _mock_an_app()


@pytest.fixture(scope="function")
def empty_mock_app(real_adapter):
    """Return the path to a mocked app object without any data"""
    return _mock_an_app()


################## Requests fixture #####################


@pytest.fixture
def mock_redirect():
    message = {"test": "redirect"}
    resp = jsonify(message)
    resp.status_code = 302
    return resp


##################### Gene fixtures #####################


@pytest.fixture
def gene_obj():
    """Get a dictionary with with gene obj information"""
    gene = HgncGene(
        **dict(
            hgnc_symbol="B3GALT6",
            hgnc_id=17978,
            ensembl_id="ENSG00000176022",
            chromosome="1",
            start=1232237,
            end=1235041,
            build="38",
        )
    )

    return gene.model_dump(exclude_none=True)


@pytest.fixture
def unparsed_transcript(request):
    """Get a dictionary with *unparsed* transcript information"""
    unparsed_transcript = dict(
        chrom="1",
        end=1170421,
        ens_gene_id="ENSG00000176022",
        ens_transcript_id="ENST00000379198",
        refseq_mrna="NM_080605",
        refseq_mrna_pred="",
        refseq_ncrna="",
        start=1167629,
        mane_select="NM_022114.4",
        mane_plus_clinical="NM_001160331.2",
    )
    return unparsed_transcript


@pytest.fixture
def transcript_info():
    """Get a dictionary with parsed transcript information"""
    transcript = {
        "chrom": "1",
        "ensembl_gene_id": "ENSG00000176022",
        "ensembl_transcript_id": "ENST00000379198",
        "hgnc_id": 17978,
        "mrna": {"NM_080605"},
        "mrna_predicted": set(),
        "nc_rna": set(),
        "primary_transcripts": {"NM_080605"},
        "transcript_end": 1170421,
        "transcript_start": 1167629,
    }
    return transcript


@pytest.fixture
def genes(
    request,
    genes37_handle,
    hgnc_handle,
    exac_handle,
    mim2gene_handle,
    genemap_handle,
    hpo_genes_handle,
):
    """Get a dictionary with the linked genes"""

    gene_dict = link_genes(
        ensembl_lines=genes37_handle,
        hgnc_lines=hgnc_handle,
        exac_lines=exac_handle,
        mim2gene_lines=mim2gene_handle,
        genemap_lines=genemap_handle,
        hpo_lines=hpo_genes_handle,
    )

    return gene_dict


@pytest.fixture
def ensembl_genes(request, gene_bulk):
    """Return a dictionary that maps ensembl ids on genes"""
    _ensembl_genes = {}
    for gene_obj in gene_bulk:
        _ensembl_genes[gene_obj["ensembl_id"]] = gene_obj
    return _ensembl_genes


@pytest.fixture
def broad_ucsc_liftover_response():
    """Returns a  response from the Broad Institute's liftover API - UCSC tool."""
    _response = {
        "chrom": "chr8",
        "end": "141310715",
        "format": "interval",
        "start": "141310715",
        "hg": "hg19-to-hg38",
        "pos": 141310716,
        "output_chrom": "chr8",
        "output_pos": 140300617,
        "output_start": 140300616,  # This is liftover position
        "output_end": 140300616,
        "output_strand": "+",
        "liftover_tool": "UCSC liftover tool",
    }
    return _response


@pytest.fixture
def broad_bcftools_liftover_response():
    """Returns a  response from the Broad Institute's liftover API - BCFtools tool."""
    _response = {
        "alt": "G",
        "chrom": "chr8",
        "ref": "T",
        "pos": "141310715",
        "end": "141310715",
        "format": "variant",
        "hg": "hg19-to-hg38",
        "start": 141310714,
        "output_chrom": "chr8",
        "output_pos": 140300616,  # This is liftover position
        "output_ref": "T",
        "output_alt": "G",
        "output_reverse_complemented": False,
        "output_ref_alt_swap": None,
        "liftover_tool": "bcftools liftover plugin",
        "normalized_chrom": "8",
        "normalized_pos": "141310715",
        "normalized_ref": "T",
        "normalized_alt": "G",
    }
    return _response


@pytest.fixture(scope="function")
def gene_bulk(genes):
    """Return a list with HgncGene objects"""
    bulk = []
    for gene_key in genes:
        bulk.append(build_hgnc_gene(genes[gene_key]))

    return bulk


@pytest.fixture(scope="function")
def gene_bulk_38(genes):
    """Return a list with HgncGene objects"""
    bulk = []
    for gene_key in genes:
        gene_obj = build_hgnc_gene(genes[gene_key])
        gene_obj["build"] = "38"
        bulk.append(gene_obj)

    return bulk


@pytest.fixture(scope="function")
def gene_bulk_all(gene_bulk, gene_bulk_38):
    """Return a list with HgncGene objects"""

    return gene_bulk + gene_bulk_38


@pytest.fixture
def transcript_objs(request, parsed_transcripts):
    """Return a list with transcript objs"""

    _transcripts = []
    for tx_id in parsed_transcripts:
        tx_info = parsed_transcripts[tx_id]
        _transcripts.append(build_transcript(tx_info))

    return _transcripts


#############################################################
################# Hpo terms fixtures ########################
#############################################################


@pytest.fixture
def hpo_term(gene_list):
    """A test HPO term"""
    term = {
        "_id": "HP:0001250",
        "hpo_id": "HP:0001250",
        "description": "Seizure",
        "genes": gene_list,
    }
    return term


@pytest.fixture
def gene_list():
    """A list of HGNC ids"""
    gene_list = [26113, 9479, 10889, 18040, 10258, 1968]
    return gene_list


@pytest.fixture
def hpo_genes_handle(request, hpo_genes_file):
    """Get a file handle to a genes_to_phenotypes HPO mapping file"""
    return get_file_handle(hpo_genes_file)


@pytest.fixture
def hpo_genes_file(request):
    """Get the path to the genes_to_phenotypes HPO mapping file"""
    return genes_to_phenotype_reduced_path


@pytest.fixture
def test_hpo_terms(request):
    """Return a list with 3 HPO terms formatted
    as case_obj.phenotyope terms"""
    pheno_terms = [
        {"phenotype_id": "HP:0000533", "feature": "Chorioretinal atrophy"},
        {"phenotype_id": "HP:0000529", "feature": "Progressive visual loss"},
        {"phenotype_id": "HP:0000543", "feature": "Optic disc pallor"},
    ]
    return pheno_terms


@pytest.fixture
def phenotype_to_genes_file(request):
    """Get the path to the phenotypes_to_genes mapping file"""
    return phenotype_to_genes_reduced_path


@pytest.fixture
def hpo_terms_handle(request, hpo_terms_file):
    """Get a file handle to a hpo terms file (https://raw.githubusercontent.com/obophenotype/human-phenotype-ontology/master/hp.obo)"""
    hpo_lines = get_file_handle(hpo_terms_file)
    return hpo_lines


@pytest.fixture
def hpo_terms_file(request):
    """Get the path to the hpo terms file"""
    return hpoterms_reduced_path


@pytest.fixture
def hpo_disease_handle(request, phenotype_to_genes_file):
    """Get a file handle to a phenotypes_to_genes mapping file"""
    handle = get_file_handle(phenotype_to_genes_file)
    return handle


@pytest.fixture
def hpo_phenotype_annotation_file(request):
    """Get a file handle to a phenotype.hpoa file."""
    return hpo_phenotype_annotation_reduced_path


@pytest.fixture
def hpo_phenotype_annotation_handle(request, hpo_phenotype_annotation_file):
    """Get a file handle to a phenotype.hpoa file."""
    handle = get_file_handle(hpo_phenotype_annotation_file)
    return handle


@pytest.fixture(scope="function")
def hpo_database(
    request,
    gene_database,
    genemap_file,
    hpo_terms_file,
    phenotype_to_genes_file,
):
    "Returns an adapter to a database populated with hpo terms"
    adapter = gene_database

    load_hpo_terms(
        adapter=gene_database,
        hpo_lines=get_file_handle(hpo_terms_file),
        hpo_gene_lines=get_file_handle(phenotype_to_genes_file),
    )
    # Load diseases
    # load_disease_terms(adapter=gene_database, genemap_lines=get_file_handle(genemap_file))
    return adapter


@pytest.fixture(scope="function")
def disease_database(
    request,
    gene_database,
    genemap_file,
):
    "Returns an adapter to a database populated with disease terms"
    adapter = gene_database

    # Load diseases
    load_disease_terms(
        adapter=gene_database,
        genemap_lines=get_file_handle(genemap_file),
        orpha_to_hpo_lines=get_file_handle(orpha_to_hpo_reduced_path),
        orpha_to_genes_lines=get_file_handle(orpha_to_genes_reduced_path),
        orpha_inheritance_lines=get_file_handle(orpha_inheritance_reduced_path),
        clingen_disease_lines=get_file_handle(clingen_disease_reduced_path),
    )
    return adapter


#############################################################
################# disease terms fixtures #######################
#############################################################

TEST_OMIM_DISEASES = {
    "OMIM:614116": {
        "inheritance": {"AD"},
        "description": "Neuropathy hereditary sensory type IE",
        "hgnc_symbols": {"DNMT1"},
        "hpo_terms": {
            "HP:0000741",
            "HP:0000737",
            "HP:0000407",
            "HP:0001251",
            "HP:0100710",
            "HP:0011462",
            "HP:0000726",
            "HP:0003676",
            "HP:0001265",
            "HP:0001262",
            "HP:0002460",
            "HP:0002354",
            "HP:0000006",
            "HP:0000365",
            "HP:0002059",
        },
        "hgnc_ids": set(),
    },
    "OMIM:604121": {
        "inheritance": {"AD"},
        "description": "Cerebellar ataxia deafness and narcolepsy autosomal dominant",
        "hgnc_symbols": {"DNMT1"},
        "hpo_terms": set(),
        "hgnc_ids": set(),
    },
    "OMIM:260005": {
        "inheritance": {"AR", "AD"},
        "description": "5-oxoprolinase deficiency",
        "hpo_terms": {"HP:0002027", "HP:0008672", "HP:0003137"},
        "hgnc_ids": set(),
        "hgnc_symbols": {"OPLAH"},
    },
}

TEST_ORPHA_DISEASES = {
    "ORPHA:585": {
        "inheritance": {"AR"},
        "description": "Multiple sulfatase deficiency",
        "hgnc_ids": {20376},
        "hpo_terms": {"HP:0000238", "HP:0000252", "HP:0000256", "HP:0000280"},
    },
    "ORPHA:118": {
        "inheritance": {"AR"},
        "description": "Beta-mannosidosis",
        "hgnc_ids": {6831},
        "hpo_terms": {
            "HP:0000365",
            "HP:0001249",
        },
    },
}


@pytest.fixture(scope="function")
def test_parsed_hpo_annotations(request):
    """Returns information for a sub set of omim diseases found in the demo resource-files
    in the format expected after parsing of hpo information from omim-files"""
    test_parsed_hpo_annotations = {}
    for key, content in TEST_OMIM_DISEASES.items():
        test_parsed_hpo_annotations[key] = {
            "source": "OMIM",
            "description": content["description"],
            "hpo_terms": content["hpo_terms"],
        }
    test_parsed_hpo_annotations.update(
        {
            "OMIM:612201": {
                "source": "OMIM",
                "description": "Atrial fibrillation, familial, 6",
                "hpo_terms": {"HP:0001712", "HP:0012664", "HP:0000006", "HP:0005110", "HP:0011462"},
            },
        },
    )
    return test_parsed_hpo_annotations


@pytest.fixture(scope="function")
def test_genemap_diseases(request):
    """Returns information for a sub set of omim diseases found in the demo resource-files
    in the format expected after parsing of gene information from omim-files"""
    test_genemap_diseases = {}
    for key, content in TEST_OMIM_DISEASES.items():
        test_genemap_diseases[key] = {
            "inheritance": content["inheritance"],
            "description": content["description"],
            "hgnc_symbols": content["hgnc_symbols"],
        }

    return test_genemap_diseases


@pytest.fixture(scope="function")
def test_orpha_hpo_annotations(request):
    """Returns information for a sub set of orpha diseases found in the demo resource-files
    in the format expected after parsing of hpo information from orpha-files"""
    test_orpha_hpo_annotations = {}
    for key, content in TEST_ORPHA_DISEASES.items():
        test_orpha_hpo_annotations[key] = {
            "description": content["description"],
            "hgnc_ids": content["hgnc_ids"],
            "hpo_terms": content["hpo_terms"],
        }

    return test_orpha_hpo_annotations


@pytest.fixture(scope="function")
def test_orpha_gene_annotations(request):
    """Returns information for a sub set of orpha diseases found in the demo resource-files
    in the format expected after parsing of gene information from orpha-files"""
    test_orpha_gene_annotations = {}
    for key, content in TEST_ORPHA_DISEASES.items():
        test_orpha_gene_annotations[key] = {
            "description": content["description"],
            "hgnc_ids": content["hgnc_ids"],
        }

    return test_orpha_gene_annotations


@pytest.fixture(scope="function")
def test_orpha_disease_terms(request):
    """Returns a set of orpha diseases found in the demo resource-files"""
    orpha_disease_terms = TEST_ORPHA_DISEASES

    return orpha_disease_terms


@pytest.fixture(scope="function")
def test_omim_disease_terms(request):
    """Returns a sub set of omim diseases found in the demo resource-files"""
    test_omim_diseases = TEST_OMIM_DISEASES
    return test_omim_diseases


@pytest.fixture(scope="function")
def test_omim_database_term(request):
    """Return a test OMIM disease object formatted as expected in the scout-database"""
    omim_term = {}
    for key, content in TEST_OMIM_DISEASES.items():
        if key == "OMIM:260005":
            source, disease_nr = key.split(":")
            omim_term = {
                "_id": key,
                "disease_id": key,
                "disease_nr": int(disease_nr),
                "description": content["description"],
                "source": source,
                "genes": [8149],
                "hpo_terms": list(content["hpo_terms"]),
            }
    return omim_term


@pytest.fixture
def test_orpha_database_term(request):
    """Return a test ORPHA object formatted as expected in the scout-database"""
    orpha_term = {}
    for key, content in TEST_ORPHA_DISEASES.items():
        if key == "ORPHA:585":
            source, disease_nr = key.split(":")
            orpha_term = {
                "_id": key,
                "disease_id": key,
                "disease_nr": disease_nr,
                "description": content["description"],
                "source": source,
                "genes": [8149],
                "hpo_terms": list(content["hpo_terms"]),
            }

    return orpha_term


#############################################################
##################### Case fixtures #########################
#############################################################
@pytest.fixture(scope="function")
def ped_lines(request):
    """Get the lines for a case"""
    case_lines = [
        "#Family ID	Individual ID	Paternal ID	Maternal ID	Sex	Phenotype",
        "643594	ADM1059A1	0	0	1	1",
        "643594	ADM1059A2	ADM1059A1	ADM1059A3	1	2",
        "643594	ADM1059A3	0	0	2	1",
    ]
    return case_lines


@pytest.fixture(scope="function")
def parsed_case(request, scout_config) -> dict:
    """Get a WES parsed case."""
    case = parse_case_config(scout_config)
    return case


@pytest.fixture(scope="function")
def cancer_parsed_case(request, cancer_scout_config) -> dict:
    """Get a cancer panel parsed case."""
    case = parse_case_config(cancer_scout_config)
    return case


@pytest.fixture(scope="function")
def fusion_parsed_case(request, fusion_scout_config) -> dict:
    """Get a parsed RNA fusion case."""
    return parse_case_config(fusion_scout_config)


@pytest.fixture(scope="function")
def cancer_case_obj(request, cancer_parsed_case):
    """Return a cancer case object"""

    case = cancer_parsed_case
    case["_id"] = cancer_parsed_case["case_id"]
    case["owner"] = cancer_parsed_case["owner"]
    case["has_svvariants"] = True
    case["status"] = "inactive"

    case["individuals"][0]["sex"] = "1"
    case["individuals"][1]["sex"] = "1"

    case["phenotype_terms"] = []  # do not assign any phenotype

    return case


@pytest.fixture(scope="function")
def case_obj(request, parsed_case):
    case = parsed_case
    case["_id"] = parsed_case["case_id"]
    case["owner"] = parsed_case["owner"]
    case["collaborators"] = [parsed_case["owner"]]
    case["created_at"] = parsed_case["analysis_date"]
    case["dynamic_gene_list"] = []
    case["has_svvariants"] = True

    case["individuals"][0]["sex"] = "1"
    case["individuals"][1]["sex"] = "1"
    case["individuals"][2]["sex"] = "2"

    case["is_migrated"] = False
    case["is_research"] = False

    case["panels"] = [
        {
            "display_name": "Test panel",
            "is_default": True,
            "nr_genes": 263,
            "panel_id": "panel1",
            "panel_name": "panel1",
            "updated_at": datetime.datetime(2018, 4, 25, 15, 43, 44, 823465),
            "version": 1.0,
        }
    ]
    case["rerun_requested"] = False
    case["research_requested"] = False
    case["status"] = "inactive"
    case["synopsis"] = ""
    case["updated_at"] = parsed_case["analysis_date"]
    case["delivery_report"] = parsed_case["delivery_report"]
    case["custom_images"] = parsed_case["custom_images"]
    case["assignees"] = []
    case["phenotype_terms"] = []  # do not assign any phenotype
    case["phenotype_groups"] = []  # do not assign any phenotype groups
    case["cohorts"] = []  # do not assign any cohort

    return case


@pytest.fixture(scope="function")
def singleton_case(case_obj):
    """A fixture that returns a singleton case object."""

    case_obj["individuals"] = [case_obj["individuals"][0]]

    return case_obj


@pytest.fixture(scope="function")
def one_individual(case_obj):
    return case_obj["individuals"][0]


@pytest.fixture(scope="function")
def fusion_case_obj(request, fusion_parsed_case) -> dict:
    """Returns a DNA fusion case."""
    case: dict = fusion_parsed_case
    case["_id"] = fusion_parsed_case["case_id"]
    case["status"] = "inactive"
    case["phenotype_terms"] = []  # do not assign any phenotype
    case["cohorts"] = []  # do not assign any cohort
    return case


#############################################################
##################### Institute fixtures ####################
#############################################################
@pytest.fixture(scope="function")
def parsed_institute(request):
    institute = {
        "institute_id": "cust000",
        "display_name": "test_institute",
        "sanger_recipients": ["john@doe.com", "jane@doe.com"],
    }

    return institute


@pytest.fixture(scope="function")
def institute_obj(request, parsed_institute):
    LOG.info("Building a institute")
    institute = build_institute(
        internal_id=parsed_institute["institute_id"],
        display_name=parsed_institute["display_name"],
        sanger_recipients=parsed_institute["sanger_recipients"],
    )
    # move institute created time 1 day back in time
    institute["created_at"] = datetime.datetime.now() - datetime.timedelta(days=1)
    return institute


#############################################################
################# Managed variant fixtures ##################
#############################################################


@pytest.fixture(scope="function")
def managed_variants_lines(request):
    managed_variants_lines = [
        "##my_panel_file",
        "#chromosome;position;end;reference;alternative;category;sub_category;description\n",
        "14;76548781;76548781;CTGGACC;G;snv;indel;IFT43 indel test\n",
        "17;48696925;48696925;G;T;snv;snv;CACNA1G intronic test\n",
        "7;124491972;124491972;C;A;snv;snv;POT1 test snv\n",
    ]
    return managed_variants_lines


@pytest.fixture(scope="function")
def managed_variants_first_line_header(request):
    managed_variants_lines = [
        "chromosome;position;end;reference;alternative;category;sub_category;description\n",
        "14;76548781;76548781;CTGGACC;G;snv;indel;IFT43 indel test\n",
        "17;48696925;48696925;G;T;snv;snv;CACNA1G intronic test\n",
        ";;;;;;;\n",
        "7;124491972;124491972;C;A;snv;snv;POT1 test snv\n",
    ]
    return managed_variants_lines


#############################################################
##################### User fixtures #########################
#############################################################
@pytest.fixture(scope="function")
def parsed_user(request, institute_obj):
    """Return user info"""
    user_info = {
        "email": "john@doe.com",
        "name": "John Doe",
        "location": "here",
        "institutes": [institute_obj["internal_id"]],
        "roles": ["admin"],
    }
    return user_info


@pytest.fixture(scope="function")
def user_obj(request, parsed_user):
    """Return a User object"""
    _user_obj = build_user(parsed_user)
    return _user_obj


#############################################################
##################### Adapter fixtures #####################
#############################################################


@pytest.fixture(scope="function")
def database_name(request):
    """Get the name of the test database"""
    return DATABASE


@pytest.fixture(scope="function")
def real_database_name(request):
    """Get the name of the test database"""
    return REAL_DATABASE


@pytest.fixture(scope="function")
def pymongo_client(request):
    """Get a client to the mongo database"""

    LOG.info("Get a mongomock client")
    start_time = datetime.datetime.now()
    mock_client = MongoClient()

    def teardown():
        print("\n")
        LOG.info("Deleting database")
        mock_client.drop_database(DATABASE)
        LOG.info("Database deleted")
        LOG.info("Time to run test:{}".format(datetime.datetime.now() - start_time))

    request.addfinalizer(teardown)

    return mock_client


@pytest.fixture(scope="function")
def real_pymongo_client(request):
    """Get a client to the mongo database"""

    LOG.info("Get a real pymongo client")
    start_time = datetime.datetime.now()
    mongo_client = pymongo.MongoClient()

    def teardown():
        print("\n")
        LOG.info("Deleting database")
        mongo_client.drop_database(REAL_DATABASE)
        mongo_client.close()
        LOG.info("Database deleted")
        LOG.info("Time to run test:{}".format(datetime.datetime.now() - start_time))

    request.addfinalizer(teardown)

    return mongo_client


@pytest.fixture(scope="function")
def real_adapter(request, real_pymongo_client):
    """Get an adapter connected to mongo database"""
    mongo_client = real_pymongo_client

    LOG.info("Connecting to database %s", REAL_DATABASE)

    database = mongo_client[REAL_DATABASE]
    mongo_adapter = PymongoAdapter(database)

    mongo_adapter.load_indexes()

    LOG.info("Connected to database")

    return mongo_adapter


@pytest.fixture(scope="function")
def adapter(request, pymongo_client):
    """Get an adapter connected to mongo database"""
    LOG.info("Connecting to database...")
    mongo_client = pymongo_client

    database = mongo_client[DATABASE]
    mongo_adapter = PymongoAdapter(database)
    mongo_adapter.setup(database)

    LOG.info("Connected to database")

    return mongo_adapter


@pytest.fixture(scope="function")
def institute_database(request, adapter, institute_obj, user_obj):
    "Returns an adapter to a database populated with institute"
    adapter.add_institute(institute_obj)
    adapter.add_user(user_obj)

    return adapter


##################### Real database snapshots #####################
# The real test database is built in stages (institute, genes, panel, case, variants).
# Building it once per session and copying a stage into REAL_DATABASE for each test
# is much faster than rebuilding it from the source files for every test.

SNAPSHOT_STAGES = ["institute", "genes", "panel", "case", "variants"]


def _snapshot_name(stage: str) -> str:
    """Name of the database holding the snapshot for a stage"""
    return f"{REAL_DATABASE}_snapshot_{stage}"


def _copy_database(client: pymongo.MongoClient, source_name: str, target_name: str) -> None:
    """Replace the target database with a copy of the source, including indexes"""
    client.drop_database(target_name)
    source = client[source_name]
    target = client[target_name]
    for coll_name in source.list_collection_names():
        source_coll = source[coll_name]
        docs = list(source_coll.find({}))
        if docs:
            target[coll_name].insert_many(docs)
        else:
            target.create_collection(coll_name)
        for index in source_coll.list_indexes():
            if index["name"] == "_id_":
                continue
            options = {k: v for k, v in index.items() if k not in ("v", "key", "name", "ns")}
            target[coll_name].create_index(
                list(index["key"].items()), name=index["name"], **options
            )


@pytest.fixture(scope="session")
def real_snapshots(request):
    """Build the real test database once, saving a snapshot after each stage.
    The per-test fixtures below copy a snapshot into REAL_DATABASE.
    The inputs below must match the fixtures they replace (institute_obj, user_obj,
    parsed_panel, parsed_case and the gene file handles)."""
    client = pymongo.MongoClient()
    build_name = f"{REAL_DATABASE}_build"
    client.drop_database(build_name)
    adapter = PymongoAdapter(client[build_name])
    adapter.load_indexes()

    # Stage: institute and user
    institute_obj = build_institute(
        internal_id="cust000",
        display_name="test_institute",
        sanger_recipients=["john@doe.com", "jane@doe.com"],
    )
    institute_obj["created_at"] = datetime.datetime.now() - datetime.timedelta(days=1)
    user_obj = build_user(
        {
            "email": "john@doe.com",
            "name": "John Doe",
            "location": "here",
            "institutes": [institute_obj["internal_id"]],
            "roles": ["admin"],
        }
    )
    adapter.add_institute(institute_obj)
    adapter.add_user(user_obj)
    _copy_database(client, build_name, _snapshot_name("institute"))

    # Stage: genes
    load_hgnc_genes(
        adapter=adapter,
        ensembl_lines=get_file_handle(genes37_reduced_path),
        hgnc_lines=get_file_handle(hgnc_reduced_path),
        exac_lines=get_file_handle(constraint_reduced_path),
        mim2gene_lines=get_file_handle(mim2gene_reduced_path),
        genemap_lines=get_file_handle(genemap2_reduced_path),
        hpo_lines=get_file_handle(genes_to_phenotype_reduced_path),
        build="37",
    )
    _copy_database(client, build_name, _snapshot_name("genes"))

    # Stage: panel
    parsed_panel = parse_gene_panel(
        path=panel_path,
        institute="cust000",
        panel_id="panel1",
        panel_type="clinical",
        date=datetime.datetime.now(),
        version="1.0",
        display_name="Test panel",
    )
    adapter.load_panel(parsed_panel=parsed_panel)
    _copy_database(client, build_name, _snapshot_name("panel"))

    # Stage: case
    parsed_case = parse_case_config(yaml.safe_load(get_file_handle(load_path)))
    case_obj = build_case(parsed_case, adapter)
    add_paraphrase_info(case_obj)
    add_smn_info(case_obj)
    adapter.add_case(case_obj, institute_obj)
    _copy_database(client, build_name, _snapshot_name("case"))

    # Stage: variants
    _load_omics_variants(adapter)
    _load_variants(adapter)
    _copy_database(client, build_name, _snapshot_name("variants"))

    def teardown():
        for name in [build_name] + [_snapshot_name(stage) for stage in SNAPSHOT_STAGES]:
            client.drop_database(name)
        client.close()

    request.addfinalizer(teardown)


@pytest.fixture(scope="function")
def real_restored_stage(request):
    """Tracks which stage the real test database holds in this test.
    A test can request several stages (e.g. app and real_panel_database), and the
    database should keep the deepest one, as it did when the stages were built in sequence."""
    return {"stage": None}


def _restore_snapshot(client: pymongo.MongoClient, restored: dict, stage: str) -> PymongoAdapter:
    """Copy a stage snapshot into the real test database and return an adapter to it.
    Does nothing if the database already holds this stage or a later one."""
    current = restored["stage"]
    if current is None or SNAPSHOT_STAGES.index(stage) > SNAPSHOT_STAGES.index(current):
        _copy_database(client, _snapshot_name(stage), REAL_DATABASE)
        restored["stage"] = stage
    return PymongoAdapter(client[REAL_DATABASE])


@pytest.fixture(scope="function")
def real_institute_database(request, real_pymongo_client, real_snapshots, real_restored_stage):
    "Returns an adapter to a database populated with institute"
    return _restore_snapshot(real_pymongo_client, real_restored_stage, "institute")


@pytest.fixture(scope="function")
def gene_database(request, institute_database, genes):
    "Returns an adapter to a database populated with user, institute, case and genes"
    adapter = institute_database

    gene_objs = load_hgnc_genes(adapter=adapter, genes=genes, build="37")

    LOG.info("Creating index on hgnc collection")
    adapter.hgnc_collection.create_index(
        [("build", pymongo.ASCENDING), ("hgnc_symbol", pymongo.ASCENDING)]
    )

    transcripts_handle = get_file_handle(transcripts37_reduced_path)
    load_transcripts(adapter, transcripts_handle, build="37")

    adapter.transcript_collection.create_index(
        [("build", pymongo.ASCENDING), ("hgnc_id", pymongo.ASCENDING)]
    )

    LOG.info("Index done")

    return adapter


@pytest.fixture(scope="function")
def real_gene_database(request, real_pymongo_client, real_snapshots, real_restored_stage):
    "Returns an adapter to a database populated with user, institute, case and genes"
    return _restore_snapshot(real_pymongo_client, real_restored_stage, "genes")


@pytest.fixture(scope="function")
def panel_database(request, gene_database, parsed_panel):
    "Returns an adapter to a database populated with user, institute and case"
    adapter = gene_database
    LOG.info("Adding panel to adapter")

    adapter.load_panel(parsed_panel=parsed_panel)

    return adapter


@pytest.fixture(scope="function")
def real_panel_database(request, real_pymongo_client, real_snapshots, real_restored_stage):
    "Returns an adapter to a database populated with user, institute and case"
    return _restore_snapshot(real_pymongo_client, real_restored_stage, "panel")


@pytest.fixture(scope="function")
def populated_database(request, panel_database, parsed_case, institute_obj):
    "Returns an adapter to a database populated with user, institute case, genes, panels"
    adapter = panel_database

    case_obj = build_case(parsed_case, adapter)

    add_paraphrase_info(case_obj)
    add_smn_info(case_obj)

    adapter.add_case(case_obj, institute_obj)
    return adapter


@pytest.fixture(scope="function")
def real_populated_database(request, real_pymongo_client, real_snapshots, real_restored_stage):
    "Returns an adapter to a database populated with user, institute case, genes, panels"
    return _restore_snapshot(real_pymongo_client, real_restored_stage, "case")


def _load_variants(database):
    """Returns an adapter to a database populated with user, institute, case
    and variants"""
    adapter = database
    # Load variants
    case_obj = adapter.case_collection.find_one()

    adapter.load_variants(
        case_obj,
        variant_type="clinical",
        category="snv",
        rank_threshold=-10,
        build="37",
    )
    return adapter


def _load_omics_variants(adapter):
    """Returns an adapter populated with OMICS variants."""
    # GIVEN an adapter with at least one populated case
    case_obj = adapter.case_collection.find_one()
    # THEN load OMICS variants
    for file_type in ["fraser", "outrider"]:
        adapter.load_omics_variants(case_obj, file_type, "37")
    return adapter


@pytest.fixture(scope="function")
def variant_database(populated_database):
    """Returns an adapter to a database populated with user, institute, case
    and variants"""

    _load_omics_variants(populated_database)
    return _load_variants(populated_database)


@pytest.fixture(scope="function")
def real_variant_database(request, real_pymongo_client, real_snapshots, real_restored_stage):
    """Returns an adapter to a real database populated with user, institute, case
    and variants"""
    return _restore_snapshot(real_pymongo_client, real_restored_stage, "variants")


@pytest.fixture(scope="function")
def sv_database(request, populated_database):
    """Returns an adapter to a database populated with user, institute, case
    and variants"""
    adapter = populated_database

    case_obj = adapter.case_collection.find_one()
    # Load sv variants
    adapter.load_variants(
        case_obj, variant_type="clinical", category="sv", rank_threshold=-10, build="37"
    )

    return adapter


####################################
########## Filter fixtures ##########
####################################


@pytest.fixture
def filter_obj():
    filter_obj_md = MultiDict(
        {
            "variant_type": "clinical",
            "region_annotations": ["exonic", "splicing"],
            "filter_display_name": "clinical-exonic-splicing",
            "empty_value": "",
            "save_filter": True,
        }
    )
    return filter_obj_md


#############################################################
##################### Panel fixtures #####################
#############################################################
@pytest.fixture(scope="function")
def panel_info(request):
    "Return one panel info as specified in tests/fixtures/config1.ini"
    panel = {
        "date": datetime.datetime.now(),
        "file": panel_path,
        "type": "clinical",
        "institute": "cust000",
        "version": "1.0",
        "panel_name": "panel1",
        "full_name": "Test panel",
    }
    return panel


@pytest.fixture(scope="function")
def parsed_panel(request, panel_info):
    """docstring for parsed_panels"""
    panel = parse_gene_panel(
        path=panel_info["file"],
        institute=panel_info["institute"],
        panel_id=panel_info["panel_name"],
        panel_type=panel_info["type"],
        date=panel_info["date"],
        version=panel_info["version"],
        display_name=panel_info["full_name"],
    )

    return panel


@pytest.fixture(scope="function")
def testpanel_geneobj():
    """A panel gene object"""
    gene_obj = {}

    gene_obj["symbol"] = "AAA"
    gene_obj["hgnc_id"] = 100

    return gene_obj


@pytest.fixture(scope="function")
def testpanel_obj(parsed_panel):
    """Return a test panel object"""
    testpanel = {}

    testpanel["panel_name"] = parsed_panel["panel_id"]
    testpanel["institute"] = parsed_panel["institute"]
    testpanel["version"] = float(parsed_panel["version"])
    testpanel["date"] = parsed_panel["date"]
    testpanel["display_name"] = parsed_panel["display_name"]
    testpanel["description"] = "A panel description"
    testpanel["genes"] = [
        {"symbol": "AAA", "hgnc_id": 100},
        {"symbol": "BBB", "hgnc_id": 222},
    ]

    return testpanel


@pytest.fixture(scope="function")
def panel_obj(request, parsed_panel, gene_database):
    """Return a panel object"""
    panel = build_panel(parsed_panel, gene_database)

    return panel


@pytest.fixture(scope="function")
def gene_panels(request, parsed_case):
    """Return a list with the gene panels of parsed case"""
    panels = parsed_case["gene_panels"]

    return panels


@pytest.fixture(scope="function")
def default_panels(request, parsed_case):
    """Return a list with the gene panels of parsed case"""
    panels = parsed_case["default_panels"]

    return panels


#############################################################
##################### Variant fixtures #####################
#############################################################
@pytest.fixture(scope="function")
def basic_variant_dict(request):
    """Return a variant dict with the required information"""
    variant = {
        "CHROM": "1",
        "ID": ".",
        "POS": "10",
        "REF": "A",
        "ALT": "C",
        "QUAL": "100",
        "FILTER": "PASS",
        "FORMAT": "GT",
        "INFO": ".",
        "info_dict": {},
    }
    return variant


@pytest.fixture(scope="function")
def one_variant(request, variant_clinical_file):
    LOG.info("Return one parsed variant")
    variant_parser = VCF(variant_clinical_file)

    variant = next(variant_parser)
    return variant


@pytest.fixture(scope="function")
def one_vep97_annotated_variant(request, vep_97_annotated_variant_clinical_file):
    LOG.info("Return one parsed variant")
    variant_parser = VCF(vep_97_annotated_variant_clinical_file)

    variant = next(variant_parser)
    return variant


@pytest.fixture(scope="function")
def one_vep104_annotated_variant(request, vep_104_annotated_variant_clinical_file):
    LOG.info("Return one parsed variant")
    variant_parser = VCF(vep_104_annotated_variant_clinical_file)

    variant = next(variant_parser)
    return variant


@pytest.fixture(scope="function")
def one_vep113_existing_variation_variant(request, vep_113_existing_variation_file):
    variant_parser = VCF(vep_113_existing_variation_file)

    variant = next(variant_parser)
    return variant


@pytest.fixture(scope="function")
def one_vep116_existing_variation_variant(request, vep_116_existing_variation_file):
    variant_parser = VCF(vep_116_existing_variation_file)

    variant = next(variant_parser)
    return variant


@pytest.fixture(scope="function")
def one_cancer_manta_SV_variant(request, vep_94_manta_annotated_SV_variants_file):
    LOG.info("Return one parsed cancer SV variant")
    variant_parser = VCF(vep_94_manta_annotated_SV_variants_file)

    variant = next(variant_parser)
    return variant


@pytest.fixture(scope="function")
def one_cancer_variant(request, cancer_snv_file):
    LOG.info("Return one parsed cancer variant")
    variant_parser = VCF(cancer_snv_file)

    variant = next(variant_parser)
    return variant


@pytest.fixture(scope="function")
def parsed_cancer_variant(request, cancer_variants, one_cancer_variant, cancer_case_obj):
    """Return a parsed variant"""

    individual_positions = {}
    for i, ind in enumerate(cancer_variants.samples):
        individual_positions[ind] = i

    variant_dict = parse_variant(
        one_cancer_variant, cancer_case_obj, individual_positions=individual_positions
    )

    return variant_dict


@pytest.fixture(scope="function")
def cancer_variant_obj(request, parsed_cancer_variant):
    LOG.info("Return one cancer variant obj")
    institute_id = "cust000"

    variant = build_variant(parsed_cancer_variant, institute_id=institute_id)
    return variant


@pytest.fixture(scope="function")
def one_variant_customannotation(request, customannotation_snv_file):
    """Return one parsed variant with custom annotations"""
    variant_parser = VCF(customannotation_snv_file)

    variant = next(variant_parser)
    return variant


@pytest.fixture(scope="function")
def one_sv_variant(request, sv_clinical_file):
    """Return one parsed SV variant"""
    variant_parser = VCF(sv_clinical_file)

    variant = next(variant_parser)

    return variant


@pytest.fixture(scope="function")
def sv_variant_obj(request, parsed_sv_variant):
    """Return one built SV variant object"""
    institute_id = "cust000"
    variant = build_variant(parsed_sv_variant, institute_id=institute_id)
    return variant


@pytest.fixture(scope="function")
def one_str_variant(request, str_clinical_file):
    """Return one parsed STR variant"""
    variant_parser = VCF(str_clinical_file)

    variant = next(variant_parser)
    return variant


@pytest.fixture(scope="function")
def one_trgt_variant(str_trgt_file):
    variant_parser = VCF(str_trgt_file)

    variant = next(variant_parser)
    return variant


@pytest.fixture(scope="function")
def rank_results_header(request, variant_clinical_file):
    LOG.info("Return a VCF parser with one variant")
    variants = VCF(variant_clinical_file)
    rank_results = parse_rank_results_header(variants)

    return rank_results


@pytest.fixture(scope="function")
def sv_variants(request, sv_clinical_file):
    LOG.info("Return a VCF parser many svs")
    variants = VCF(sv_clinical_file)
    return variants


@pytest.fixture(scope="function")
def str_variants(request, str_clinical_file):
    LOG.info("Return a VCF parser many STRs")
    variants = VCF(str_clinical_file)
    return variants


@pytest.fixture(scope="function")
def variants(request, variant_clinical_file):
    LOG.info("Return a VCF parser many svs")
    variants = VCF(variant_clinical_file)
    return variants


@pytest.fixture(scope="function")
def cancer_variants(cancer_snv_file):
    LOG.info("Return VCF-parsed cancer SNVs")
    cancer_variants = VCF(cancer_snv_file)
    return cancer_variants


@pytest.fixture(scope="function")
def parsed_variant(request, one_variant, case_obj):
    """Return a parsed variant"""

    variant_dict = parse_variant(one_variant, case_obj)
    return variant_dict


@pytest.fixture(scope="function")
def parsed_str_variant(request, one_str_variant, case_obj):
    """Return a parsed variant"""

    variant_dict = parse_variant(one_str_variant, case_obj, category="str")
    return variant_dict


@pytest.fixture(scope="function")
def variant_obj(request, parsed_variant):
    """Return a variant object"""

    institute_id = "cust000"
    variant = build_variant(parsed_variant, institute_id=institute_id)
    return variant


@pytest.fixture(scope="function")
def str_variant_obj(request, parsed_str_variant):
    """Return a variant object"""

    institute_id = "cust000"
    variant = build_variant(parsed_str_variant, institute_id=institute_id)
    return variant


@pytest.fixture(scope="function")
def cyvcf2_variant():
    """Return a variant object"""

    class Cyvcf2Variant(object):
        def __init__(self):
            self.CHROM = "1"
            self.REF = "A"
            self.ALT = ["C"]
            self.POS = 10
            self.end = 11
            self.FILTER = None
            self.ID = "."
            self.QUAL = None
            self.var_type = "snp"
            self.INFO = {"RankScore": "internal_id:10"}

    variant = Cyvcf2Variant()
    return variant


@pytest.fixture(scope="function")
def parsed_sv_variant(request, one_sv_variant, sv_variants, case_obj):
    """Return a parsed variant"""

    individual_positions = {}
    for i, ind in enumerate(sv_variants.samples):
        individual_positions[ind] = i

    variant_dict = parse_variant(
        one_sv_variant, case_obj, category="sv", individual_positions=individual_positions
    )
    return variant_dict


@pytest.fixture(scope="function")
def parsed_variants(request, variants, case_obj):
    """Get a generator with parsed variants"""

    individual_positions = {}
    for i, ind in enumerate(variants.samples):
        individual_positions[ind] = i

    return (
        parse_variant(variant, case_obj, individual_positions=individual_positions)
        for variant in variants
    )


@pytest.fixture(scope="function")
def parsed_sv_variants(request, sv_variants, case_obj):
    """Get a generator with parsed variants"""
    individual_positions = {}
    for i, ind in enumerate(sv_variants.samples):
        individual_positions[ind] = i

    return (
        parse_variant(variant, case_obj, individual_positions=individual_positions)
        for variant in sv_variants
    )


@pytest.fixture(scope="function")
def variant_objs(request, parsed_variants, institute_obj):
    """Get a generator with parsed variants"""

    return (build_variant(variant, institute_obj) for variant in parsed_variants)


@pytest.fixture(scope="function")
def sv_variant_objs(request, parsed_sv_variants, institute_obj):
    """Get a generator with parsed variants"""

    return (build_variant(variant, institute_obj) for variant in parsed_sv_variants)


@pytest.fixture(scope="function")
def fusion_variants(request) -> VCF:
    """Return a VCF object containing RNA fusion variants."""
    return VCF(clinical_fusion_path)


@pytest.fixture(scope="function")
def one_cyvcf2_fusion_variant(request, fusion_variants) -> "Cyvcf2Variant":
    "Return one fusion variant."
    return next(fusion_variants)


@pytest.fixture(scope="function")
def parsed_fusion_variants(request, fusion_variants, fusion_case_obj) -> Iterable:
    """Get a generator with parsed fusion variants"""
    individual_positions = {}
    for i, ind in enumerate(fusion_variants.samples):
        individual_positions[ind] = i

    return (
        parse_variant(variant, fusion_case_obj, individual_positions=individual_positions)
        for variant in fusion_variants
    )


@pytest.fixture(scope="function")
def fusion_variant_objs(request, parsed_fusion_variants, institute_obj) -> Iterable:
    """Get an iterator containing fusion variants as they would be loaded in the database."""
    return (build_variant(variant, institute_obj) for variant in parsed_fusion_variants)


@pytest.fixture(scope="function")
def one_fusion_variant(institute_obj, parsed_fusion_variants) -> dict:
    """Return one fusion variant as it would be loaded in the database."""
    return build_variant(next(parsed_fusion_variants), institute_id=institute_obj["_id"])


#############################################################
##################### File fixtures #########################
#############################################################


@pytest.fixture
def config_file(request):
    """Get the path to a config file"""
    return load_path


@pytest.fixture
def panel_1_file(request):
    """Get the path to a config file"""
    return panel_path


@pytest.fixture
def hgnc_file(request):
    """Get the path to a hgnc file"""
    return hgnc_reduced_path


@pytest.fixture
def transcripts_file(request):
    """Get the path to a ensembl transcripts file"""
    return transcripts37_reduced_path


@pytest.fixture
def exons_file(request):
    """Get the path to an ensembl exons file"""
    return exons37_reduced_path


@pytest.fixture
def exons_38_file(request):
    """Get the path to an ensembl exons file build 38"""
    return exons38_reduced_path


@pytest.fixture
def genes37_file(request):
    """Get the path to an ensembl genes file"""
    return genes37_reduced_path


@pytest.fixture
def exac_file(request):
    """Get the path to an GnomAD/ExAC genes file"""
    return constraint_reduced_path


@pytest.fixture
def mim2gene_file(request):
    """Get the path to the mim2genes file"""
    return mim2gene_reduced_path


@pytest.fixture
def genemap_file(request):
    """Get the path to the mim2genes file"""
    return genemap2_reduced_path


@pytest.fixture(scope="function")
def variant_clinical_file(request):
    """Get the path to a variant file"""
    return clinical_snv_path


@pytest.fixture(scope="function")
def vep_104_annotated_variant_clinical_file(request):
    """Get a path to a VCF file annotated with VEP 104 MIP11, with CSQ.rs_dbSNP150 dbsnp_id."""
    return vep_104_annotated_path


@pytest.fixture(scope="function")
def vep_97_annotated_variant_clinical_file(request):
    """Get a path to a VCF file annotated with VEP and containing conservation
    and REVEL score in the CSQ field
    """
    return vep_97_annotated_path


@pytest.fixture(scope="function")
def vep_113_existing_variation_file(request):
    """Get a path to a VCF file annotated with VEP 113 using `--check-existing`
    and a custom annotation with an unmodified ClinVar VCF file.
    """
    return vep_113_existing_variation_path


@pytest.fixture(scope="function")
def vep_116_existing_variation_file(request):
    """Get a path to a VCF file annotated with VEP 116, including AVI score and AlphaMissense."""
    return vep_116_existing_variation_path


@pytest.fixture(scope="function")
def vep_94_manta_annotated_SV_variants_file(request):
    """Get a path to a Manta VCF outfile annotated containg SVs
    annotated with VEP
    """
    return cancer_sv_path


@pytest.fixture(scope="function")
def cancer_snv_file(request):
    """Get the path to a variant file"""
    return cancer_snv_path


@pytest.fixture(scope="function")
def sv_clinical_file(request):
    """Get the path to a variant file"""
    return clinical_sv_path


@pytest.fixture(scope="function")
def str_clinical_file(request):
    """Get the path to a variant file"""
    return clinical_str_path


@pytest.fixture(scope="function")
def str_trgt_file(request):
    """Get a path to a TRGT variant file"""
    return str_trgt_path


@pytest.fixture(scope="function")
def empty_sv_clinical_file(request):
    """Get the path to a variant file without variants"""
    return empty_sv_clinical_path


@pytest.fixture(scope="function")
def customannotation_snv_file(request):
    """Get the path to a variant file with custom annotations"""
    return customannotation_snv_path


@pytest.fixture(scope="function")
def ped_file(request):
    """Get the path to a ped file"""
    return ped_path


@pytest.fixture(scope="function")
def scout_config(request, config_file) -> dict:
    """Return a dictionary with scout configs"""
    in_handle = get_file_handle(config_file)
    data = yaml.safe_load(in_handle)
    return data


@pytest.fixture(scope="function")
def cancer_scout_config(request) -> dict:
    """Return a dictionary with cancer case scout configs"""
    in_handle = get_file_handle(cancer_load_path)
    data = yaml.safe_load(in_handle)
    return data


@pytest.fixture(scope="function")
def fusion_scout_config(request) -> dict:
    """Return a dictionary with fusion case scout configs"""
    in_handle = get_file_handle(rnafusion_load_path)
    data = yaml.safe_load(in_handle)
    return data


@pytest.fixture(scope="function")
def minimal_config(request, scout_config):
    """Return a minimal config"""
    config = scout_config
    config.pop("madeline")
    config.pop("vcf_sv")
    config.pop("vcf_snv_research")
    config.pop("vcf_sv_research")
    config.pop("gene_panels")
    config.pop("default_gene_panels")
    config.pop("rank_model_version")
    config.pop("rank_score_threshold")
    config.pop("sv_rank_model_version")

    return config


@pytest.fixture
def panel_handle(request, panel_1_file):
    """Get a file handle to a gene panel file"""
    return get_file_handle(panel_1_file)


@pytest.fixture
def hgnc_handle(request, hgnc_file):
    """Get a file handle to an hgnc file"""
    return get_file_handle(hgnc_file)


@pytest.fixture
def hgnc_genes(request, hgnc_handle):
    """Get a dictionary with hgnc genes"""
    return parse_hgnc_genes(hgnc_handle)


@pytest.fixture
def genes37_handle(request, genes37_file):
    """Get a file handle to an ensembl gene file"""
    return get_file_handle(genes37_file)


@pytest.fixture
def transcripts_handle(request, transcripts_file):
    """Get a file handle to an ensembl transcripts file"""
    return get_file_handle(transcripts_file)


@pytest.fixture
def transcripts(request, transcripts_handle):
    """Get the parsed ensembl transcripts"""
    return parse_ensembl_transcripts(transcripts_handle)


@pytest.fixture
def exons_handle(request, exons_file):
    """Get a file handle to an ensembl exons file"""
    return get_file_handle(exons_file)


@pytest.fixture
def exons_38_handle(request, exons_38_file):
    """Get a file handle to an ensembl exons file"""
    return get_file_handle(exons_38_file)


@pytest.fixture
def exons(request, exons_handle):
    """Get the parsed ensembl transcripts"""
    return parse_ensembl_exons(exons_handle)


@pytest.fixture
def exons_38(request, exons_38_handle):
    """Get the parsed ensembl transcripts"""
    return parse_ensembl_exons(exons_38_handle)


@pytest.fixture
def parsed_transcripts(request, transcripts_handle, ensembl_genes):
    """Get the parsed ensembl transcripts"""
    transcripts = parse_transcripts(transcripts_handle)
    for tx_id in transcripts:
        tx_info = transcripts[tx_id]
        ens_gene_id = tx_info["ensembl_gene_id"]
        gene_obj = ensembl_genes.get(ens_gene_id)
        if not gene_obj:
            continue
        tx_info["hgnc_id"] = gene_obj["hgnc_id"]
        tx_info["primary_transcripts"] = set(gene_obj.get("primary_transcripts", []))

    return transcripts


@pytest.fixture
def exac_handle(request, exac_file):
    """Get a file handle to a ensembl gene file"""

    return get_file_handle(exac_file)


@pytest.fixture
def exac_genes(request, exac_handle):
    """Get the parsed exac genes"""

    return parse_constraint_genes(exac_handle)


@pytest.fixture
def mim2gene_handle(request, mim2gene_file):
    """Get a file handle to a mim2genes file"""

    return get_file_handle(mim2gene_file)


@pytest.fixture
def genemap_handle(request, genemap_file):
    """Get a file handle to a mim2genes file"""

    return get_file_handle(genemap_file)


"""Fixtures supplying paths to demo-files from orphadata"""


@pytest.fixture
def orphadata_en_product4_file(request) -> str:
    """Get the path to the orphadata_en_product4 file, which contains orpha_to_hpo_lines."""
    return orpha_to_hpo_reduced_path


@pytest.fixture
def orphadata_en_product6_file(request) -> str:
    """Get the path to the orphadata_en_product6 file, which contains orpha_to_genes_lines."""
    return orpha_to_genes_reduced_path


@pytest.fixture
def en_product9_ages_file(request) -> str:
    """Get the path to the en_product9_ages file, which contains orpha_inheritance_lines."""
    return orpha_inheritance_reduced_path


"""Fixtures supplying read lines from orphadata files"""


@pytest.fixture
def orpha_to_genes_lines(request, orphadata_en_product6_file: str) -> list:
    """Get the lines of the orphadata_en_product6_file, which contain orpha_to_genes info."""
    orpha_to_genes_lines = get_file_handle(orphadata_en_product6_file)
    return orpha_to_genes_lines


@pytest.fixture
def orpha_to_hpo_lines(request, orphadata_en_product4_file: str) -> list[str]:
    """Get the lines of the orphadata_en_product4_file, which contain orpha_to_hpo info."""
    orpha_to_hpo_lines = get_file_handle(orphadata_en_product4_file)
    return orpha_to_hpo_lines


@pytest.fixture
def orpha_inheritance_lines(request, en_product9_ages_file: str) -> list[str]:
    """Get the lines of the en_product9_ages_file, which contain orpha_inheritance."""
    orpha_inheritance_lines = get_file_handle(en_product9_ages_file)
    return orpha_inheritance_lines


@pytest.fixture
def clingen_disease_lines(request) -> list[str]:
    """Get the lines of the reduced ClinGen gene-disease validity file."""
    return get_file_handle(clingen_disease_reduced_path)


#############################################################
#################### MatchMaker Fixtures ####################
#############################################################


@pytest.fixture(scope="function")
def mme_submission():
    mme_subm_obj = {
        "patients": [{"id": "internal_id.ADM1059A2"}],
        "created_at": datetime.datetime(2018, 4, 25, 15, 43, 44, 823465),
        "updated_at": datetime.datetime(2018, 4, 25, 15, 43, 44, 823465),
        "sex": True,
        "features": [],
        "disorders": [],
        "genes_only": False,
    }
    return mme_subm_obj


@pytest.fixture(scope="function")
def mme_patient():
    json_patient = {
        "contact": {
            "href": "mailto:contact_email@email.com",
            "name": "A contact at an institute",
        },
        "features": [{"id": "HP:0001644", "label": "Dilated cardiomyopathy", "observed": "yes"}],
        "genomicFeatures": [
            {
                "gene": {"id": "LIMS2"},
                "type": {"id": "SO:0001583", "label": "MISSENSE"},
                "variant": {
                    "alternateBases": "C",
                    "assembly": "GRCh37",
                    "end": 128412081,
                    "referenceBases": "G",
                    "referenceName": "2",
                    "start": 128412080,
                },
                "zygosity": 1,
            }
        ],
        "id": "internal_id.ADM1059A2",
        "label": "A patient for testing",
    }
    return json_patient


@pytest.fixture(scope="function")
def match_objs():
    """Mock the results of an internal and an external match"""
    matches = [
        {  # External match where test_patient is the query and with results
            "_id": {"$oid": "match_1"},
            "created": {"$date": 1549964103911},
            "has_matches": True,
            "data": {
                "patient": {
                    "id": "internal_id.ADM1059A2",
                    "contact": {"href": "mailto:test_contact@email.com"},
                }
            },
            "results": [
                {
                    "node": "external_test_node",
                    "patients": [
                        {
                            "patient": {"id": "match_1_id"},
                            "contact": {
                                "href": "mailto:match_user@mail.com",
                                "name": "Test External User",
                            },
                            "score": {"patient": 0.425},
                        },
                        {
                            "patient": {"id": "match_2_id"},
                            "contact": {
                                "href": "mailto:match_user@mail.com",
                                "name": "Test External User",
                            },
                            "score": {"patient": 0.333},
                        },
                    ],
                }
            ],
            "match_type": "external",
        },
        {  #  Internal match where test_patient is among results
            "_id": {"$oid": "match_2"},
            "created": {"$date": 1549964103911},
            "has_matches": True,
            "data": {
                "patient": {
                    "id": "external_patient_x",
                    "contact": {"href": "mailto:test_contact@email.com"},
                }
            },
            "results": [
                {
                    "node": "internal_node",
                    "patients": [
                        {
                            "patient": {"id": "internal_id.ADM1059A2"},
                            "contact": {
                                "href": "mailto:match_user@mail.com",
                                "name": "Test Internal User",
                            },
                            "score": {"patient": 0.87},
                        },
                        {
                            "patient": {"id": "external_patient_y"},
                            "contact": {
                                "href": "mailto:match_user@mail.com",
                                "name": "Test Internal User",
                            },
                            "score": {"patient": 0.76},
                        },
                    ],
                }
            ],
            "match_type": "internal",
        },
    ]
    return matches


@pytest.fixture(name="custom_temp_file")
def custom_temp_file(tmp_path) -> PosixPath:
    """Returns a temp file with the provided extension."""

    def _get_file_with_extension(extension):  # extension example -> '.bam'
        tmp_file = tmp_path / extension
        tmp_file.touch()
        tmp_file.write_text("some_content")
        return tmp_file

    return _get_file_with_extension
