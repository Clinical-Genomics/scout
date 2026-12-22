# -*- coding: utf-8 -*-
import logging
import os.path

from flask import flash
from flask_login import current_user

from scout.constants import (
    CASE_INDIVIDUAL_DISPLAY_OBJECT_MAP,
    CASE_SPECIFIC_TRACKS,
    DEFAULT_TRACK_NAMES,
    HUMAN_REFERENCE,
    IGV_TRACKS,
)
from scout.server.extensions import config_igv_tracks, store
from scout.server.utils import (
    case_append_alignments,
    find_index,
    get_case_genome_build,
)
from scout.utils.broad_liftover_client import BroadLiftoverApiClient

LOG = logging.getLogger(__name__)


def authorize_common_tracks(resource: str) -> bool:
    """Check if requested resource is in static common annotation tracks."""
    for igv_tracks in IGV_TRACKS.values():
        if resource in [
            url
            for track in igv_tracks
            for url in (track.get("url"), track.get("indexURL"))
            if url is not None
        ]:
            return True

    for reference_tracks in HUMAN_REFERENCE.values():
        if resource in [
            url
            for url in [
                reference_tracks.get("fastaURL"),
                reference_tracks.get("indexURL"),
                reference_tracks.get("cytobandURL"),
                reference_tracks.get("aliasURL"),
            ]
            if url is not None
        ]:
            return True

    return False


def authorize_config_custom_reference(resource: str) -> bool:
    """Check if requested resource is in custom human reference tracks."""
    if hasattr(config_igv_tracks, "custom_reference"):
        for build in config_igv_tracks.custom_reference.keys():
            build_tracks = config_igv_tracks.custom_reference.get(build, {})

            if resource in [
                url
                for url in (
                    build_tracks.get("fastaURL"),
                    build_tracks.get("indexURL"),
                    build_tracks.get("cytobandURL"),
                    build_tracks.get("aliasURL"),
                )
                if url is not None
            ]:
                return True
    return False


def authorize_config_custom_tracks(resource: str) -> bool:
    """Check if requested resource is in IGV config session custom tracks.
    These are available from the config IGV track extension, and
    can be both local or cloud tracks."""
    if hasattr(config_igv_tracks, "tracks"):
        for build in config_igv_tracks.tracks.keys():
            build_tracks = config_igv_tracks.tracks.get(build, [])

            if resource in [
                url
                for track in build_tracks
                for url in (track.get("url"), track.get("indexURL"))
                if url is not None
            ]:
                return True
    return False


def authorize_individual_file_path(resource: str, case: dict) -> bool:
    """Accept file requests for the requested case files, or their indexes.
    All such file paths can be found in the CASE_INDIVIDUAL_DISPLAY_OBJECT_MAP,
    which is also used to populate the display object with these paths.
    The indexes for some larger tracks are not always available on the case individual,
    but found by default extension from the track file name.
    """

    accepted_file_paths = [
        individual.get(case_display_map["path"])
        for case_display_map in CASE_INDIVIDUAL_DISPLAY_OBJECT_MAP
        for individual in case["individuals"]
    ]
    if resource in accepted_file_paths:
        return True

    accepted_index_paths = [
        find_index(file_path)
        for file_path in accepted_file_paths
        if file_path and os.path.exists(file_path)
    ]
    if resource in accepted_index_paths:
        return True

    return False


def authorize_group_alignment_file_path(resource: str, case: dict) -> bool:
    """Accept file requests for the alignment paths from cases in the same case group."""

    return any(
        authorize_individual_file_path(resource, group_case)
        for group_case in store.get_case_group(case)
    )


