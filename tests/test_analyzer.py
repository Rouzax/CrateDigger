from pathlib import Path
from unittest.mock import patch

import pytest

from festival_organizer.analyzer import analyse_file
from festival_organizer.config import Config
from festival_organizer.models import MediaFile
from tests.conftest import TEST_CONFIG

CFG = Config(TEST_CONFIG)


def test_analyse_with_1001tl_overrides_filename():
    """1001TL dedicated tags should take priority over filename parsing."""
    fake_meta = {
        "title": "MARTIN GARRIX LIVE @ AMF 2024",
        "tracklists_title": "Martin Garrix @ Amsterdam Music Festival, Johan Cruijff ArenA, Amsterdam Dance Event, Netherlands 2024-10-19",
        "tracklists_url": "https://www.1001tracklists.com/tracklist/qv6kl89/",
        "tracklists_artists": "Martin Garrix",
        "tracklists_festival": "Amsterdam Music Festival",
        "tracklists_date": "2024-10-19",
        "tracklists_venue": "Johan Cruijff ArenA",
        "duration_seconds": 7200.0,
        "width": 3840,
        "height": 2160,
        "video_format": "VP9",
        "audio_format": "Opus",
        "audio_bitrate": "125000",
        "overall_bitrate": "13500000",
        "artist_tag": "",
        "date_tag": "",
        "description": "",
        "comment": "",
        "purl": "",
    }
    with patch("festival_organizer.analyzer.extract_metadata", return_value=fake_meta):
        mf = analyse_file(
            Path(
                "//hyperv/Data/Concerts/AMF/2024 - AMF/MARTIN GARRIX LIVE @ AMF 2024.mkv"
            ),
            Path("//hyperv/Data/Concerts"),
            CFG,
        )
    assert isinstance(mf, MediaFile)
    assert mf.artist == "Martin Garrix"
    assert mf.festival == "AMF"
    assert mf.year == "2024"
    assert mf.date == "2024-10-19"
    assert mf.metadata_source == "1001tracklists"


def test_analyser_surfaces_location_from_metadata():
    """CRATEDIGGER_1001TL_LOCATION is surfaced onto MediaFile.location.

    The location tag carries a plain-text venue+city scraped from the 1001TL
    h1 tail when no linked festival/venue source is present. The analyzer
    must read it via the `tracklists_location` alias and expose it as
    `MediaFile.location` for downstream consumers (embedded synopsis, NFOs).
    """
    fake_meta = {
        "title": "",
        "tracklists_title": "Fred again.. @ Alexandra Palace London, United Kingdom 2024-11-02",
        "tracklists_url": "https://www.1001tracklists.com/tracklist/abc/",
        "tracklists_artists": "Fred again..",
        "tracklists_date": "2024-11-02",
        "tracklists_country": "United Kingdom",
        "tracklists_location": "Alexandra Palace London",
        "duration_seconds": 3600.0,
        "width": 1920,
        "height": 1080,
        "video_format": "",
        "audio_format": "",
        "audio_bitrate": "",
        "overall_bitrate": "",
        "artist_tag": "",
        "date_tag": "",
        "description": "",
        "comment": "",
        "purl": "",
    }
    with patch("festival_organizer.analyzer.extract_metadata", return_value=fake_meta):
        mf = analyse_file(
            Path("//lib/Fred again.. @ Alexandra Palace London.mkv"),
            Path("//lib"),
            CFG,
        )
    assert isinstance(mf, MediaFile)
    assert mf.location == "Alexandra Palace London"
    assert mf.country == "United Kingdom"


def test_analyse_identified_file_ignores_filename_set_title():
    """For identified files (tracklists_url present), set_title/title should not
    be derived from the filename. Without this gate, re-analyzing an already-
    canonical filename yields a different set_title than the first pass, which
    makes `render(analyze(render(mf))) != render(mf)` and causes organize to
    rename on every run."""
    # Mirrors the Eric Prydz fixture: the file has been organized once, so its
    # name already contains "[stage] - SET_TITLE"; a second analyze on this
    # name must not produce yet another set_title.
    fake_meta = {
        "title": "",
        "tracklists_title": "Eric Prydz @ Resistance Megastructure, Ultra Music Festival Miami, United States 2026-03-27",
        "tracklists_url": "https://www.1001tracklists.com/tracklist/qy9yyy9/",
        "tracklists_artists": "Eric Prydz",
        "tracklists_stage": "Resistance Megastructure",
        "tracklists_festival": "Ultra Music Festival Miami",
        "tracklists_date": "2026-03-27",
        "artist_tag": "",
        "date_tag": "",
        "duration_seconds": 7200.0,
        "width": 1920,
        "height": 1080,
        "video_format": "",
        "audio_format": "",
        "audio_bitrate": "",
        "overall_bitrate": "",
        "description": "",
        "comment": "",
        "purl": "",
    }
    # Pre-organize YouTube-style filename — current code derives
    # set_title='RESISTANCE MEGASTRUCTURE' from the tail of this name,
    # which then churns on the next render cycle.
    orig_name = "ERIC PRYDZ LIVE @ ULTRA MUSIC FESTIVAL MIAMI 2026 ｜ RESISTANCE MEGASTRUCTURE [hU-z3iV0LOg].mkv"
    with patch("festival_organizer.analyzer.extract_metadata", return_value=fake_meta):
        mf = analyse_file(
            Path(f"//lib/{orig_name}"),
            Path("//lib"),
            CFG,
        )
    assert mf.metadata_source == "1001tracklists"
    assert mf.set_title == "", (
        f"identified file leaked filename-derived set_title: {mf.set_title!r}"
    )
    assert mf.title == "", (
        f"identified file leaked filename-derived title: {mf.title!r}"
    )


