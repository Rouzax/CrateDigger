from pathlib import Path
from typing import Any
from unittest.mock import MagicMock, patch

from PIL import Image

from festival_organizer import paths as paths_mod
from festival_organizer.cache_maintenance import (
    fetch_deezer_artwork as _REAL_FETCH_DEEZER_ARTWORK,
)
from festival_organizer.config import DEFAULT_CONFIG, Config, load_config
from festival_organizer.fanart import load_artwork_urls, save_artwork_urls
from festival_organizer.models import MediaFile
from festival_organizer.operations import (
    AlbumPosterOperation,
    ArtOperation,
    CoverEmbedOperation,
    FanartOperation,
    NfoOperation,
    OrganizeOperation,
    PosterOperation,
    TagsOperation,
    _resolve_poster_fields,
)


def _win_normcase(s: str) -> str:
    return s.replace("/", "\\").lower()


def _make_mf(**kwargs: Any) -> MediaFile:
    defaults: dict[str, Any] = {
        "source_path": Path("test.mkv"),
        "artist": "Test",
        "festival": "TML",
        "year": "2024",
        "content_type": "festival_set",
    }
    defaults.update(kwargs)
    return MediaFile(**defaults)


def _stub_generate_album_poster(**kwargs):
    """Stand-in for generate_album_poster in mocked tests.

    Honors the real contract (generate_album_poster always writes output_path) so
    the folder-stamp injection that runs after it has a file to stamp.
    """
    out = Path(kwargs["output_path"])
    out.write_bytes(b"\xff\xd8\xff\xd9")
    return out


def test_nfo_op_needed_when_missing(tmp_path):
    """NFO operation needed when .nfo file doesn't exist."""
    video = tmp_path / "test.mkv"
    video.write_bytes(b"")
    op = NfoOperation(load_config())
    assert op.is_needed(video, _make_mf()) is True


def test_nfo_op_not_needed_when_exists(tmp_path):
    """NFO operation not needed when .nfo content matches current MediaFile."""
    video = tmp_path / "test.mkv"
    video.write_bytes(b"")
    mf = _make_mf()
    config = load_config()
    from festival_organizer.nfo import generate_nfo

    generate_nfo(mf, video, config)
    op = NfoOperation(config)
    assert op.is_needed(video, mf) is False


def test_nfo_op_needed_when_forced(tmp_path):
    """NFO operation needed when forced, even if .nfo exists."""
    video = tmp_path / "test.mkv"
    video.write_bytes(b"")
    mf = _make_mf()
    config = load_config()
    from festival_organizer.nfo import generate_nfo

    generate_nfo(mf, video, config)
    op = NfoOperation(config, force=True)
    assert op.is_needed(video, mf) is True


def test_nfo_op_needed_when_artist_changed(tmp_path):
    """NFO regenerated when artist list changes."""
    video = tmp_path / "test.mkv"
    video.write_bytes(b"")
    config = load_config()
    from festival_organizer.nfo import generate_nfo

    generate_nfo(_make_mf(artists=["Artist A"]), video, config)
    op = NfoOperation(config)
    assert op.is_needed(video, _make_mf(artists=["Artist B"])) is True


def test_nfo_op_needed_when_genre_added(tmp_path):
    """NFO regenerated when genres change."""
    video = tmp_path / "test.mkv"
    video.write_bytes(b"")
    config = load_config()
    from festival_organizer.nfo import generate_nfo

    generate_nfo(_make_mf(), video, config)
    op = NfoOperation(config)
    assert op.is_needed(video, _make_mf(genres=["Techno"])) is True


def test_nfo_op_needed_when_stage_changed(tmp_path):
    """NFO regenerated when stage changes."""
    video = tmp_path / "test.mkv"
    video.write_bytes(b"")
    config = load_config()
    from festival_organizer.nfo import generate_nfo

    generate_nfo(_make_mf(stage="Mainstage"), video, config)
    op = NfoOperation(config)
    assert op.is_needed(video, _make_mf(stage="Freedom")) is True


def test_nfo_op_skipped_when_only_dateadded_differs(tmp_path):
    """NFO not regenerated when only dateadded timestamp differs."""
    video = tmp_path / "test.mkv"
    video.write_bytes(b"")
    mf = _make_mf()
    config = load_config()
    from festival_organizer.nfo import generate_nfo

    generate_nfo(mf, video, config, dateadded="2020-01-01 00:00:00")
    op = NfoOperation(config)
    assert op.is_needed(video, mf) is False


def test_nfo_op_needed_when_dj_cache_adds_group_member(tmp_path):
    """NFO regenerated when DJ cache introduces new group member tags."""
    video = tmp_path / "test.mkv"
    video.write_bytes(b"")
    config = load_config()
    mf = _make_mf(artists=["Gaia"])
    from festival_organizer.nfo import generate_nfo

    generate_nfo(mf, video, config)

    dj_cache = MagicMock()
    dj_cache.derive_group_members.return_value = {
        "Gaia": ["Armin van Buuren", "Benno de Goeij"]
    }
    op = NfoOperation(config, dj_cache=dj_cache)
    assert op.is_needed(video, mf) is True


def test_nfo_op_preserves_dateadded_on_regen(tmp_path):
    """Regenerated NFO keeps the original dateadded timestamp."""
    video = tmp_path / "test.mkv"
    video.write_bytes(b"")
    config = load_config()
    original_ts = "2023-06-15 14:30:00"
    import xml.etree.ElementTree as ET

    from festival_organizer.nfo import generate_nfo

    generate_nfo(_make_mf(stage="Mainstage"), video, config, dateadded=original_ts)
    op = NfoOperation(config)
    op.execute(video, _make_mf(stage="Freedom"))
    root = ET.fromstring((tmp_path / "test.nfo").read_text(encoding="utf-8"))
    assert root.findtext("dateadded") == original_ts


def test_nfo_op_needed_when_nfo_is_corrupt(tmp_path):
    """Corrupt NFO file triggers regeneration."""
    video = tmp_path / "test.mkv"
    video.write_bytes(b"")
    (tmp_path / "test.nfo").write_text("<<<not xml>>>")
    op = NfoOperation(load_config())
    assert op.is_needed(video, _make_mf()) is True


def test_art_op_needed_when_missing(tmp_path):
    """Art operation needed when thumb doesn't exist."""
    video = tmp_path / "test.mkv"
    video.write_bytes(b"")
    op = ArtOperation()
    assert op.is_needed(video, _make_mf()) is True


def test_art_op_not_needed_when_exists(tmp_path):
    """Art operation not needed when thumb exists."""
    video = tmp_path / "test.mkv"
    video.write_bytes(b"")
    (tmp_path / "test-thumb.jpg").write_bytes(b"\xff\xd8")
    op = ArtOperation()
    assert op.is_needed(video, _make_mf()) is False


def test_poster_op_needed_when_thumb_exists_but_poster_missing(tmp_path):
    """Poster operation needed when thumb exists but poster doesn't."""
    video = tmp_path / "test.mkv"
    video.write_bytes(b"")
    (tmp_path / "test-thumb.jpg").write_bytes(b"\xff\xd8")
    op = PosterOperation(load_config())
    assert op.is_needed(video, _make_mf()) is True


def test_poster_op_not_needed_when_stamp_matches(tmp_path):
    """Skip when the sidecar stamp equals the current resolved inputs."""
    from festival_organizer.poster import build_cover_stamp, inject_poster_stamp

    video = tmp_path / "test.mkv"
    video.write_bytes(b"")
    (tmp_path / "test-thumb.jpg").write_bytes(b"\xff\xd8")
    poster = tmp_path / "test-poster.jpg"
    Image.new("RGB", (1000, 1500), (10, 10, 10)).save(str(poster), "JPEG")
    cfg = load_config()
    op = PosterOperation(cfg)
    mf = _make_mf()
    inject_poster_stamp(
        poster,
        build_cover_stamp(
            **_resolve_poster_fields(mf, cfg), artists_1001tl=mf.artists_1001tl
        ),
    )
    assert op.is_needed(video, mf) is False


def test_poster_op_needed_when_stamp_absent(tmp_path):
    """Poster exists but carries no stamp (older CrateDigger) -> re-render."""
    video = tmp_path / "test.mkv"
    video.write_bytes(b"")
    (tmp_path / "test-thumb.jpg").write_bytes(b"\xff\xd8")
    poster = tmp_path / "test-poster.jpg"
    Image.new("RGB", (1000, 1500), (10, 10, 10)).save(str(poster), "JPEG")
    assert PosterOperation(load_config()).is_needed(video, _make_mf()) is True


def test_poster_op_non_matroska_needed_when_unstamped(tmp_path):
    """Non-Matroska poster without a stamp now regenerates (to add the stamp)."""
    video = tmp_path / "test.mp4"
    video.write_bytes(b"")
    (tmp_path / "test-thumb.jpg").write_bytes(b"\xff\xd8")
    poster = tmp_path / "test-poster.jpg"
    Image.new("RGB", (1000, 1500), (10, 10, 10)).save(str(poster), "JPEG")  # no stamp
    assert PosterOperation(load_config()).is_needed(video, _make_mf()) is True


def test_poster_op_non_matroska_not_needed_when_stamp_matches(tmp_path):
    """Non-Matroska poster carrying a matching stamp is up to date."""
    from festival_organizer.poster import build_cover_stamp, inject_poster_stamp

    video = tmp_path / "test.mp4"
    video.write_bytes(b"")
    (tmp_path / "test-thumb.jpg").write_bytes(b"\xff\xd8")
    poster = tmp_path / "test-poster.jpg"
    Image.new("RGB", (1000, 1500), (10, 10, 10)).save(str(poster), "JPEG")
    cfg = load_config()
    mf = _make_mf()
    inject_poster_stamp(
        poster,
        build_cover_stamp(
            **_resolve_poster_fields(mf, cfg), artists_1001tl=mf.artists_1001tl
        ),
    )
    assert PosterOperation(cfg).is_needed(video, mf) is False


def test_poster_op_execute_stamps_non_matroska(tmp_path):
    """execute() stamps a non-Matroska sidecar, so a second run is a no-op."""
    video = tmp_path / "test.mp4"
    video.write_bytes(b"")
    Image.new("RGB", (1280, 720), (50, 60, 90)).save(str(tmp_path / "test-thumb.jpg"))
    cfg = load_config()
    op = PosterOperation(cfg)
    mf = _make_mf()
    assert op.execute(video, mf).status == "done"
    assert op.is_needed(video, mf) is False


def test_poster_op_execute_stamps_webm(tmp_path):
    """WebM has no cover embed step, so PosterOperation stamps its sidecar itself."""
    video = tmp_path / "test.webm"
    video.write_bytes(b"")
    Image.new("RGB", (1280, 720), (50, 60, 90)).save(str(tmp_path / "test-thumb.jpg"))
    cfg = load_config()
    op = PosterOperation(cfg)
    mf = _make_mf()
    assert op.execute(video, mf).status == "done"
    assert op.is_needed(video, mf) is False  # stamped -> second run is a no-op


def test_poster_op_needed_when_field_changes(tmp_path):
    from festival_organizer.poster import build_cover_stamp, inject_poster_stamp

    video = tmp_path / "test.mkv"
    video.write_bytes(b"")
    (tmp_path / "test-thumb.jpg").write_bytes(b"\xff\xd8")
    poster = tmp_path / "test-poster.jpg"
    Image.new("RGB", (1000, 1500), (10, 10, 10)).save(str(poster), "JPEG")
    cfg = load_config()
    old = _resolve_poster_fields(_make_mf(artist="Old"), cfg)
    inject_poster_stamp(poster, build_cover_stamp(**old, artists_1001tl=[]))
    assert PosterOperation(cfg).is_needed(video, _make_mf(artist="New")) is True


def test_poster_op_not_needed_when_no_thumb(tmp_path):
    """Poster operation not needed when no thumb available."""
    video = tmp_path / "test.mkv"
    video.write_bytes(b"")
    op = PosterOperation(load_config())
    assert op.is_needed(video, _make_mf()) is False


def _run_poster_and_capture_festival(tmp_path, mf):
    video = tmp_path / "test.mkv"
    video.write_bytes(b"")
    (tmp_path / "test-thumb.jpg").write_bytes(b"\xff\xd8")
    with patch("festival_organizer.poster.generate_set_poster") as gen:
        PosterOperation(load_config()).execute(video, mf)
    return gen.call_args.kwargs["festival"]


