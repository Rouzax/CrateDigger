"""The index file for the Kodi add-on."""

import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest
from PIL import Image

from festival_organizer import kodi_index, metadata
from festival_organizer.config import Config
from festival_organizer.kodi_art import (
    ARTISTS,
    BACKGROUNDS,
    accent_color,
    artist_poster,
)
from festival_organizer.kodi_index import INDEX_FILE, read_tracks, write_index
from festival_organizer.poster import wcag_contrast
from festival_organizer.templates import render_folder
from festival_organizer.tracklists.api import Track
from festival_organizer.tracklists.dj_cache import DjCache
from festival_organizer.tracklists.overlays import AssembledChapter
from festival_organizer.tracklists.song_numbers import store
from tests.conftest import TEST_CONFIG, make_mediafile

TRACK = {
    "id": 1,
    "start": 0,
    "title": "One",
    "artist": "Argy",
    "artists": [{"name": "Argy", "slug": "argy"}],
    "labels": [],
    "genres": [],
}


@pytest.fixture
def config(tmp_path, monkeypatch):
    cfg = Config(TEST_CONFIG)
    monkeypatch.setattr(type(cfg), "dj_cache", DjCache(tmp_path / "dj.json"))
    monkeypatch.setattr(type(cfg), "artist_aliases", {}, raising=False)
    return cfg


@pytest.fixture
def lib(tmp_path, monkeypatch):
    """The library root; every video has one track unless a test says otherwise."""
    monkeypatch.setattr(
        kodi_index,
        "read_tracks",
        lambda _v: [{**TRACK, "artists": [{**a} for a in TRACK["artists"]]}],
    )
    root = tmp_path / "lib"
    root.mkdir()
    return root


def add(root, artist="Argy", tracklist="abc123", **kw):
    video = root / artist / f"{kw.pop('stem', artist)}.mkv"
    video.parent.mkdir(exist_ok=True)
    video.write_bytes(b"video")
    video.with_suffix(".nfo").write_text(
        "<musicvideo><dateadded>2026-05-07 13:47:41</dateadded></musicvideo>"
    )
    kw = {
        "content_type": "festival_set",
        "artists": [artist],
        "artist_slugs": [artist.lower()],
        "festival": "Head Trip",
        "year": "2026",
        "tracklists_url": f"https://www.1001tracklists.com/tracklist/{tracklist}/x.html",
        **kw,
    }
    return video, make_mediafile(source_path=video, artist=artist, **kw)


def picture(path, color):
    path.parent.mkdir(parents=True, exist_ok=True)
    Image.new("RGB", (320, 180), color).save(path)
    return path


def write(root, config, files, posters=None, festivals=None):
    result = write_index(files, config, root, posters or {}, festivals or {}, "1.2.3")
    return result, json.loads((root / INDEX_FILE).read_text(encoding="utf-8"))


def test_a_set_with_everything(lib, config):
    video, mf = add(
        lib,
        date="2026-05-01",
        stage="Mainstage",
        set_title="WE2",
        country="Belgium",
        genres=["Trance"],
        duration_seconds=3605.25,
        width=3840,
        height=2160,
        video_format="av1",
        color_transfer="smpte2084",
        audio_format="opus",
        audio_channels=2,
    )
    picture(video.parent / "Argy-thumb.jpg", (200, 20, 20))
    (video.parent / "folder.jpg").write_bytes(b"folder")
    poster = lib / ".cratedigger/kodi/festivals/head-trip-2026-0a1b2c3d4e5f.jpg"
    result, index = write(lib, config, [(video, mf)], {"Head Trip 2026": poster})

    assert (result.written, result.sets) == (True, 1)
    assert (index["schema"], index["cratedigger"]) == (1, "1.2.3")
    [entry] = index["sets"]
    assert {k: entry[k] for k in ("id", "artists", "groups", "edition", "weekend")} == {
        "id": "abc123",
        "artists": ["argy"],
        "groups": [],
        "edition": "Head Trip 2026",
        "weekend": "WE2",
    }
    assert (entry["duration"], entry["date"]) == (3605250, "2026-05-01")
    assert entry["media"] == {
        "width": 3840,
        "height": 2160,
        "video_codec": "av1",
        "audio_codec": "opus",
        "audio_channels": 2,
        "color_transfer": "smpte2084",
    }
    assert (entry["venue"], entry["poster"], entry["fanart"]) == (None, None, None)
    red, green, blue = bytes.fromhex(entry["accent"])
    assert red > 200 and green < 150 and blue < 150
    with Image.open(lib / entry["background"]["path"]) as im:
        assert im.size == (1280, 720)
    assert entry["video"] == "Argy/Argy.mkv"
    assert entry["thumb"]["path"] == "Argy/Argy-thumb.jpg"
    assert re.fullmatch("[0-9a-f]{12}", entry["thumb"]["hash"])
    assert re.fullmatch(r"2026-05-0\dT\d\d:47:41Z", entry["added"])
    assert index["editions"] == [
        {
            "key": "Head Trip 2026",
            "name": "Head Trip",
            "year": 2026,
            "poster": {
                "path": poster.relative_to(lib).as_posix(),
                "hash": "0a1b2c3d4e5f",
            },
        }
    ]
    [artist] = index["artists"]
    assert (artist["name"], artist["poster"]["path"]) == ("Argy", "Argy/folder.jpg")