def test_analyse_unidentified_file_keeps_filename_set_title():
    """Unidentified files still salvage set_title from the filename tail —
    otherwise the filename template loses information for files the user hasn't
    matched to a tracklist yet."""
    with patch("festival_organizer.analyzer.extract_metadata", return_value={}):
        mf = analyse_file(
            Path(
                "//hyperv/Data/Concerts/Tomorrowland/Martin Garrix @ Tomorrowland 2024 Mainstage Closing Set.mkv"
            ),
            Path("//hyperv/Data/Concerts"),
            CFG,
        )
    assert mf.metadata_source == "filename"
    assert mf.set_title == "Mainstage Closing Set", (
        f"filename salvage must still populate set_title, got {mf.set_title!r}"
    )


def test_analyse_filename_only():
    """When no metadata is available, filename parsing should work."""
    with patch("festival_organizer.analyzer.extract_metadata", return_value={}):
        mf = analyse_file(
            Path(
                "//hyperv/Data/Concerts/AMF/2025 - AMF/2025 - AMF - Armin van Buuren.mkv"
            ),
            Path("//hyperv/Data/Concerts"),
            CFG,
        )
    assert mf.artist == "Armin van Buuren"
    assert mf.festival == "AMF"
    assert mf.year == "2025"
    assert mf.metadata_source == "filename"


def test_analyse_concert_film():
    """Concert films with minimal metadata."""
    with patch("festival_organizer.analyzer.extract_metadata", return_value={}):
        mf = analyse_file(
            Path(
                "//hyperv/Data/Concerts/Adele/2011 - Live/Adele - Live At The Royal Albert Hall-concert.mkv"
            ),
            Path("//hyperv/Data/Concerts"),
            CFG,
        )
    assert "Adele" in mf.artist
    assert mf.year == "2011"


def test_analyse_embedded_artist_tag():
    """ARTIST metadata tag should fill in if filename doesn't provide it."""
    fake_meta = {
        "title": "",
        "tracklists_title": "",
        "tracklists_url": "",
        "artist_tag": "Michael Bublé",
        "date_tag": "20171215",
        "duration_seconds": 3900.0,
        "width": 3840,
        "height": 2160,
        "video_format": "VP9",
        "audio_format": "Opus",
        "audio_bitrate": "",
        "overall_bitrate": "",
        "description": "",
        "comment": "",
        "purl": "",
    }
    with patch("festival_organizer.analyzer.extract_metadata", return_value=fake_meta):
        mf = analyse_file(
            Path("//hyperv/Data/Concerts/Michael Buble/some file.mkv"),
            Path("//hyperv/Data/Concerts"),
            CFG,
        )
    assert mf.artist == "Michael Bublé"
    assert mf.year == "2017"


def test_analyse_maps_enrichment_fields():
    """Enrichment fields (fanart_url, etc.) are mapped from metadata."""
    fake_meta = {
        "title": "",
        "tracklists_title": "",
        "tracklists_url": "",
        "artist_tag": "Test",
        "date_tag": "",
        "fanart_url": "https://fanart.tv/bg.jpg",
        "clearlogo_url": "https://fanart.tv/logo.png",
        "enriched_at": "2026-03-30T12:00:00",
        "duration_seconds": None,
        "width": None,
        "height": None,
        "video_format": "",
        "audio_format": "",
        "audio_bitrate": "",
        "overall_bitrate": "",
        "description": "",
        "comment": "",
        "purl": "",
    }
    with patch("festival_organizer.analyzer.extract_metadata", return_value=fake_meta):
        mf = analyse_file(Path("/tmp/test/file.mkv"), Path("/tmp/test"), CFG)
    assert mf.fanart_url == "https://fanart.tv/bg.jpg"
    assert mf.clearlogo_url == "https://fanart.tv/logo.png"
    assert mf.enriched_at == "2026-03-30T12:00:00"


def test_analyse_normalizes_genre_spacing_from_tag():
    """Genres read from the 1001TL tag get compact-slash normalization (retroactive
    on enrich, no re-identify needed)."""
    fake_meta = {
        "title": "",
        "tracklists_title": "",
        "tracklists_url": "",
        "artist_tag": "Test",
        "date_tag": "",
        "tracklists_genres": "Melodic House/Techno|Dance / Electro Pop|Minimal / Deep Tech|House",
        "duration_seconds": None,
        "width": None,
        "height": None,
        "video_format": "",
        "audio_format": "",
        "audio_bitrate": "",
        "overall_bitrate": "",
        "description": "",
        "comment": "",
        "purl": "",
    }
    with patch("festival_organizer.analyzer.extract_metadata", return_value=fake_meta):
        mf = analyse_file(Path("/tmp/test/file.mkv"), Path("/tmp/test"), CFG)
    assert mf.genres == [
        "Melodic House/Techno",
        "Dance/Electro Pop",
        "Minimal/Deep Tech",
        "House",
    ]


