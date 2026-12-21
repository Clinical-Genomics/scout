# coding=UTF-8
import pytest

from scout.constants import HUMAN_REFERENCE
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