def authorize_case_rna_tracks(resource: str, case: dict) -> bool:
    """Accept file requests for RNA alignment and junction tracks that are added
    outside the common group and case track construction mechanism."""

    accepted_coverage_files = [
        individual.get("rna_coverage_bigwig") for individual in case["individuals"]
    ]
    if resource in accepted_coverage_files:
        return True

    accepted_junction_paths = [
        individual.get("splice_junctions_bed") for individual in case["individuals"]
    ]
    if resource in accepted_junction_paths:
        return True

    accepted_junction_index_paths = [
        f"{splicej_bed}.tbi"
        for splicej_bed in accepted_junction_paths
        if os.path.isfile(f"{splicej_bed}.tbi")
    ]
    if resource in accepted_junction_index_paths:
        return True

    accepted_rna_aln_paths = [
        individual.get("rna_alignment_path") for individual in case["individuals"]
    ]
    if resource in accepted_rna_aln_paths:
        return True

    accepted_rna_aln_index_paths = [
        find_index(rna_aln) for rna_aln in accepted_rna_aln_paths if rna_aln
    ]
    if resource in accepted_rna_aln_index_paths:
        return True

    return False


def authorize_case_tracks(resource: str, case: dict):
    """Make sure that a user requesting a resource is authenticated and
    the resource requested is among the tracks that a user
    authorized to view the case is allowed to view.

    Args:
        resource(str): a resource on the server or on a remote URL

    Returns
        True if user has access to resource else False
    """

    if authorize_common_tracks(resource):
        return True

    if authorize_config_custom_reference(resource):
        return True

    if authorize_config_custom_tracks(resource):
        return True

    if authorize_case_rna_tracks(resource, case):
        return True

    if authorize_group_alignment_file_path(resource, case):
        return True

    LOG.warning(
        f"Requested resource to be displayed in IGV not in cases list of IGV tracks: {resource}"
    )
    return False


def get_display_chromosome(chrom: str | None, variant_obj: dict | None = None) -> str:
    """Return display chromosome. If chrom is givin in locus input, use it,
    otherwise use the variant chrmosome. Always fix any MT in chromosome to M."""

    display_chrom = "All"
    if chrom:
        display_chrom = chrom
    elif variant_obj:
        display_chrom = variant_obj.get("chromosome")
    if display_chrom:
        display_chrom = display_chrom.replace("MT", "M")
    return display_chrom


def get_loci_from_coords(
    chromosome: str | None, start: int | None, stop: int | None, end_chrom: str | None
) -> list[str]:
    """Return list of loci strings for DNA variants. If end_chrom is set, return two loci
    for a split view."""
    loci = ["All"]
    if all([start, stop, chromosome]):
        if end_chrom:
            end_chromosome = end_chrom.replace("MT", "M")
            loci = [
                f"chr{chromosome}:{start}",
                f"chr{end_chromosome}:{stop}",
            ]
        else:
            loci = [f"chr{chromosome}:{start}-{stop}"]

    return loci