def _identified_meta(**overrides):
    base = {
        "title": "",
        "tracklists_title": "",
        "tracklists_url": "https://1001.tl/x",
        "artist_tag": "Test",
        "date_tag": "",
        "duration_seconds": None,
        "width": None,
        "height": None,
        "video_format": "",
        "audio_format": "",
        "audio_bitrate": "",
        "overall_bitrate": "",
        "description": "",
        "comment": "",
        "purl": "",
    }
    base.update(overrides)
    return base


def test_analyse_edition_from_country_when_name_has_none():
    """Festival 'Dreamstate' + country 'Australia' resolves the Australia edition."""
    meta = _identified_meta(
        tracklists_festival="Dreamstate", tracklists_country="Australia"
    )
    with patch("festival_organizer.analyzer.extract_metadata", return_value=meta):
        mf = analyse_file(Path("/tmp/test/file.mkv"), Path("/tmp/test"), CFG)
    assert mf.festival == "Dreamstate"
    assert mf.edition == "Australia"


def test_analyse_touring_edition_from_country_under_main_festival_source():
    """Tomorrowland Thailand: 1001TL names the source plain "Tomorrowland", and
    the country (from the title) selects the shipped Thailand edition."""
    meta = _identified_meta(
        tracklists_festival="Tomorrowland", tracklists_country="Thailand"
    )
    with patch("festival_organizer.analyzer.extract_metadata", return_value=meta):
        mf = analyse_file(Path("/tmp/test/file.mkv"), Path("/tmp/test"), CFG)
    assert mf.festival == "Tomorrowland"
    assert mf.edition == "Thailand"


def test_analyse_name_edition_wins_over_country():
    """Festival 'Tomorrowland Winter' keeps the name edition even with country France."""
    meta = _identified_meta(
        tracklists_festival="Tomorrowland Winter", tracklists_country="France"
    )
    with patch("festival_organizer.analyzer.extract_metadata", return_value=meta):
        mf = analyse_file(Path("/tmp/test/file.mkv"), Path("/tmp/test"), CFG)
    assert mf.festival == "Tomorrowland"
    assert mf.edition == "Winter"


def test_analyse_main_edition_stays_editionless():
    """Festival 'Tomorrowland' + country 'Belgium' stays the main (no edition)."""
    meta = _identified_meta(
        tracklists_festival="Tomorrowland", tracklists_country="Belgium"
    )
    with patch("festival_organizer.analyzer.extract_metadata", return_value=meta):
        mf = analyse_file(Path("/tmp/test/file.mkv"), Path("/tmp/test"), CFG)
    assert mf.festival == "Tomorrowland"
    assert mf.edition == ""


def test_analyse_enrichment_fields_default_empty():
    """Enrichment fields default to empty when not in metadata."""
    with patch("festival_organizer.analyzer.extract_metadata", return_value={}):
        mf = analyse_file(Path("/tmp/test/file.mkv"), Path("/tmp/test"), CFG)
    assert mf.fanart_url == ""
    assert mf.clearlogo_url == ""
    assert mf.enriched_at == ""


def test_display_artist_from_1001tl_b2b():
    """display_artist preserves full B2B name from 1001TL artists tag."""
    fake_meta = {
        "title": "MARTIN GARRIX B2B ALESSO LIVE @ RED ROCKS 2025",
        "tracklists_title": "Martin Garrix & Alesso @ Red Rocks Amphitheatre, United States 2025-10-24",
        "tracklists_url": "https://www.1001tracklists.com/tracklist/20uhfc4k/",
        "tracklists_artists": "Martin Garrix|Alesso",
        "artist_tag": "Martin Garrix, Alesso",
        "date_tag": "",
        "duration_seconds": 3600.0,
        "width": 1920,
        "height": 1080,
        "video_format": "VP9",
        "audio_format": "Opus",
        "audio_bitrate": "",
        "overall_bitrate": "",
        "description": "",
        "comment": "",
        "purl": "",
    }
    with patch("festival_organizer.analyzer.extract_metadata", return_value=fake_meta):
        mf = analyse_file(
            Path(
                "D:/TEMP/_ORG/MARTIN GARRIX B2B ALESSO LIVE @ RED ROCKS 2025 [J8P_X7Fc5as].mkv"
            ),
            Path("D:/TEMP/_ORG"),
            CFG,
        )
    assert mf.artist == "Martin Garrix"  # primary for folders
    assert mf.display_artist == "Martin Garrix & Alesso"  # full for filenames


