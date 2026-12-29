"""Artist photos from Spotify's public pages: opt-in, careful, and never costly."""

import json
import os
from pathlib import Path

import pytest
import requests

from festival_organizer import cache_maintenance, spotify
from festival_organizer.cache_maintenance import (
    fetch_spotify_artwork,
    refresh_artist_images,
)
from festival_organizer.config import DEFAULT_CONFIG, Config
from festival_organizer.fanart import MusicBrainzError
from festival_organizer.spotify import (
    SpotifyMisses,
    SpotifyOverrides,
    SpotifyUnavailable,
    find_photo,
)
from festival_organizer.tracklists.dj_cache import DjCache
from tests.test_cache_maintenance import _fake_image_response

ID = "2o5jDhtHVPhrJdv3cEQ99Z"
PAGE = f"https://open.spotify.com/artist/{ID}"
PHOTO = "https://i.scdn.co/image/" + "ab6761610000e5eb" + "0123456789abcdef01234567"


def page(image=PHOTO, status=200):
    class _Resp:
        status_code = status
        text = f'<html><head><meta property="og:image" content="{image}"></head></html>'

        def raise_for_status(self):
            if status >= 400:
                raise requests.HTTPError(str(status))

    return _Resp()


@pytest.fixture(autouse=True)
def _no_pause(monkeypatch):
    monkeypatch.setattr(spotify.time, "sleep", lambda _s: None)
    monkeypatch.setattr(spotify, "_stopped", False)


@pytest.fixture
def web(monkeypatch):
    """Record requests; answer artist pages with `state["page"]`."""
    state: dict = {"page": page(), "asked": []}

    def get(url, **_k):
        state["asked"].append(url)
        if url.startswith("https://open.spotify.com/"):
            return state["page"]
        return _fake_image_response(640, 640)

    monkeypatch.setattr("requests.get", get)
    return state


def test_photo_from_the_page(web):
    assert find_photo(ID) == PHOTO
    assert web["asked"] == [PAGE]


@pytest.mark.parametrize("image", ["", "https://open.spotifycdn.com/share.png"])
def test_a_page_without_a_photo_gives_none(web, image):
    web["page"] = page(image)
    assert find_photo(ID) == ""


def test_an_unknown_artist_gives_none(web):
    web["page"] = page(status=404)
    assert find_photo(ID) == ""


@pytest.mark.parametrize("status", [403, 429, 503])
def test_refusal_is_not_an_answer(web, status):
    web["page"] = page(status=status)
    with pytest.raises(SpotifyUnavailable):
        find_photo(ID)
    web["page"] = page()
    with pytest.raises(SpotifyUnavailable):
        find_photo(ID)
    assert len(web["asked"]) == 1, "neither retried nor asked again in this run"


def fetch(tmp_path, url=PAGE, overrides=None, dest=None):
    return fetch_spotify_artwork(
        "Argy",
        dest or tmp_path / "argy" / "spotify-artist.jpg",
        spotify_url=url,
        mbid_cache=None,
        mbid_overrides=None,
        spotify_misses=SpotifyMisses(tmp_path),
        spotify_overrides=overrides,
        ttl_days=90,
    )


def pins(tmp_path, data) -> SpotifyOverrides:
    (tmp_path / "artist_spotify_ids.json").write_text(json.dumps(data))
    return SpotifyOverrides(tmp_path)


def test_the_1001tl_link_needs_no_musicbrainz(tmp_path, web, monkeypatch):
    monkeypatch.setattr(
        cache_maintenance, "lookup_mbid", lambda *_a, **_k: pytest.fail("asked")
    )
    saved = fetch(tmp_path)
    assert saved is not None and saved.name == "spotify-artist.jpg"
    assert web["asked"] == [PAGE, PHOTO]


def test_the_link_can_come_from_musicbrainz(tmp_path, web, monkeypatch):
    monkeypatch.setattr(cache_maintenance, "lookup_mbid", lambda *_a, **_k: "mbid")
    monkeypatch.setattr(
        cache_maintenance,
        "mb_url_relations",
        lambda _m: ["https://argy.example", f"https://open.spotify.com/artist/{ID}"],
    )
    assert fetch(tmp_path, url="") is not None