def _run_poster_and_capture_kwargs(tmp_path, mf):
    video = tmp_path / "test.mkv"
    video.write_bytes(b"")
    (tmp_path / "test-thumb.jpg").write_bytes(b"\xff\xd8")
    with patch("festival_organizer.poster.generate_set_poster") as gen:
        PosterOperation(load_config()).execute(video, mf)
    return gen.call_args.kwargs


def test_resolve_poster_fields_uses_display_artist_and_edition_slot():
    cfg = load_config()
    mf = _make_mf(
        artist="afrojack",
        display_artist="AFROJACK",
        place="UMF",
        edition="",
        stage="Mainstage",
        date="2026-03-29",
        year="2026",
    )
    f = _resolve_poster_fields(mf, cfg)
    assert f["artist"] == "AFROJACK"
    assert f["stage"] == "Mainstage"
    assert f["date"] == "2026-03-29"
    assert f["year"] == "2026"
    assert "venue" in f and "festival" in f


def test_resolve_poster_fields_drops_venue_when_place_is_venue():
    cfg = load_config()
    mf = _make_mf(place="Some Club", place_kind="venue", venue="Some Club")
    assert _resolve_poster_fields(mf, cfg)["venue"] == ""


def test_poster_festival_slot_uses_place_for_festival(tmp_path):
    """Festival set: mf.place fills the headline slot."""
    mf = _make_mf(
        festival="Tomorrowland",
        venue="Some Venue",
        location="Some Location",
        title="Artist @ Stage, TML",
        place="Tomorrowland",
        place_kind="festival",
    )
    assert _run_poster_and_capture_festival(tmp_path, mf) == "Tomorrowland"


def test_poster_festival_slot_uses_place_for_venue(tmp_path):
    """Concert at a linked venue: mf.place holds the venue and fills the slot."""
    mf = _make_mf(
        festival="",
        venue="Alexandra Palace London",
        location="ignored freeform",
        title="Fred again.. @ USB002",
        place="Alexandra Palace London",
        place_kind="venue",
    )
    assert _run_poster_and_capture_festival(tmp_path, mf) == "Alexandra Palace London"


def test_poster_festival_slot_uses_place_for_location(tmp_path):
    """Freeform location: mf.place carries the canonical location."""
    mf = _make_mf(
        festival="",
        venue="",
        location="Some Unlinked Venue",
        title="Artist @ Stage",
        place="Some Unlinked Venue",
        place_kind="location",
    )
    assert _run_poster_and_capture_festival(tmp_path, mf) == "Some Unlinked Venue"


def test_poster_venue_subline_suppressed_when_place_kind_is_venue(tmp_path):
    """When place_kind=venue the venue is already in the slot; subline is blank."""
    mf = _make_mf(
        festival="",
        venue="Red Rocks Amphitheatre",
        stage="",
        title="Martin Garrix @ Red Rocks",
        place="Red Rocks Amphitheatre",
        place_kind="venue",
    )
    kwargs = _run_poster_and_capture_kwargs(tmp_path, mf)
    assert kwargs["festival"] == "Red Rocks Amphitheatre"
    assert kwargs["venue"] == ""


def test_poster_venue_subline_suppressed_when_place_kind_is_location(tmp_path):
    """place_kind=location also suppresses the venue subline (same slot)."""
    mf = _make_mf(
        festival="",
        venue="Some Bar",
        location="Some Bar, Berlin",
        stage="",
        title="irrelevant",
        place="Some Bar, Berlin",
        place_kind="location",
    )
    kwargs = _run_poster_and_capture_kwargs(tmp_path, mf)
    assert kwargs["festival"] == "Some Bar, Berlin"
    assert kwargs["venue"] == ""


def test_poster_venue_subline_rendered_when_place_kind_is_festival(tmp_path):
    """Real festival in the slot: venue still renders as a subline."""
    mf = _make_mf(
        festival="Amsterdam Music Festival",
        venue="Johan Cruijff ArenA Amsterdam",
        stage="Mainstage",
        title="irrelevant",
        place="Amsterdam Music Festival",
        place_kind="festival",
    )
    kwargs = _run_poster_and_capture_kwargs(tmp_path, mf)
    assert kwargs["festival"] == "Amsterdam Music Festival"
    assert kwargs["venue"] == "Johan Cruijff ArenA Amsterdam"


def test_poster_festival_slot_uses_edition_display(tmp_path):
    """When mf.edition matches a known edition, the slot uses 'Place Edition'."""
    mf = _make_mf(
        festival="Tomorrowland",
        edition="Winter",
        place="Tomorrowland",
        place_kind="festival",
        title="irrelevant",
    )
    cfg = load_config()
    cfg._data["place_config"] = {"Tomorrowland": {"editions": {"Winter": {}}}}
    video = tmp_path / "test.mkv"
    video.write_bytes(b"")
    (tmp_path / "test-thumb.jpg").write_bytes(b"\xff\xd8")
    with patch("festival_organizer.poster.generate_set_poster") as gen:
        PosterOperation(cfg).execute(video, mf)
    assert gen.call_args.kwargs["festival"] == "Tomorrowland Winter"


def test_organize_op_needed_when_not_at_target(tmp_path):
    """Organize operation needed when file is not at target location."""
    video = tmp_path / "test.mkv"
    video.write_bytes(b"")
    target = tmp_path / "Artist" / "test.mkv"
    op = OrganizeOperation(target=target)
    assert op.is_needed(video, _make_mf()) is True


def test_organize_op_not_needed_when_at_target(tmp_path):
    """Organize operation not needed when file is already at target."""
    target = tmp_path / "Artist" / "test.mkv"
    target.parent.mkdir(parents=True)
    target.write_bytes(b"")
    op = OrganizeOperation(target=target)
    assert op.is_needed(target, _make_mf()) is False


def test_organize_op_needed_for_case_only_rename(tmp_path):
    """Canonical-casing rename (e.g. Alok -> ALOK) must still run.

    On case-insensitive filesystems (NTFS, APFS default) Path.resolve()
    normalises both sides to the same string; is_needed must not treat that
    as "already at target".
    """
    source = tmp_path / "2025 - Alok - EDC.mkv"
    source.write_bytes(b"")
    target = tmp_path / "2025 - ALOK - EDC.mkv"
    op = OrganizeOperation(target=target)
    assert op.is_needed(source, _make_mf()) is True


def test_organize_op_not_needed_for_prefix_case():
    """e:\\ vs E:\\ prefix difference is not a real rename."""
    with (
        patch("festival_organizer.paths.os.sep", "\\"),
        patch("festival_organizer.paths.os.path.normcase", side_effect=_win_normcase),
    ):
        source = Path("e:\\Data\\AMF\\2024 - Marlon Hoffstadt - AMF.mkv")
        target = Path("E:\\Data\\AMF\\2024 - Marlon Hoffstadt - AMF.mkv")
        root = Path("E:\\Data")
        op = OrganizeOperation(target=target, output_root=root)
        assert op.is_needed(source, _make_mf()) is False


def test_organize_op_case_only_rename_executes_without_collision_suffix(tmp_path):
    """Case-only rename lands on the exact target, not on a (1) variant.

    resolve_collision must recognise that the 'colliding' target is the
    source file itself on a case-insensitive fs and allow the rename.
    Simulated here by monkey-patching Path.samefile so the scenario works
    on Linux too.
    """
    source = tmp_path / "alok.mkv"
    source.write_bytes(b"payload")
    target = tmp_path / "ALOK.mkv"
    # On a case-sensitive fs these are distinct files. Create the "collision"
    # and teach samefile to treat it as identical to the source, matching
    # case-insensitive fs behaviour.
    target.write_bytes(b"payload")

    real_samefile = Path.samefile

    def fake_samefile(self, other):
        a = str(self).lower()
        b = str(other).lower()
        if a == b:
            return True
        return real_samefile(self, other)

    with patch.object(Path, "samefile", fake_samefile):
        op = OrganizeOperation(target=target, action="rename")
        assert op.is_needed(source, _make_mf()) is True
        result = op.execute(source, _make_mf())

    assert result.status == "done"
    assert op.target == target
    # No (1) sibling was produced.
    assert not (tmp_path / "ALOK (1).mkv").exists()


def test_album_poster_needed_when_missing(tmp_path):
    """Album poster needed when folder.jpg doesn't exist."""
    video = tmp_path / "test.mkv"
    video.write_bytes(b"")
    op = AlbumPosterOperation(config=load_config())
    assert op.is_needed(video, _make_mf()) is True


def test_album_poster_not_needed_when_stamp_matches(tmp_path):
    """Folder poster is up to date when folder.jpg carries the matching stamp."""
    from festival_organizer.poster import inject_poster_stamp

    video = tmp_path / "test.mkv"
    video.write_bytes(b"")
    folder_jpg = tmp_path / "folder.jpg"
    folder_jpg.write_bytes(b"\xff\xd8\xff\xd9")
    op = AlbumPosterOperation(config=load_config())
    mf = _make_mf()
    inject_poster_stamp(folder_jpg, op._expected_folder_stamp(mf, tmp_path))
    assert op.is_needed(video, mf) is False


def test_album_poster_needed_when_unstamped(tmp_path):
    """Existing folder.jpg with no stamp (pre-stamp libraries) regenerates once."""
    video = tmp_path / "test.mkv"
    video.write_bytes(b"")
    (tmp_path / "folder.jpg").write_bytes(b"\xff\xd8\xff\xd9")  # valid JPEG, no stamp
    op = AlbumPosterOperation(config=load_config())
    assert op.is_needed(video, _make_mf()) is True


def test_album_poster_needed_when_stamp_mismatch(tmp_path):
    """Folder poster regenerates when the rendered identity changed (stamp mismatch)."""
    from festival_organizer.poster import inject_poster_stamp

    video = tmp_path / "test.mkv"
    video.write_bytes(b"")
    folder_jpg = tmp_path / "folder.jpg"
    folder_jpg.write_bytes(b"\xff\xd8\xff\xd9")
    op = AlbumPosterOperation(config=load_config())
    inject_poster_stamp(
        folder_jpg, op._expected_folder_stamp(_make_mf(artist="Old Name"), tmp_path)
    )
    assert op.is_needed(video, _make_mf(artist="New Name")) is True


def test_album_poster_regenerates_on_version_bump(tmp_path, monkeypatch):
    """Bumping FOLDER_POSTER_VERSION invalidates existing folder-poster stamps."""
    from festival_organizer import poster as poster_mod
    from festival_organizer.poster import inject_poster_stamp

    video = tmp_path / "test.mkv"
    video.write_bytes(b"")
    folder_jpg = tmp_path / "folder.jpg"
    folder_jpg.write_bytes(b"\xff\xd8\xff\xd9")
    op = AlbumPosterOperation(config=load_config())
    mf = _make_mf()
    inject_poster_stamp(folder_jpg, op._expected_folder_stamp(mf, tmp_path))
    assert op.is_needed(video, mf) is False
    monkeypatch.setattr(
        poster_mod, "FOLDER_POSTER_VERSION", poster_mod.FOLDER_POSTER_VERSION + 1
    )
    assert op.is_needed(video, mf) is True


def test_album_poster_execute_parses_filenames(tmp_path):
    """Album poster execute() correctly passes config to parse_filename."""
    video = tmp_path / "2024 - Tomorrowland - Bicep.mkv"
    video.write_bytes(b"")
    (tmp_path / "2024 - Tomorrowland - Bicep-thumb.jpg").write_bytes(b"\xff\xd8")
    op = AlbumPosterOperation(config=load_config())
    mf = _make_mf(festival="Tomorrowland", artist="Bicep", year="2024")
    with patch(
        "festival_organizer.poster.generate_album_poster",
        side_effect=_stub_generate_album_poster,
    ):
        result = op.execute(video, mf)
    assert result.status == "done"


def test_album_poster_fanart_multi_artist_returns_none(tmp_path):
    """Fanart background skipped for multi-artist folders."""
    (tmp_path / "2024 - TML - Artist1.mkv").write_bytes(b"")
    (tmp_path / "2024 - TML - Artist2.mkv").write_bytes(b"")
    lib = tmp_path / "lib"
    lib.mkdir()
    op = AlbumPosterOperation(config=load_config(), library_root=lib)
    result = op._find_fanart_background(tmp_path, "Artist1")
    assert result is None


def test_album_poster_fanart_single_artist_finds_image(tmp_path):
    """Fanart background returned for single-artist folder."""
    (tmp_path / "2024 - TML - Bicep.mkv").write_bytes(b"")
    (tmp_path / "2024 - TML - Bicep WE2.mkv").write_bytes(b"")
    fanart = tmp_path / "artists" / "bicep" / "fanart.jpg"
    fanart.parent.mkdir(parents=True)
    fanart.write_bytes(b"\xff\xd8")
    op = AlbumPosterOperation(config=load_config(), library_root=tmp_path)
    with patch("festival_organizer.operations.paths.cache_dir", return_value=tmp_path):
        result = op._find_fanart_background(tmp_path, "Bicep")
    assert result == fanart


