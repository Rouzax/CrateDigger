"""Cross-layer tests for the CRATEDIGGER_1001TL_LOCATION cleanup contract.

These tests exercise the full ``export_tracklist`` to ``embed_chapters``
pipeline with only the HTTP boundary (``_request``) and the MKV write
boundary (``write_merged_tags`` + ``mkvpropedit``) mocked. Everything in
between (h1 parsing, source cache lookup, ``sources_by_type`` grouping,
location suppression, and the ``embed_chapters`` clear-path logic) runs
for real.

The scenario covered: a file previously enriched with
``CRATEDIGGER_1001TL_LOCATION`` set (free-text venue string derived from
the h1 tail) is re-identified against a tracklist page that now carries
a linked ``Event Location`` source. The stale LOCATION tag must be
cleared on re-embed, not left behind alongside the new
``CRATEDIGGER_1001TL_VENUE`` value.

The unit-level counterpart lives in
``tests/tracklists/test_embed_chapters_orchestration.py`` where
``sources_by_type`` is passed directly into ``embed_chapters``. These
tests close the gap by ensuring the real parse-and-group chain produces
the same input.
"""

from unittest.mock import MagicMock, patch

from festival_organizer.mkv_tags import CLEAR_TAG
from festival_organizer.tracklists.api import TracklistSession
from festival_organizer.tracklists.chapters import (
    embed_chapters,
    parse_tracklist_lines,
)


def _track_row(index: int, cue_seconds: int, cue_display: str, name: str) -> str:
    """One cued main row, the minimum markup _parse_tracks needs."""
    return (
        f'<div class="tlpTog bItm tlpItem trRow{index}">'
        f'<input id="tlp{index}_cue_seconds" value="{cue_seconds}">'
        f'<div class="cue" onclick="toggleCue(event);">{cue_display}</div>'
        f'<meta itemprop="name" content="{name}"></div>'
    )


# Three cued mains, so the synthesized lines carry real timestamps for
# parse_tracklist_lines (the exporter derives lines from these rows now).
_TRACK_ROWS = (
    _track_row(1, 0, "00:00", "Opening Artist - Opener")
    + _track_row(2, 60, "01:00", "Second Artist - Second")
    + _track_row(3, 120, "02:00", "Third Artist - Third")
)


def _build_minimal_page_html(h1_inner: str) -> str:
    """Minimal HTML document the exporter can parse: <title>, <h1>, and
    the cued track rows the lines are synthesized from."""
    return (
        "<html><head><title>Fred again.. @ Alexandra Palace | 1001Tracklists</title>"
        "</head><body>"
        f'<h1 class="notranslate">{h1_inner}</h1>'
        f"{_TRACK_ROWS}"
        "</body></html>"
    )


class _StubSourceCache:
    """Minimal source cache double: pre-seeded with per-id type entries.

    Mirrors the subset of the SourceCache API that export_tracklist calls:
    ``get`` (to check freshness), ``put`` (to write after fetch), and
    ``group_by_type`` (to produce the sources_by_type map). The real
    cache does a freshness check on ``get``; for tests we treat every
    seeded entry as fresh.
    """

    def __init__(self, entries: dict[str, dict]):
        self._data = dict(entries)

    def get(self, sid: str):
        return self._data.get(sid)

    def put(self, sid: str, entry: dict) -> None:
        self._data[sid] = entry

    def group_by_type(self, source_ids: list[str]) -> dict[str, list[str]]:
        groups: dict[str, list[str]] = {}
        for sid in source_ids:
            entry = self._data.get(sid)
            if entry:
                groups.setdefault(entry["type"], []).append(entry["name"])
        return groups


def _build_export_mock_responses(page_html: str):
    """Return a _request side_effect that serves the tracklist page.

    export_tracklist fetches only that page now; the tracklist lines are
    synthesized from its rows rather than pulled from the export API.
    """
    page_resp = MagicMock()
    page_resp.status_code = 200
    page_resp.text = page_html
    page_resp.url = (
        "https://www.1001tracklists.com/tracklist/abc123/"
        "fred-again-alexandra-palace-2026.html"
    )

    def _side_effect(method, url, *args, **kwargs):
        return page_resp

    return _side_effect