# Name, folders of the festival sets and of concerts, artists that have a folder.
STYLES = [
    ("artist_flat", None, {"alok", "b"}),
    ("place_flat", None, {"b"}),
    ("artist_nested", None, {"alok", "b"}),
    ("place_nested", None, {"b"}),
    ("own", "Sets/{year}/{place}", set()),
    ("fixed", "Sets/{artist}", {"alok", "b"}),
    ("root", "", set()),
]


@pytest.mark.parametrize(("style", "template", "with_folder"), STYLES)
def test_every_folder_style_gives_the_same_index(
    lib, config, monkeypatch, style, template, with_folder
):
    config.dj_cache.put(
        "alok", {"name": "ALOK", "aliases": [{"slug": "other", "name": "OTHER"}]}
    )
    layouts = dict(config.layouts)
    if template is not None:
        layouts[style] = {"festival_set": template, "concert_film": template}
    monkeypatch.setattr(type(config), "layouts", layouts)
    monkeypatch.setitem(config._data, "default_layout", style)

    def build(layout_name):
        monkeypatch.setitem(config._data, "default_layout", layout_name)
        root = lib / layout_name
        files = []
        for number, (artist, slug, billed, kind, festival) in enumerate(
            (
                ("ALOK", "alok", "ALOK", "festival_set", "Head Trip"),
                ("ALOK", "other", "OTHER", "festival_set", "Other Fest"),
                ("B", "b", "B", "concert_film", ""),
            )
        ):
            mf = make_mediafile(
                source_path=Path("x.mkv"),
                artist=artist,
                artists=[artist],
                artist_slugs=[slug],
                artists_1001tl=[billed],
                content_type=kind,
                festival=festival,
                place=festival,
                place_kind="festival" if festival else "artist",
                title="Live" if kind == "concert_film" else "",
                year="2026",
                tracklists_url=f"https://www.1001tracklists.com/tracklist/id{number}/",
            )
            layout = config.get_layout_template(kind)
            folder = root / render_folder(mf, config) if layout else root
            folder.mkdir(parents=True, exist_ok=True)
            video = folder / f"{number}.mkv"
            video.write_bytes(b"video")
            video.with_suffix(".nfo").write_text(
                "<musicvideo><dateadded>2026-05-07 13:47:41</dateadded></musicvideo>"
            )
            picture(folder / f"{number}-thumb.jpg", ("red", "blue", "green")[number])
            while folder != root:
                picture(folder / "folder.jpg", "white")
                folder = folder.parent
            files.append((video, mf))
        _result, index = write(root, config, files)
        for artist in index["artists"]:
            assert (root / artist["poster"]["path"]).exists()
        return index

    def meaning(index):
        def plain(entry):
            hidden = {"video", "poster", "thumb"}
            return {k: v for k, v in entry.items() if k not in hidden}

        sets = sorted(index["sets"], key=lambda s: s["id"])
        artists = sorted(index["artists"], key=lambda a: a["slug"])
        editions = sorted(index["editions"], key=lambda e: e["key"])
        return [[plain(e) for e in part] for part in (sets, artists, editions)]

    index = build(style)
    folders = {
        a["slug"]
        for a in index["artists"]
        if a["poster"]["path"].endswith("folder.jpg")
    }
    assert folders == with_folder
    assert [s["edition"] for s in sorted(index["sets"], key=lambda s: s["id"])] == [
        "Head Trip 2026",
        "Other Fest 2026",
        None,
    ]
    if style != "artist_flat":
        assert meaning(index) == meaning(build("artist_flat"))