def test_album_poster_fanart_single_artist_dash_we(tmp_path):
    """Dash-separated WE suffix doesn't split artist detection."""
    (tmp_path / "2024 - TML - Bicep - WE1.mkv").write_bytes(b"")
    (tmp_path / "2024 - TML - Bicep - WE2.mkv").write_bytes(b"")
    fanart = tmp_path / "artists" / "bicep" / "fanart.jpg"
    fanart.parent.mkdir(parents=True)
    fanart.write_bytes(b"\xff\xd8")
    op = AlbumPosterOperation(config=load_config(), library_root=tmp_path)
    with patch("festival_organizer.operations.paths.cache_dir", return_value=tmp_path):
        result = op._find_fanart_background(tmp_path, "Bicep")
    assert result == fanart


def test_album_poster_dedup_same_folder(tmp_path):
    """Album poster skips second file in same folder after first completes."""
    video1 = tmp_path / "2024 - TML - Bicep - WE1.mkv"
    video2 = tmp_path / "2024 - TML - Bicep - WE2.mkv"
    video1.write_bytes(b"")
    video2.write_bytes(b"")
    op = AlbumPosterOperation(config=load_config(), force=True)
    mf = _make_mf(festival="TML", artist="Bicep", year="2024")
    # First file: needed
    assert op.is_needed(video1, mf) is True
    # Simulate execute completing
    with patch(
        "festival_organizer.poster.generate_album_poster",
        side_effect=_stub_generate_album_poster,
    ):
        op.execute(video1, mf)
    # Second file in same folder: not needed
    assert op.is_needed(video2, mf) is False


def test_album_poster_dedup_different_folders(tmp_path):
    """Album poster processes both files when in different folders."""
    folder1 = tmp_path / "Artist1"
    folder2 = tmp_path / "Artist2"
    folder1.mkdir()
    folder2.mkdir()
    video1 = folder1 / "2024 - TML - Artist1.mkv"
    video2 = folder2 / "2024 - TML - Artist2.mkv"
    video1.write_bytes(b"")
    video2.write_bytes(b"")
    op = AlbumPosterOperation(config=load_config(), force=True)
    mf1 = _make_mf(artist="Artist1")
    mf2 = _make_mf(artist="Artist2")
    with patch(
        "festival_organizer.poster.generate_album_poster",
        side_effect=_stub_generate_album_poster,
    ):
        op.execute(video1, mf1)
    # Different folder: still needed
    assert op.is_needed(video2, mf2) is True


def test_album_poster_type_from_artist_flat_layout():
    """artist_flat layout: {artist} -> artist poster type."""
    from festival_organizer.config import DEFAULT_CONFIG, Config

    config = Config(DEFAULT_CONFIG)
    config._data["default_layout"] = "artist_flat"
    op = AlbumPosterOperation(config=config)
    mf = _make_mf(place="Test", place_kind="festival")
    assert op._get_folder_poster_type(mf) == "artist"


def test_album_poster_type_from_place_flat_layout():
    """place_flat layout: {festival} -> festival poster type."""
    from festival_organizer.config import DEFAULT_CONFIG, Config

    config = Config(DEFAULT_CONFIG)
    config._data["default_layout"] = "place_flat"
    op = AlbumPosterOperation(config=config)
    mf = _make_mf(place="Tomorrowland", place_kind="festival")
    assert op._get_folder_poster_type(mf) == "festival"


def test_album_poster_type_nested_segments():
    """artist_nested layout: {artist}/{festival}/{year} -> per-segment types."""
    from festival_organizer.config import DEFAULT_CONFIG, Config

    config = Config(DEFAULT_CONFIG)
    config._data["default_layout"] = "artist_nested"
    op = AlbumPosterOperation(config=config)
    segments = op._get_layout_segments("festival_set")
    assert segments == ["artist", "festival", "year"]


def _stamp_type(folder_jpg: Path):
    from festival_organizer.poster import read_poster_stamp

    raw = read_poster_stamp(folder_jpg)
    return raw.decode().split("\x1f")[1] if raw else None


def test_album_poster_layout_levels_place_nested(tmp_path):
    """place_nested {place}/{year}/{artist}: each depth typed, parents tracked."""
    config = Config(DEFAULT_CONFIG)
    config._data["default_layout"] = "place_nested"
    artist = tmp_path / "EDC Las Vegas" / "2025" / "Tiesto"
    artist.mkdir(parents=True)
    video = artist / "2025 - EDC Las Vegas - Tiesto.mkv"
    video.write_bytes(b"")
    op = AlbumPosterOperation(config=config, library_root=tmp_path)
    mf = _make_mf(
        place="EDC Las Vegas", place_kind="festival", artist="Tiesto", year="2025"
    )
    assert [(f.name, t, p) for f, t, p in op._layout_levels(video, mf)] == [
        ("EDC Las Vegas", "festival", None),
        ("2025", "year", "festival"),
        ("Tiesto", "artist", "year"),
    ]


def test_album_poster_layout_levels_artist_nested(tmp_path):
    """artist_nested {artist}/{place}/{year}: year's parent is the place."""
    config = Config(DEFAULT_CONFIG)
    config._data["default_layout"] = "artist_nested"
    year = tmp_path / "Tiesto" / "EDC Las Vegas" / "2025"
    year.mkdir(parents=True)
    video = year / "2025 - EDC Las Vegas - Tiesto.mkv"
    video.write_bytes(b"")
    op = AlbumPosterOperation(config=config, library_root=tmp_path)
    mf = _make_mf(
        place="EDC Las Vegas", place_kind="festival", artist="Tiesto", year="2025"
    )
    assert [(f.name, t, p) for f, t, p in op._layout_levels(video, mf)] == [
        ("Tiesto", "artist", None),
        ("EDC Las Vegas", "festival", "artist"),
        ("2025", "year", "festival"),
    ]


def test_album_poster_generates_all_levels(tmp_path):
    """execute writes a stamped folder.jpg at every level with the right type."""
    config = Config(DEFAULT_CONFIG)
    config._data["default_layout"] = "place_nested"
    artist = tmp_path / "EDC Las Vegas" / "2025" / "Tiesto"
    artist.mkdir(parents=True)
    video = artist / "2025 - EDC Las Vegas - Tiesto.mkv"
    video.write_bytes(b"")
    op = AlbumPosterOperation(config=config, library_root=tmp_path)
    mf = _make_mf(
        place="EDC Las Vegas", place_kind="festival", artist="Tiesto", year="2025"
    )
    with patch(
        "festival_organizer.poster.generate_album_poster",
        side_effect=_stub_generate_album_poster,
    ):
        assert op.execute(video, mf).status == "done"
    levels = op._layout_levels(video, mf)
    assert [t for _, t, _ in levels] == ["festival", "year", "artist"]
    for folder, ptype, _ in levels:
        fj = folder / "folder.jpg"
        assert fj.exists(), f"missing {fj}"
        assert _stamp_type(fj) == ptype


def test_year_level_stamp_name_place_vs_artist():
    """Year folder is named/edition'd by its parent: place -> place+edition, artist -> artist."""
    op = AlbumPosterOperation(config=load_config())
    mf = _make_mf(place="EDC", artist="Tiesto", edition="Winter")
    assert op._level_stamp_fields("year", "festival", "2025", mf) == {
        "poster_type": "year",
        "name": "EDC",
        "year": "2025",
        "edition": "Winter",
    }
    assert op._level_stamp_fields("year", "artist", "2025", mf) == {
        "poster_type": "year",
        "name": "Tiesto",
        "year": "2025",
        "edition": "",
    }


def test_album_poster_regenerates_on_artwork_change(tmp_path, monkeypatch):
    """An artist folder poster regenerates when its DJ artwork changes (bg fingerprint)."""
    from festival_organizer.poster import inject_poster_stamp

    video = tmp_path / "test.mkv"
    video.write_bytes(b"")
    folder_jpg = tmp_path / "folder.jpg"
    folder_jpg.write_bytes(b"\xff\xd8\xff\xd9")
    art_dir = tmp_path / "art"
    art_dir.mkdir()
    (art_dir / "dj-artwork.jpg").write_bytes(b"x" * 100)
    monkeypatch.setattr(paths_mod, "artist_cache_dir", lambda key: art_dir)

    op = AlbumPosterOperation(
        config=load_config()
    )  # artist_flat default -> artist poster
    mf = _make_mf()
    inject_poster_stamp(folder_jpg, op._expected_folder_stamp(mf, tmp_path))
    assert op.is_needed(video, mf) is False

    # Refreshed artwork (different size) -> fingerprint changes -> regenerate.
    (art_dir / "dj-artwork.jpg").write_bytes(b"x" * 200)
    assert op.is_needed(video, mf) is True


def _deezer_config(enabled: bool = True, chain: list[str] | None = None) -> Config:
    from festival_organizer.config import DEFAULT_CONFIG

    data = {**DEFAULT_CONFIG, "deezer": {"enabled": enabled}}
    if chain is not None:
        data["poster_settings"] = {
            **DEFAULT_CONFIG["poster_settings"],
            "artist_background_priority": chain,
        }
    return Config(data)


def test_artist_chain_uses_deezer_before_dj_artwork(tmp_path):
    deezer_img = tmp_path / "deezer-artist.jpg"
    op = AlbumPosterOperation(_deezer_config())
    with (
        patch(
            "festival_organizer.operations.fetch_deezer_artwork",
            return_value=deezer_img,
        ),
        patch.object(op, "_find_dj_artwork", return_value=tmp_path / "dj.jpg"),
    ):
        bg, source = op._resolve_background(
            op._get_priority_chain_for_poster_type("artist"), tmp_path, _make_mf()
        )
    assert (bg, source) == (deezer_img, "deezer")


def test_artist_chain_falls_back_to_dj_artwork_without_deezer_photo(tmp_path):
    dj_img = tmp_path / "dj-artwork.jpg"
    op = AlbumPosterOperation(_deezer_config())
    with (
        patch("festival_organizer.operations.fetch_deezer_artwork", return_value=None),
        patch.object(op, "_find_dj_artwork", return_value=dj_img),
    ):
        bg, source = op._resolve_background(
            op._get_priority_chain_for_poster_type("artist"), tmp_path, _make_mf()
        )
    assert (bg, source) == (dj_img, "dj_artwork")


def test_deezer_lookup_uses_the_first_artist_and_its_spotify_link(
    tmp_path, monkeypatch
):
    monkeypatch.setattr(paths_mod, "artist_cache_dir", lambda key: tmp_path / key)
    dj_cache = MagicMock()
    dj_cache.spotify_url.side_effect = {"argy": "https://sp/argy"}.get
    op = AlbumPosterOperation(_deezer_config())
    mf = _make_mf(artist="Argy & Omnya")
    mf.artists = ["Argy", "Omnya"]
    mf.artist_slugs = ["argy", "omnya"]
    with (
        patch.object(Config, "dj_cache", dj_cache),
        patch("festival_organizer.operations.fetch_deezer_artwork") as fetch,
    ):
        op._try_background_source("deezer", tmp_path, mf)
    args, kwargs = fetch.call_args
    assert args[0] == "Argy"
    assert args[1].name == "deezer-artist.jpg"
    assert kwargs["spotify_url"] == "https://sp/argy"


def test_custom_chain_without_deezer_never_asks_deezer(tmp_path):
    op = AlbumPosterOperation(_deezer_config(chain=["dj_artwork", "gradient"]))
    with (
        patch("festival_organizer.operations.fetch_deezer_artwork") as fetch,
        patch.object(op, "_find_dj_artwork", return_value=None),
    ):
        op._resolve_background(
            op._get_priority_chain_for_poster_type("artist"), tmp_path, _make_mf()
        )
    fetch.assert_not_called()


def test_deezer_disabled_skips_the_source(tmp_path):
    op = AlbumPosterOperation(_deezer_config(enabled=False))
    with patch("festival_organizer.operations.fetch_deezer_artwork") as fetch:
        assert op._try_background_source("deezer", tmp_path, _make_mf()) is None
    fetch.assert_not_called()