def test_no_link_is_remembered(tmp_path, web, monkeypatch):
    asked = []
    monkeypatch.setattr(cache_maintenance, "lookup_mbid", lambda *_a, **_k: "mbid")
    monkeypatch.setattr(
        cache_maintenance, "mb_url_relations", lambda m: asked.append(m) or []
    )
    assert fetch(tmp_path, url="") is None
    assert fetch(tmp_path, url="") is None
    assert asked == ["mbid"]
    assert web["asked"] == []


def test_musicbrainz_down_is_not_remembered(tmp_path, web, monkeypatch):
    monkeypatch.setattr(cache_maintenance, "lookup_mbid", lambda *_a, **_k: "mbid")

    def down(_m):
        raise MusicBrainzError("503")

    monkeypatch.setattr(cache_maintenance, "mb_url_relations", down)
    with pytest.raises(SpotifyUnavailable):
        fetch(tmp_path, url="")
    assert not SpotifyMisses(tmp_path).has("mbid")


@pytest.mark.parametrize("answer", [page(""), page(status=404)])
def test_a_page_without_a_photo_keeps_the_stored_one(tmp_path, web, answer):
    """A changed page looks like "no photo" for every artist at once."""
    dest = tmp_path / "argy" / "spotify-artist.jpg"
    dest.parent.mkdir()
    dest.write_bytes(b"old")
    os.utime(dest, (0, 0))
    web["page"] = answer
    assert fetch(tmp_path, dest=dest) == dest
    assert dest.read_bytes() == b"old"


def test_overrides_block_and_pin(tmp_path, web):
    dest = tmp_path / "argy" / "spotify-artist.jpg"
    dest.parent.mkdir()
    dest.write_bytes(b"old")
    assert fetch(tmp_path, overrides=pins(tmp_path, {"argy": None}), dest=dest) is None
    assert not dest.exists()
    assert web["asked"] == []
    other = "0" * 22
    fetch(tmp_path, overrides=pins(tmp_path, {"Argy": other}))
    assert web["asked"][0].endswith(other)


def test_a_malformed_pin_is_ignored(tmp_path):
    loaded = pins(tmp_path, {"A": "../x", "B": 5, "C": ID})
    assert [loaded.has(n) for n in ("a", "b", "c")] == [False, False, True]


def test_a_refused_picture_stops_the_lookups_too(tmp_path, web, monkeypatch):
    asked = []

    def get(url, **_k):
        asked.append(url)
        if url == PAGE:
            return page()
        response = requests.Response()
        response.status_code = 429
        raise requests.HTTPError("429", response=response)

    monkeypatch.setattr("requests.get", get)
    for _ in range(2):
        with pytest.raises(SpotifyUnavailable):
            fetch(tmp_path)
    assert asked == [PAGE, PHOTO]


def test_a_block_holds_after_a_refusal(tmp_path, monkeypatch):
    dest = tmp_path / "argy" / "spotify-artist.jpg"
    dest.parent.mkdir()
    dest.write_bytes(b"blocked")
    monkeypatch.setattr(spotify, "_stopped", True)
    assert fetch(tmp_path, overrides=pins(tmp_path, {"Argy": None}), dest=dest) is None
    assert not dest.exists()


def test_a_page_without_photo_found_through_musicbrainz_is_remembered(
    tmp_path, web, monkeypatch
):
    asked = []
    monkeypatch.setattr(cache_maintenance, "lookup_mbid", lambda *_a, **_k: "mbid")
    monkeypatch.setattr(
        cache_maintenance, "mb_url_relations", lambda m: asked.append(m) or [PAGE]
    )
    web["page"] = page("")
    fetch(tmp_path, url="")
    fetch(tmp_path, url="")
    assert (asked, web["asked"]) == (["mbid"], [PAGE])