def test_ids_that_are_missing_or_shared_come_from_the_path(lib, config):
    files = [
        add(lib, "A", "same"),
        add(lib, "B", "same"),
        add(lib, "C", tracklists_url=""),
        add(lib, "D", "own"),
    ]
    _result, index = write(lib, config, files)
    ids = [s["id"] for s in index["sets"]]
    assert ids[3] == "own"
    assert all(re.fullmatch("p-[0-9a-f]{12}", i) for i in ids[:3])
    assert len(set(ids)) == 4


def test_one_artist_has_one_slug(lib, config):
    config.dj_cache.put(
        "tiesto",
        {"name": "Tiësto", "aliases": [{"slug": "verwest", "name": "VER:WEST"}]},
    )
    config.dj_cache.put("arminvanbuuren", {"name": "Armin van Buuren"})
    files = [
        add(lib, "VER:WEST".replace(":", ""), "a", artist_slugs=["verwest"]),
        add(
            lib,
            "Armin van Buuren",
            "b",
            artist_slugs=["armin-van-buuren"],
        ),
    ]
    _result, index = write(lib, config, files)
    assert {s["artists"][0] for s in index["sets"]} == {"tiesto", "arminvanbuuren"}


def test_an_alias_under_an_old_slug_is_still_the_artist(lib, config, monkeypatch):
    config.dj_cache.put(
        "alok",
        {"name": "ALOK", "aliases": [{"slug": "other-br", "name": "OTHER"}]},
    )
    track = {**TRACK, "artists": [{"name": "OTHER", "slug": "other-old"}]}
    monkeypatch.setattr(kodi_index, "read_tracks", lambda _v: [track])
    # The analyzer already gives the main name, next to the slug from the file.
    _result, index = write(
        lib,
        config,
        [add(lib, "ALOK", artist_slugs=["other-old"], artists_1001tl=["OTHER"])],
    )
    [entry] = index["sets"]
    assert entry["artists"] == ["alok"]
    assert entry["tracks"][0]["artists"][0]["slug"] == "alok"
    assert [a["slug"] for a in index["artists"]] == ["alok"]


def test_an_older_spelling_of_a_sign_is_the_same_artist(lib, config):
    config.dj_cache.put("kislashki", {"name": "KI/KI"})
    video, mf = add(lib, "KIKI", artist_slugs=["kiandki"], artists_1001tl=["KI/KI"])
    _result, index = write(lib, config, [(video, mf)])
    assert index["sets"][0]["artists"] == ["kislashki"]


def test_the_users_own_alias_goes_by_the_main_name(lib, config):
    files = [
        add(
            lib,
            "Main Name",
            "a",
            stem="alias",
            artist_slugs=["side-name"],
            artists_1001tl=["Side Name"],
        ),
        add(lib, "Main Name", "b", stem="main", artist_slugs=["main-name"]),
    ]
    _result, index = write(lib, config, files)
    first, second = (s["artists"] for s in index["sets"])
    assert first == second and len(index["artists"]) == 1


def test_another_artist_of_the_same_name_stays_apart(lib, config):
    config.dj_cache.put("echo-us", {"name": "Echo"})
    files = [
        add(lib, "Echo", "a", stem="uk", artist_slugs=["echo-uk"]),
        add(lib, "Echo", "b", stem="us", artist_slugs=["echo-us"]),
    ]
    _result, index = write(lib, config, files)
    assert [s["artists"] for s in index["sets"]] == [["echo-uk"], ["echo-us"]]


def test_a_member_without_slug_gets_it_from_their_own_profile(config):
    cache = config.dj_cache
    cache.put("duo", {"name": "Duo", "members": [{"name": "One"}]})
    cache.put("one", {"name": "One", "member_of": [{"name": "Duo", "slug": "duo"}]})
    assert cache.group_members() == {"duo": [{"name": "One", "slug": "one"}]}
    assert cache.derive_group_members() == {"duo": ["One"]}