def test_bg_fingerprint_follows_chain_order(tmp_path, monkeypatch):
    (tmp_path / "dj-artwork.jpg").write_bytes(b"d" * 10)
    (tmp_path / "deezer-artist.jpg").write_bytes(b"z" * 20)
    monkeypatch.setattr(paths_mod, "artist_cache_dir", lambda key: tmp_path)
    op = AlbumPosterOperation(_deezer_config())
    assert op._expected_bg_fingerprint("artist", _make_mf()).startswith(
        "deezer-artist.jpg:"
    )
    op = AlbumPosterOperation(_deezer_config(chain=["dj_artwork", "gradient"]))
    assert op._expected_bg_fingerprint("artist", _make_mf()).startswith(
        "dj-artwork.jpg:"
    )


def test_bg_fingerprint_empty_for_year():
    """Year folders render a gradient (no background image) -> no fingerprint overhead."""
    op = AlbumPosterOperation(config=load_config())
    assert op._expected_bg_fingerprint("year", _make_mf()) == ""


def test_album_poster_type_place_nested_segments():
    """place_nested: {festival}/{year}/{artist} -> per-segment types."""
    from festival_organizer.config import DEFAULT_CONFIG, Config

    config = Config(DEFAULT_CONFIG)
    config._data["default_layout"] = "place_nested"
    op = AlbumPosterOperation(config=config)
    segments = op._get_layout_segments("festival_set")
    assert segments == ["festival", "year", "artist"]


def test_album_poster_type_mixed_segment_place_wins():
    """Mixed segment {artist} - {place} -> place wins (higher priority)."""
    from festival_organizer.config import DEFAULT_CONFIG, Config

    config = Config(
        {
            **DEFAULT_CONFIG,
            "layouts": {
                **DEFAULT_CONFIG["layouts"],
                "custom": {"festival_set": "{artist} - {place}"},
            },
        }
    )
    config._data["default_layout"] = "custom"
    op = AlbumPosterOperation(config=config)
    mf = _make_mf(place="Tomorrowland", place_kind="festival")
    assert op._get_folder_poster_type(mf) == "festival"


def test_album_poster_segment_for_folder_depth(tmp_path):
    """Correct poster type at each folder depth in nested layout."""
    from festival_organizer.config import DEFAULT_CONFIG, Config

    config = Config(DEFAULT_CONFIG)
    config._data["default_layout"] = "artist_nested"
    op = AlbumPosterOperation(config=config, library_root=tmp_path)
    mf = _make_mf(place="Tomorrowland", place_kind="festival")
    # Template: {artist}/{festival}/{year}; the file lives at the deepest (year) folder.
    video = tmp_path / "Tiësto" / "Tomorrowland" / "2025" / "x.mkv"
    video.parent.mkdir(parents=True)
    video.write_bytes(b"")
    types = {f.name: t for f, t, _ in op._layout_levels(video, mf)}
    assert types["Tiësto"] == "artist"
    assert types["Tomorrowland"] == "festival"
    assert types["2025"] == "year"


def test_layout_levels_bounded_to_layout_depth(tmp_path):
    """Regression: the per-level walk is bounded by the layout depth, not by where
    a .cratedigger marker lives, so posters are never generated above the library."""
    config = Config(DEFAULT_CONFIG)
    config._data["default_layout"] = "place_nested"
    # File is nested under extra ancestors; library_root points far above them.
    video = tmp_path / "a" / "b" / "EDC Las Vegas" / "2025" / "Tiesto" / "x.mkv"
    video.parent.mkdir(parents=True)
    video.write_bytes(b"")
    op = AlbumPosterOperation(config=config, library_root=tmp_path)
    mf = _make_mf(
        place="EDC Las Vegas", place_kind="festival", artist="Tiesto", year="2025"
    )
    levels = op._layout_levels(video, mf)
    # Exactly the 3 layout folders; the "a"/"b" ancestors are never touched.
    assert [f.name for f, _, _ in levels] == ["EDC Las Vegas", "2025", "Tiesto"]
    assert [t for _, t, _ in levels] == ["festival", "year", "artist"]


def test_get_folder_poster_type_returns_festival_for_festival_kind():
    """place_kind='festival' on a place_flat layout yields 'festival' poster type."""
    from festival_organizer.config import DEFAULT_CONFIG, Config

    config = Config(DEFAULT_CONFIG)
    config._data["default_layout"] = "place_flat"
    op = AlbumPosterOperation(config=config)
    mf = _make_mf(place="Tomorrowland", place_kind="festival")
    assert op._get_folder_poster_type(mf) == "festival"


def test_get_folder_poster_type_returns_festival_for_venue_kind():
    """place_kind='venue' still routes through the festival poster pipeline."""
    from festival_organizer.config import DEFAULT_CONFIG, Config

    config = Config(DEFAULT_CONFIG)
    config._data["default_layout"] = "place_flat"
    op = AlbumPosterOperation(config=config)
    mf = _make_mf(place="Printworks", place_kind="venue")
    assert op._get_folder_poster_type(mf) == "festival"


def test_get_folder_poster_type_returns_festival_for_location_kind():
    """place_kind='location' still routes through the festival poster pipeline."""
    from festival_organizer.config import DEFAULT_CONFIG, Config

    config = Config(DEFAULT_CONFIG)
    config._data["default_layout"] = "place_flat"
    op = AlbumPosterOperation(config=config)
    mf = _make_mf(place="Some Bar, Berlin", place_kind="location")
    assert op._get_folder_poster_type(mf) == "festival"


def test_get_folder_poster_type_returns_artist_for_artist_fallback():
    """place_kind='artist' overrides the layout's place segment to 'artist' poster type."""
    from festival_organizer.config import DEFAULT_CONFIG, Config

    config = Config(DEFAULT_CONFIG)
    config._data["default_layout"] = "place_flat"
    op = AlbumPosterOperation(config=config)
    mf = _make_mf(place="Fred again..", place_kind="artist")
    assert op._get_folder_poster_type(mf) == "artist"


def test_priority_chain_uses_place_background_priority():
    """The poster pipeline reads place_background_priority for festival/place posters."""
    cfg = load_config()
    op = AlbumPosterOperation(cfg, library_root=Path("/tmp"))
    chain = op._get_priority_chain_for_poster_type("festival")
    assert chain == ["curated_logo", "gradient"]


def test_priority_chain_artist_returns_artist_chain():
    """Artist poster_type uses artist_background_priority."""
    cfg = load_config()
    op = AlbumPosterOperation(cfg, library_root=Path("/tmp"))
    chain = op._get_priority_chain_for_poster_type("artist")
    assert chain == ["deezer", "dj_artwork", "fanart_tv", "gradient"]


def test_priority_chain_year_returns_year_chain():
    """Year poster_type uses year_background_priority."""
    cfg = load_config()
    op = AlbumPosterOperation(cfg, library_root=Path("/tmp"))
    chain = op._get_priority_chain_for_poster_type("year")
    assert chain == ["gradient"]


def test_album_poster_hero_text_uses_mf_place(tmp_path):
    """Album poster hero/festival slot equals mf.place, regardless of place_kind."""
    from festival_organizer.config import DEFAULT_CONFIG, Config

    config = Config(DEFAULT_CONFIG)
    config._data["default_layout"] = "place_flat"
    folder = tmp_path / "Alexandra Palace"
    folder.mkdir()
    video = folder / "2024 - Alexandra Palace - Fred again...mkv"
    video.write_bytes(b"")
    op = AlbumPosterOperation(config=config, force=True)
    mf = _make_mf(
        festival="",
        artist="Fred again..",
        place="Alexandra Palace",
        place_kind="venue",
        year="2024",
    )
    with patch("festival_organizer.poster.generate_edition_poster") as gen:
        op.execute(video, mf)
    assert gen.call_args.kwargs["name"] == "Alexandra Palace"


def test_album_poster_color_lookup_uses_canonical_place(tmp_path):
    """Brand color lookup keys on mf.place, not mf.festival."""
    from festival_organizer.config import DEFAULT_CONFIG, Config

    config = Config(
        {
            **DEFAULT_CONFIG,
            "default_layout": "place_flat",
            "place_config": {"Tomorrowland": {"color": "#9B1B5A"}},
        }
    )
    folder = tmp_path / "Tomorrowland"
    folder.mkdir()
    video = folder / "2024 - Tomorrowland - Tiesto.mkv"
    video.write_bytes(b"")
    op = AlbumPosterOperation(config=config, force=True)
    mf = _make_mf(
        festival="",
        artist="Tiesto",
        place="Tomorrowland",
        place_kind="festival",
        year="2024",
    )
    with patch("festival_organizer.poster.generate_edition_poster") as gen:
        with patch(
            "festival_organizer.poster._hex_to_rgb", return_value=(0x9B, 0x1B, 0x5A)
        ) as hexer:
            op.execute(video, mf)
    hexer.assert_called_with("#9B1B5A")
    assert gen.call_args.kwargs["brand_color"] == (0x9B, 0x1B, 0x5A)


def test_set_poster_subline_skipped_when_venue_is_place(tmp_path):
    """When place_kind=venue, the venue is in the festival slot, so the subline must not repeat it."""
    video = tmp_path / "test.mkv"
    video.write_bytes(b"")
    (tmp_path / "test-thumb.jpg").write_bytes(b"\xff\xd8")
    mf = _make_mf(
        festival="",
        artist="Fred again..",
        venue="Printworks",
        place="Printworks",
        place_kind="venue",
        title="irrelevant",
    )
    with patch("festival_organizer.poster.generate_set_poster") as gen:
        PosterOperation(load_config()).execute(video, mf)
    kwargs = gen.call_args.kwargs
    assert kwargs["festival"] == "Printworks"
    assert kwargs["venue"] == ""


def test_album_poster_config_priority_defaults():
    """Default poster settings have correct priority chains."""
    from festival_organizer.config import DEFAULT_CONFIG, Config

    config = Config(DEFAULT_CONFIG)
    ps = config.poster_settings
    assert ps["artist_background_priority"] == [
        "deezer",
        "spotify",
        "dj_artwork",
        "fanart_tv",
        "gradient",
    ]
    assert ps["place_background_priority"] == ["curated_logo", "gradient"]
    assert ps["year_background_priority"] == ["gradient"]


def test_album_poster_execute_uses_layout_based_type(tmp_path):
    """Execute uses layout template to determine poster type, not folder scanning."""
    from festival_organizer.config import DEFAULT_CONFIG, Config

    # artist_flat layout — should always be "artist" type regardless of folder contents
    config = Config(DEFAULT_CONFIG)
    config._data["default_layout"] = "artist_flat"
    lib = tmp_path / "lib"
    (lib / ".cratedigger").mkdir(parents=True)

    # Create a folder with multiple different "artists" in filenames
    # Old code would detect multi-artist → festival style
    # New code should use layout template → artist style
    folder = lib / "Tiësto"
    folder.mkdir()
    (folder / "2024 - AMF - Tiësto.mkv").write_bytes(b"")
    (folder / "2024 - AMF - Tiësto-thumb.jpg").write_bytes(b"\xff\xd8")
    video = folder / "2024 - AMF - Tiësto.mkv"

    op = AlbumPosterOperation(config=config, library_root=lib, force=True)
    mf = _make_mf(artist="Tiësto", festival="AMF", year="2024")

    with patch("festival_organizer.poster.generate_album_poster") as mock_gen:
        op.execute(video, mf)
        # hero_text should be the artist (artist-type poster)
        call_kwargs = mock_gen.call_args
        assert call_kwargs is not None
        _, kwargs = call_kwargs
        assert kwargs.get("hero_text") == "Tiësto"


def _festival_folder(tmp_path):
    """A festival folder with two sets, and what draws its poster."""
    config = Config(DEFAULT_CONFIG)
    config._data["default_layout"] = "place_flat"
    config._data["place_config"] = {"Tomorrowland": {"editions": {"Winter": {}}}}
    folder = tmp_path / "Tomorrowland Winter"
    folder.mkdir()
    for name, color in (("2024 - A", "blue"), ("2025 - B - Mainstage", "red")):
        (folder / f"{name}.mkv").write_bytes(b"")
        Image.new("RGB", (320, 180), color).save(folder / f"{name}-thumb.jpg")
    mf = _make_mf(place="Tomorrowland", place_kind="festival", edition="Winter")
    op = AlbumPosterOperation(config=config, library_root=tmp_path)
    return op, folder / "2024 - A.mkv", mf


def test_festival_folder_poster_shows_the_name_and_a_main_stage_photo(tmp_path):
    op, video, mf = _festival_folder(tmp_path)
    with patch(
        "festival_organizer.poster.generate_edition_poster",
        side_effect=_stub_generate_album_poster,
    ) as gen:
        assert op.execute(video, mf).status == "done"
    kwargs = gen.call_args.kwargs
    assert (kwargs["name"], kwargs["year"]) == ("Tomorrowland Winter", "")
    assert kwargs["logo"] is None
    photo = video.with_name("2025 - B - Mainstage-thumb.jpg")
    assert kwargs["photo"] == photo.read_bytes()


