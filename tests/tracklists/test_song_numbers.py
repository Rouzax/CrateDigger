"""The 1001Tracklists number of every track, kept for the Kodi add-on's index."""

import json
from unittest.mock import MagicMock, patch

import pytest

from festival_organizer import paths
from festival_organizer.tracklists import canary
from festival_organizer.tracklists.api import Track, TracklistExport, _parse_tracks
from festival_organizer.tracklists.cli_handler import _fetch_and_embed
from festival_organizer.tracklists.overlays import AssembledChapter
from festival_organizer.tracklists.song_numbers import SongNumbers, store
from tests.tracklists.test_overlay_chapters_e2e import _make_config
from tests.tracklists.test_parse_tracks import FIXTURE


def song(text, number="", *, mashup=False, part=False, overlay=False, **kw):
    artist, _, title = text.partition(" - ")
    return Track(
        start_ms=0,
        raw_text=text,
        artist_slugs=[artist.lower()],
        artist_names=[artist],
        genres=[],
        title=title,
        track_id=number,
        is_mashup=mashup,
        is_subcomponent=part,
        is_overlay=overlay or part,
        **kw,
    )


def chapter(*songs, start=0):
    return AssembledChapter(start, "", songs[0], list(songs[1:]))


def track(title, start=0):
    return {
        "start": start,
        "title": title,
        "artists": [],
        "version": None,
        "song_id": None,
        "components": [],
    }


def applied(title, tracklist="abc", start=0, others=()):
    result = track(title, start)
    SongNumbers([tracklist, *others]).apply(tracklist, result)
    return result


def same(one, other):
    """Whether two rows with a different number count as one song."""
    store("s1", 0, [chapter(song(one, "n1"))])
    store("s2", 0, [chapter(song(other, "n2"))])
    numbers = SongNumbers(["s1", "s2"])
    return numbers.song_id("n1") == numbers.song_id("n2")


def test_the_page_gives_every_known_track_its_number():
    tracks = _parse_tracks(FIXTURE.read_text(encoding="utf-8"))
    assert all(t.track_id for t in tracks if t.is_subcomponent)
    assert sum(bool(t.track_id) for t in tracks) > len(tracks) * 0.8
    by_number = {}
    for t in tracks:
        if t.track_id:
            by_number.setdefault(t.track_id, set()).add(t.raw_text)
    assert all(len(names) == 1 for names in by_number.values())


def test_a_page_without_any_number_is_reported():
    html = FIXTURE.read_text(encoding="utf-8")
    label = "track page address"
    assert label not in canary.check_tracklist_page(html)
    assert label in canary.check_tracklist_page(html.replace('"/track/', '"/song/'))


def test_a_plain_track_gets_its_song_and_version():
    store("abc", 0, [chapter(song("A - One (B Remix)", "n1"))])
    result = applied("One (B Remix)")
    assert (result["song_id"], result["version"]) == ("n1", "B Remix")
    assert result["components"] == []


@pytest.mark.parametrize(("title", "start"), [("Two", 0), ("One", 1)])
def test_another_song_or_time_than_in_the_video_is_left_alone(title, start):
    store("abc", 0, [chapter(song("A - One", "n1"))])
    assert applied(title, start=start) == track(title, start)


def test_a_mashup_gets_its_songs():
    store(
        "abc",
        0,
        [
            chapter(
                song("A vs. B - One vs. Two (C Mashup)", "m1", mashup=True),
                song("A - One", "n1", part=True, label="Label"),
                song("B - Two (Acappella)", "n2", part=True),
            )
        ],
    )
    result = applied("One vs. Two (C Mashup)")
    assert (result["song_id"], result["version"]) == (None, None)
    assert result["components"] == [
        {
            "title": "One",
            "artist": "A",
            "artists": [{"name": "A", "slug": "a"}],
            "labels": ["Label"],
            "version": None,
            "unreleased": False,
            "song_id": "n1",
        },
        {
            "title": "Two (Acappella)",
            "artist": "B",
            "artists": [{"name": "B", "slug": "b"}],
            "labels": [],
            "version": "Acappella",
            "unreleased": False,
            "song_id": "n2",
        },
    ]


def test_a_layered_song_makes_components_too():
    store(
        "abc",
        0,
        [
            chapter(
                song("A - One", "n1"),
                song("B - Two", "n2", overlay=True),
                song("C - ID", "", overlay=True),
            )
        ],
    )
    result = applied("One vs. Two vs. ID")
    assert result["song_id"] is None
    assert [c["song_id"] for c in result["components"]] == ["n1", "n2", None]
    assert [c["unreleased"] for c in result["components"]] == [False, False, True]


def test_a_layered_mashup_comes_after_the_track_below_it():
    store(
        "abc",
        0,
        [
            chapter(
                song("A - One", "n1"),
                song("B vs. C - Two vs. Three", "m1", mashup=True, overlay=True),
                song("B - Two", "n2", part=True),
                song("C - Three", "n3", part=True),
            )
        ],
    )
    result = applied("One vs. Two vs. Three")
    assert [c["song_id"] for c in result["components"]] == ["n1", "n2", "n3"]


