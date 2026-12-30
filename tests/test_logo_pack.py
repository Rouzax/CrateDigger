"""Logos from the public collection: the user's own files win, and nothing gets lost."""

import hashlib
import io
import json
import logging
import os
import time
from pathlib import Path
from typing import Any

import pytest
import requests
from PIL import Image

from festival_organizer import logo_pack, paths
from festival_organizer.config import DEFAULT_CONFIG, Config
from festival_organizer.logo_pack import LogoPack
from festival_organizer.operations import AlbumPosterOperation
from festival_organizer.place_art import find_curated_logo, place_brand_color
from festival_organizer.poster import _darken_brand_color
from tests.conftest import make_mediafile


def png(color: str) -> bytes:
    data = io.BytesIO()
    Image.new("RGB", (550, 550), color).save(data, "PNG")
    return data.getvalue()


class Site:
    """The collection as GitHub would serve it."""

    def __init__(self) -> None:
        self.asked: list[str] = []
        self.down = False
        self.files: dict[str, bytes] = {}
        self.places: list[dict[str, Any]] = [
            {
                "name": "Tomorrowland",
                "aliases": ["TML"],
                "color": "#9B1B5A",
                "logo": self.logo("places/tomorrowland/logo.png", "red"),
                "editions": [
                    {
                        "name": "Winter",
                        "aliases": ["Snowland"],
                        "color": "#5B9BD5",
                        "logo": self.logo(
                            "places/tomorrowland/winter/logo.png", "blue"
                        ),
                    },
                    {"name": "Thailand", "aliases": [], "color": None, "logo": None},
                ],
            },
            {"name": "Cocoricò", "color": "#68B42D", "logo": None},
        ]

    def logo(self, path: str, color: str) -> dict[str, str]:
        self.files[path] = png(color)
        return {"path": path, "sha256": hashlib.sha256(self.files[path]).hexdigest()}

    def fetch(self, path: str, _limit: int) -> bytes:
        self.asked.append(path)
        if self.down:
            raise requests.ConnectionError("offline")
        if path == "index.json":
            return json.dumps({"schema": 1, "places": self.places}).encode()
        return self.files[path]


@pytest.fixture
def site(monkeypatch: pytest.MonkeyPatch) -> Site:
    site = Site()
    monkeypatch.setattr(logo_pack, "_fetch", site.fetch)
    return site


def color_of(path: Path | None) -> Any:
    assert path is not None
    with Image.open(path) as image:
        return image.getpixel((0, 0))


RED, BLUE = (255, 0, 0), (0, 0, 255)


@pytest.mark.parametrize(
    ("place", "edition", "color"),
    [
        ("Tomorrowland", "", RED),
        ("tml", "", RED),
        ("Tomorrowland", "Winter", BLUE),
        ("Tomorrowland Winter", "", BLUE),
        ("TML Winter", "", BLUE),
        ("Snowland", "", BLUE),
        ("Tomorrowland", "Thailand", RED),
        ("Tomorrowland", "Unheard Of", RED),
    ],
)
def test_places_are_found_by_every_listed_name(
    site: Site, place: str, edition: str, color: tuple[int, int, int]
) -> None:
    assert color_of(LogoPack().logo(place, edition)) == color


def test_nothing_is_guessed(site: Site) -> None:
    pack = LogoPack()
    assert pack.logo("Tomorrowland Festival") is None
    assert pack.logo("") is None
    assert pack.logo("Cocorico") is None
    assert pack.color("Cocorico") == "#68B42D"
    assert pack.color("Tomorrowland", "Thailand") == "#9B1B5A"
    assert site.asked == ["index.json"]


def test_only_needed_files_are_downloaded_and_kept(site: Site) -> None:
    first = LogoPack().logo("Tomorrowland")
    assert site.asked == ["index.json", "places/tomorrowland/logo.png"]
    assert first and first.is_relative_to(paths.state_dir())
    site.down = True
    assert LogoPack().logo("Tomorrowland") == first
    assert len(site.asked) == 2


def make_old(pack: LogoPack) -> None:
    old = time.time() - logo_pack.MAX_AGE_SECONDS - 10
    os.utime(pack.folder / "index.json", (old, old))


