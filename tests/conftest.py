"""Shared test configuration for CrateDigger tests."""

import json
from pathlib import Path

import pytest

from festival_organizer import paths as _paths_module
from festival_organizer.config import DEFAULT_CONFIG
from festival_organizer.models import MediaFile


def make_mediafile(
    *, place: str | None = None, place_kind: str | None = None, **kwargs
) -> MediaFile:
    """Construct a MediaFile and auto-populate ``place`` / ``place_kind`` for tests.

    Production code populates ``mf.place`` and ``mf.place_kind`` in
    ``analyzer.py`` via ``Config.resolve_place_for_media(mf)`` after MediaFile
    construction. Tests that bypass the analyzer use this helper to mimic that
    auto-population so the templates engine (which routes via ``mf.place``) sees
    a non-empty value.

    The chain mirrors ``Config.resolve_place_for_media``:
    festival -> venue -> location -> artist. Pass ``place=`` and/or
    ``place_kind=`` explicitly to override.
    """
    mf = MediaFile(**kwargs)
    if place is not None:
        mf.place = place
    elif mf.festival.strip():
        mf.place = mf.festival.strip()
        mf.place_kind = "festival"
    elif mf.venue.strip():
        mf.place = mf.venue.strip()
        mf.place_kind = "venue"
    elif mf.location.strip():
        mf.place = mf.location.strip()
        mf.place_kind = "location"
    elif mf.artist.strip():
        mf.place = mf.artist.strip()
        mf.place_kind = "artist"
    if place_kind is not None:
        mf.place_kind = place_kind
    if mf.stage and mf.stage == mf.place:
        mf.stage = ""
    return mf


@pytest.fixture(autouse=True)
def _reset_per_process_state():
    """Reset module-level once-per-process flags between tests.

    ``paths._migrated_this_process`` gates the legacy-path auto-migration so
    it runs at most once per process. Reset so each test that constructs a
    Config sees a fresh migration attempt.
    """
    _paths_module._migrated_this_process = False
    yield
    _paths_module._migrated_this_process = False


@pytest.fixture(autouse=True)
def _isolated_user_dirs(monkeypatch, tmp_path_factory):
    """Point every user directory CrateDigger resolves at a fresh temp dir.

    A test that drives a whole command (``run(["enrich", ...])``) otherwise
    reads the user's real config and caches, and enrich's artist-cache
    maintenance prunes and downloads into the real cache. That also made
    coverage depend on whether a real cached image happened to be past its
    TTL. platformdirs honours the XDG variables on Linux, where the suite
    runs; ``CRATEDIGGER_DATA_DIR`` covers the visible data dir. Uses
    ``tmp_path_factory`` rather than ``tmp_path`` so a test's own
    ``tmp_path`` stays empty.
    """
    home = tmp_path_factory.mktemp("user")
    for var in ("XDG_CACHE_HOME", "XDG_STATE_HOME", "XDG_CONFIG_HOME", "XDG_DATA_HOME"):
        monkeypatch.setenv(var, str(home / var.lower()))
    data = home / "data"
    data.mkdir()
    monkeypatch.setenv("CRATEDIGGER_DATA_DIR", str(data))
    # Windows and macOS ignore the XDG variables, and the logo collection deletes files.
    monkeypatch.setattr(
        _paths_module.platformdirs,
        "user_state_dir",
        lambda *_a, **_k: str(home / "state"),
    )


@pytest.fixture(autouse=True)
def _no_deezer_lookups(monkeypatch):
    """Artist posters and enrich's artist-image refresh try Deezer, which asks
    MusicBrainz and Deezer and reads the user's real caches. Tests get no
    Deezer photo; tests of the Deezer path patch fetch_deezer_artwork
    themselves.
    """
    for module in ("operations", "cache_maintenance"):
        monkeypatch.setattr(
            f"festival_organizer.{module}.fetch_deezer_artwork",
            lambda *args, **kwargs: None,
        )


@pytest.fixture(autouse=True)
def _no_logo_pack_downloads(monkeypatch):
    """The logo collection is on by default; tests of it patch _fetch themselves."""

    def offline(path: str, _limit: int) -> bytes:
        raise ValueError(f"no downloads in tests: {path}")

    monkeypatch.setattr("festival_organizer.logo_pack._fetch", offline)


@pytest.fixture(autouse=True)
def _no_backup_font_downloads(monkeypatch):
    """A poster with, say, a Japanese name would download a font."""
    monkeypatch.setattr("festival_organizer.backup_fonts._path", lambda _key: None)


_REPO_ROOT = Path(__file__).resolve().parent.parent

_artists = json.loads((_REPO_ROOT / "artists.example.json").read_text(encoding="utf-8"))
_places = json.loads((_REPO_ROOT / "places.example.json").read_text(encoding="utf-8"))

# Build alias and config dicts from the unified place registry format
_place_aliases: dict[str, list[str]] = {}
_place_config: dict[str, dict] = {}
for _canon, _pc in _places.items():
    if _canon.startswith("_") or not isinstance(_pc, dict):
        continue
    _aliases = list(_pc.get("aliases", []))
    for _ed_conf in _pc.get("editions", {}).values():
        _aliases.extend(_ed_conf.get("aliases", []))
    _place_aliases[_canon] = _aliases
    _place_config[_canon] = _pc

# Config dict that includes everything tests need. Uses the example JSON
# files as the single source of truth for aliases, groups, and place config.
TEST_CONFIG = {
    **DEFAULT_CONFIG,
    "place_aliases": _place_aliases,
    "place_config": _place_config,
    "artist_aliases": _artists["aliases"],
    "artist_groups": _artists["groups"],
}