def test_poster_uses_the_known_link_when_the_file_has_no_slug(tmp_path, monkeypatch):
    from festival_organizer import operations
    from tests.conftest import make_mediafile

    cfg = config(enabled=True)
    dj_cache = DjCache(tmp_path / "dj.json")
    dj_cache.put("argy", {"name": "Argy", "spotify_url": PAGE})
    monkeypatch.setattr(type(cfg), "dj_cache", dj_cache)
    seen = []
    monkeypatch.setattr(
        operations,
        "fetch_spotify_artwork",
        lambda name, dest, **k: seen.append((name, dest.parent.name, k["spotify_url"])),
    )
    op = operations.AlbumPosterOperation(config=cfg)
    mf = make_mediafile(source_path=Path("a.mkv"), artist="Argy")
    op._try_background_source("spotify", tmp_path, mf)
    assert seen == [("Argy", "argy", PAGE)]


def config(**spotify_settings) -> Config:
    data = {**DEFAULT_CONFIG, "deezer": {"enabled": False}}
    return Config({**data, "spotify": spotify_settings} if spotify_settings else data)


def test_off_by_default():
    assert "spotify" not in config().artist_background_priority
    assert config(enabled=True).artist_background_priority[0] == "spotify"
    chain = Config({**DEFAULT_CONFIG, "spotify": {"enabled": True}})
    assert chain.artist_background_priority[:3] == ["deezer", "spotify", "dj_artwork"]


def test_only_a_real_true_turns_it_on():
    assert not config(enabled="false").spotify_enabled
    assert not config(enabled="true").spotify_enabled


def test_refresh_removes_a_blocked_photo_behind_a_better_one(tmp_path, monkeypatch):
    dj_cache = DjCache(tmp_path / "dj.json")
    dj_cache.put("argy", {"name": "Argy"})
    folder = tmp_path / "artists" / "argy"
    folder.mkdir(parents=True)
    (folder / "deezer-artist.jpg").write_bytes(b"deezer")
    (folder / "spotify-artist.jpg").write_bytes(b"blocked")
    blocked = pins(tmp_path, {"Argy": None})
    deps = {"spotify_overrides": blocked}
    monkeypatch.setattr(cache_maintenance, "spotify_lookup_deps", lambda _c: deps)
    monkeypatch.setattr(
        cache_maintenance, "fetch_deezer_artwork", lambda *_a, **_k: None
    )
    both = Config({**DEFAULT_CONFIG, "spotify": {"enabled": True}})
    refresh_artist_images(tmp_path / "artists", dj_cache, both)
    assert not (folder / "spotify-artist.jpg").exists()


def test_refresh_asks_nothing_when_off(tmp_path, monkeypatch):
    dj_cache = DjCache(tmp_path / "dj.json")
    dj_cache.put("argy", {"name": "Argy", "spotify_url": PAGE})
    monkeypatch.setattr(
        cache_maintenance, "fetch_spotify_artwork", lambda *_a, **_k: pytest.fail("on")
    )
    refresh_artist_images(tmp_path / "artists", dj_cache, config())


def test_refresh_skips_artists_with_a_better_photo_and_stops_when_refused(
    tmp_path, monkeypatch
):
    dj_cache = DjCache(tmp_path / "dj.json")
    for slug in ("a", "b", "c"):
        dj_cache.put(slug, {"name": slug.upper(), "spotify_url": PAGE})
    root = tmp_path / "artists"
    (root / "a").mkdir(parents=True)
    (root / "a" / "deezer-artist.jpg").write_bytes(b"deezer")
    asked = []

    def refused(name, _dest: Path, **_k):
        asked.append(name)
        raise SpotifyUnavailable(name)

    monkeypatch.setattr(
        cache_maintenance, "fetch_deezer_artwork", lambda *_a, **_k: None
    )
    monkeypatch.setattr(cache_maintenance, "fetch_spotify_artwork", refused)
    both = Config({**DEFAULT_CONFIG, "spotify": {"enabled": True}})
    refresh_artist_images(root, dj_cache, both)
    assert asked == ["B"]
    assert (root / "a" / "portrait.jpg").read_bytes() == b"deezer"