def test_groups_and_their_members(lib, config):
    config.dj_cache.put(
        "trio",
        {"name": "Trio", "members": [{"name": "One", "slug": "one"}, {"name": "Two"}]},
    )
    _result, index = write(lib, config, [add(lib, "Trio")])
    assert index["sets"][0]["groups"] == ["trio"]
    assert index["groups"][0]["members"] == [
        {"name": "One", "slug": "one"},
        {"name": "Two", "slug": None},
    ]
    assert {a["slug"] for a in index["artists"]} == {"trio", "one"}


def test_an_unreadable_video_keeps_its_entry(lib, config, monkeypatch):
    first, second = add(lib, "A", "a"), add(lib, "B", "b", festival="Other")
    _result, before = write(lib, config, [first, second])
    new = add(lib, "C", "c")

    def fail(video):
        if video.stem != "A":
            raise OSError("share gone")
        return []

    monkeypatch.setattr(kodi_index, "read_tracks", fail)
    result, after = write(lib, config, [first, second, new])
    assert (result.kept, result.left_out) == (["B/B.mkv"], ["C/C.mkv"])
    assert after["sets"][1] == before["sets"][1]
    assert "Other 2026" in {e["key"] for e in after["editions"]}
    assert "Other" in {f["name"] for f in after["festivals"]}
    assert "b" in {a["slug"] for a in after["artists"]}


MEDIA_KEYS = {
    "width",
    "height",
    "video_codec",
    "audio_codec",
    "audio_channels",
    "color_transfer",
}


def test_a_festival_has_one_entry_for_all_its_years(lib, config):
    files = [
        add(lib, "A", "a"),
        add(lib, "B", "b", year="2025"),
        add(lib, "C", "c", festival="Other"),
    ]
    poster = lib / ".cratedigger/kodi/festivals/head-trip-0a1b2c3d4e5f.jpg"
    poster.parent.mkdir(parents=True)
    poster.write_bytes(b"poster")
    image = {"path": poster.relative_to(lib).as_posix(), "hash": "0a1b2c3d4e5f"}
    expected = [
        {"name": "Head Trip", "poster": image},
        {"name": "Other", "poster": None},
    ]
    _result, index = write(lib, config, files, festivals={"Head Trip": poster})
    assert index["festivals"] == expected
    assert {e["name"] for e in index["editions"]} == {"Head Trip", "Other"}

    # A poster that could not be drawn now: the previous one is used.
    _result, index = write(lib, config, files)
    assert index["festivals"] == expected
    poster.unlink()
    _result, index = write(lib, config, files)
    assert index["festivals"][0] == {"name": "Head Trip", "poster": None}


def test_an_index_without_festivals_is_not_damaged(lib, config, caplog):
    files = [add(lib, "A", "a")]
    _result, index = write(lib, config, files)
    del index["festivals"]
    (lib / INDEX_FILE).write_text(json.dumps(index))
    _result, index = write(lib, config, files)
    assert index["festivals"] == [{"name": "Head Trip", "poster": None}]
    assert "damaged" not in caplog.text


def test_unknown_picture_and_sound_are_null(lib, config):
    _result, index = write(lib, config, [add(lib)])
    assert index["sets"][0]["media"] == dict.fromkeys(MEDIA_KEYS)


@pytest.mark.parametrize("older", [None, {"width": 1920}])
def test_a_set_kept_from_an_older_index_has_every_media_key(
    lib, config, monkeypatch, older
):
    files = [add(lib, "A", "a"), add(lib, "B", "b")]
    _result, index = write(lib, config, files)
    index["sets"][0].pop("media")
    if older:
        index["sets"][0]["media"] = older
    (lib / INDEX_FILE).write_text(json.dumps(index))

    def read(video):
        if video.stem == "A":
            raise OSError("share gone")
        return []

    monkeypatch.setattr(kodi_index, "read_tracks", read)
    result, after = write(lib, config, files)
    assert result.kept == ["A/A.mkv"]
    assert after["sets"][0]["media"] == dict.fromkeys(MEDIA_KEYS) | (older or {})