def test_display_artist_solo_matches_artist():
    """For solo artists, display_artist equals artist."""
    fake_meta = {
        "title": "MARTIN GARRIX LIVE @ AMF 2024",
        "tracklists_title": "Martin Garrix @ Amsterdam Music Festival, Johan Cruijff ArenA, Amsterdam Dance Event, Netherlands 2024-10-19",
        "tracklists_url": "https://www.1001tracklists.com/tracklist/qv6kl89/",
        "tracklists_artists": "Martin Garrix",
        "artist_tag": "",
        "date_tag": "",
        "duration_seconds": 7200.0,
        "width": 3840,
        "height": 2160,
        "video_format": "VP9",
        "audio_format": "Opus",
        "audio_bitrate": "125000",
        "overall_bitrate": "13500000",
        "description": "",
        "comment": "",
        "purl": "",
    }
    with patch("festival_organizer.analyzer.extract_metadata", return_value=fake_meta):
        mf = analyse_file(
            Path(
                "//hyperv/Data/Concerts/AMF/2024 - AMF/MARTIN GARRIX LIVE @ AMF 2024.mkv"
            ),
            Path("//hyperv/Data/Concerts"),
            CFG,
        )
    assert mf.artist == "Martin Garrix"
    assert mf.display_artist == "Martin Garrix"


def test_display_artist_ignores_artist_tag():
    """display_artist is NOT derived from ARTIST tag (which stores primary only)."""
    fake_meta = {
        "title": "",
        "tracklists_title": "",
        "tracklists_url": "",
        "artist_tag": "Martin Garrix",
        "date_tag": "",
        "duration_seconds": None,
        "width": None,
        "height": None,
        "video_format": "",
        "audio_format": "",
        "audio_bitrate": "",
        "overall_bitrate": "",
        "description": "",
        "comment": "",
        "purl": "",
    }
    with patch("festival_organizer.analyzer.extract_metadata", return_value=fake_meta):
        mf = analyse_file(
            Path(
                "/library/Martin Garrix/2025 - Red Rocks - Martin Garrix & Alesso.mkv"
            ),
            Path("/library"),
            CFG,
        )
    # Filename gives "Martin Garrix & Alesso", ARTIST tag gives "Martin Garrix"
    # display_artist should come from filename (skip ARTIST tag)
    assert mf.display_artist == "Martin Garrix & Alesso"
    assert mf.artist == "Martin Garrix"  # resolved primary


def test_display_artist_filename_only_b2b():
    """display_artist works from filename alone (no tags)."""
    with patch("festival_organizer.analyzer.extract_metadata", return_value={}):
        mf = analyse_file(
            Path("/downloads/MARTIN GARRIX B2B ALESSO LIVE @ RED ROCKS 2025.mkv"),
            Path("/downloads"),
            CFG,
        )
    assert mf.display_artist == "Martin Garrix B2B Alesso"
    # artist is the primary (first) from B2B split; stays uppercase without alias match
    assert mf.artist == "MARTIN GARRIX"


def test_analyzer_artists_tag_collab():
    """tracklists_artists with 2 entries splits into artist + display_artist."""
    fake_meta = {
        "tracklists_artists": "Armin van Buuren|KI/KI",
        "tracklists_festival": "Tomorrowland",
        "tracklists_date": "2025-07-18",
    }
    with patch("festival_organizer.analyzer.extract_metadata", return_value=fake_meta):
        mf = analyse_file(
            Path("/library/2025 - Tomorrowland - Armin van Buuren.mkv"),
            Path("/library"),
            CFG,
        )
    assert mf.artist == "Armin van Buuren"
    assert mf.display_artist == "Armin van Buuren & KI/KI"


def test_analyzer_artists_tag_solo():
    """tracklists_artists with 1 entry uses same for artist and display_artist."""
    fake_meta = {
        "tracklists_artists": "Dimitri Vegas & Like Mike",
        "tracklists_festival": "Tomorrowland",
    }
    with patch("festival_organizer.analyzer.extract_metadata", return_value=fake_meta):
        mf = analyse_file(
            Path("/library/2025 - Tomorrowland - DVLM.mkv"),
            Path("/library"),
            CFG,
        )
    assert mf.artist == "Dimitri Vegas & Like Mike"
    assert mf.display_artist == "Dimitri Vegas & Like Mike"


def test_display_artist_group_with_members():
    """display_artist enriched from 1001TL title for group acts with members."""
    fake_meta = {
        "tracklists_artists": "Everything Always",
        "tracklists_title": "Everything Always (Dom Dolla & John Summit) @ Mainstage, Ultra Music Festival Miami, United States 2025-03-28",
        "tracklists_festival": "Ultra Music Festival Miami",
        "tracklists_date": "2025-03-28",
        "tracklists_stage": "Mainstage",
    }
    with patch("festival_organizer.analyzer.extract_metadata", return_value=fake_meta):
        mf = analyse_file(
            Path(
                "/library/UMF Miami/2025 - Everything Always (Dom Dolla & John Summit) - UMF Miami [Mainstage].mkv"
            ),
            Path("/library"),
            CFG,
        )
    assert mf.artist == "Everything Always"
    assert mf.display_artist == "Everything Always (Dom Dolla & John Summit)"


def test_analyzer_no_artists_tag_falls_back():
    """Without tracklists_artists, falls back to filename parsing."""
    with patch("festival_organizer.analyzer.extract_metadata", return_value={}):
        mf = analyse_file(
            Path("/library/2025 - AMF - Armin van Buuren.mkv"),
            Path("/library"),
            CFG,
        )
    assert mf.artist == "Armin van Buuren"
    assert mf.metadata_source == "filename"