def make_igv_tracks(
    case_obj: dict,
    variant_id: str | None = None,
    chrom: str | None = None,
    start: int | None = None,
    stop: int | None = None,
    end_chrom: str | None = None,
    omics_variant_id: str | None = None,
) -> dict:
    """Create a dictionary containing the required tracks for displaying IGV tracks for case or a group of cases

    If an omics_variant_id is given, produce a DNA track view with display in the case build coordinates.
    An omics variant can be either DNA (e.g. lrs methylation) or RNA (e.g. Tomte DROP expression outliers, and has
    its own build given on the variant, which we can compare to the display build and liftover if necessary.

    Requested chromosome can be 1-22, X, Y, M or MT. The latter two are mapped back to M for igv loci by subsequent call
    to get_display_chromosome.

    Given chrom, start, stop coords are used for locus construction, rather than the variant coords.
    This is used from the SV variant page, where you have to pass breakpoints coordinates for single breakpoint zoom in

    end_chrom: chromosome of end coordinate if different from start chromosome - generate locus list for such loci
    This is used for split view of different breakpoints for translocations/fusions.
    """

    display_obj = {"case_display_name": case_obj["display_name"], "institute_id": case_obj["owner"]}

    if variant_id:
        if variant_obj := store.variant(document_id=variant_id):
            start = start or variant_obj["position"]
            stop = stop or variant_obj["end"]

        chromosome = get_display_chromosome(chrom, variant_obj)
        display_build = get_display_build(case_obj, chromosome)
        loci = get_loci_from_coords(chromosome, start, stop, end_chrom)
    elif omics_variant_id:
        variant_obj = store.omics_variant(variant_id=omics_variant_id)
        chromosome = get_display_chromosome(chrom, variant_obj)
        display_build = get_display_build(case_obj, chromosome)
        loci = [make_locus_from_variant(variant_obj, case_obj, display_build)]
    else:
        chromosome = get_display_chromosome(chrom)
        display_build = get_display_build(case_obj, chromosome)
        loci = get_loci_from_coords(chromosome, start, stop, end_chrom)

    display_obj["loci"] = loci

    if not display_build:
        display_build = case_obj.get("build")

    set_common_tracks(display_obj, display_build)

    # Add track data to connected case dictionary
    grouped_cases = store.get_case_group(case_obj)
    for case in grouped_cases:
        case_append_alignments(case)

    # Set up bam/cram alignments for case group samples:
    set_sample_tracks(display_obj, grouped_cases, chromosome)

    # When chrom != MT, set up case-specific tracks (might be present according to the pipeline)
    if chromosome != "M":
        set_case_specific_tracks(display_obj, case_obj)

    # Set up custom cloud public tracks, if available
    set_config_custom_tracks(display_obj, display_build)

    # A config track with the name of a built-in track replaces it, e.g. a local copy of its file.
    # The template keeps the replacing tracks among the built-in tracks, at the top of the track list
    config_track_names = {track["name"] for track in display_obj.get("config_custom_tracks", [])}
    display_obj["replaced_track_names"] = config_track_names & {
        track["name"] for track in display_obj["custom_tracks"]
    }
    display_obj["custom_tracks"] = [
        track for track in display_obj["custom_tracks"] if track["name"] not in config_track_names
    ]

    display_obj["display_center_guide"] = True

    return display_obj


PREVIEW_FLANK = 20  # bases shown on each side of a small variant: wide enough to read the bases
PREVIEW_BREAKPOINT_FLANK = 150  # bases shown on each side of each SV breakpoint
PREVIEW_MAX_SPAN = 1000  # longer SVs are shown as one view per breakpoint
PREVIEW_TRACK_NAMES = ["Genes"]
PREVIEW_ALIGNMENT_HEIGHT = 250


def get_preview_loci(variant_obj: dict, chromosome: str) -> list[str]:
    """Return the loci for a variant-centric preview: the variant with a few bases on each side,
    or one locus per breakpoint for SVs that span more than PREVIEW_MAX_SPAN or two chromosomes."""
    start = variant_obj["position"]
    end = variant_obj.get("end") or start
    end_chromosome = get_display_chromosome(variant_obj.get("end_chrom") or chromosome)

    if end_chromosome != chromosome or end - start > PREVIEW_MAX_SPAN:
        return [
            f"chr{chromosome}:{max(1, start - PREVIEW_BREAKPOINT_FLANK)}-{start + PREVIEW_BREAKPOINT_FLANK}",
            f"chr{end_chromosome}:{max(1, end - PREVIEW_BREAKPOINT_FLANK)}-{end + PREVIEW_BREAKPOINT_FLANK}",
        ]
    return [f"chr{chromosome}:{max(1, start - PREVIEW_FLANK)}-{end + PREVIEW_FLANK}"]


