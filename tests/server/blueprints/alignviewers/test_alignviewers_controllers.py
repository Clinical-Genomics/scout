# -*- coding: utf-8 -*-
import responses
from flask import url_for
from flask_login import current_user

from scout.constants import HUMAN_REFERENCE
from scout.constants.igv_tracks import (
    HG19MISSENSE_CONSTRAINT_URL,
    HG19PEXT_MEAN_URL,
    HG19UNIPROT_DOMAINS_URL,
    HG38MISSENSE_CONSTRAINT_URL,
    HG38PEXT_MEAN_URL,
    HG38UNIPROT_DOMAINS_URL,
    MISSENSE_CONSTRAINT_TRACK_NAME,
    PEXT_MEAN_TRACK_NAME,
    UNIPROT_DOMAINS_TRACK_NAME,
)
from scout.server.blueprints.alignviewers import controllers
from scout.server.extensions import config_igv_tracks, store
from scout.utils.broad_liftover_client import LIFTOVER_URL


@responses.activate
def test_make_sashimi_tracks_variant_38(app, case_obj, broad_ucsc_liftover_response):
    """Test function that creates splice junction tracks for a variant with genome build 38"""

    # WHEN the gene splice junction track is created for any variant in a gene
    test_variant = store.variant_collection.find_one({"hgnc_symbols": ["POT1"]})

    # GIVEN a patched response from the liftover tool
    url = f"{LIFTOVER_URL}/?hg=hg19-to-hg38&format=interval&chrom={test_variant['chromosome']}&start={test_variant['position']}&end={test_variant['end']}"
    responses.add(
        responses.GET,
        url,
        json=broad_ucsc_liftover_response,
        status=200,
    )

    # GIVEN a case with genome build 38
    store.case_collection.find_one_and_update(
        {"_id": case_obj["_id"]}, {"$set": {"genome_build": "38"}}
    )

    # WHEN the gene splice junction track is created for any variant in a gene
    test_variant = store.variant_collection.find_one({"hgnc_symbols": ["POT1"]})

    with app.test_client() as client:
        # GIVEN that the user could be logged in
        resp = client.get(url_for("auto_login"))
        assert resp.status_code == 200

        # THEN it should return the expected data
        display_obj = controllers.make_sashimi_tracks(case_obj, test_variant["_id"])
        assert display_obj["case"] == case_obj["display_name"]
        assert display_obj["locus"]
        assert display_obj["tracks"][0]["name"]
        assert display_obj["tracks"][0]["coverage_wig"]
        assert display_obj["tracks"][0]["splicej_bed"]
        assert display_obj["tracks"][0]["splicej_bed_index"]
        assert display_obj["reference_track"]  # Reference genome track
        assert display_obj["custom_tracks"]  # Custom tracks include gene track in the right build


@responses.activate
def test_make_sashimi_tracks_variant_37(app, case_obj, broad_ucsc_liftover_response):
    """Test function that creates splice junction tracks for a variant with genome build 37"""

    # WHEN the gene splice junction track is created for any variant in a gene
    test_variant = store.variant_collection.find_one({"hgnc_symbols": ["POT1"]})

    # GIVEN a patched response from the liftover tool
    url = f"{LIFTOVER_URL}/?hg=hg19-to-hg38&format=interval&chrom={test_variant['chromosome']}&start={test_variant['position']}&end={test_variant['end']}"
    responses.add(
        responses.GET,
        url,
        json=broad_ucsc_liftover_response,
        status=200,
    )

    with app.test_client() as client:
        # GIVEN that the user could be logged in
        resp = client.get(url_for("auto_login"))
        assert resp.status_code == 200

        # THEN it should return the expected data
        display_obj = controllers.make_sashimi_tracks(case_obj, test_variant["_id"])
        assert display_obj["case"] == case_obj["display_name"]
        assert display_obj["locus"]
        assert display_obj["tracks"][0]["name"]
        assert display_obj["tracks"][0]["coverage_wig"]
        assert display_obj["tracks"][0]["splicej_bed"]
        assert display_obj["tracks"][0]["splicej_bed_index"]
        assert display_obj["reference_track"]  # Reference genome track
        assert display_obj["custom_tracks"]  # Custom tracks include gene track in the right build


def test_custom_references(app, monkeypatch):
    """Test function that creates custom reference tracks"""

    # GIVEN an app configured with custom reference tracks
    test_url = "test/url"
    reference_tracks = {
        build: dict(reference, fastaURL=test_url) for build, reference in HUMAN_REFERENCE.items()
    }
    monkeypatch.setattr(config_igv_tracks, "custom_reference", reference_tracks, raising=False)

    display_obj = {}
    build = "37"

    with app.test_client() as client:
        # GIVEN a logged in user
        client.get(url_for("auto_login"))

        # WHEN adding common tracks
        controllers.set_common_tracks(display_obj, build)
        # THEN the display object should contain the custom reference track
        assert display_obj["reference_track"]["fastaURL"] == test_url