def test_festival_folder_poster_uses_the_logo_instead_of_a_photo(tmp_path):
    op, video, mf = _festival_folder(tmp_path)
    logo = tmp_path / "logo.png"
    logo.write_bytes(b"logo")
    with (
        patch.object(op, "_find_curated_logo", return_value=logo),
        patch(
            "festival_organizer.poster.generate_edition_poster",
            side_effect=_stub_generate_album_poster,
        ) as gen,
    ):
        assert op.execute(video, mf).status == "done"
    kwargs = gen.call_args.kwargs
    assert (kwargs["logo"], kwargs["photo"]) == (b"logo", None)


def test_festival_folder_poster_is_redrawn_only_when_needed(tmp_path, monkeypatch):
    from festival_organizer import poster as poster_mod

    op, video, mf = _festival_folder(tmp_path)

    def needed():
        # The operation remembers finished folders for the rest of its run.
        op._completed_folders.clear()
        return op.is_needed(video, mf)

    assert op.execute(video, mf).status == "done"
    assert not needed()
    Image.new("RGB", (320, 180), "green").save(video.with_name("2023 - C-thumb.jpg"))
    assert not needed(), "one more set"
    for thumb in video.parent.glob("*-thumb.jpg"):
        thumb.unlink()
    assert needed(), "from a photo to none"
    assert op.execute(video, mf).status == "done"
    assert not needed()
    monkeypatch.setattr(poster_mod, "FESTIVAL_POSTER_VERSION", "next")
    assert needed(), "a new design"


def test_a_new_festival_design_leaves_other_folder_posters_alone(monkeypatch):
    from festival_organizer import poster as poster_mod

    def stamps():
        return [
            poster_mod.build_folder_stamp(
                poster_type=kind, name="N", year="", edition=""
            )
            for kind in ("artist", "year", "festival")
        ]

    before = stamps()
    monkeypatch.setattr(poster_mod, "FESTIVAL_POSTER_VERSION", "next")
    after = stamps()
    assert after[:2] == before[:2] and after[2] != before[2]


def test_album_poster_warms_caches_for_unused_sources(tmp_path):
    """Album poster warms fanart_tv and DJ artwork caches even for festival layout."""
    from festival_organizer.config import DEFAULT_CONFIG, Config

    config = Config(DEFAULT_CONFIG)
    config._data["default_layout"] = "place_flat"
    lib = tmp_path / "lib"
    (lib / ".cratedigger").mkdir(parents=True)

    folder = lib / "Tomorrowland"
    folder.mkdir()
    (folder / "2024 - Tomorrowland - Tiesto.mkv").write_bytes(b"")
    video = folder / "2024 - Tomorrowland - Tiesto.mkv"

    op = AlbumPosterOperation(config=config, library_root=lib, force=True)
    mf = _make_mf(artist="Tiesto", festival="Tomorrowland", year="2024")

    with patch(
        "festival_organizer.poster.generate_album_poster",
        side_effect=_stub_generate_album_poster,
    ):
        with patch.object(
            op, "_try_background_source", wraps=op._try_background_source
        ) as mock_try:
            with patch.object(op, "_warm_dj_artwork_cache") as mock_warm:
                op.execute(video, mf)

    # Festival priority is [curated_logo, gradient]; fanart_tv should be
    # called via _try_background_source, DJ artwork via _warm_dj_artwork_cache
    called_sources = [call.args[0] for call in mock_try.call_args_list]
    assert "fanart_tv" in called_sources
    mock_warm.assert_called_once_with(folder)


def test_keyboard_interrupt_propagates_from_nfo(tmp_path):
    """KeyboardInterrupt during NFO generation propagates, not swallowed."""
    import pytest

    video = tmp_path / "test.mkv"
    video.write_bytes(b"")
    mf = _make_mf()
    op = NfoOperation(load_config())

    with patch("festival_organizer.nfo.generate_nfo", side_effect=KeyboardInterrupt):
        with pytest.raises(KeyboardInterrupt):
            op.execute(video, mf)


# --- Sidecar move tests (Issue 2.4) ---


_SV81619 = "https://www.1001tracklists.com/tracklist/sv81619/alesso-mainstage.html"


def _organize_onto_existing(tmp_path: Path, existing_meta: dict):
    """Organize a set onto a target name another file already holds."""
    incoming = tmp_path / "incoming"
    incoming.mkdir()
    source = incoming / "set.mkv"
    source.write_bytes(b"second recording")
    target = tmp_path / "Alesso" / "set.mkv"
    target.parent.mkdir()
    target.write_bytes(b"first recording")
    op = OrganizeOperation(target=target)
    with patch(
        "festival_organizer.operations.extract_metadata", return_value=existing_meta
    ):
        result = op.execute(source, _make_mf(tracklists_url=_SV81619))
    return result, source, target


def test_organize_leaves_a_second_recording_of_the_same_set_in_place(tmp_path):
    """A file whose 1001TL set is already at the target is not placed beside it."""
    result, source, target = _organize_onto_existing(
        tmp_path, {"tracklists_id": "sv81619"}
    )

    assert result.status == "skipped"
    assert result.detail == "same 1001TL set already in library"
    assert source.read_bytes() == b"second recording"
    assert target.read_bytes() == b"first recording"
    assert not (target.parent / "set (1).mkv").exists()


def test_organize_matches_an_existing_file_tagged_with_only_the_url(tmp_path):
    result, source, _ = _organize_onto_existing(
        tmp_path,
        {"tracklists_url": "https://www.1001tracklists.com/tracklist/sv81619/"},
    )
    assert result.status == "skipped"
    assert source.exists()


def test_organize_still_suffixes_a_different_set_with_the_same_name(tmp_path):
    result, source, target = _organize_onto_existing(
        tmp_path, {"tracklists_id": "2wrmg6f1"}
    )
    assert result.status == "done"
    assert (target.parent / "set (1).mkv").read_bytes() == b"second recording"
    assert not source.exists()


def test_organize_still_suffixes_when_the_existing_file_is_unidentified(tmp_path):
    result, _, target = _organize_onto_existing(tmp_path, {})
    assert result.status == "done"
    assert (target.parent / "set (1).mkv").exists()


def test_organize_moves_nfo_sidecar(tmp_path):
    """Organize moves .nfo sidecar along with the video."""
    src = tmp_path / "src"
    dst = tmp_path / "dst"
    src.mkdir()
    dst.mkdir()
    video = src / "2024 - AMF - Tiësto.mkv"
    video.write_bytes(b"video")
    nfo = src / "2024 - AMF - Tiësto.nfo"
    nfo.write_text("<nfo/>")

    target = dst / "Tiësto - AMF - 2024.mkv"
    op = OrganizeOperation(target=target)
    result = op.execute(video, _make_mf())

    assert result.status == "done"
    # Video moved
    assert target.exists()
    assert not video.exists()
    # NFO sidecar moved and renamed to match new stem
    assert (dst / "Tiësto - AMF - 2024.nfo").exists()
    assert not nfo.exists()


def test_organize_moves_dash_suffixed_sidecars(tmp_path):
    """Organize moves -poster.jpg and -thumb.jpg sidecars."""
    src = tmp_path / "src"
    dst = tmp_path / "dst"
    src.mkdir()
    dst.mkdir()
    video = src / "2024 - AMF - Tiësto.mkv"
    video.write_bytes(b"video")
    poster = src / "2024 - AMF - Tiësto-poster.jpg"
    poster.write_bytes(b"\xff\xd8poster")
    thumb = src / "2024 - AMF - Tiësto-thumb.jpg"
    thumb.write_bytes(b"\xff\xd8thumb")

    target = dst / "Tiësto - AMF - 2024.mkv"
    op = OrganizeOperation(target=target)
    result = op.execute(video, _make_mf())

    assert result.status == "done"
    assert (dst / "Tiësto - AMF - 2024-poster.jpg").exists()
    assert (dst / "Tiësto - AMF - 2024-thumb.jpg").exists()
    assert not poster.exists()
    assert not thumb.exists()


def test_organize_moves_subtitle_sidecars(tmp_path):
    """Organize moves .srt, .ass, .sub, .idx subtitle sidecars."""
    src = tmp_path / "src"
    dst = tmp_path / "dst"
    src.mkdir()
    dst.mkdir()
    video = src / "set.mkv"
    video.write_bytes(b"video")
    for ext in (".srt", ".ass", ".sub", ".idx"):
        (src / f"set{ext}").write_text("subtitle")

    target = dst / "set.mkv"
    op = OrganizeOperation(target=target)
    result = op.execute(video, _make_mf())

    assert result.status == "done"
    for ext in (".srt", ".ass", ".sub", ".idx"):
        assert (dst / f"set{ext}").exists()
        assert not (src / f"set{ext}").exists()


def test_organize_does_not_move_folder_level_files(tmp_path):
    """Organize does NOT move folder.jpg, fanart.jpg."""
    src = tmp_path / "src"
    dst = tmp_path / "dst"
    src.mkdir()
    dst.mkdir()
    video = src / "set.mkv"
    video.write_bytes(b"video")
    # Folder-level files that must stay
    (src / "folder.jpg").write_bytes(b"\xff\xd8")
    (src / "fanart.jpg").write_bytes(b"\xff\xd8")
    # Also a real sidecar that should move
    (src / "set.nfo").write_text("<nfo/>")

    target = dst / "set.mkv"
    op = OrganizeOperation(target=target)
    op.execute(video, _make_mf())

    # Folder-level files must remain
    assert (src / "folder.jpg").exists()
    assert (src / "fanart.jpg").exists()
    # Sidecar should have moved
    assert (dst / "set.nfo").exists()


def test_organize_does_not_move_unrelated_files(tmp_path):
    """Organize does not move files with a different stem."""
    src = tmp_path / "src"
    dst = tmp_path / "dst"
    src.mkdir()
    dst.mkdir()
    video = src / "set1.mkv"
    video.write_bytes(b"video")
    # Unrelated file with different stem
    (src / "set2.nfo").write_text("<nfo/>")
    (src / "set2-poster.jpg").write_bytes(b"\xff\xd8")

    target = dst / "set1.mkv"
    op = OrganizeOperation(target=target)
    op.execute(video, _make_mf())

    # Unrelated files must remain
    assert (src / "set2.nfo").exists()
    assert (src / "set2-poster.jpg").exists()


def test_organize_copy_copies_sidecars(tmp_path):
    """Organize with action=copy copies sidecars instead of moving."""
    src = tmp_path / "src"
    dst = tmp_path / "dst"
    src.mkdir()
    dst.mkdir()
    video = src / "set.mkv"
    video.write_bytes(b"video")
    nfo = src / "set.nfo"
    nfo.write_text("<nfo/>")

    target = dst / "set.mkv"
    op = OrganizeOperation(target=target, action="copy")
    result = op.execute(video, _make_mf())

    assert result.status == "done"
    # Both source and destination should exist for copy
    assert video.exists()
    assert nfo.exists()
    assert (dst / "set.nfo").exists()


def test_organize_rename_moves_sidecars(tmp_path):
    """Organize with action=rename also moves sidecars."""
    src = tmp_path / "src"
    video = src / "old.mkv"
    src.mkdir()
    video.write_bytes(b"video")
    (src / "old.nfo").write_text("<nfo/>")
    (src / "old-poster.jpg").write_bytes(b"\xff\xd8")

    target = src / "new.mkv"
    op = OrganizeOperation(target=target, action="rename")
    result = op.execute(video, _make_mf())

    assert result.status == "done"
    assert (src / "new.nfo").exists()
    assert (src / "new-poster.jpg").exists()
    assert not (src / "old.nfo").exists()
    assert not (src / "old-poster.jpg").exists()


def test_organize_sidecar_stem_rename(tmp_path):
    """Sidecars get renamed from old stem to new stem when filename template changes."""
    src = tmp_path / "src"
    dst = tmp_path / "dst"
    src.mkdir()
    dst.mkdir()
    video = src / "2024 - AMF - Tiësto.mkv"
    video.write_bytes(b"video")
    (src / "2024 - AMF - Tiësto.nfo").write_text("<nfo/>")
    (src / "2024 - AMF - Tiësto-poster.jpg").write_bytes(b"\xff\xd8")

    target = dst / "Tiësto - AMF - 2024.mkv"
    op = OrganizeOperation(target=target)
    op.execute(video, _make_mf())

    # Sidecars should use the new stem
    assert (dst / "Tiësto - AMF - 2024.nfo").exists()
    assert (dst / "Tiësto - AMF - 2024-poster.jpg").exists()
    # Old files gone
    assert not (src / "2024 - AMF - Tiësto.nfo").exists()
    assert not (src / "2024 - AMF - Tiësto-poster.jpg").exists()