def test_a_kept_set_and_a_new_one_share_the_slug(lib, config, monkeypatch):
    config.dj_cache.put("above-&-beyond", {"name": "Above & Beyond"})
    files = [
        add(lib, "Above & Beyond", tl, stem=tl, artist_slugs=["above-&-beyond"])
        for tl in ("a", "b")
    ]
    write(lib, config, files)
    path = lib / INDEX_FILE
    path.write_text(path.read_text().replace("above-&-beyond", "aboveandbeyond"))

    def read(video):
        if video.stem == "a":
            raise OSError("share gone")
        return []

    monkeypatch.setattr(kodi_index, "read_tracks", read)
    _result, index = write(lib, config, files)
    assert [s["artists"] for s in index["sets"]] == [["aboveandbeyond"]] * 2
    assert [a["slug"] for a in index["artists"]] == ["aboveandbeyond"]


def test_damaged_entries_do_not_cost_the_good_ones(lib, config, monkeypatch):
    files = [add(lib, n, n.lower()) for n in ("A", "B", "C")]
    _result, index = write(lib, config, files)
    index["sets"][1] = {"video": "B/B.mkv"}
    index["artists"].insert(0, None)
    (lib / INDEX_FILE).write_text(json.dumps(index))

    def read(video):
        if video.stem != "C":
            raise OSError("share gone")
        return []

    monkeypatch.setattr(kodi_index, "read_tracks", read)
    result, after = write(lib, config, files)
    assert (result.kept, result.left_out) == (["A/A.mkv"], ["B/B.mkv"])
    assert {a["slug"] for a in after["artists"]} == {"a", "c"}


@pytest.mark.parametrize(
    "damage",
    [
        lambda i: i["artists"][0].pop("poster"),
        lambda i: i["groups"][0]["members"][0].pop("slug"),
        lambda i: i["sets"][0].update(title="\ud800"),
        lambda i: i["sets"][0].update(added="2026-02-30T12:00:00Z"),
        lambda i: i["sets"][0].update(tracks=[{"artists": [None]}]),
    ],
)
def test_no_damage_in_a_kept_entry_stops_the_index(lib, config, monkeypatch, damage):
    config.dj_cache.put("a", {"name": "A", "members": [{"name": "One", "slug": "o"}]})
    files = [add(lib, "A", "a"), add(lib, "B", "b")]
    _result, index = write(lib, config, files)
    damage(index)
    (lib / INDEX_FILE).write_text(json.dumps(index))

    def read(video):
        if video.stem == "A":
            raise OSError("share gone")
        return []

    monkeypatch.setattr(kodi_index, "read_tracks", read)
    result, after = write(lib, config, files)
    assert result.written
    assert all("poster" in a for a in after["artists"])


def test_a_mistake_in_the_index_does_not_fail_the_run(lib, config, monkeypatch):
    monkeypatch.setattr(kodi_index, "build_index", lambda *_a: 1 / 0)
    assert not write_index([add(lib)], config, lib, {}, {}, "1").written


def test_an_index_that_cannot_be_read_now_is_not_replaced(lib, config, monkeypatch):
    files = [add(lib)]
    write(lib, config, files)
    path, real = lib / INDEX_FILE, Path.read_text
    before = path.read_bytes()

    def read_text(self, *args, **kwargs):
        if self == path:
            raise PermissionError("share gone")
        return real(self, *args, **kwargs)

    monkeypatch.setattr(Path, "read_text", read_text)
    assert not write_index(files, config, lib, {}, {}, "1").written
    assert path.read_bytes() == before


def test_an_nfo_that_cannot_be_read_now_does_not_change_the_date(
    lib, config, monkeypatch
):
    video, mf = add(lib)
    write(lib, config, [(video, mf)])

    def parse(_path):
        raise PermissionError("in use")

    monkeypatch.setattr(kodi_index.ET, "parse", parse)
    assert kodi_index._read_all([(video, mf)]) == [None]
    video.with_suffix(".nfo").unlink()
    monkeypatch.undo()
    assert kodi_index._added(video).endswith("Z")
    video.with_suffix(".nfo").write_text('<?xml version="1.0" encoding="bogus"?><a/>')
    assert kodi_index._added(video).endswith("Z")


def test_nothing_is_written_when_no_video_can_be_read(lib, config, monkeypatch):
    files = [add(lib)]
    write(lib, config, files)
    before = (lib / INDEX_FILE).read_bytes()

    def fail(_video):
        raise OSError("share gone")

    monkeypatch.setattr(kodi_index, "read_tracks", fail)
    assert not write_index(files, config, lib, {}, {}, "1").written
    assert not write_index([], config, lib, {}, {}, "1").written
    assert (lib / INDEX_FILE).read_bytes() == before