def test_set_config_custom_tracks(app):
    """Test function that adds custom tracks taken from the scout config file to the IGV display object."""

    # GIVEN an app with public cloud tracks initialized
    patched_track = {"37": [{"name": "test track"}]}
    config_igv_tracks.tracks = patched_track

    display_obj = {}
    build = "37"

    with app.test_client() as client:
        # GIVEN that the user could be logged in
        client.get(url_for("auto_login"))

        # And the user has the test track preselected:
        store.user_collection.find_one_and_update(
            {"email": current_user.email}, {"$set": {"igv_tracks": ["test track"]}}
        )

        # Then the set_cloud_public_tracks controller should add the test track to the display object
        controllers.set_config_custom_tracks(display_obj, build)
        assert display_obj["config_custom_tracks"] == patched_track["37"]


def test_make_igv_tracks(app, case_obj, variant_obj):
    """Test function that creates igv track dictionaries"""

    # GIVEN a user that is logged in the app
    with app.test_client() as client:
        client.get(url_for("auto_login"))

        ## MT but case build is 37

        # GIVEN that the case build is 37
        case_build = "37"
        case_obj["genome_build"] = case_build

        # WHEN making igv tracks
        display_obj = controllers.make_igv_tracks(
            case_obj=case_obj, variant_id=variant_obj["_id"], chrom="MT", start=100, stop=101
        )

        # The function should return a track list with the expected tracks
        assert display_obj["loci"] == ["chrM:100-101"]
        assert display_obj["display_center_guide"] == True
        assert display_obj["reference_track"] == HUMAN_REFERENCE["38"]  # MT variant
        assert display_obj["custom_tracks"]
        assert len(display_obj["sample_tracks"]) == 3  # 3 individuals in demo case

        ## hg19 nuclear

        # GIVEN that the case build is 37
        case_build = "37"
        case_obj["genome_build"] = case_build

        # WHEN making igv tracks
        display_obj = controllers.make_igv_tracks(
            case_obj=case_obj, variant_id=variant_obj["_id"], chrom="1", start=100, stop=101
        )

        # THEN the function should return a track list with the expected tracks
        assert display_obj["reference_track"] == HUMAN_REFERENCE[case_build]
        assert display_obj["loci"] == ["chr1:100-101"]

        ## 38 nuclear

        # GIVEN that the case build is 38
        case_build = "38"
        case_obj["genome_build"] = case_build

        # WHEN making igv tracks
        display_obj = controllers.make_igv_tracks(
            case_obj=case_obj, variant_id=variant_obj["_id"], chrom="1", start=100, stop=101
        )

        # The function should return a track list with the expected tracks
        assert display_obj["reference_track"] == HUMAN_REFERENCE[case_build]
        assert display_obj["loci"] == ["chr1:100-101"]


def test_make_igv_tracks_config_track_replaces_built_in(app, case_obj, variant_obj, monkeypatch):
    """Test that a config custom track with the name of a built-in track replaces the built-in one."""

    # GIVEN a config custom track named like the built-in pext mean track, with a local file
    local_pext = {
        "name": PEXT_MEAN_TRACK_NAME,
        "type": "wig",
        "format": "bigwig",
        "url": "/local/path/hg19_mean_proportion.bw",
    }
    monkeypatch.setattr(config_igv_tracks, "tracks", {"37": [local_pext], "38": []}, raising=False)
    case_obj["genome_build"] = "37"

    with app.test_client() as client:
        # GIVEN a logged in user who shows the pext mean track
        client.get(url_for("auto_login"))
        store.user_collection.find_one_and_update(
            {"email": current_user.email}, {"$set": {"igv_tracks": [PEXT_MEAN_TRACK_NAME]}}
        )

        # WHEN making igv tracks
        display_obj = controllers.make_igv_tracks(
            case_obj=case_obj, variant_id=variant_obj["_id"], chrom="1", start=100, stop=101
        )

    # THEN the track is shown once, from the config
    assert PEXT_MEAN_TRACK_NAME not in [track["name"] for track in display_obj["custom_tracks"]]
    assert display_obj["config_custom_tracks"] == [local_pext]
    # THEN it is marked as replacing a built-in track, to keep its place among them
    assert display_obj["replaced_track_names"] == {PEXT_MEAN_TRACK_NAME}