def test_without_github_the_stored_logos_stay(
    site: Site, caplog: pytest.LogCaptureFixture
) -> None:
    pack = LogoPack()
    first = pack.logo("Tomorrowland")
    make_old(pack)
    site.down = True
    site.asked.clear()
    later = LogoPack()
    with caplog.at_level(logging.WARNING):
        assert later.logo("Tomorrowland") == first
        assert later.logo("Tomorrowland", "Winter") == first
    assert site.asked == ["index.json"]
    assert caplog.text.count("logo_pack.unavailable") == 1


def test_a_replaced_logo_is_kept_until_the_new_one_is_here(site: Site) -> None:
    pack = LogoPack()
    first = pack.logo("Tomorrowland")
    winter = pack.logo("Tomorrowland", "Winter")
    make_old(pack)
    new = site.logo("places/tomorrowland/logo.png", "green")
    site.places[0]["logo"] = new
    site.files[new["path"]] = b"damaged on the way"
    assert LogoPack().logo("Tomorrowland") == first
    site.files[new["path"]] = png("green")
    pack = LogoPack()
    assert color_of(pack.logo("Tomorrowland")) == (0, 128, 0)
    assert first and first.exists()
    make_old(pack)
    assert color_of(LogoPack().logo("Tomorrowland")) == (0, 128, 0)
    assert not first.exists()
    assert winter and winter.exists()


def test_an_edition_keeps_the_logo_of_the_place_while_its_own_is_missing(
    site: Site,
) -> None:
    pack = LogoPack()
    first = pack.logo("Tomorrowland", "Thailand")
    make_old(pack)
    own = site.logo("places/tomorrowland/thailand/logo.png", "green")
    site.places[0]["editions"][1]["logo"] = own
    site.files[own["path"]] = b"not there yet"
    assert LogoPack().logo("Tomorrowland", "Thailand") == first


def test_a_file_in_use_does_not_stop_the_refresh(
    site: Site, monkeypatch: pytest.MonkeyPatch
) -> None:
    pack = LogoPack()
    pack.logo("Tomorrowland", "Winter")
    make_old(pack)
    site.places[0]["editions"] = []
    real = Path.unlink

    def unlink(self: Path, missing_ok: bool = False) -> None:
        if self.suffix == ".png":
            raise PermissionError("in use")
        real(self, missing_ok=missing_ok)

    monkeypatch.setattr(Path, "unlink", unlink)
    assert color_of(LogoPack().logo("Tomorrowland")) == RED


def test_paths_that_look_alike_do_not_share_a_file(site: Site) -> None:
    for name, path in (("One", "places/foo-bar"), ("Two", "places/foo/bar")):
        logo = site.logo(f"{path}/logo.png", "red")
        site.places.append({"name": name, "logo": logo})
    pack = LogoPack()
    assert pack.logo("One") != pack.logo("Two")


def test_a_withdrawn_logo_is_deleted(site: Site) -> None:
    pack = LogoPack()
    winter = pack.logo("Tomorrowland", "Winter")
    make_old(pack)
    site.places[0]["editions"] = []
    assert color_of(LogoPack().logo("Tomorrowland", "Winter")) == RED
    assert winter and not winter.exists()


def test_downloading_again_does_not_look_like_a_new_logo(site: Site) -> None:
    first = LogoPack().logo("Tomorrowland")
    assert first
    before = first.stat().st_mtime
    first.unlink()
    again = LogoPack().logo("Tomorrowland")
    assert again == first and again.stat().st_mtime == before


@pytest.mark.parametrize(
    "logo",
    [
        {"path": "../../evil.png", "sha256": "0" * 64},
        {"path": "https://example.com/logo.png", "sha256": "0" * 64},
        {"path": "places/x/logo.png", "sha256": "short"},
        "text",
    ],
)
def test_strange_entries_are_skipped(site: Site, logo: Any) -> None:
    site.places.insert(0, {"name": "Odd", "logo": logo, "color": "red", "editions": 3})
    site.places.insert(0, {"aliases": ["No name"]})
    pack = LogoPack()
    assert pack.logo("Odd") is None and pack.color("Odd") is None
    assert color_of(pack.logo("Tomorrowland")) == RED