def test_analyzer_edition_empty_for_amf():
    """AMF with venue/conference in title should NOT produce edition."""
    fake_meta = {
        "tracklists_festival": "Amsterdam Music Festival",
    }
    with patch("festival_organizer.analyzer.extract_metadata", return_value=fake_meta):
        mf = analyse_file(
            Path("/library/2024 - AMF - Martin Garrix.mkv"),
            Path("/library"),
            CFG,
        )
    assert mf.edition == ""


def test_analyzer_tracklists_date_overwrites():
    """tracklists_date should overwrite date and year."""
    fake_meta = {
        "tracklists_artists": "Hardwell",
        "tracklists_date": "2025-10-25",
    }
    with patch("festival_organizer.analyzer.extract_metadata", return_value=fake_meta):
        mf = analyse_file(
            Path("/library/2024 - AMF - Hardwell.mkv"),
            Path("/library"),
            CFG,
        )
    assert mf.date == "2025-10-25"
    assert mf.year == "2025"


def test_mediafile_new_fields_default_empty():
    """New fields artists, country, source_type default to empty."""
    mf = MediaFile(source_path=Path("/tmp/test.mkv"))
    assert mf.artists == []
    assert mf.country == ""
    assert mf.source_type == ""
    assert mf.festival_full == ""


def test_analyzer_festival_full_preserves_raw_name():
    """festival_full keeps raw 1001TL name while festival gets resolved."""
    fake_meta = {
        "tracklists_artists": "Martin Garrix",
        "tracklists_festival": "Amsterdam Music Festival",
        "tracklists_date": "2024-10-19",
    }
    with patch("festival_organizer.analyzer.extract_metadata", return_value=fake_meta):
        mf = analyse_file(
            Path("/library/2024 - AMF - Martin Garrix.mkv"),
            Path("/library"),
            CFG,
        )
    assert mf.festival == "AMF"  # resolved alias
    assert mf.festival_full == "Amsterdam Music Festival"  # raw 1001TL name


def test_analyzer_country_and_source_type():
    """Country and source_type are populated from 1001TL tags."""
    fake_meta = {
        "tracklists_artists": "Armin van Buuren",
        "tracklists_festival": "Tomorrowland",
        "tracklists_date": "2024-07-21",
        "tracklists_country": "Belgium",
        "tracklists_source_type": "Open Air / Festival",
    }
    with patch("festival_organizer.analyzer.extract_metadata", return_value=fake_meta):
        mf = analyse_file(
            Path("/library/2024 - Tomorrowland - Armin van Buuren.mkv"),
            Path("/library"),
            CFG,
        )
    assert mf.country == "Belgium"
    assert mf.source_type == "Open Air / Festival"


def test_analyzer_country_defaults_empty():
    """Country and source_type default to empty when tags absent."""
    with patch("festival_organizer.analyzer.extract_metadata", return_value={}):
        mf = analyse_file(Path("/tmp/test.mkv"), Path("/tmp"), CFG)
    assert mf.country == ""
    assert mf.source_type == ""


def test_analyzer_youtube_id_falls_back_to_stored_tag():
    """A renamed/organized file with no `[id]` filename suffix recovers its
    source YouTube id from the stored CRATEDIGGER_1001TL_YOUTUBE_ID tag.

    Fresh downloads carry the id in the filename ([id] suffix); once organized
    the suffix is gone, so mf.youtube_id must fall back to the persisted tag
    (surfaced by extract_metadata as `tracklists_youtube_id`). This is what
    lets a re-run of a renamed multi-source file recover its player by id.
    """
    fake_meta = {
        "tracklists_artists": "Martin Garrix",
        "tracklists_festival": "Americas Tour",
        "tracklists_date": "2026-05-15",
        "tracklists_youtube_id": "p-nL0FjuCPs",
    }
    with patch("festival_organizer.analyzer.extract_metadata", return_value=fake_meta):
        mf = analyse_file(
            Path("/library/2026 - Americas Tour - Martin Garrix.mkv"),
            Path("/library"),
            CFG,
        )
    assert mf.youtube_id == "p-nL0FjuCPs"


def test_analyzer_artists_list_b2b():
    """artists list populated from pipe-separated 1001TL tag."""
    fake_meta = {
        "tracklists_artists": "Martin Garrix|Alesso",
        "tracklists_festival": "Red Rocks",
    }
    with patch("festival_organizer.analyzer.extract_metadata", return_value=fake_meta):
        mf = analyse_file(
            Path("/library/2025 - Red Rocks - Martin Garrix & Alesso.mkv"),
            Path("/library"),
            CFG,
        )
    assert mf.artists == ["Martin Garrix", "Alesso"]


def test_analyzer_artists_list_solo():
    """Single artist in artists list."""
    fake_meta = {
        "tracklists_artists": "Armin van Buuren",
        "tracklists_festival": "Tomorrowland",
    }
    with patch("festival_organizer.analyzer.extract_metadata", return_value=fake_meta):
        mf = analyse_file(
            Path("/library/2024 - Tomorrowland - Armin van Buuren.mkv"),
            Path("/library"),
            CFG,
        )
    assert mf.artists == ["Armin van Buuren"]