@pytest.mark.parametrize("text", ["{", "[]", '{"schema": 1, "sets": [1]}'])
def test_a_broken_previous_index_is_replaced(lib, config, text):
    (lib / INDEX_FILE).parent.mkdir(parents=True)
    (lib / INDEX_FILE).write_text(text)
    assert write(lib, config, [add(lib)])[0].written


def test_the_index_can_be_replaced_while_kodi_reads_it(lib, config, monkeypatch):
    real, refused = kodi_index.os.replace, []

    def replace(source, target):
        if target.name == "index.json" and len(refused) < 2:
            refused.append(1)
            raise PermissionError
        real(source, target)

    monkeypatch.setattr(kodi_index.os, "replace", replace)
    monkeypatch.setattr(kodi_index.time, "sleep", lambda _s: None)
    assert write(lib, config, [add(lib)])[0].written
    assert not list((lib / INDEX_FILE).parent.glob("*.tmp"))


def test_a_picture_is_read_again_only_after_a_change(lib, config):
    video, mf = add(lib)
    thumb = video.parent / "Argy-thumb.jpg"
    thumb.write_bytes(b"one")
    first = write(lib, config, [(video, mf)])[1]["sets"][0]["thumb"]["hash"]
    cache = lib / kodi_index._IMAGES_FILE
    cache.write_text(cache.read_text().replace(first, "aaaaaaaaaaaa"))
    again = write(lib, config, [(video, mf)])[1]["sets"][0]["thumb"]["hash"]
    assert again == "aaaaaaaaaaaa"
    thumb.write_bytes(b"other")
    assert write(lib, config, [(video, mf)])[1]["sets"][0]["thumb"]["hash"] not in (
        first,
        again,
    )


def names(folder):
    return {p.name for p in folder.glob("*.jpg")}


def test_pictures_are_made_once_and_removed_one_run_after_use(lib, config):
    video, mf = add(lib, "A", artists=["A", "B"], artist_slugs=["a", "b"])
    thumb = picture(video.with_name("A-thumb.jpg"), "red")
    backgrounds, artists = lib / BACKGROUNDS, lib / ARTISTS
    _result, index = write(lib, config, [(video, mf)])
    old, made = names(backgrounds), names(artists)
    # A has a folder, though without a picture in it, and B has none.
    assert (len(old), len(made)) == (1, 2)
    assert all((lib / a["poster"]["path"]).exists() for a in index["artists"])
    before = {p: p.stat().st_mtime_ns for p in backgrounds.iterdir()}
    write(lib, config, [(video, mf)])
    assert {p: p.stat().st_mtime_ns for p in backgrounds.iterdir()} == before

    picture(thumb, "blue")
    write(lib, config, [(video, mf)])
    assert len(names(backgrounds)) == 2
    write(lib, config, [(video, mf)])
    assert len(names(backgrounds)) == 1 and not names(backgrounds) & old
    assert not names(artists) & made


