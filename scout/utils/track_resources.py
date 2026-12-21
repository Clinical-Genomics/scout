# coding=UTF-8
import logging
import re
from os.path import abspath, exists, isabs

from scout.constants import HUMAN_REFERENCE, IGV_TRACKS

LOG = logging.getLogger(__name__)

REQUIRED_FIELDS = ["name", "type", "url"]
TRACK_KEYS = [
    "name",
    "type",
    "format",
    "url",
    "indexURL",
    "sourceType",
    "height",
    "min",
    "max",
    "autoscale",
    "color",
    "displayMode",
    "visibilityWindow",
]
URL_PATTERN = re.compile("https?://")
REFERENCE_URL_KEYS = ["fastaURL", "indexURL", "cytobandURL", "aliasURL"]


class AlignTrackHandler:
    """Class collecting external IGV tracks stored in the cloud"""

    def init_app(self, app):
        if app.config.get("CUSTOM_IGV_TRACKS") or app.config.get("CLOUD_IGV_TRACKS"):
            self.tracks = self.set_custom_tracks(
                app.config.get("CUSTOM_IGV_TRACKS") or app.config.get("CLOUD_IGV_TRACKS")
            )
        self.common_tracks = self.set_common_tracks(app.config.get("COMMON_IGV_TRACKS") or {})
        if app.config.get("CUSTOM_REFERENCE"):
            self.custom_reference = self.set_custom_reference(app.config.get("CUSTOM_REFERENCE"))

    def track_template(self, track_info: dict) -> dict:
        """Provides the template for a VCF track object"""
        track = {}

        for key in TRACK_KEYS:
            if key in track_info:
                track[key] = track_info[key]

        # Save track only of it contains the minimal required keys
        if all(track.get(key) for key in REQUIRED_FIELDS):
            return track
        else:
            raise FileNotFoundError(
                f"One or more custom tracks specified in the config file could not be used, Please provide all required keys:{REQUIRED_FIELDS}"
            )

    def set_local_track_path(self, path: str) -> str:
        """Returns the complete path to a local igv track file"""
        if exists(path) and isabs(path):
            return path
        elif exists(path):
            return abspath(path)
        else:
            raise FileNotFoundError(f"Could not verify path to IGV track:{path}")

    def set_custom_reference(self, custom_references: dict) -> dict:
        """Return the IGV reference tracks for each genome build, with the config settings
        given in CUSTOM_REFERENCE on top of Scout's default reference.

        A build can give only the keys it changes, e.g. a local mirror of the cytoband file,
        and the default is used for the rest. Local file paths are checked and made absolute.
        """
        references = {}
        for build, default_ref in HUMAN_REFERENCE.items():
            reference = dict(default_ref)
            reference.update(custom_references.get(build) or {})
            for url_type in REFERENCE_URL_KEYS:
                if reference.get(url_type) and not URL_PATTERN.search(reference[url_type]):
                    reference[url_type] = self.set_local_track_path(reference[url_type])
            references[build] = reference
        return references

    def set_common_tracks(self, overrides: dict) -> dict:
        """Return Scout's built-in IGV tracks for each genome build, with the settings given in
        COMMON_IGV_TRACKS on top, e.g. a local copy of a track file instead of the default URL.

        Overrides are given per build and track name. A new url replaces the default indexURL too,
        so a local file only gets an index if the override gives one. Local file paths are checked
        and made absolute.
        """
        common_tracks = {}
        for build, default_tracks in IGV_TRACKS.items():
            build_overrides = dict(overrides.get(build) or {})
            tracks = []
            for default_track in default_tracks:
                track = dict(default_track)
                override = build_overrides.pop(track["name"], None)
                if override:
                    track.update(self.common_track_override(build, track["name"], override))
                tracks.append(track)
            for unknown_name in build_overrides:
                LOG.warning(
                    f"COMMON_IGV_TRACKS: no built-in IGV track '{unknown_name}' for build {build}"
                )
            common_tracks[build] = tracks
        for build in overrides:
            if build not in IGV_TRACKS:
                LOG.warning(f"COMMON_IGV_TRACKS: unknown genome build {build}, use '37' or '38'")
        return common_tracks

    def common_track_override(self, build: str, name: str, override: dict | str) -> dict:
        """Return the settings that change a built-in IGV track, with local paths checked.
        A plain string is taken as the track's url."""
        if isinstance(override, str):
            override = {"url": override}
        settings = {}
        for key, value in override.items():
            if key in TRACK_KEYS and key != "name":
                settings[key] = value
            else:
                LOG.warning(f"COMMON_IGV_TRACKS: ignoring '{key}' for '{name}', build {build}")
        if "url" in settings:
            settings.setdefault("indexURL", None)
        for url_type in ["url", "indexURL"]:
            if settings.get(url_type) and not URL_PATTERN.search(settings[url_type]):
                settings[url_type] = self.set_local_track_path(settings[url_type])
        return settings

    def set_custom_tracks(self, track_dictionaries: list[dict]) -> dict:
        """Return a list of IGV tracks collected from the config settings

        Args:
            track_dictionaries: a list of cloud bucket dictionaries containing IGV tracks, can be public or private
        """
        custom_tracks = {"37": [], "38": []}
        # Loop over the bucket list and collect all public tracks
        for track_category in track_dictionaries:
            for track in track_category.get("tracks", []):
                build = track.get("build")
                if build not in ["37", "38"]:
                    LOG.warning(
                        "One or more IGV public tracks could not be used, Please provide a genome build ('37', '38') for it."
                    )
                    continue
                track_obj = self.track_template(track)

                if not URL_PATTERN.search(track_obj["url"]):  # It's a local file
                    track_obj["url"] = self.set_local_track_path(track_obj["url"])

                custom_tracks[build].append(track_obj)
        return custom_tracks