def test_a_mashup_without_parts_is_no_song():
    store("abc", 0, [chapter(song("A vs. B - One vs. Two", "m1"))])
    assert applied("One vs. Two") == track("One vs. Two")


@pytest.mark.parametrize(
    ("one", "other"),
    [
        ("A ft. H - One", "A ft. H - One (Acappella)"),
        ("A - One", "a - ONE (B & C Rework)"),
        ("A - One (B Remix)", "A - One (B Remix 2024)"),
        ("Tiësto - Été", "Tiesto - Ete (Extended Mix)"),
        ("A - One (Lose My Mind)", "A - One (Lose My Mind) (B Bootleg)"),
        ("A - One ft. H (B Edit)", "A - One"),
    ],
)
def test_versions_are_one_song(one, other):
    assert same(one, other)


@pytest.mark.parametrize(
    ("one", "other"),
    [
        ("A - One", "B - One"),
        ("A - One", "A - Two"),
        ("A - One (Lose My Mind)", "A - One (Find My Mind)"),
        ("A - (Remix)", "A - (Edit)"),
    ],
)
def test_other_songs_stay_apart(one, other):
    assert not same(one, other)


def test_the_note_of_an_editor_does_not_hide_the_song():
    store("s1", 0, [chapter(song("A - One", "n1", qualifier="(ID Remix)"))])
    store("s2", 0, [chapter(song("A - One", "n1"))])
    first = applied("One (ID Remix)", "s1", others=["s2"])
    assert (first["song_id"], first["version"]) == ("n1", "ID Remix")
    assert applied("One", "s2")["song_id"] == "n1"


def test_an_older_track_follows_its_song_to_another_number():
    store("s1", 0, [chapter(song("A - One", "n5"))])
    store("s2", 0, [chapter(song("A - One (Edit)", "n1"))])
    old = {"song_id": "n5", "components": [{"song_id": "n5"}, {"song_id": "gone"}]}
    SongNumbers(["s1", "s2"]).refresh(old)
    assert old == {
        "song_id": "n1",
        "components": [{"song_id": "n1"}, {"song_id": "gone"}],
    }


def test_each_source_of_a_tracklist_keeps_its_own_times():
    store("abc", 1, [chapter(song("A - One", "n1"), start=5000)])
    store("abc", 2, [chapter(song("A - One", "n1"), start=9000)])
    assert applied("One", start=5000)["song_id"] == "n1"
    assert applied("One", start=9000)["song_id"] == "n1"


@pytest.mark.parametrize("text", ["{", "{}", '[{"start": 0}]', "[1]"])
def test_a_damaged_file_only_costs_the_numbers(text):
    store("abc", 0, [chapter(song("A - One", "n1"))])
    [file] = (paths.state_dir() / "song_numbers").iterdir()
    file.write_text(text, encoding="utf-8")
    assert applied("One") == track("One")


def test_an_odd_id_is_no_path():
    store("../x", 0, [chapter(song("A - One", "n1"))])
    assert not paths.state_dir().exists() or not any(paths.state_dir().rglob("*.json"))
    assert applied("One", "../x") == track("One")


def test_a_folder_that_cannot_be_written_does_not_stop_identify():
    paths.state_dir().mkdir(parents=True, exist_ok=True)
    (paths.state_dir() / "song_numbers").write_text("in the way")
    store("abc", 0, [chapter(song("A - One", "n1"))])


@pytest.mark.parametrize("preview", [False, True])
def test_identify_keeps_the_numbers_unless_it_only_shows(tmp_path, preview):
    first, second = song("A - One", "n1"), song("B - Two", "n2")
    second.start_ms = 60_000
    export = TracklistExport(
        lines=["[00:00] A - One", "[01:00] B - Two"],
        url="https://www.1001tracklists.com/tracklist/abc/x.html",
        title="Set",
        tracks=[first, second],
    )
    module = "festival_organizer.tracklists.cli_handler"
    with (
        patch(f"{module}.embed_chapters", return_value=True),
        patch(f"{module}.extract_existing_chapters", return_value=None),
        patch(f"{module}.extract_stored_tracklist_info", return_value=None),
    ):
        session = MagicMock()
        session.export_tracklist.return_value = export
        _fetch_and_embed(
            session,
            export.url,
            tmp_path / "set.mkv",
            _make_config(),
            preview=preview,
            quiet=True,
            language="eng",
            tracklist_id="abc",
            duration_seconds=600.0,
        )
    files = list((paths.state_dir() / "song_numbers").glob("*"))
    if preview:
        assert files == []
    else:
        [file] = files
        kept = json.loads(file.read_text(encoding="utf-8"))
        assert [e["songs"][0]["number"] for e in kept] == ["n1", "n2"]
        assert applied("Two", start=60_000)["song_id"] == "n2"