def test_get_locus_from_omics_variant(app, case_obj):
    """Test getting locus string components for an omics variant zoom in given a case"""

    # GIVEN a case and variant with build 38
    case_obj["genome_build"] = "38"

    # GIVEN an omics variant
    omics_variant = store.omics_variant_collection.find_one({"hgnc_symbols": ["POT1"]})

    # GIVEN that the variant build is the same as the case (38)
    omics_variant["build"] = "38"

    display_chr, locus_start_coord, locus_end_coord = controllers.get_locus_from_variant(
        omics_variant, case_obj
    )

    assert display_chr == omics_variant["chromosome"]
    assert locus_end_coord
    assert locus_start_coord


@responses.activate
def test_get_locus_from_omics_variant_liftover(app, case_obj, broad_ucsc_liftover_response):
    """Test getting locus string components for an omics variant zoom in given a case,
    with liftover"""

    # GIVEN an omics variant
    omics_variant = store.omics_variant_collection.find_one({"hgnc_symbols": ["POT1"]})

    # GIVEN a case and variant with build 37
    assert case_obj["genome_build"] == "37"
    # GIVEN an omics variant with build 38
    omics_variant["build"] = "38"

    # GIVEN a patched response from the liftover tool, lifting the build 38 variant to the build 37 case
    url = f"{LIFTOVER_URL}/?hg=hg38-to-hg19&format=interval&chrom={omics_variant['chromosome']}&start={omics_variant['position']}&end={omics_variant['end']}"
    responses.add(
        responses.GET,
        url,
        json=broad_ucsc_liftover_response,
        status=200,
    )

    display_chr, locus_start_coord, locus_end_coord = controllers.get_locus_from_variant(
        omics_variant, case_obj
    )

    assert display_chr == omics_variant["chromosome"]
    assert locus_end_coord
    assert locus_start_coord


def test_set_case_specific_tracks(case_obj):
    """Test function that creates tracks based on case-specific files:
    (rhocall files, tiddit coverage files, upd regions and sites files)
    """

    # GIVEN a case with a rhocall bed file and a TIDDIT wig file

    case_data = {
        "rhocall_beds": "rhocall.bed",
        "tiddit_coverage_wigs": "tiddit_coverage.wig",
        "minor_allele_frequency_wigs": "minor_allele_frequency.wig",
    }

    for individual in case_obj["individuals"]:
        # Add sample name - display name tuple
        sample_name = f"{case_obj.get('display_name', '')} - {individual.get('display_name', '')}"
        case_obj.setdefault("sample_names", []).append(sample_name)

    print(f"Sample names: {case_obj.get('sample_names')}")

    for track, content in case_data.items():
        case_obj.setdefault(track, []).append(content)

    # THEN case_specific_tracks function should return the expected tracks
    display_obj = {}
    controllers.set_case_specific_tracks(display_obj, case_obj)
    print(display_obj)
    assert display_obj["rhocall_beds"][0]["url"] == case_data["rhocall_beds"]
    assert display_obj["tiddit_coverage_wigs"][0]["url"] == case_data["tiddit_coverage_wigs"]
    assert (
        display_obj["minor_allele_frequency_wigs"][0]["url"]
        == case_data["minor_allele_frequency_wigs"]
    )


def test_make_omics_locus(app, case_obj):
    """Test making loci for IGV viewing for OMICS variants."""

    # GIVEN an OMICS variants
    omics_variant = store.omics_variant_collection.find_one({"hgnc_symbols": ["POT1"]})

    # GIVEN that the OMICS variant is the same build as the case (liftover not triggered)
    build = case_obj["genome_build"]
    omics_variant["build"] = build

    # WHEN asking for a locus for the OMICS variant
    locus_str = controllers.make_locus_from_variant(omics_variant, case_obj, build)
    # THEN a locus is returned on the right chromosome
    assert omics_variant["chromosome"] in locus_str


def test_set_common_tracks_pext_mean_default(app):
    """Test that the gnomAD pext mean track is shown by default, in both genome builds"""

    with app.test_client() as client:
        # GIVEN a logged in user without saved IGV track settings
        client.get(url_for("auto_login"))
        store.user_collection.update_one(
            {"email": current_user.email}, {"$unset": {"igv_tracks": ""}}
        )

        for build, url in [("37", HG19PEXT_MEAN_URL), ("38", HG38PEXT_MEAN_URL)]:
            # WHEN adding common tracks
            display_obj = {}
            controllers.set_common_tracks(display_obj, build)

            # THEN the pext mean track of the build is shown, on a fixed 0-1 scale
            pext_tracks = [
                track
                for track in display_obj["custom_tracks"]
                if track["name"] == PEXT_MEAN_TRACK_NAME
            ]
            assert len(pext_tracks) == 1
            assert pext_tracks[0]["url"] == url
            assert (pext_tracks[0]["min"], pext_tracks[0]["max"]) == (0, 1)
            assert pext_tracks[0]["autoscale"] is False

            # AND its file can be fetched by the IGV browser
            assert controllers.authorize_common_tracks(url)