def test_analyzer_artists_list_empty_without_tag():
    """artists list is empty when no 1001TL artists tag."""
    with patch("festival_organizer.analyzer.extract_metadata", return_value={}):
        mf = analyse_file(Path("/tmp/test.mkv"), Path("/tmp"), CFG)
    assert mf.artists == []


def test_analyzer_artists_list_known_group():
    """Known group stays as single entry in artists list."""
    fake_meta = {
        "tracklists_artists": "Dimitri Vegas & Like Mike",
        "tracklists_festival": "Tomorrowland",
    }
    with patch("festival_organizer.analyzer.extract_metadata", return_value=fake_meta):
        mf = analyse_file(
            Path("/library/2025 - Tomorrowland - DVLM.mkv"),
            Path("/library"),
            CFG,
        )
    assert mf.artists == ["Dimitri Vegas & Like Mike"]


def test_analyse_standalone_set_clears_festival():
    """When 1001TL has no festival and parsed festival matches artist, clear festival."""
    fake_meta = {
        "title": "FISHER LIVE FROM BAY OVAL PARK IN NEW ZEALAND 2026",
        "tracklists_title": "FISHER @ Bay Oval Park, New Zealand 2026-01-31",
        "tracklists_url": "https://www.1001tracklists.com/tracklist/1dcsnz21/",
        "tracklists_artists": "FISHER",
        "tracklists_date": "2026-01-31",
        "tracklists_stage": "Bay Oval Park, New Zealand 2026-01-31",
        "artist_tag": "FISHER",
        "date_tag": "20260329",
        "duration_seconds": 7320.0,
        "width": 1920,
        "height": 1080,
        "video_format": "AVC",
        "audio_format": "AAC",
        "audio_bitrate": "",
        "overall_bitrate": "9243000",
        "description": "",
        "comment": "https://www.youtube.com/watch?v=2dBfvEhwe2Q",
        "purl": "https://www.youtube.com/watch?v=2dBfvEhwe2Q",
    }
    with patch("festival_organizer.analyzer.extract_metadata", return_value=fake_meta):
        mf = analyse_file(
            Path(
                "D:/TEMP/_ORG/2026 - FISHER - [Bay Oval Park, New Zealand 2026-01-31].mkv"
            ),
            Path("D:/TEMP/_ORG"),
            CFG,
        )
    assert mf.artist == "FISHER"
    assert mf.festival == ""  # Should NOT be "FISHER"
    assert mf.year == "2026"
    assert mf.stage == "Bay Oval Park, New Zealand 2026-01-31"
    assert mf.metadata_source == "1001tracklists"


def test_analyse_standalone_set_keeps_known_festival():
    """Known festival that happens to match a pattern should NOT be cleared."""
    fake_meta = {
        "tracklists_artists": "Martin Garrix",
        "tracklists_festival": "Amsterdam Music Festival",
        "tracklists_date": "2024-10-19",
    }
    with patch("festival_organizer.analyzer.extract_metadata", return_value=fake_meta):
        mf = analyse_file(
            Path("/library/2024 - AMF - Martin Garrix.mkv"),
            Path("/library"),
            CFG,
        )
    assert mf.festival == "AMF"  # Resolved alias, kept
    assert mf.artist == "Martin Garrix"


def test_analyse_standalone_set_reparse_after_organize():
    """Re-analyzing an organized standalone set should still clear festival.

    After organize, the filename becomes '2026 - FISHER [Bay Oval Park, ...]'
    which the parser garbles. The 1001TL tags (no festival) should still
    cause festival to be cleared.
    """
    fake_meta = {
        "tracklists_title": "FISHER @ Bay Oval Park, New Zealand 2026-01-31",
        "tracklists_url": "https://www.1001tracklists.com/tracklist/1dcsnz21/",
        "tracklists_artists": "FISHER",
        "tracklists_date": "2026-01-31",
        "tracklists_stage": "Bay Oval Park, New Zealand 2026-01-31",
        "artist_tag": "FISHER",
        "date_tag": "20260329",
        "duration_seconds": 7320.0,
        "width": 1920,
        "height": 1080,
        "video_format": "AVC",
        "audio_format": "AAC",
        "audio_bitrate": "",
        "overall_bitrate": "9243000",
        "description": "",
        "comment": "",
        "purl": "",
    }
    with patch("festival_organizer.analyzer.extract_metadata", return_value=fake_meta):
        mf = analyse_file(
            Path(
                "E:/Data/Concerts/FISHER/2026 - FISHER [Bay Oval Park, New Zealand 2026-01-31].mkv"
            ),
            Path("E:/Data/Concerts"),
            CFG,
        )
    assert mf.artist == "FISHER"
    assert mf.festival == ""  # Garbled parse cleared by 1001TL-no-festival check
    assert mf.stage == "Bay Oval Park, New Zealand 2026-01-31"


def test_analyse_1001tl_artists_preserves_known_festival_from_filename():
    """1001TL artists tag without festival should NOT clear a known festival from filename."""
    fake_meta = {
        "tracklists_artists": "Martin Garrix",
        "tracklists_date": "2025-07-18",
    }
    with patch("festival_organizer.analyzer.extract_metadata", return_value=fake_meta):
        mf = analyse_file(
            Path("/library/Tomorrowland/2025 - Tomorrowland - Martin Garrix.mkv"),
            Path("/library"),
            CFG,
        )
    assert mf.festival == "Tomorrowland"  # Known festival preserved
    assert mf.artist == "Martin Garrix"