def make_igv_preview_tracks(case_obj: dict, variant_obj: dict) -> dict:
    """Create the tracks for a variant-centric IGV preview, for a quick look at read support.

    Compared to make_igv_tracks, the preview is centered tightly on the variant, has shorter
    alignment tracks, shows only the samples of this case (not its case group), and only the
    reference and gene tracks, so that it loads fast in a small window.
    """
    chromosome = get_display_chromosome(None, variant_obj)
    display_build = get_display_build(case_obj, chromosome)

    display_obj = {
        "case_display_name": case_obj["display_name"],
        "institute_id": case_obj["owner"],
        "loci": get_preview_loci(variant_obj, chromosome),
        "display_center_guide": True,
    }

    set_common_tracks(display_obj, display_build)
    display_obj["custom_tracks"] = [
        track for track in display_obj["custom_tracks"] if track["name"] in PREVIEW_TRACK_NAMES
    ]

    # A fresh case dict: the variant page controller has already set bam_files to a bool on case_obj
    alignment_case = {
        "display_name": case_obj["display_name"],
        "individuals": case_obj.get("individuals", []),
    }
    case_append_alignments(alignment_case)
    set_sample_tracks(display_obj, [alignment_case], chromosome)
    for track in display_obj.get("sample_tracks", []):
        track["height"] = PREVIEW_ALIGNMENT_HEIGHT

    return display_obj


def get_display_build(case_obj: dict, chromosome: str) -> str:
    """Set build for displaying alignments according to case genome build. Set to 38 if chromosome is M. Default to 37."""

    if get_case_genome_build(case_obj) == "38" or chromosome in ["M", "MT"]:
        build = "38"
    else:
        build = "37"

    return build


def make_sashimi_tracks(
    case_obj: dict, variant_id: str | None = None, omics_variant_id: str | None = None
):
    """Create a dictionary containing the required tracks for a splice junction plot
    If a regular variant_id is passed, set display to a particular gene locus.
    If an omics_variant_id is passed, set display to a window surrounding the variant, which can be a
    gene or an affected region.
    Otherwise defaults to whole genome "All" view.

    Returns:
        display_obj(dict): A display object containing case name, list of genes, locus and tracks
    """

    def get_variant_build(variant_obj):
        if variant_obj.get("chromosome") in ("M", "MT"):
            return "38"
        return "37" if "37" in str(case_obj.get("rna_genome_build", "38")) else "38"

    locus = "All"
    build = "37" if "37" in str(case_obj.get("rna_genome_build", "38")) else "38"

    if variant_id:
        variant_obj = store.variant(document_id=variant_id)
        build = get_variant_build(variant_obj)
        locus = make_locus_from_gene(variant_obj, case_obj, build)
    if omics_variant_id:
        variant_obj = store.omics_variant(variant_id=omics_variant_id)
        build = get_variant_build(variant_obj)
        locus = make_locus_from_variant(variant_obj, case_obj, build)

    display_obj = {
        "locus": locus,
        "tracks": [],
        "case_display_name": case_obj["display_name"],
        "institute_id": case_obj["owner"],
    }

    set_common_tracks(display_obj, build)

    # Populate tracks for each individual with splice junction track data
    for ind in case_obj.get("individuals", []):
        if all([ind.get("splice_junctions_bed"), ind.get("rna_coverage_bigwig")]):
            track = make_merged_splice_track(ind)
            display_obj["tracks"].append(track)
        if ind.get("rna_alignment_path"):
            rna_aln = ind["rna_alignment_path"]
            aln_track = {
                "name": ind["display_name"],
                "url": rna_aln,
                "indexURL": find_index(rna_aln),
                "format": rna_aln.split(".")[-1],  # "bam" or "cram"
                "aln_height": 400,
            }
            display_obj["tracks"].append(aln_track)
    display_obj["case"] = case_obj["display_name"]

    return display_obj


def make_merged_splice_track(ind: dict) -> dict:
    """
    Retrieve individual splice track component and store in a dict for use when generating an IGV.js config.

    Args:
        ind: dict individual (sample)

    Returns:
        track: dict with merged track data for igv configuration
    """
    coverage_wig = ind["rna_coverage_bigwig"]
    splicej_bed = ind["splice_junctions_bed"]
    splicej_bed_index = f"{splicej_bed}.tbi" if os.path.isfile(f"{splicej_bed}.tbi") else None
    if splicej_bed_index is None:
        flash(f"Missing bed file index for individual {ind['display_name']}")
    track = {
        "name": ind["display_name"],
        "coverage_wig": coverage_wig,
        "splicej_bed": splicej_bed,
        "splicej_bed_index": splicej_bed_index,
    }
    return track