def test_an_artist_poster_shows_the_stored_photo(lib, config, tmp_path, monkeypatch):
    monkeypatch.setattr(kodi_index, "artist_cache_dir", lambda key: tmp_path / key)
    picture(tmp_path / "b" / "portrait.jpg", "green")
    files = [add(lib, "A", artists=["A", "B"], artist_slugs=["a", "b"])]
    _result, index = write(lib, config, files)
    [poster] = [a["poster"] for a in index["artists"] if a["slug"] == "b"]
    with Image.open(lib / poster["path"]) as im:
        red, green, blue = im.convert("RGB").getpixel((im.width // 2, 400))
    assert green > 100 and red < 60 and blue < 60


def test_a_damaged_photo_leaves_the_poster_to_the_thumb(tmp_path):
    portrait, thumb = tmp_path / "portrait.jpg", tmp_path / "thumb.jpg"
    portrait.write_bytes(b"no picture")
    first = artist_poster(tmp_path, "b", "B", portrait, picture(thumb, "red"))
    second = artist_poster(tmp_path, "b", "B", portrait, picture(thumb, "blue"))
    assert first.exists() and second.exists() and first != second


def test_a_damaged_set_picture_still_gives_a_poster(tmp_path):
    thumb = tmp_path / "thumb.jpg"
    thumb.write_bytes(b"no picture")
    assert artist_poster(tmp_path, "b", "B", tmp_path / "none.jpg", thumb).exists()


def test_a_group_member_without_a_photo_shows_a_set_of_the_group(
    lib, config, tmp_path, monkeypatch
):
    monkeypatch.setattr(kodi_index, "artist_cache_dir", lambda key: tmp_path / key)
    members = [{"name": "One", "slug": "one"}, {"name": "Two"}]
    config.dj_cache.put("duo", {"name": "Duo", "members": members})
    files = [add(lib, "Duo"), add(lib, "One", "def456")]
    picture(files[0][0].with_name("Duo-thumb.jpg"), "green")

    def colour():
        _result, index = write(lib, config, files)
        [poster] = [a["poster"] for a in index["artists"] if a["slug"] == "one"]
        with Image.open(lib / poster["path"]) as im:
            return im.convert("RGB").getpixel((im.width // 2, 200))

    red, green, blue = colour()
    assert green > 60 and red < 30 and blue < 30
    # A set of their own goes first.
    picture(files[1][0].with_name("One-thumb.jpg"), "blue")
    red, green, blue = colour()
    assert blue > 100 and green < 30


def test_a_far_too_large_picture_does_not_stop_the_index(lib, config, monkeypatch):
    files = [add(lib, "A", artists=["A", "B"], artist_slugs=["a", "b"])]
    picture(files[0][0].with_name("A-thumb.jpg"), "red")
    monkeypatch.setattr(Image, "MAX_IMAGE_PIXELS", 100)
    result, _index = write(lib, config, files)
    assert result.written and result.pictures_failed


def test_names_without_latin_letters_stay_apart(lib, config):
    files = [
        add(lib, name, tl, artist_slugs=[]) for name, tl in (("星", "a"), ("月", "b"))
    ]
    _result, index = write(lib, config, files)
    assert len({s["artists"][0] for s in index["sets"]}) == 2


def test_a_damaged_picture_costs_only_itself(lib, config):
    good, bad = add(lib, "A", "a"), add(lib, "B", "b")
    picture(good[0].with_name("A-thumb.jpg"), "red")
    bad[0].with_name("B-thumb.jpg").write_bytes(b"no picture")
    result, index = write(lib, config, [good, bad])
    assert result.pictures_failed
    assert [bool(s["background"]) for s in index["sets"]] == [True, False]


def test_accents_follow_the_picture_and_stay_readable():
    dark_blue = Image.new("RGB", (64, 36), (0, 0, 120))
    accent = accent_color(dark_blue)
    assert accent
    red, green, blue = bytes.fromhex(accent)
    assert blue == 255 and wcag_contrast(red, green, blue) >= 5.5
    assert accent_color(Image.new("RGB", (64, 36), (90, 90, 90))) is None
    # Gold with some purple is gold, not the red that lies between them.
    mixed = Image.new("RGB", (100, 50), (230, 170, 40))
    mixed.paste((150, 40, 200), (0, 0, 30, 50))
    accent = accent_color(mixed)
    assert accent
    red, green, blue = bytes.fromhex(accent)
    assert red > green > blue and green > 170


@pytest.mark.parametrize(
    ("title", "unreleased"),
    [
        ("ID", True),
        ("ID (Argy Remix)", True),
        ("IDentity", False),
        ("ID vs. One", False),
    ],
)
def test_unreleased(title, unreleased):
    assert bool(kodi_index.UNRELEASED.fullmatch(title)) is unreleased


needs_tools = pytest.mark.skipif(
    not all(map(shutil.which, ("ffmpeg", "mkvpropedit", "mkvextract"))),
    reason="needs ffmpeg and mkvtoolnix",
)

CHAPTERS = """<?xml version="1.0"?>
<Chapters><EditionEntry>
<ChapterAtom><ChapterUID>22</ChapterUID><ChapterTimeStart>00:01:02.500000000</ChapterTimeStart>
<ChapterDisplay><ChapterString>Just a name</ChapterString><ChapterLanguage>eng</ChapterLanguage></ChapterDisplay></ChapterAtom>
<ChapterAtom><ChapterUID>11</ChapterUID><ChapterTimeStart>00:00:00.000000000</ChapterTimeStart>
<ChapterDisplay><ChapterString>A &amp; B - Öne [Label]</ChapterString><ChapterLanguage>eng</ChapterLanguage></ChapterDisplay></ChapterAtom>
</EditionEntry></Chapters>"""
TAGS = """<Tags><Tag><Targets><TargetTypeValue>30</TargetTypeValue><ChapterUID>11</ChapterUID></Targets>
<Simple><Name>CRATEDIGGER_TRACK_TITLE</Name><String>Öne</String></Simple>
<Simple><Name>CRATEDIGGER_TRACK_PERFORMER</Name><String>A &amp; B</String></Simple>
<Simple><Name>CRATEDIGGER_TRACK_PERFORMER_NAMES</Name><String>A|B</String></Simple>
<Simple><Name>CRATEDIGGER_TRACK_PERFORMER_SLUGS</Name><String>a|</String></Simple>
<Simple><Name>CRATEDIGGER_TRACK_LABEL</Name><String>Label</String></Simple></Tag></Tags>"""


@needs_tools
def test_tracks_of_a_real_video(tmp_path, monkeypatch):
    monkeypatch.setattr(metadata, "MKVEXTRACT_PATH", shutil.which("mkvextract"))
    raw, video = tmp_path / "raw.mkv", tmp_path / "video.mkv"
    (tmp_path / "c.xml").write_text(CHAPTERS, encoding="utf-8")
    (tmp_path / "t.xml").write_text(TAGS, encoding="utf-8")
    make = [
        "ffmpeg",
        "-v",
        "error",
        "-f",
        "lavfi",
        "-i",
        "color=s=64x64:d=1",
        "-c:v",
        "ffv1",
    ]
    subprocess.run([*make, str(raw)], check=True)
    shutil.copy(raw, video)
    chapters = ["--chapters", str(tmp_path / "c.xml")]
    tags = ["--tags", f"all:{tmp_path / 't.xml'}"]
    subprocess.run(["mkvpropedit", "-q", str(video), *chapters, *tags], check=True)

    first, second = read_tracks(video)
    assert (first["id"], first["start"], first["title"]) == (1, 0, "Öne")
    assert first["artists"] == [{"name": "A", "slug": "a"}, {"name": "B", "slug": None}]
    assert (first["artist"], first["labels"]) == ("A & B", ["Label"])
    assert (second["start"], second["title"]) == (62500, "Just a name")
    assert (second["artist"], second["artists"]) == (None, [])
    assert read_tracks(raw) == []
    (tmp_path / "broken.mkv").write_bytes(b"no video")
    with pytest.raises(OSError, match="exit code"):
        read_tracks(tmp_path / "broken.mkv")


def keep_number(tracklist, number, title="One", **kw):
    row = Track(0, f"Argy - {title}", ["argy"], [], ["Argy"], track_id=number, **kw)
    store(tracklist, 0, [AssembledChapter(0, "", row)])


def with_song_fields(monkeypatch):
    monkeypatch.setattr(
        kodi_index,
        "read_tracks",
        lambda _v: [{**TRACK, "version": None, "song_id": None, "components": []}],
    )


def test_the_same_song_in_two_sets_has_one_song_id(lib, config, monkeypatch):
    with_song_fields(monkeypatch)
    keep_number("aaa", "n2")
    keep_number("bbb", "n2")
    files = [add(lib, "Argy", "aaa"), add(lib, "Bee", "bbb"), add(lib, "Cee", "ccc")]
    _result, index = write(lib, config, files)
    assert [s["tracks"][0]["song_id"] for s in index["sets"]] == ["n2", "n2", None]


def test_a_kept_set_follows_its_song(lib, config, monkeypatch):
    with_song_fields(monkeypatch)
    keep_number("aaa", "n5")
    first = add(lib, "Argy", "aaa")
    write(lib, config, [first])

    def unreadable(video):
        if video == first[0]:
            raise OSError("busy")
        return [{**TRACK, "title": "One (Edit)", "song_id": None, "components": []}]

    monkeypatch.setattr(kodi_index, "read_tracks", unreadable)
    keep_number("bbb", "n1", "One (Edit)")
    result, index = write(lib, config, [first, add(lib, "Bee", "bbb")])
    assert len(result.kept) == 1
    assert [s["tracks"][0]["song_id"] for s in index["sets"]] == ["n1", "n1"]