@pytest.mark.parametrize(
    "data",
    [
        b"",
        b"[]",
        b'{"schema": 2}',
        b'{"schema": 1}',
        b'{"schema": 1, "places": [3]}',
        b"[" * 200_000,
    ],
)
def test_an_unusable_list_is_not_stored(
    monkeypatch: pytest.MonkeyPatch, data: bytes
) -> None:
    monkeypatch.setattr(logo_pack, "_fetch", lambda *_a: data)
    pack = LogoPack()
    assert pack.logo("Tomorrowland") is None
    assert not pack.folder.exists()


def test_the_download_is_limited(monkeypatch: pytest.MonkeyPatch) -> None:
    class Response:
        status_code = 200

        def __enter__(self) -> "Response":
            return self

        def __exit__(self, *_a: object) -> None: ...

        def iter_content(self, _size: int) -> list[bytes]:
            return [b"x" * 60, b"x" * 60]

    monkeypatch.undo()
    asked: dict[str, Any] = {}

    def get(url: str, **options: Any) -> Response:
        asked.update(options, url=url)
        return Response()

    monkeypatch.setattr(requests, "get", get)
    assert len(logo_pack._fetch("index.json", 120)) == 120
    assert asked["url"] == logo_pack.BASE_URL + "index.json"
    assert asked["allow_redirects"] is False and asked["timeout"]
    with pytest.raises(ValueError, match="too large"):
        logo_pack._fetch("index.json", 100)
    Response.status_code = 404
    with pytest.raises(ValueError, match="404"):
        logo_pack._fetch("index.json", 120)


def config(**extra: Any) -> Config:
    return Config({**DEFAULT_CONFIG, **extra})


def test_the_users_own_logo_and_color_win(site: Site, tmp_path: Path) -> None:
    own = tmp_path / ".cratedigger" / "places" / "Tomorrowland" / "logo.png"
    own.parent.mkdir(parents=True)
    own.write_bytes(png("white"))
    cfg = config(
        place_config={"Tomorrowland": {"color": "#010203", "editions": {"Winter": {}}}}
    )
    mf = make_mediafile(
        source_path=Path("a.mkv"), festival="Tomorrowland", edition="Winter"
    )
    assert find_curated_logo(cfg, tmp_path, "Tomorrowland", "Winter") == own
    assert place_brand_color(cfg, mf) == (1, 2, 3)
    assert site.asked == []
    own.unlink()
    assert color_of(find_curated_logo(cfg, tmp_path, "Tomorrowland", "Winter")) == BLUE
    assert place_brand_color(config(), mf) == (0x5B, 0x9B, 0xD5)


def test_an_artist_with_the_name_of_a_festival_gets_none_of_its_art(
    site: Site, tmp_path: Path
) -> None:
    mf = make_mediafile(source_path=Path("a.mkv"), artist="Tomorrowland")
    assert place_brand_color(config(), mf) is None
    poster = AlbumPosterOperation(config=config(), library_root=tmp_path)
    assert poster._try_background_source("curated_logo", tmp_path, mf) is None
    assert site.asked == []


def test_a_list_that_explodes_is_refused(monkeypatch: pytest.MonkeyPatch) -> None:
    place = {
        "name": "A",
        "aliases": [f"a{n}" for n in range(1000)],
        "editions": [{"name": f"e{n}"} for n in range(1000)],
    }
    data = json.dumps({"schema": 1, "places": [place]}).encode()
    monkeypatch.setattr(logo_pack, "_fetch", lambda *_a: data)
    assert LogoPack().logo("A") is None


def test_it_can_be_turned_off(site: Site, tmp_path: Path) -> None:
    assert config(logo_pack=False).logo_pack is None
    cfg = config(logo_pack={"enabled": False})
    assert cfg.logo_pack is None
    assert find_curated_logo(cfg, tmp_path, "Tomorrowland") is None
    assert site.asked == []


def test_a_gray_brand_color_stays_gray() -> None:
    assert len(set(_darken_brand_color((217, 217, 217)))) == 1
    red, green, blue = _darken_brand_color((230, 51, 18))
    assert red > green > blue