def test_reidentify_clears_stale_location_when_linked_event_location_appears(tmp_path):
    """End-to-end cleanup: a file that previously carried
    CRATEDIGGER_1001TL_LOCATION = "Alexandra Palace London" is
    re-identified against a tracklist page whose h1 now links a
    /source/ of type "Event Location". The full pipeline (real
    export_tracklist -> real parse_tracklist_lines -> real
    embed_chapters) must emit a TTV=70 tag map that:

      - sets CRATEDIGGER_1001TL_VENUE from the linked Event Location, and
      - clears CRATEDIGGER_1001TL_LOCATION via the CLEAR_TAG sentinel.

    No fixture MKV or mkvpropedit invocation is needed: we patch
    write_merged_tags to capture its arguments and MKVPROPEDIT_PATH so
    the chapter-XML subprocess is a no-op.
    """
    # Page HTML with a linked Event Location source. Suppression upstream
    # (in export_tracklist) will blank export.location because the source
    # is location-bearing; the cleanup itself happens inside embed_chapters
    # when it sees VENUE in the resulting tags.
    h1_inner = (
        '<a href="/dj/fredagain/index.html" class="notranslate ">Fred again..</a>'
        ' @ <a href="/source/venue/alexandra-palace/index.html">Alexandra Palace</a>,'
        " Alexandra Palace London, United Kingdom 2026-02-27"
    )
    page_html = _build_minimal_page_html(h1_inner)

    cache = _StubSourceCache(
        {
            "venue": {
                "name": "Alexandra Palace",
                "type": "Event Location",
                "country": "United Kingdom",
            },
        }
    )
    session = TracklistSession(source_cache=cache)

    with (
        patch.object(
            session, "_request", side_effect=_build_export_mock_responses(page_html)
        ),
        patch.object(session, "_fetch_dj_profile", return_value={"artwork_url": ""}),
    ):
        export = session.export_tracklist("abc123")

    # Sanity check the export-layer contract these tests are built on:
    # the h1 location is suppressed when a linked Event Location is present,
    # and sources_by_type carries the venue.
    assert export.location == ""
    assert export.sources_by_type.get("Event Location") == ["Alexandra Palace"]

    chapters = parse_tracklist_lines(export.lines)
    assert len(chapters) >= 2

    fake_mkv = tmp_path / "fred-again-alexandra-palace.mkv"
    fake_mkv.write_bytes(b"")

    with (
        patch("festival_organizer.metadata.MKVPROPEDIT_PATH", "/bin/true"),
        patch("festival_organizer.tracklists.chapters.write_merged_tags") as mock_write,
        patch("subprocess.run") as mock_run,
    ):
        mock_run.return_value = MagicMock(returncode=0, stdout="", stderr="")
        mock_write.return_value = True
        embed_chapters(
            fake_mkv,
            chapters,
            tracklist_url=export.url,
            tracklist_title=export.title,
            sources_by_type=export.sources_by_type,
            country=export.country,
            location=export.location,
        )

    # write_merged_tags is called with tags keyed by target-type value; 70
    # is the album-level map.
    album_tags = mock_write.call_args[0][1][70]
    assert album_tags["CRATEDIGGER_1001TL_VENUE"] == "Alexandra Palace"
    assert album_tags["CRATEDIGGER_1001TL_LOCATION"] is CLEAR_TAG


def test_reidentify_writes_location_when_no_linked_location_source(tmp_path):
    """Companion to the cleanup case: when the page's only linked source
    is NOT location-bearing (e.g. an Event Promoter like USB002), the h1
    tail's free-text venue string survives and is written to
    CRATEDIGGER_1001TL_LOCATION. The full pipeline is exercised; no
    mocks between export_tracklist and embed_chapters.
    """
    h1_inner = (
        '<a href="/dj/fredagain/index.html" class="notranslate ">Fred again..</a>'
        ' @ <a href="/source/abc/usb002/index.html">USB002</a>,'
        " Alexandra Palace London, United Kingdom 2026-02-27"
    )
    page_html = _build_minimal_page_html(h1_inner)

    # Event Promoter is NOT in LOCATION_BEARING_TYPES, so export.location
    # must survive and flow through to the tag map.
    cache = _StubSourceCache(
        {
            "abc": {
                "name": "USB002",
                "type": "Event Promoter",
                "country": "United Kingdom",
            },
        }
    )
    session = TracklistSession(source_cache=cache)

    with (
        patch.object(
            session, "_request", side_effect=_build_export_mock_responses(page_html)
        ),
        patch.object(session, "_fetch_dj_profile", return_value={"artwork_url": ""}),
    ):
        export = session.export_tracklist("abc123")

    assert export.location == "Alexandra Palace London"
    # Country is now extracted from the h1 tail even when a linked source
    # is present: previously this only populated when no source link
    # existed at all.
    assert export.country == "United Kingdom"

    chapters = parse_tracklist_lines(export.lines)
    assert len(chapters) >= 2

    fake_mkv = tmp_path / "fred-again-usb002.mkv"
    fake_mkv.write_bytes(b"")

    with (
        patch("festival_organizer.metadata.MKVPROPEDIT_PATH", "/bin/true"),
        patch("festival_organizer.tracklists.chapters.write_merged_tags") as mock_write,
        patch("subprocess.run") as mock_run,
    ):
        mock_run.return_value = MagicMock(returncode=0, stdout="", stderr="")
        mock_write.return_value = True
        embed_chapters(
            fake_mkv,
            chapters,
            tracklist_url=export.url,
            tracklist_title=export.title,
            sources_by_type=export.sources_by_type,
            country=export.country,
            location=export.location,
        )

    album_tags = mock_write.call_args[0][1][70]
    assert album_tags["CRATEDIGGER_1001TL_LOCATION"] == "Alexandra Palace London"
    assert album_tags["CRATEDIGGER_1001TL_COUNTRY"] == "United Kingdom"
    # No venue / festival / conference / radio applies, so they are cleared
    # by the blanket managed-tag sweep.
    assert album_tags["CRATEDIGGER_1001TL_VENUE"] is CLEAR_TAG