def _venue_alias_config() -> Config:
    """Config with a curated venue alias for venue-resolution tests."""
    data = dict(TEST_CONFIG)
    data["place_config"] = {
        **TEST_CONFIG.get("place_config", {}),
        "Alexandra Palace": {
            "aliases": ["alexandra palace, london"],
        },
    }
    return Config(data)


def test_analyzer_venue_full_preserves_raw_and_resolves_alias():
    """venue_full keeps raw 1001TL text while venue gets alias-resolved."""
    cfg = _venue_alias_config()
    fake_meta = {
        "tracklists_artists": "Fred again..",
        "tracklists_venue": "alexandra palace, london",
        "tracklists_date": "2024-11-02",
    }
    with patch("festival_organizer.analyzer.extract_metadata", return_value=fake_meta):
        mf = analyse_file(
            Path("/library/2024 - Fred again.. - Alexandra Palace.mkv"),
            Path("/library"),
            cfg,
        )
    assert mf.venue == "Alexandra Palace"  # resolved canonical
    assert mf.venue_full == "alexandra palace, london"  # raw 1001TL text


def test_analyzer_venue_without_alias_match_stays_raw():
    """When no alias matches, mf.venue equals mf.venue_full (raw passthrough)."""
    cfg = _venue_alias_config()
    fake_meta = {
        "tracklists_artists": "Some DJ",
        "tracklists_venue": "Some Uncurated Bar",
        "tracklists_date": "2024-05-01",
    }
    with patch("festival_organizer.analyzer.extract_metadata", return_value=fake_meta):
        mf = analyse_file(
            Path("/library/2024 - Some DJ - Some Uncurated Bar.mkv"),
            Path("/library"),
            cfg,
        )
    assert mf.venue == "Some Uncurated Bar"
    assert mf.venue_full == "Some Uncurated Bar"


def test_analyzer_venue_full_empty_when_no_tag():
    """venue_full and venue both empty when no 1001TL venue tag is present."""
    with patch("festival_organizer.analyzer.extract_metadata", return_value={}):
        mf = analyse_file(Path("/tmp/test.mkv"), Path("/tmp"), CFG)
    assert mf.venue == ""
    assert mf.venue_full == ""


def test_analyzer_populates_place_for_festival_set():
    """A 1001TL festival tag drives mf.place via the festival chain step."""
    fake_meta = {
        "tracklists_artists": "Martin Garrix",
        "tracklists_festival": "Tomorrowland",
        "tracklists_date": "2024-07-21",
    }
    with patch("festival_organizer.analyzer.extract_metadata", return_value=fake_meta):
        mf = analyse_file(
            Path("/library/2024 - Tomorrowland - Martin Garrix.mkv"),
            Path("/library"),
            CFG,
        )
    assert mf.festival == "Tomorrowland"
    assert mf.place == "Tomorrowland"
    assert mf.place_kind == "festival"


def test_analyzer_populates_place_for_venue_set():
    """A venue tag with no festival drives mf.place via the venue chain step."""
    cfg = _venue_alias_config()
    fake_meta = {
        "tracklists_artists": "Fred again..",
        "tracklists_venue": "alexandra palace, london",
        "tracklists_date": "2024-11-02",
    }
    with patch("festival_organizer.analyzer.extract_metadata", return_value=fake_meta):
        mf = analyse_file(
            Path("/library/2024 - Fred again.. - Alexandra Palace.mkv"),
            Path("/library"),
            cfg,
        )
    assert mf.festival == ""
    assert mf.venue == "Alexandra Palace"
    assert mf.place == "Alexandra Palace"
    assert mf.place_kind == "venue"


def test_analyzer_populates_place_for_artist_fallback():
    """With no festival/venue/location tag, mf.place falls back to the artist."""
    fake_meta = {
        "tracklists_artists": "Hardwell",
        "tracklists_date": "2024-11-02",
    }
    with patch("festival_organizer.analyzer.extract_metadata", return_value=fake_meta):
        mf = analyse_file(
            Path("/library/2024 - Hardwell - studio set.mkv"),
            Path("/library"),
            CFG,
        )
    assert mf.festival == ""
    assert mf.venue == ""
    assert mf.location == ""
    assert mf.place == "Hardwell"
    assert mf.place_kind == "artist"