def get_locus_from_variant(
    variant_obj: dict, case_obj: dict, display_build: str | None = None
) -> tuple:
    """
    Check if variant coordinates are in display genome build (typically 38), otherwise do variant coords liftover.
    Use original coordinates only if genome build was already 38, or if it'a MT variant or liftover didn't work. If no display build is given,
    assume it is the same as the case genome build.
    Omics variants have build set on them, but for ordinary DNA variants we need to fetch case build.
    Collect locus coordinates.
    """
    MIN_LOCUS_SIZE_OFFSET = 100

    locus_start_coord = variant_obj.get("position")
    locus_end_coord = variant_obj.get("end")

    case_build = get_case_genome_build(case_obj)

    if variant_obj.get("chromosome") in ("MT", "M"):
        variant_build = display_build = "38"
    else:
        display_build = display_build or case_build
        variant_build = variant_obj.get("build", case_build)

    if variant_build != display_build:
        client = BroadLiftoverApiClient()
        if mapped_coords := client.liftover(
            build_from=variant_build,
            chrom=variant_obj.get("chromosome"),
            start=variant_obj.get("position"),
            end=variant_obj.get("end"),
        ):
            mapped_start = mapped_coords["output_start"]
            mapped_end = mapped_coords.get("output_end") or mapped_start
            locus_start_coord = mapped_start
            locus_end_coord = mapped_end

    variant_size_offset = (variant_obj.get("end") - variant_obj.get("position")) / 10
    if variant_size_offset < (MIN_LOCUS_SIZE_OFFSET * 2):
        variant_size_offset = MIN_LOCUS_SIZE_OFFSET
    locus_start_coord -= variant_size_offset
    locus_end_coord += variant_size_offset

    return (variant_obj["chromosome"], locus_start_coord, locus_end_coord)


def make_locus_from_variant(variant_obj: dict, case_obj: dict, display_build: str) -> str:
    """Given a variant obj, construct a locus string across variant plus a percent size offset around the variant."""

    chrom, locus_start, locus_end = get_locus_from_variant(variant_obj, case_obj, display_build)
    return f"{chrom}:{locus_start}-{locus_end}"


def make_locus_from_gene(variant_obj: dict, case_obj: dict, build: str) -> str:
    """Given a variant obj, construct a locus string across any gene touched for IGV to display.
    Initialize locus coordinates with variant coordinates so it won't crash if variant gene(s) no longer exist in database.
    Check if variant coordinates are in genome build 38, otherwise do variant coords liftover.
    Use original coordinates only if genome build was already 38 or liftover didn't work.
    Collect locus coordinates. Take into account that variant can hit multiple genes.
    The returned locus will so span all genes the variant falls into.
    """

    chrom, locus_start, locus_end = get_locus_from_variant(variant_obj, case_obj, build)
    locus_start_coords = [locus_start]
    locus_end_coords = [locus_end]

    variant_genes_ids = [gene["hgnc_id"] for gene in variant_obj.get("genes", [])]
    for gene_id in variant_genes_ids:
        gene_caption = store.hgnc_gene_caption(hgnc_identifier=gene_id, build=build)
        if gene_caption is None:
            continue
        locus_start_coords.append(gene_caption["start"])
        locus_end_coords.append(gene_caption["end"])

    locus_start = min(locus_start_coords)
    locus_end = max(locus_end_coords)

    return f"{chrom}:{locus_start}-{locus_end}"


def get_tracks(name_list: list, file_list: list) -> list[dict]:
    """Return a list of dict according to IGV track format.

    If an index can be found (e.g. for bam, cram files), use it explicitly.
    If the format is one of those two alignment types, set it explicitly: it will need to be dynamically
    filled into the igv_viewer html template script for igv.js.
    """
    track_list = []
    for name, track in zip(name_list, file_list):
        if track == "missing":
            continue
        track_config = {"name": name, "url": track, "min": 0.0}
        if index := find_index(track):
            track_config["indexURL"] = index
        file_format_ending: str = track.split(".")[-1]
        if file_format_ending in {"bam", "cram"}:
            track_config["format"] = file_format_ending
            track_config["autoscaleGroup"] = "alignments"
        track_list.append(track_config)
    return track_list