# --- Artist artwork URLs: recorded by FanartOperation, tagged by TagsOperation ---


def _fanart_config() -> Config:
    return Config(
        {
            **DEFAULT_CONFIG,
            "fanart": {"enabled": True, "project_api_key": "test-key"},
        }
    )


def _artist_dir(config: Config, name: str) -> Path:
    return paths_mod.artist_cache_dir(
        paths_mod.artist_cache_folder_key(name, dj_cache=config.dj_cache)
    )


_FANART_DATA = {
    "hdmusiclogo": [{"url": "https://fanart.tv/logo.png", "likes": "5", "lang": "en"}],
    "artistbackground": [{"url": "https://fanart.tv/bg.jpg", "likes": "3"}],
}


def _run_fanart(op: FanartOperation, video: Path, mf: MediaFile, data) -> None:
    with (
        patch(
            "festival_organizer.fanart.download_artist_images",
            return_value=(True, True),
        ),
        patch("festival_organizer.operations.lookup_mbid", return_value="mbid-123"),
        patch("festival_organizer.fanart.fetch_artist_images", return_value=data),
    ):
        op.execute(video, mf)


def _tagged_urls(config: Config, video: Path, mf: MediaFile) -> tuple[str, str]:
    """Run TagsOperation and return the URLs embed_tags was handed."""
    seen: dict[str, str] = {}

    def fake_embed(media_file, path):
        seen["fanart"] = media_file.fanart_url
        seen["clearlogo"] = media_file.clearlogo_url
        return "done"

    with patch("festival_organizer.embed_tags.embed_tags", side_effect=fake_embed):
        TagsOperation(config).execute(video, mf)
    return seen["fanart"], seen["clearlogo"]


def test_fanart_op_records_picked_urls_in_artist_cache(tmp_path):
    config = _fanart_config()
    _run_fanart(
        FanartOperation(config, tmp_path),
        tmp_path / "a.mkv",
        _make_mf(artist="Hardwell"),
        _FANART_DATA,
    )
    assert load_artwork_urls(_artist_dir(config, "Hardwell")) == (
        "https://fanart.tv/bg.jpg",
        "https://fanart.tv/logo.png",
    )


def test_fanart_op_is_done_when_it_only_recorded_urls(tmp_path):
    config = _fanart_config()
    with (
        patch(
            "festival_organizer.fanart.download_artist_images",
            return_value=(False, False),
        ),
        patch("festival_organizer.operations.lookup_mbid", return_value="mbid-123"),
        patch("festival_organizer.fanart.fetch_artist_images") as fetch,
    ):
        for data, status in ((_FANART_DATA, "done"), (None, "skipped")):
            fetch.return_value = data
            op = FanartOperation(config, tmp_path)
            result = op.execute(tmp_path / "a.mkv", _make_mf(artist="Hardwell"))
            assert result.status == status


def test_fanart_op_records_an_artist_fanart_tv_does_not_know(tmp_path):
    config = _fanart_config()
    _run_fanart(
        FanartOperation(config, tmp_path),
        tmp_path / "a.mkv",
        _make_mf(artist="Hardwell"),
        None,
    )
    assert load_artwork_urls(_artist_dir(config, "Hardwell")) == ("", "")


def _fresh_images(config: Config, name: str) -> Path:
    d = _artist_dir(config, name)
    d.mkdir(parents=True, exist_ok=True)
    (d / "clearlogo.png").write_bytes(b"x")
    (d / "fanart.jpg").write_bytes(b"x")
    return d


def test_fanart_op_needed_when_images_are_cached_but_urls_are_not(tmp_path):
    """Caches from before the URL record existed get it on the next run."""
    config = _fanart_config()
    _fresh_images(config, "Hardwell")
    op = FanartOperation(config, tmp_path)
    assert op.is_needed(tmp_path / "a.mkv", _make_mf(artist="Hardwell")) is True


def test_tags_op_tags_recorded_urls_on_a_file_with_none(tmp_path):
    config = _fanart_config()
    save_artwork_urls(
        _artist_dir(config, "Hardwell"),
        "https://fanart.tv/bg.jpg",
        "https://fanart.tv/logo.png",
    )
    urls = _tagged_urls(config, tmp_path / "a.mkv", _make_mf(artist="Hardwell"))
    assert urls == ("https://fanart.tv/bg.jpg", "https://fanart.tv/logo.png")


def test_tags_op_keeps_urls_the_file_already_carries(tmp_path):
    config = _fanart_config()
    save_artwork_urls(
        _artist_dir(config, "Hardwell"), "https://new/bg.jpg", "https://new/logo.png"
    )
    mf = _make_mf(
        artist="Hardwell",
        fanart_url="https://old/bg.jpg",
        clearlogo_url="https://old/logo.png",
    )
    assert _tagged_urls(config, tmp_path / "a.mkv", mf) == (
        "https://old/bg.jpg",
        "https://old/logo.png",
    )


def test_tags_op_takes_each_url_from_the_first_artist_that_has_one(tmp_path):
    config = _fanart_config()
    save_artwork_urls(_artist_dir(config, "Argy"), "", "https://argy/logo.png")
    save_artwork_urls(
        _artist_dir(config, "Anyma"), "https://anyma/bg.jpg", "https://anyma/logo.png"
    )
    mf = _make_mf(artist="Argy & Anyma")
    assert _tagged_urls(config, tmp_path / "a.mkv", mf) == (
        "https://anyma/bg.jpg",
        "https://argy/logo.png",
    )


def test_second_file_of_an_artist_in_one_run_gets_the_urls(tmp_path):
    """The fanart lookup runs once per artist per run; every file is still tagged."""
    config = _fanart_config()
    op = FanartOperation(config, tmp_path)
    first, second = _make_mf(artist="Hardwell"), _make_mf(artist="Hardwell")
    _run_fanart(op, tmp_path / "a.mkv", first, _FANART_DATA)

    assert op.is_needed(tmp_path / "b.mkv", second) is False
    assert _tagged_urls(config, tmp_path / "b.mkv", second) == (
        "https://fanart.tv/bg.jpg",
        "https://fanart.tv/logo.png",
    )


def test_fanart_op_looks_artists_up_by_their_spotify_link(tmp_path):
    """Each artist's MBID lookup gets the Spotify page of the slug beside it."""
    config = Config(
        {
            **DEFAULT_CONFIG,
            "fanart": {"enabled": True, "project_api_key": "test-key"},
        }
    )
    lib = tmp_path / "lib"
    lib.mkdir()
    mf = _make_mf(artist="Argy & Anyma")
    mf.artists = ["Argy", "Anyma"]
    mf.artist_slugs = ["argy", "anyma"]
    dj_cache = MagicMock()
    dj_cache.spotify_url.side_effect = {"argy": "https://sp/argy"}.get
    seen: dict[str, str] = {}

    def fake_lookup(name, cache, overrides=None, spotify_url=""):
        seen[name] = spotify_url
        return None

    with (
        patch.object(Config, "dj_cache", dj_cache),
        patch("festival_organizer.operations.lookup_mbid", side_effect=fake_lookup),
        patch(
            "festival_organizer.fanart.download_artist_images",
            return_value=(False, False),
        ),
    ):
        FanartOperation(config, lib).execute(tmp_path / "set.mkv", mf)

    assert seen == {"Argy": "https://sp/argy", "Anyma": ""}


def test_fanart_op_honours_the_mbid_override_file(tmp_path):
    """A pin in artist_mbids.json applies to artist images too, as documented."""
    config = Config(
        {
            **DEFAULT_CONFIG,
            "fanart": {"enabled": True, "project_api_key": "test-key"},
        }
    )
    lib = tmp_path / "lib"
    lib.mkdir()
    pinned = MagicMock()
    seen = []

    def fake_lookup(name, cache, overrides=None, spotify_url=""):
        seen.append(overrides)
        return None

    with (
        patch("festival_organizer.fanart.ArtistMbidOverrides", return_value=pinned),
        patch("festival_organizer.operations.lookup_mbid", side_effect=fake_lookup),
        patch(
            "festival_organizer.fanart.download_artist_images",
            return_value=(False, False),
        ),
    ):
        FanartOperation(config, lib).execute(
            tmp_path / "set.mkv", _make_mf(artist="Argy")
        )

    assert seen == [pinned]


def test_artist_dir_uses_global_cache(tmp_path):
    """Artist artwork directory resolves under the user cache_dir(), not library root."""
    lib = tmp_path / "lib"
    lib.mkdir()
    cache_root = tmp_path / "cache"
    cache_root.mkdir()

    config = Config(
        {
            **DEFAULT_CONFIG,
            "fanart": {"enabled": True, "project_api_key": "test-key"},
        }
    )
    op = FanartOperation(config, lib)
    with patch(
        "festival_organizer.operations.paths.cache_dir", return_value=cache_root
    ):
        result = op._artist_dir("Tiesto")

    assert str(cache_root) in str(result)
    assert str(lib) not in str(result)
    assert result == cache_root / "artists" / "Tiesto"


def test_artist_cache_dir_joins_folder_key():
    """paths.artist_cache_dir joins a canonical folder key under cache_dir()/artists."""
    from festival_organizer import paths

    result = paths.artist_cache_dir("tiesto")
    assert result == paths.cache_dir() / "artists" / "tiesto"

    result = paths.artist_cache_dir("arminvanbuuren")
    assert result == paths.cache_dir() / "artists" / "arminvanbuuren"


# --- AlbumPosterOperation DJ artwork fallback via tracklist URL ---


def test_album_poster_dj_artwork_fallback_from_tracklist(tmp_path):
    """When dj_artwork_url is empty but tracklists_url exists, fetch DJ artwork from tracklist page."""
    config = Config(
        {
            **DEFAULT_CONFIG,
            "tracklists": {"email": "test@test.com", "password": "pw"},
        }
    )
    lib = tmp_path / "lib"
    lib.mkdir()

    folder = tmp_path / "artist"
    folder.mkdir()
    video = folder / "set.mkv"
    video.write_bytes(b"")

    # MediaFile with tracklists_url but no dj_artwork_url
    mf = _make_mf(
        tracklists_url="https://www.1001tracklists.com/tracklist/abc123/",
        dj_artwork_url="",
    )

    op = AlbumPosterOperation(config=config, library_root=lib)

    page = '<h1><a href="/dj/martingarrix/">MG</a> @ X</h1>'

    # Mock analyse_file to return our mf (with tracklists_url, no dj_artwork_url)
    with patch("festival_organizer.analyzer.analyse_file", return_value=mf):
        with patch("festival_organizer.tracklists.api.TracklistSession") as MockSession:
            api_instance = MockSession.return_value
            api_instance.login.return_value = None
            api_instance.fetch_tracklist_page.return_value = ("https://x", page)
            api_instance._fetch_dj_profile.return_value = {
                "artwork_url": "https://cdn.1001tracklists.com/images/dj/martingarrix.jpg",
                "aliases": [],
                "member_of": [],
            }
            with patch.object(
                op, "_download_dj_artwork", return_value=Path("/tmp/cached.jpg")
            ):
                result = op._find_dj_artwork(folder)

    assert result is not None


def test_dj_artwork_fallback_stops_after_a_block(tmp_path, monkeypatch):
    """Each lookup signs in anew, so a block would otherwise be waited out every time."""
    from festival_organizer.tracklists.api import RateLimitError

    config = Config(DEFAULT_CONFIG)
    monkeypatch.setattr(Config, "tracklists_credentials", ("a", "b"))
    op = AlbumPosterOperation(config=config, library_root=tmp_path)
    with patch("festival_organizer.tracklists.api.TracklistSession") as session:
        session.return_value.login.side_effect = RateLimitError("refused")
        for _ in range(3):
            assert op._fetch_dj_artwork_from_tracklist("https://x", "A") is None
    assert session.call_count == 1


def test_album_poster_dj_artwork_fallback_no_credentials(tmp_path):
    """Without credentials, fallback returns None (no crash)."""
    config = Config(DEFAULT_CONFIG)  # No tracklists credentials
    lib = tmp_path / "lib"
    lib.mkdir()

    folder = tmp_path / "artist"
    folder.mkdir()
    video = folder / "set.mkv"
    video.write_bytes(b"")

    mf = _make_mf(
        tracklists_url="https://www.1001tracklists.com/tracklist/abc123/",
        dj_artwork_url="",
    )

    op = AlbumPosterOperation(config=config, library_root=lib)

    # Mock analyse_file to return our mf
    with patch("festival_organizer.analyzer.analyse_file", return_value=mf):
        result = op._find_dj_artwork(folder)

    # Should return None (no credentials, no dj_artwork_url)
    assert result is None