def test_analyse_populates_artists_1001tl_billed_list():
    """artists_1001tl is the raw pipe-split 1001TL list; a duo stays one element."""
    fake_meta = {
        "title": "DVLM B2B MARTIN GARRIX @ TML 2024",
        "tracklists_title": "Dimitri Vegas & Like Mike B2B Martin Garrix @ Tomorrowland, Belgium 2024-07-19",
        "tracklists_url": "https://www.1001tracklists.com/tracklist/abc/",
        "tracklists_artists": "Dimitri Vegas & Like Mike|Martin Garrix",
        "tracklists_festival": "Tomorrowland",
        "tracklists_date": "2024-07-19",
        "duration_seconds": 7200.0,
        "width": 3840,
        "height": 2160,
        "video_format": "VP9",
        "audio_format": "Opus",
        "audio_bitrate": "125000",
        "overall_bitrate": "13500000",
        "artist_tag": "",
        "date_tag": "",
        "description": "",
        "comment": "",
        "purl": "",
    }
    with patch("festival_organizer.analyzer.extract_metadata", return_value=fake_meta):
        mf = analyse_file(
            Path("//hyperv/Data/Concerts/TML/2024 - TML/set.mkv"),
            Path("//hyperv/Data/Concerts"),
            CFG,
        )
    assert mf.artists_1001tl == ["Dimitri Vegas & Like Mike", "Martin Garrix"]


def test_analyse_identified_file_derives_weekend_set_title_from_location():
    """Identified files derive set_title (WE1/WE2) from the tag-backed
    1001TL location field, not the filename, so multi-weekend festivals
    (Tomorrowland, Coachella) keep distinct canonical names without
    breaking render idempotency."""
    fake_meta = {
        "title": "",
        "tracklists_title": "Alesso @ Mainstage, Tomorrowland Weekend 1, Belgium 2026-07-19",
        "tracklists_url": "https://www.1001tracklists.com/tracklist/dr4mczt/",
        "tracklists_artists": "Alesso",
        "tracklists_stage": "Mainstage",
        "tracklists_festival": "Tomorrowland",
        "tracklists_location": "Weekend 1",
        "tracklists_date": "2026-07-19",
    }
    with patch("festival_organizer.analyzer.extract_metadata", return_value=fake_meta):
        mf = analyse_file(
            Path("//lib/2026 - Alesso - Tomorrowland [Mainstage].mkv"),
            Path("//lib"),
            CFG,
        )
    assert mf.metadata_source == "1001tracklists"
    assert mf.set_title == "WE1"


def test_analyse_identified_file_derives_weekend_set_title_from_title_tag():
    """Files identified before LOCATION carried the weekend (pre-fix
    library) still heal: the weekend is salvaged from the embedded 1001TL
    title when the location tag is absent."""
    fake_meta = {
        "title": "",
        "tracklists_title": "Armin van Buuren @ Mainstage, Tomorrowland Weekend 2, Belgium 2026-07-25",
        "tracklists_url": "https://www.1001tracklists.com/tracklist/2s558yl9/",
        "tracklists_artists": "Armin van Buuren",
        "tracklists_stage": "Mainstage",
        "tracklists_festival": "Tomorrowland",
        "tracklists_date": "2026-07-25",
    }
    with patch("festival_organizer.analyzer.extract_metadata", return_value=fake_meta):
        mf = analyse_file(
            Path("//lib/2026 - Armin van Buuren - Tomorrowland [Mainstage].mkv"),
            Path("//lib"),
            CFG,
        )
    assert mf.metadata_source == "1001tracklists"
    assert mf.set_title == "WE2"


@pytest.mark.parametrize(
    ("location", "stage_tag", "place", "stage"),
    [
        ("Mainstage, TRNSMT Festival", "", "TRNSMT Festival", "Mainstage"),
        ("Main Stage, Some Park, Leeds", "", "Some Park, Leeds", "Main Stage"),
        ("Freedom Stage, Some Festival", "", "Some Festival", "Freedom Stage"),
        # No stage in front of the comma: venues, clubs and event names.
        ("Backstage, Munich", "", "Backstage, Munich", ""),
        ("The Stage, Leeds", "", "The Stage, Leeds", ""),
        ("Stackt Market, Toronto", "", "Stackt Market, Toronto", ""),
        ("Mainstage", "", "Mainstage", ""),
        ("Mainstage, ", "", "Mainstage, ", ""),
        # A stage tag of its own is authoritative, so the text stays whole.
        ("Mainstage, Some Festival", "Dome", "Mainstage, Some Festival", "Dome"),
    ],
)
def test_stage_in_front_of_a_free_text_location(location, stage_tag, place, stage):
    meta = {
        "tracklists_title": f"Some DJ @ {location}, United Kingdom 2026-06-20",
        "tracklists_artists": "Some DJ",
        "tracklists_date": "2026-06-20",
        "tracklists_location": location,
        "tracklists_stage": stage_tag,
    }
    with patch("festival_organizer.analyzer.extract_metadata", return_value=meta):
        mf = analyse_file(Path("/lib/set.mkv"), Path("/lib"), CFG)
    assert (mf.location, mf.stage) == (place, stage)


def test_location_known_as_a_whole_keeps_its_stage():
    """An alias for the complete text keeps matching."""
    config = Config(TEST_CONFIG)
    text = "Mainstage, Some Festival"
    with (
        patch.object(
            config,
            "resolve_place_alias",
            side_effect=lambda n: {text: "Mine"}.get(n, n),
        ),
        patch(
            "festival_organizer.analyzer.extract_metadata",
            return_value={
                "tracklists_title": f"Some DJ @ {text} 2026-06-20",
                "tracklists_location": text,
            },
        ),
    ):
        mf = analyse_file(Path("/lib/set.mkv"), Path("/lib"), config)
    assert (mf.location, mf.stage, mf.place) == (text, "", "Mine")