def test_export_keeps_weekend_designator_despite_linked_festival(tmp_path):
    """Sub-event designators ("Weekend 1"/"Weekend 2") in the h1 tail are
    NOT redundant with the linked festival source: Tomorrowland and
    Coachella run the same lineup twice and the weekend is the only
    disambiguator. The suppression rule must keep them in
    export.location (and hence CRATEDIGGER_1001TL_LOCATION) while
    continuing to drop freeform venue tails (covered by the cleanup test
    above)."""
    h1_inner = (
        '<a href="/dj/alesso/index.html" class="notranslate ">Alesso</a>'
        ' @ Mainstage, <a href="/source/fgcfkm/tomorrowland/index.html">Tomorrowland</a>'
        " Weekend 1, Belgium 2026-07-19"
    )
    page_html = _build_minimal_page_html(h1_inner)

    cache = _StubSourceCache(
        {
            "fgcfkm": {
                "name": "Tomorrowland",
                "type": "Open Air / Festival",
                "country": "Belgium",
            },
        }
    )
    session = TracklistSession(source_cache=cache)

    with (
        patch.object(
            session, "_request", side_effect=_build_export_mock_responses(page_html)
        ),
        patch.object(session, "_fetch_dj_profile", return_value={"artwork_url": ""}),
    ):
        export = session.export_tracklist("dr4mczt")

    assert export.location == "Weekend 1"
    assert export.sources_by_type == {"Open Air / Festival": ["Tomorrowland"]}

    chapters = parse_tracklist_lines(export.lines)
    fake_mkv = tmp_path / "alesso-tml-we1.mkv"
    fake_mkv.write_bytes(b"")

    with (
        patch("festival_organizer.metadata.MKVPROPEDIT_PATH", "/bin/true"),
        patch("festival_organizer.tracklists.chapters.write_merged_tags") as mock_write,
        patch("subprocess.run") as mock_run,
    ):
        mock_run.return_value = MagicMock(returncode=0, stdout="", stderr="")
        mock_write.return_value = True
        embed_chapters(
            fake_mkv,
            chapters,
            tracklist_url=export.url,
            tracklist_title=export.title,
            sources_by_type=export.sources_by_type,
            country=export.country,
            location=export.location,
        )

    album_tags = mock_write.call_args[0][1][70]
    assert album_tags["CRATEDIGGER_1001TL_LOCATION"] == "Weekend 1"
    assert album_tags["CRATEDIGGER_1001TL_FESTIVAL"] == "Tomorrowland"


def _export_country(h1_inner: str, source_country: str) -> str:
    """Country export_tracklist derives for a page linking one festival source."""
    cache = _StubSourceCache(
        {
            "fgcfkm": {
                "name": "Tomorrowland",
                "type": "Open Air / Festival",
                "country": source_country,
            },
        }
    )
    session = TracklistSession(source_cache=cache)
    with (
        patch.object(
            session,
            "_request",
            side_effect=_build_export_mock_responses(
                _build_minimal_page_html(h1_inner)
            ),
        ),
        patch.object(session, "_fetch_dj_profile", return_value={"artwork_url": ""}),
    ):
        return session.export_tracklist("abc123").country


def test_country_in_the_title_wins_over_the_festival_source_default():
    """A touring edition filed under the main festival source keeps its own country.

    1001TL files Tomorrowland Thailand under the Belgian "Tomorrowland" source;
    only the h1 tail says Thailand.
    """
    h1_inner = (
        '<a href="/dj/alanwalker/index.html">Alan Walker</a>'
        ' @ Mainstage, <a href="/source/fgcfkm/tomorrowland/index.html">Tomorrowland</a>,'
        " Thailand 2026-12-11"
    )
    assert _export_country(h1_inner, "Belgium") == "Thailand"


def test_festival_source_country_is_used_when_the_title_names_none():
    h1_inner = (
        '<a href="/dj/alanwalker/index.html">Alan Walker</a>'
        ' @ Mainstage, <a href="/source/fgcfkm/tomorrowland/index.html">Tomorrowland</a>'
        " 2026-07-19"
    )
    assert _export_country(h1_inner, "Belgium") == "Belgium"