# --- Curated logo tests ---


def test_find_curated_logo_library_level(tmp_path):
    """Curated logo found at library .cratedigger/places/{Name}/logo.png."""
    config = Config(DEFAULT_CONFIG)
    config._data["place_aliases"] = {"Tomorrowland": ["TML", "Tomorrowland Belgium"]}
    lib = tmp_path / "lib"
    logo_dir = lib / ".cratedigger" / "places" / "Tomorrowland"
    logo_dir.mkdir(parents=True)
    logo_file = logo_dir / "logo.png"
    logo_file.write_bytes(b"\x89PNG")

    op = AlbumPosterOperation(config=config, library_root=lib)
    result = op._find_curated_logo("Tomorrowland")
    assert result == logo_file


def test_find_curated_logo_alias_resolution(tmp_path):
    """Alias resolves to canonical name for logo lookup."""
    config = Config(DEFAULT_CONFIG)
    config._data["place_aliases"] = {"Tomorrowland": ["TML"]}
    lib = tmp_path / "lib"
    logo_dir = lib / ".cratedigger" / "places" / "Tomorrowland"
    logo_dir.mkdir(parents=True)
    (logo_dir / "logo.jpg").write_bytes(b"\xff\xd8")

    op = AlbumPosterOperation(config=config, library_root=lib)
    result = op._find_curated_logo("TML")
    assert result is not None
    assert result.name == "logo.jpg"


def test_find_curated_logo_missing(tmp_path):
    """Returns None when no curated logo exists."""
    config = Config(DEFAULT_CONFIG)
    lib = tmp_path / "lib"
    lib.mkdir()

    op = AlbumPosterOperation(config=config, library_root=lib)
    assert op._find_curated_logo("Nonexistent") is None


def test_find_curated_logo_user_global(tmp_path, monkeypatch):
    """Curated logo resolved from user-global paths.places_logo_dir()."""
    config = Config(DEFAULT_CONFIG)
    config._data["place_aliases"] = {"Tomorrowland": ["TML"]}
    lib = tmp_path / "lib"
    lib.mkdir()
    user_global_dir = tmp_path / "user_places"
    (user_global_dir / "Tomorrowland").mkdir(parents=True)
    logo_file = user_global_dir / "Tomorrowland" / "logo.png"
    logo_file.write_bytes(b"\x89PNG")
    monkeypatch.setattr(
        "festival_organizer.operations.paths.places_logo_dir",
        lambda: user_global_dir,
    )

    op = AlbumPosterOperation(config=config, library_root=lib)
    assert op._find_curated_logo("Tomorrowland") == logo_file


def test_find_curated_logo_library_wins_over_user_global(tmp_path, monkeypatch):
    """Library-local logo wins when both library and user-global contain a logo."""
    config = Config(DEFAULT_CONFIG)
    config._data["place_aliases"] = {"Tomorrowland": ["TML"]}
    lib = tmp_path / "lib"
    lib_logo_dir = lib / ".cratedigger" / "places" / "Tomorrowland"
    lib_logo_dir.mkdir(parents=True)
    lib_logo = lib_logo_dir / "logo.png"
    lib_logo.write_bytes(b"\x89PNG")

    user_global_dir = tmp_path / "user_places"
    (user_global_dir / "Tomorrowland").mkdir(parents=True)
    (user_global_dir / "Tomorrowland" / "logo.png").write_bytes(b"\x89PNG")
    monkeypatch.setattr(
        "festival_organizer.operations.paths.places_logo_dir",
        lambda: user_global_dir,
    )

    op = AlbumPosterOperation(config=config, library_root=lib)
    assert op._find_curated_logo("Tomorrowland") == lib_logo


def test_find_curated_logo_empty_festival(tmp_path):
    """Returns None for empty festival name."""
    config = Config(DEFAULT_CONFIG)
    op = AlbumPosterOperation(config=config, library_root=tmp_path)
    assert op._find_curated_logo("") is None


def test_try_background_source_curated_logo(tmp_path):
    """curated_logo source calls _find_curated_logo with mf.place."""
    config = Config(DEFAULT_CONFIG)
    config._data["place_aliases"] = {"AMF": ["AMF"]}
    lib = tmp_path / "lib"
    logo_dir = lib / ".cratedigger" / "places" / "AMF"
    logo_dir.mkdir(parents=True)
    logo_file = logo_dir / "logo.webp"
    logo_file.write_bytes(b"RIFF")

    op = AlbumPosterOperation(config=config, library_root=lib)
    mf = _make_mf(festival="AMF", place="AMF", place_kind="festival")
    result = op._try_background_source("curated_logo", tmp_path, mf)
    assert result == logo_file


def test_curated_logo_found_in_places_dir(tmp_path):
    """Curated logo found at library .cratedigger/places/{Name}/logo.png."""
    config = Config(DEFAULT_CONFIG)
    config._data["place_aliases"] = {"Tomorrowland": ["TML"]}
    lib = tmp_path / "lib"
    logo_dir = lib / ".cratedigger" / "places" / "Tomorrowland"
    logo_dir.mkdir(parents=True)
    logo_file = logo_dir / "logo.png"
    logo_file.write_bytes(b"\x89PNG")

    op = AlbumPosterOperation(config=config, library_root=lib)
    assert op._find_curated_logo("Tomorrowland") == logo_file


def test_try_background_source_uses_mf_place_for_venue(tmp_path):
    """_try_background_source passes mf.place (not mf.festival) to logo lookup."""
    config = Config(DEFAULT_CONFIG)
    op = AlbumPosterOperation(config=config, library_root=tmp_path)
    mf = _make_mf(festival="", place="Alexandra Palace", place_kind="venue")
    with patch.object(op, "_find_curated_logo", return_value=None) as find:
        op._try_background_source("curated_logo", tmp_path, mf)
    find.assert_called_once_with("Alexandra Palace", mf.edition)


def test_logo_summary_tracks_hits_and_misses(tmp_path):
    """logo_summary reports used logos and missing ones."""
    config = Config(DEFAULT_CONFIG)
    config._data["place_aliases"] = {"AMF": ["AMF"], "TML": ["TML"]}
    lib = tmp_path / "lib"
    logo_dir = lib / ".cratedigger" / "places" / "AMF"
    logo_dir.mkdir(parents=True)
    logo_file = logo_dir / "logo.png"
    logo_file.write_bytes(b"\x89PNG")

    op = AlbumPosterOperation(config=config, library_root=lib)
    op._logo_hits["AMF"] = logo_file
    op._logo_misses.add("TML")

    summary = op.logo_summary()
    assert any("Curated logos used: 1" in line for line in summary)
    assert any("Missing curated logos: 1" in line for line in summary)
    assert any("AMF" in line for line in summary)
    assert any("TML" in line for line in summary)


def test_logo_summary_scans_places_dir(tmp_path):
    """logo_summary reports unmatched folders from .cratedigger/places/."""
    config = Config(DEFAULT_CONFIG)
    lib = tmp_path / "lib"
    (lib / ".cratedigger" / "places" / "PlaceOnly").mkdir(parents=True)

    op = AlbumPosterOperation(config=config, library_root=lib)
    summary = op.logo_summary()
    text = "\n".join(summary)
    assert "PlaceOnly" in text


def test_download_dj_artwork_saves_as_jpeg_in_artist_dir(tmp_path):
    """DJ artwork is saved as dj-artwork.jpg in the artist's directory."""
    import io

    from PIL import Image

    img = Image.new("RGB", (800, 800), color="red")
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    image_bytes = buf.getvalue()

    mock_resp = MagicMock()
    mock_resp.content = image_bytes
    mock_resp.raise_for_status = MagicMock()

    cache_root = tmp_path / "cache"
    cache_root.mkdir()

    op = AlbumPosterOperation(config=Config(DEFAULT_CONFIG), library_root=tmp_path)
    with patch(
        "festival_organizer.operations.paths.cache_dir", return_value=cache_root
    ):
        with patch("requests.get", return_value=mock_resp):
            result = op._download_dj_artwork("https://example.com/photo.png", "Tiesto")

    assert result is not None
    assert result.name == "dj-artwork.jpg"
    assert "tiesto" in str(result)
    with Image.open(result) as saved:
        assert saved.format == "JPEG"


def test_download_dj_artwork_crops_and_resizes(tmp_path):
    """DJ artwork is center-cropped to square and resized to 550px max."""
    import io

    from PIL import Image

    img = Image.new("RGB", (1200, 800), color="blue")
    buf = io.BytesIO()
    img.save(buf, format="JPEG")
    image_bytes = buf.getvalue()

    mock_resp = MagicMock()
    mock_resp.content = image_bytes
    mock_resp.raise_for_status = MagicMock()

    cache_root = tmp_path / "cache"
    cache_root.mkdir()

    op = AlbumPosterOperation(config=Config(DEFAULT_CONFIG), library_root=tmp_path)
    with patch(
        "festival_organizer.operations.paths.cache_dir", return_value=cache_root
    ):
        with patch("requests.get", return_value=mock_resp):
            result = op._download_dj_artwork("https://example.com/big.jpg", "Tiesto")

    assert result is not None
    with Image.open(result) as saved:
        assert saved.width == 550
        assert saved.height == 550


def test_download_dj_artwork_returns_cached(tmp_path):
    """DJ artwork returns cached file if fresh."""
    from PIL import Image

    cache_root = tmp_path / "cache"
    cache_root.mkdir()

    artist_dir = cache_root / "artists" / "tiesto"
    artist_dir.mkdir(parents=True)
    cached = artist_dir / "dj-artwork.jpg"
    # Write a valid tiny JPEG
    img = Image.new("RGB", (10, 10), color="red")
    img.save(cached, "JPEG")

    op = AlbumPosterOperation(config=Config(DEFAULT_CONFIG), library_root=tmp_path)
    with patch(
        "festival_organizer.operations.paths.cache_dir", return_value=cache_root
    ):
        result = op._download_dj_artwork("https://example.com/photo.jpg", "Tiesto")

    assert result == cached


def test_organize_op_tracks_sidecars_moved(tmp_path):
    """OrganizeOperation.sidecars_moved counts sidecars after execute."""
    video = tmp_path / "test.mkv"
    video.write_bytes(b"video")
    (tmp_path / "test.nfo").write_text("<nfo/>")
    (tmp_path / "test-thumb.jpg").write_bytes(b"\xff\xd8")

    target = tmp_path / "sub" / "test.mkv"
    op = OrganizeOperation(target=target, action="move")
    result = op.execute(video, _make_mf())
    assert result.status == "done"
    assert op.sidecars_moved == 2


def test_organize_op_sidecars_moved_zero_when_none(tmp_path):
    """sidecars_moved is 0 when no sidecars exist."""
    video = tmp_path / "test.mkv"
    video.write_bytes(b"video")

    target = tmp_path / "sub" / "test.mkv"
    op = OrganizeOperation(target=target, action="move")
    result = op.execute(video, _make_mf())
    assert result.status == "done"
    assert op.sidecars_moved == 0


# --- AlbumPosterOperation._classify_segment ---


def test_classify_segment_recognizes_place():
    assert AlbumPosterOperation._classify_segment("{place}{ edition}") == "festival"
    assert AlbumPosterOperation._classify_segment("{place}") == "festival"


def test_classify_segment_festival_token_no_longer_recognized():
    # {festival} was removed in 0.15.0; classifier no longer treats it as a place token.
    # A segment containing only {festival} therefore defaults to "artist".
    assert AlbumPosterOperation._classify_segment("{festival}{ edition}") == "artist"


def test_classify_segment_artist_token():
    # place wins over artist when both tokens are present in a segment
    assert AlbumPosterOperation._classify_segment("{artist}/{place}") == "festival"
    assert AlbumPosterOperation._classify_segment("{artist}") == "artist"


def test_classify_segment_year_token():
    assert AlbumPosterOperation._classify_segment("{year}") == "year"


def test_classify_segment_default_to_artist():
    assert AlbumPosterOperation._classify_segment("literal_text_no_tokens") == "artist"


def _portrait(path):
    Image.new("RGB", (1000, 1500), (10, 10, 20)).save(str(path), "JPEG", quality=95)


