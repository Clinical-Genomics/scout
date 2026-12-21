# coding=UTF-8
import logging

import pytest

from scout.constants import HUMAN_REFERENCE, IGV_TRACKS
from scout.constants.igv_tracks import HG19PEXT_MEAN_URL, PEXT_MEAN_TRACK_NAME
from scout.resources import cytobands_38_path, mane_igv_track_path
from scout.server.app import create_app
from scout.server.extensions import config_igv_tracks


def test_align_handler_custom_remote_tracks():
    """Test The class creating custom tracks from the app config settings. Remote IGV track"""

    # GIVEN app config settings with a custom remote track
    TRACK_NAME = "A custom remote track"
    TRACK_URL = "https://track.bb"
    TRACK_BUILD = "37"
    track = {
        "name": TRACK_NAME,
        "type": "annotation",
        "format": "bigbed",
        "build": TRACK_BUILD,
        "url": TRACK_URL,
    }

    config = dict(CUSTOM_IGV_TRACKS=[{"tracks": [track]}])

    # THEN the initialized app should create a config_igv_tracks extension
    create_app(config=config)

    # With the provided track
    assert config_igv_tracks.tracks[TRACK_BUILD][0]["name"] == TRACK_NAME
    assert config_igv_tracks.tracks[TRACK_BUILD][0]["url"] == TRACK_URL


def test_align_handler_custom_local_tracks():
    """Test The class creating custom tracks from the app config settings. Local IGV track."""

    # GIVEN app config settings with a custom local track
    TRACK_NAME = "A custom local track"
    TRACK_PATH = mane_igv_track_path
    TRACK_BUILD = "37"
    track = {
        "name": TRACK_NAME,
        "type": "annotation",
        "format": "bigbed",
        "build": TRACK_BUILD,
        "url": TRACK_PATH,
    }

    # GIVEN app config settings with a custom track
    config = dict(CUSTOM_IGV_TRACKS=[{"tracks": [track]}])

    # THEN the initialized app should create a config_igv_tracks extension
    create_app(config=config)

    # With the provided track
    assert config_igv_tracks.tracks[TRACK_BUILD][0]["name"] == TRACK_NAME
    assert config_igv_tracks.tracks[TRACK_BUILD][0]["url"] == TRACK_PATH


def test_align_handler_custom_wig_track_settings():
    """Test that custom wig tracks keep their height, scale and color settings"""

    # GIVEN app config settings with a custom bigWig track on a fixed scale
    track = {
        "name": "gnomAD pext Muscle - Skeletal",
        "type": "wig",
        "format": "bigwig",
        "sourceType": "file",
        "build": "38",
        "url": "https://hgdownload.soe.ucsc.edu/gbdb/hg38/gnomAD/pext/Muscle_Skeletal.bw",
        "min": 0,
        "max": 1,
        "autoscale": False,
        "color": "rgb(0, 90, 160)",
        "height": 40,
        "displayMode": "EXPANDED",
        "visibilityWindow": 300000,
    }

    # WHEN initializing the app
    create_app(config=dict(CUSTOM_IGV_TRACKS=[{"tracks": [track]}]))

    # THEN the track keeps its height, scale and color settings
    custom_track = config_igv_tracks.tracks["38"][0]
    for key in [
        "height",
        "min",
        "max",
        "autoscale",
        "color",
        "sourceType",
        "displayMode",
        "visibilityWindow",
    ]:
        assert custom_track[key] == track[key]


@pytest.fixture
def restore_custom_reference():
    """Remove the custom reference that a test app sets on the shared IGV track extension."""
    yield
    if hasattr(config_igv_tracks, "custom_reference"):
        del config_igv_tracks.custom_reference


def test_align_handler_custom_reference_single_key(restore_custom_reference):
    """Test that a custom reference can set a single file, here a local cytoband file,
    and keep the default reference for everything else."""

    # GIVEN app config settings with only a local cytoband file for build 38
    config = dict(CUSTOM_REFERENCE={"38": {"cytobandURL": cytobands_38_path}})

    # WHEN initializing the app
    create_app(config=config)

    # THEN build 38 should use the local cytoband file
    reference_38 = config_igv_tracks.custom_reference["38"]
    assert reference_38["cytobandURL"] == cytobands_38_path
    # AND the default reference for its other keys
    for key in ["id", "name", "fastaURL", "indexURL", "aliasURL", "chromosomeOrder"]:
        assert reference_38[key] == HUMAN_REFERENCE["38"][key]
    # AND build 37 should keep the default reference
    assert config_igv_tracks.custom_reference["37"] == HUMAN_REFERENCE["37"]
    # AND the default reference itself should be unchanged
    assert HUMAN_REFERENCE["38"]["cytobandURL"].startswith("https://")