def test_set_common_tracks_missense_constraint_and_domains(app):
    """Test that users can select the gnomAD missense constraint and UniProt domain tracks"""

    track_urls = {
        "37": {
            MISSENSE_CONSTRAINT_TRACK_NAME: HG19MISSENSE_CONSTRAINT_URL,
            UNIPROT_DOMAINS_TRACK_NAME: HG19UNIPROT_DOMAINS_URL,
        },
        "38": {
            MISSENSE_CONSTRAINT_TRACK_NAME: HG38MISSENSE_CONSTRAINT_URL,
            UNIPROT_DOMAINS_TRACK_NAME: HG38UNIPROT_DOMAINS_URL,
        },
    }

    with app.test_client() as client:
        # GIVEN a logged in user who has selected the two tracks
        client.get(url_for("auto_login"))
        store.user_collection.update_one(
            {"email": current_user.email},
            {"$set": {"igv_tracks": [MISSENSE_CONSTRAINT_TRACK_NAME, UNIPROT_DOMAINS_TRACK_NAME]}},
        )

        for build, urls in track_urls.items():
            # WHEN adding common tracks
            display_obj = {}
            controllers.set_common_tracks(display_obj, build)

            # THEN both tracks of the build are shown, as bigBed annotation tracks
            shown = {track["name"]: track for track in display_obj["custom_tracks"]}
            assert set(shown) == set(urls)
            for name, url in urls.items():
                assert shown[name]["url"] == url
                assert shown[name]["format"] == "bigbed"

                # AND their files can be fetched by the IGV browser
                assert controllers.authorize_common_tracks(url)


def test_get_preview_loci():
    """Test the loci of the variant-centric IGV preview"""

    # GIVEN a SNV
    snv = {"position": 1000, "end": 1000, "category": "snv"}
    # THEN the preview should show it with a few bases on each side
    flank = controllers.PREVIEW_FLANK
    assert controllers.get_preview_loci(snv, "1") == [f"chr1:{1000 - flank}-{1000 + flank}"]

    # GIVEN a short deletion
    short_sv = {"position": 1000, "end": 1500, "category": "sv"}
    # THEN the preview should show the whole deletion
    assert controllers.get_preview_loci(short_sv, "1") == [f"chr1:{1000 - flank}-{1500 + flank}"]

    # GIVEN a long deletion
    long_sv = {"position": 1000, "end": 100000, "category": "sv"}
    # THEN the preview should show each breakpoint
    bp_flank = controllers.PREVIEW_BREAKPOINT_FLANK
    assert controllers.get_preview_loci(long_sv, "1") == [
        f"chr1:{1000 - bp_flank}-{1000 + bp_flank}",
        f"chr1:{100000 - bp_flank}-{100000 + bp_flank}",
    ]

    # GIVEN a translocation close to the chromosome start
    bnd = {"position": 100, "end": 5000, "end_chrom": "MT", "category": "sv"}
    # THEN the preview should show each breakpoint, on each chromosome, without negative coordinates
    assert controllers.get_preview_loci(bnd, "2") == [
        f"chr2:1-{100 + bp_flank}",
        f"chrM:{5000 - bp_flank}-{5000 + bp_flank}",
    ]


def test_make_igv_preview_tracks(app, case_obj, variant_obj):
    """Test the tracks of the variant-centric IGV preview"""

    # GIVEN a user that is logged in the app
    with app.test_client() as client:
        client.get(url_for("auto_login"))

        # GIVEN a mitochondrial variant, and the case's alignment availability flag as set by the
        # variant page controller
        variant_obj["chromosome"] = "MT"
        case_obj["bam_files"] = True

        # WHEN making the preview tracks
        display_obj = controllers.make_igv_preview_tracks(case_obj, variant_obj)

        # THEN the locus should be centered on the variant
        assert display_obj["loci"] == controllers.get_preview_loci(variant_obj, "M")
        # THEN only the reference and gene tracks are shown besides the alignments
        assert display_obj["reference_track"] == HUMAN_REFERENCE["38"]
        assert [track["name"] for track in display_obj["custom_tracks"]] == ["Genes"]
        # THEN every individual of the case should have a short alignment track
        assert len(display_obj["sample_tracks"]) == 3
        assert {track["height"] for track in display_obj["sample_tracks"]} == {
            controllers.PREVIEW_ALIGNMENT_HEIGHT
        }
        # THEN the case object should be left as it was
        assert case_obj["bam_files"] is True