def test_cover_op_needed_when_stamp_absent(tmp_path):
    video = tmp_path / "t.mkv"
    video.write_bytes(b"")
    _portrait(tmp_path / "t-poster.jpg")
    assert CoverEmbedOperation(load_config()).is_needed(video, _make_mf()) is True


def test_cover_op_not_needed_when_stamp_matches(tmp_path):
    from festival_organizer.poster import build_cover_stamp, inject_poster_stamp

    video = tmp_path / "t.mkv"
    video.write_bytes(b"")
    poster = tmp_path / "t-poster.jpg"
    _portrait(poster)
    cfg = load_config()
    inject_poster_stamp(
        poster,
        build_cover_stamp(**_resolve_poster_fields(_make_mf(), cfg), artists_1001tl=[]),
    )
    assert CoverEmbedOperation(cfg).is_needed(video, _make_mf()) is False


def test_cover_op_not_needed_when_no_poster(tmp_path):
    video = tmp_path / "t.mkv"
    video.write_bytes(b"")
    assert CoverEmbedOperation(load_config()).is_needed(video, _make_mf()) is False


def test_cover_op_force_overrides_stamp_match(tmp_path):
    from festival_organizer.poster import build_cover_stamp, inject_poster_stamp

    video = tmp_path / "t.mkv"
    video.write_bytes(b"")
    poster = tmp_path / "t-poster.jpg"
    _portrait(poster)
    cfg = load_config()
    inject_poster_stamp(
        poster,
        build_cover_stamp(**_resolve_poster_fields(_make_mf(), cfg), artists_1001tl=[]),
    )
    assert CoverEmbedOperation(cfg, force=True).is_needed(video, _make_mf()) is True


def test_cover_op_not_needed_for_non_matroska_suffix(tmp_path):
    video = tmp_path / "t.mp4"
    video.write_bytes(b"")
    _portrait(
        tmp_path / "t-poster.jpg"
    )  # poster present, so the False comes from the suffix gate
    assert CoverEmbedOperation(load_config()).is_needed(video, _make_mf()) is False


def test_cover_op_execute_converges_and_stamps(tmp_path):
    from festival_organizer.poster import build_cover_stamp, read_poster_stamp

    video = tmp_path / "t.mkv"
    video.write_bytes(b"")
    poster = tmp_path / "t-poster.jpg"
    _portrait(poster)
    thumb = tmp_path / "t-thumb.jpg"
    thumb.write_bytes(b"\xff\xd8")
    cfg = load_config()
    with patch(
        "festival_organizer.cover_embed.converge_cover_attachments", return_value=True
    ) as conv:
        result = CoverEmbedOperation(cfg).execute(video, _make_mf())
    conv.assert_called_once_with(video, poster, thumb)
    assert result.status == "done"
    assert read_poster_stamp(poster) == build_cover_stamp(
        **_resolve_poster_fields(_make_mf(), cfg), artists_1001tl=[]
    )


def test_cover_op_execute_no_stamp_when_converge_fails(tmp_path):
    from festival_organizer.poster import read_poster_stamp

    video = tmp_path / "t.mkv"
    video.write_bytes(b"")
    poster = tmp_path / "t-poster.jpg"
    _portrait(poster)
    (tmp_path / "t-thumb.jpg").write_bytes(b"\xff\xd8")
    with patch(
        "festival_organizer.cover_embed.converge_cover_attachments", return_value=False
    ):
        result = CoverEmbedOperation(load_config()).execute(video, _make_mf())
    assert result.status == "error"
    assert read_poster_stamp(poster) is None  # not stamped on failed embed


def test_cover_op_execute_refuses_non_portrait_poster(tmp_path):
    video = tmp_path / "t.mkv"
    video.write_bytes(b"")
    poster = tmp_path / "t-poster.jpg"
    Image.new("RGB", (1600, 900), (10, 10, 20)).save(str(poster), "JPEG")  # landscape!
    with patch("festival_organizer.cover_embed.converge_cover_attachments") as conv:
        result = CoverEmbedOperation(load_config()).execute(video, _make_mf())
    conv.assert_not_called()
    assert result.status == "error"


def test_cover_op_webm_needed_when_image_attachments_present(tmp_path):
    video = tmp_path / "t.webm"
    video.write_bytes(b"")
    with patch(
        "festival_organizer.mkv_attachments.list_image_attachments",
        return_value=[
            {"id": 1, "file_name": "cover.jpg", "content_type": "image/jpeg"}
        ],
    ):
        assert CoverEmbedOperation(load_config()).is_needed(video, _make_mf()) is True


def test_cover_op_webm_not_needed_when_no_attachments(tmp_path):
    video = tmp_path / "t.webm"
    video.write_bytes(b"")
    _portrait(tmp_path / "t-poster.jpg")  # poster present must not force an embed
    with patch(
        "festival_organizer.mkv_attachments.list_image_attachments", return_value=[]
    ):
        assert CoverEmbedOperation(load_config()).is_needed(video, _make_mf()) is False


def test_cover_op_webm_execute_strips_and_does_not_stamp(tmp_path):
    from festival_organizer.poster import read_poster_stamp

    video = tmp_path / "t.webm"
    video.write_bytes(b"")
    poster = tmp_path / "t-poster.jpg"
    _portrait(poster)
    with (
        patch(
            "festival_organizer.cover_embed.strip_cover_attachments", return_value=True
        ) as strip,
        patch("festival_organizer.cover_embed.converge_cover_attachments") as conv,
    ):
        result = CoverEmbedOperation(load_config()).execute(video, _make_mf())
    strip.assert_called_once_with(video)
    conv.assert_not_called()
    assert result.status == "done"
    assert read_poster_stamp(poster) is None  # webm has no embed step, no stamp


def test_cover_op_webm_execute_errors_on_strip_failure(tmp_path):
    video = tmp_path / "t.webm"
    video.write_bytes(b"")
    with patch(
        "festival_organizer.cover_embed.strip_cover_attachments", return_value=False
    ):
        result = CoverEmbedOperation(load_config()).execute(video, _make_mf())
    assert result.status == "error"


def test_poster_op_passes_billed_artists_not_resolved(tmp_path):
    """PosterOperation must pass the billed list (alias), never the resolved one."""
    mf = _make_mf(
        artist="ALOK",
        artists=["ALOK", "R3HAB"],  # resolved canonical
        artists_1001tl=["SOMETHING ELSE", "R3HAB"],  # billed alias
    )
    kwargs = _run_poster_and_capture_kwargs(tmp_path, mf)
    assert kwargs["artists_1001tl"] == ["SOMETHING ELSE", "R3HAB"]


def test_deezer_outage_keeps_existing_photo_and_stops_asking(tmp_path, monkeypatch):
    from festival_organizer.deezer import DeezerUnavailable

    monkeypatch.setattr(paths_mod, "artist_cache_dir", lambda key: tmp_path / key)
    op = AlbumPosterOperation(_deezer_config())
    existing = tmp_path / "test" / "deezer-artist.jpg"
    existing.parent.mkdir(parents=True)
    existing.write_bytes(b"old")
    with patch(
        "festival_organizer.operations.fetch_deezer_artwork",
        side_effect=DeezerUnavailable("down"),
    ) as fetch:
        assert op._try_background_source("deezer", tmp_path, _make_mf()) == existing
        op._try_background_source("deezer", tmp_path, _make_mf())
    assert fetch.call_count == 1


def test_deezer_disabled_drops_deezer_from_the_artist_chain():
    op = AlbumPosterOperation(_deezer_config(enabled=False))
    assert op._get_priority_chain_for_poster_type("artist") == [
        "dj_artwork",
        "fanart_tv",
        "gradient",
    ]


def test_existing_folder_posters_regenerate_once_for_deezer():
    # Deezer photos are fetched while a poster renders, so existing folder
    # posters must re-render on the first run to pick them up.
    from festival_organizer import poster

    with patch.object(poster, "FOLDER_POSTER_VERSION", 1):
        before = poster.build_folder_stamp(
            poster_type="artist", name="Argy", year="", edition=""
        )
    after = poster.build_folder_stamp(
        poster_type="artist", name="Argy", year="", edition=""
    )
    assert before != after


def test_deezer_photo_shares_the_dj_artwork_folder_without_slugs(tmp_path, monkeypatch):
    # A set without 1001TL slugs: the photo must land where the poster's
    # change detection and the DJ artwork look (keyed by the full artist),
    # while MusicBrainz is asked about the first artist only.
    keys = []
    monkeypatch.setattr(
        paths_mod, "artist_cache_dir", lambda key: keys.append(key) or tmp_path / key
    )
    op = AlbumPosterOperation(_deezer_config())
    mf = _make_mf(artist="Armin van Buuren & KI/KI")
    mf.artists = ["Armin van Buuren", "KI/KI"]
    mf.artist_slugs = []
    with patch("festival_organizer.operations.fetch_deezer_artwork") as fetch:
        op._try_background_source("deezer", tmp_path, mf)
    name, dest = fetch.call_args.args
    assert name == "Armin van Buuren"
    expected_key = paths_mod.artist_cache_folder_key(
        "Armin van Buuren & KI/KI", slug=None, dj_cache=op.config.dj_cache
    )
    assert dest.parent.name == expected_key


def test_deezer_lookup_uses_the_dj_cache_name_like_the_refresh(tmp_path, monkeypatch):
    # Overrides and the MBID cache are keyed by name; the poster and the
    # end-of-enrich refresh must ask with the same one.
    monkeypatch.setattr(paths_mod, "artist_cache_dir", lambda key: tmp_path / key)
    dj_cache = MagicMock()
    dj_cache.spotify_url.return_value = ""
    dj_cache.slugs.return_value = {"tiesto"}
    dj_cache.canonical_name.side_effect = lambda slug, fallback=None: "Tiësto"
    op = AlbumPosterOperation(_deezer_config())
    mf = _make_mf(artist="Tiesto")
    mf.artists = ["Tiesto"]
    mf.artist_slugs = ["tiesto"]
    with (
        patch.object(Config, "dj_cache", dj_cache),
        patch("festival_organizer.operations.fetch_deezer_artwork") as fetch,
    ):
        op._try_background_source("deezer", tmp_path, mf)
    assert fetch.call_args.args[0] == "Tiësto"


def test_deezer_poster_path_end_to_end(tmp_path, monkeypatch):
    """Poster source through the real fetch, MBID and Deezer code, HTTP faked."""
    import io
    import json as _json

    from PIL import Image

    from festival_organizer import cache_maintenance

    # The module-level import holds the real function; the conftest fixture
    # stubs the module attribute for every other test.
    monkeypatch.setattr(
        "festival_organizer.operations.fetch_deezer_artwork", _REAL_FETCH_DEEZER_ARTWORK
    )
    monkeypatch.setattr(paths_mod, "cache_dir", lambda: tmp_path / "cache")
    monkeypatch.setattr(paths_mod, "data_dir", lambda: tmp_path / "data")
    monkeypatch.setattr(
        paths_mod, "artist_cache_dir", lambda key: tmp_path / "artists" / key
    )
    monkeypatch.setattr("festival_organizer.fanart.time.sleep", lambda s: None)
    monkeypatch.setattr("festival_organizer.deezer.time.sleep", lambda s: None)
    monkeypatch.setattr(cache_maintenance, "lookup_mbid", lambda *a, **k: "mbid-fisher")
    buf = io.BytesIO()
    Image.new("RGB", (1000, 1000), (1, 2, 3)).save(buf, "JPEG")
    photo = "https://cdn-images.dzcdn.net/images/artist/e71e56891f8a5bf21c9b78ce31d70a8c/1000x1000-000000-80-0-0.jpg"
    bodies = {
        "https://musicbrainz.org/ws/2/artist/mbid-fisher": {
            "relations": [{"url": {"resource": "https://www.deezer.com/artist/56125"}}]
        },
        "https://api.deezer.com/artist/56125": {
            "id": 56125,
            "name": "FISHER",
            "nb_fan": 87716,
            "picture_xl": photo,
        },
        "https://api.deezer.com/artist/56125/albums": {"data": []},
    }

    def fake_get(url, *args, **kwargs):
        resp = MagicMock(status_code=200)
        resp.raise_for_status = MagicMock()
        if url == photo:
            resp.content = buf.getvalue()
        else:
            resp.json.return_value = _json.loads(_json.dumps(bodies[url]))
        return resp

    monkeypatch.setattr("requests.get", fake_get)
    op = AlbumPosterOperation(_deezer_config())
    mf = _make_mf(artist="FISHER")
    result = op._try_background_source("deezer", tmp_path, mf)
    assert result is not None and result.name == "deezer-artist.jpg"
    with Image.open(result) as img:
        assert img.size == (550, 550)