def test_align_handler_custom_reference_missing_local_file(restore_custom_reference):
    """Test that a custom reference with a local file that doesn't exist stops the app."""

    # GIVEN app config settings with a cytoband path that doesn't exist
    config = dict(CUSTOM_REFERENCE={"38": {"cytobandURL": "/no/such/cytoBand.txt.gz"}})

    # WHEN initializing the app
    # THEN it should raise an error
    with pytest.raises(FileNotFoundError):
        create_app(config=config)


def get_track(tracks: list[dict], name: str) -> dict:
    """Return the track with the given name from a list of IGV tracks."""
    return next(track for track in tracks if track["name"] == name)


def test_align_handler_common_tracks_default():
    """Test that the built-in IGV tracks are used as they are without COMMON_IGV_TRACKS settings."""

    # WHEN initializing an app without COMMON_IGV_TRACKS
    create_app(config={})

    # THEN the built-in tracks should be used unchanged
    assert config_igv_tracks.common_tracks == IGV_TRACKS


def test_align_handler_common_track_local_file():
    """Test that a built-in IGV track can read its file from local disk."""

    # GIVEN app config settings with a local file for the GRCh38 gnomAD pext mean track
    local_path = mane_igv_track_path
    config = dict(COMMON_IGV_TRACKS={"38": {PEXT_MEAN_TRACK_NAME: {"url": local_path}}})

    # WHEN initializing the app
    create_app(config=config)

    # THEN the GRCh38 pext track should use the local file
    pext_38 = get_track(config_igv_tracks.common_tracks["38"], PEXT_MEAN_TRACK_NAME)
    assert pext_38["url"] == local_path
    # AND keep its other built-in settings
    default_pext_38 = get_track(IGV_TRACKS["38"], PEXT_MEAN_TRACK_NAME)
    for key in ["type", "format", "min", "max", "autoscale", "color", "height"]:
        assert pext_38[key] == default_pext_38[key]
    # AND the GRCh37 pext track should keep its URL
    pext_37 = get_track(config_igv_tracks.common_tracks["37"], PEXT_MEAN_TRACK_NAME)
    assert pext_37["url"] == HG19PEXT_MEAN_URL
    # AND the built-in tracks themselves should be unchanged
    assert default_pext_38["url"].startswith("https://")


def test_align_handler_common_track_url_replaces_index():
    """Test that a new file for a built-in track doesn't keep the default index, unless given one."""

    # GIVEN the GRCh37 Genes track, which has a default index
    assert get_track(IGV_TRACKS["37"], "Genes")["indexURL"]

    # WHEN only its file is replaced, here with the plain string form
    create_app(config=dict(COMMON_IGV_TRACKS={"37": {"Genes": mane_igv_track_path}}))

    # THEN the track should have no index
    genes_37 = get_track(config_igv_tracks.common_tracks["37"], "Genes")
    assert genes_37["url"] == mane_igv_track_path
    assert genes_37["indexURL"] is None

    # WHEN the file and its index are both replaced
    override = {"url": mane_igv_track_path, "indexURL": mane_igv_track_path}
    create_app(config=dict(COMMON_IGV_TRACKS={"37": {"Genes": override}}))

    # THEN the track should use the given index
    genes_37 = get_track(config_igv_tracks.common_tracks["37"], "Genes")
    assert genes_37["indexURL"] == mane_igv_track_path


def test_align_handler_common_track_unknown_settings(caplog):
    """Test that unknown track names, builds and keys in COMMON_IGV_TRACKS are logged and ignored."""

    # GIVEN app config settings with an unknown track, build and key
    config = dict(
        COMMON_IGV_TRACKS={
            "38": {
                "No such track": {"url": "https://example.org/track.bb"},
                PEXT_MEAN_TRACK_NAME: {"name": "Renamed", "no_such_key": 1},
            },
            "19": {PEXT_MEAN_TRACK_NAME: {"url": "https://example.org/track.bw"}},
        }
    )

    # WHEN initializing the app
    with caplog.at_level(logging.WARNING):
        create_app(config=config)

    # THEN each should be logged
    assert "No such track" in caplog.text
    assert "unknown genome build 19" in caplog.text
    assert "ignoring 'name'" in caplog.text
    assert "ignoring 'no_such_key'" in caplog.text
    # AND the tracks should be unchanged
    assert config_igv_tracks.common_tracks == IGV_TRACKS


def test_align_handler_common_track_missing_local_file():
    """Test that a built-in track override with a local file that doesn't exist stops the app."""

    # GIVEN app config settings with a pext file path that doesn't exist
    config = dict(COMMON_IGV_TRACKS={"38": {PEXT_MEAN_TRACK_NAME: "/no/such/exp_prop_mean.bw"}})

    # WHEN initializing the app
    # THEN it should raise an error
    with pytest.raises(FileNotFoundError):
        create_app(config=config)