def set_common_tracks(display_obj, build):
    """Set up general tracks common to all cases (Genes, ClinVar ClinVar CNVs) according to user preferences

    Add Genes and reference tracks to display object

    Args:
        display_obj(dict) dictionary containing all tracks info
        build(string) "37" or "38"
    """
    user_obj = store.user(email=current_user.email)

    # Set up IGV tracks that are common for all cases:
    # The config reference, when given, holds the defaults for any keys it doesn't set
    references = getattr(config_igv_tracks, "custom_reference", HUMAN_REFERENCE)
    display_obj["reference_track"] = references[build]

    # if user settings for igv tracks exist -> use these settings, otherwise display default tracks ---> Genes, ClinVar and ClinVar CNVs
    custom_tracks_names = (
        user_obj.get("igv_tracks") if "igv_tracks" in user_obj else DEFAULT_TRACK_NAMES
    )

    display_obj["custom_tracks"] = []
    for track in IGV_TRACKS[build]:
        # if track is selected, add it to track display object
        if track["name"] in custom_tracks_names:
            display_obj["custom_tracks"].append(track)


def set_sample_tracks(display_obj: dict, case_groups: list, chromosome: str):
    """Set up individual-specific alignment tracks (bam/cram files)

    Given a dictionary containing all tracks info (display_obj), a list of case group dictionaries
    A chromosome string argument is used to check if we should look at mt alignment files for MT.

    A missing file is indicated with the string "missing", and no track is made for such entries.
    """

    sample_tracks = []

    track_items = "mt_bams" if chromosome == "M" else "bam_files"
    track_index_items = "mt_bais" if track_items == "mt_bams" else "bai_files"

    # Loop over a group of cases and add tracks for every individual of every case
    for case in case_groups:
        if None in [
            case.get("sample_names"),
            case.get(track_items),
            case.get(track_index_items),
        ]:
            case["sample_tracks"] = []
            return

        for count, sample in enumerate(case.get("sample_names")):
            if case[track_items][count] == "missing" or case[track_index_items][count] == "missing":
                continue
            sample_tracks.append(
                {
                    "name": sample,
                    "url": case[track_items][count],
                    "indexURL": case[track_index_items][count],
                    "format": case[track_items][count].split(".")[-1],  # "bam" or "cram"
                    "height": 700,
                    "show_soft_clips": case["track_items_soft_clips_settings"][count],
                }
            )
        display_obj["sample_tracks"] = sample_tracks


def set_case_specific_tracks(display_obj: dict, case_obj: dict):
    """Set up tracks from files that might be present for the focus case samples,
        not fetched for all samples in the case group.
        (rhocall files, tiddit coverage files, upd regions and sites files)
    Args:
        display_obj(dict) dictionary containing all tracks info
        form(dict) flask request form dictionary
    """
    for track, label in CASE_SPECIFIC_TRACKS.items():
        if None in [case_obj.get(track), case_obj.get("sample_names")]:
            continue

        display_obj[track] = get_tracks(
            [f"{label} - {sample}" for sample in case_obj.get("sample_names")], case_obj.get(track)
        )


def set_config_custom_tracks(display_obj: dict, build: str):
    """Set up custom public or private tracks stored in a cloud bucket or locally. These tracks were those specified in the Scout config file.
    Respect user's preferences."""
    user_obj = store.user(email=current_user.email)

    config_custom_tracks = []

    if hasattr(config_igv_tracks, "tracks"):
        build_tracks = config_igv_tracks.tracks.get(build, [])
        for track in build_tracks:
            # Do not display track if user doesn't want to see it
            if "igv_tracks" not in user_obj or track["name"] in user_obj.get("igv_tracks"):
                config_custom_tracks.append(track)
    if config_custom_tracks:
        display_obj["config_custom_tracks"] = config_custom_tracks
