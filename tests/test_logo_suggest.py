"""Logo suggestions: candidates, checks, and what each answer does."""

import io
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest
from PIL import Image

from festival_organizer import logo_suggest as ls
from festival_organizer.config import Config
from festival_organizer.tracklists.api import (
    BASE_URL,
    RateLimitError,
    TracklistSession,
    event_logo_url,
)
from tests.conftest import TEST_CONFIG, make_mediafile

PLACEHOLDER = "https://cdn.1001tracklists.com/images/static/logo_blue_white_320x250.png"
LOGO = "https://cdn.1001tracklists.com/images/artworks/sources/a/logo.jpg"


def image(fmt="PNG", size=(300, 300), color=(200, 20, 20)) -> bytes:
    buf = io.BytesIO()
    Image.new("RGB", size, color).save(buf, fmt)
    return buf.getvalue()


def og(url: str) -> str:
    return f'<html><head><meta property="og:image" content="{url}"></head></html>'


def test_event_logo_url_ignores_the_sites_own_placeholder():
    assert event_logo_url(og(LOGO)) == LOGO
    assert event_logo_url(og(PLACEHOLDER)) == ""
    assert event_logo_url("<html></html>") == ""


def test_event_logos_follow_the_tracklist_heading(tmp_path, monkeypatch):
    pages = {
        f"{BASE_URL}/tracklist/x/": (
            '<h1><a href="/dj/a/">A</a> @ Main, '
            '<a href="/source/abc/some-fest/index.html">Some Fest</a>, '
            '<a href="/source/def/some-arena/index.html">Some Arena</a> 2026-01-01</h1>'
        ),
        f"{BASE_URL}/source/abc/some-fest/index.html": og(LOGO),
        f"{BASE_URL}/source/def/some-arena/index.html": og(PLACEHOLDER),
    }
    session = TracklistSession(cookie_cache_path=tmp_path / "c.json")
    monkeypatch.setattr(session, "throttle", lambda: None)
    monkeypatch.setattr(
        session,
        "_request",
        lambda _m, url, **_k: SimpleNamespace(
            status_code=200, url=url, text=pages[url]
        ),
    )
    assert session.fetch_event_logos(f"{BASE_URL}/tracklist/x/") == [
        ("Some Fest", LOGO)
    ]


def test_a_foreign_stored_address_is_not_contacted(tmp_path, monkeypatch):
    session = TracklistSession(cookie_cache_path=tmp_path / "c.json")
    monkeypatch.setattr(session, "_request", lambda *_a, **_k: pytest.fail("asked"))
    assert session.fetch_event_logos("https://example.org/tracklist/x/") == []


def test_website_images_in_order_without_duplicates():
    html = """
    <link rel="icon" href="/favicon.ico">
    <link rel="apple-touch-icon" href="/touch.png">
    <meta property="og:image" content="https://cdn.example.org/share.jpg">
    <script type="application/ld+json">
      {"@graph": [{"@type": "Organization", "logo": {"url": "/logo.png"}}]}</script>
    <script type="application/ld+json">{broken</script>
    <img src="/appstore-logo.png" alt="logo">
    """
    assert ls.website_image_urls(html, "https://example.org/en/") == [
        "https://example.org/logo.png",
        "https://example.org/touch.png",
        "https://cdn.example.org/share.jpg",
    ]


@pytest.mark.parametrize(
    ("data", "ext"),
    [
        (image("PNG"), "png"),
        (image("JPEG"), "jpg"),
        (image("WEBP"), "webp"),
        (image("GIF"), ""),
        (image("PNG", (149, 100)), ""),
        (b"<svg xmlns='http://www.w3.org/2000/svg'/>", ""),
        (image("PNG")[:200], ""),
        (b"", ""),
    ],
)
def test_only_usable_images_pass(data, ext):
    assert ls.image_extension(data) == ext


def test_extreme_images_do_not_pass():
    assert ls.image_extension(image("PNG", (2000, 1))) == ""
    buf = io.BytesIO()
    Image.new("RGBA", (300, 300), (0, 0, 0, 0)).save(buf, "PNG")
    assert ls.image_extension(buf.getvalue()) == ""


def test_a_malformed_address_does_not_cost_the_others():
    html = """<link rel="apple-touch-icon" href="https://[broken/x.png">
    <meta property="og:image" content="/share.jpg">"""
    assert ls.website_image_urls(html, "https://example.org/") == [
        "https://example.org/share.jpg"
    ]
    assert ls.download("https://[broken/x.png") is None


class FakeResponse:
    def __init__(self, body: bytes, location: str = ""):
        self.body, self.is_redirect = body, bool(location)
        self.headers = {"location": location}

    def __enter__(self):
        return self

    def __exit__(self, *_a):
        return None

    def raise_for_status(self):
        return None

    def iter_content(self, size):
        for i in range(0, len(self.body), size):
            yield self.body[i : i + size]


def test_download_refuses_http_and_large_files(monkeypatch):
    calls = []

    def get(url, **kwargs):
        assert kwargs["allow_redirects"] is False
        calls.append(url)
        to = {"/down": "http://example.org/x", "/on": "/ok", "/loop": "/loop"}
        location = next((v for k, v in to.items() if url.endswith(k)), "")
        return FakeResponse(b"x" * (ls.MAX_BYTES + 1 if "big" in url else 10), location)

    monkeypatch.setattr(ls.requests, "get", get)
    assert ls.download("http://example.org/a.png") is None
    assert ls.download("https://example.org/down") is None
    assert calls == ["https://example.org/down"], "http is never contacted"
    assert ls.download("https://example.org/big") is None
    assert ls.download("https://example.org/loop") is None
    assert ls.download("https://example.org/on") == (
        b"x" * 10,
        "https://example.org/ok",
    )


def test_save_logo_never_replaces_one(tmp_path):
    data = image()
    saved = ls.save_logo(tmp_path, "Some Fest", data)
    assert saved == tmp_path / "Some Fest" / "logo.png"
    assert saved.read_bytes() == data
    with pytest.raises(FileExistsError):
        ls.save_logo(tmp_path, "Some Fest", image("JPEG"))
    for name in ("../outside", "D:Fest", ""):
        with pytest.raises(ValueError):
            ls.save_logo(tmp_path, name, data)
    assert [p.name for p in (tmp_path / "Some Fest").iterdir()] == ["logo.png"]


@pytest.fixture
def run(tmp_path, monkeypatch):
    """Run suggestions for places A and B with canned answers; no network, no viewer."""
    opened: list[Path] = []
    monkeypatch.setattr(ls, "_open_picture", lambda p: opened.append(p))
    monkeypatch.setattr(ls, "download", lambda url: (image(), url))
    places = {
        name: make_mediafile(
            source_path=Path(f"{name}.mkv"),
            festival=name,
            year="2026",
            tracklists_url=f"{BASE_URL}/tracklist/{name}/",
        )
        for name in ("A", "B")
    }

    def go(answers, find=lambda _url: [("A page", LOGO)], places=places):
        given = iter(answers)

        def ask(_prompt):
            try:
                return next(given)
            except StopIteration:
                raise EOFError from None

        lines: list[str] = []
        saved = ls.suggest_logos(
            places,
            Config(TEST_CONFIG),
            find,
            logo_dir=tmp_path / "places",
            state_file=tmp_path / "state.json",
            ask=ask,
            say=lines.append,
        )
        return saved, "\n".join(lines), opened

    return go


def test_approved_logo_is_saved_and_the_rest_is_not(run, tmp_path):
    saved, _out, opened = run(["1", "s"])
    assert saved == ["A"]
    assert (tmp_path / "places" / "A" / "logo.png").is_file()
    assert not (tmp_path / "places" / "B").exists()
    assert len(opened) == 2
    assert not any(p.exists() for p in opened), "previews are removed at the end"


def test_quit_or_closed_input_stops_and_keeps_earlier_choices(run, tmp_path):
    assert run(["1", "q"])[0] == ["A"]
    assert run([])[0] == []
    assert not (tmp_path / "places" / "B").exists()


def test_an_empty_or_unknown_answer_asks_again(run):
    saved, out, _ = run(["", "7", "x", "1", "q"])
    assert saved == ["A"]
    assert out.count("Please answer") == 3


def test_never_is_remembered(run):
    run(["n", "q"])
    seen = []
    run(["q"], find=lambda url: seen.append(url) or [])
    assert seen == [f"{BASE_URL}/tracklist/B/"]


def test_website_is_asked_when_nothing_was_found(run, monkeypatch):
    asked = []

    def images(url):
        asked.append(url)
        return ["https://example.org/logo.png"]

    monkeypatch.setattr(ls, "fetch_website_images", images)
    saved, out, opened = run(["w", "example.org", "1", "q"], find=lambda _u: [])
    assert saved == ["A"]
    assert asked == ["https://example.org"]
    assert "ra.co" in out
    assert len(opened) == 1


def test_rate_limit_stops_asking_1001tracklists_only(run):
    calls = []

    def find(url):
        calls.append(url)
        raise RateLimitError("Rate limited")

    saved, out, _ = run(["s", "s"], find=find)
    assert saved == []
    assert len(calls) == 1
    assert "Rate limited" in out


def test_same_picture_is_offered_once(run):
    _saved, out, _ = run(["q"], find=lambda _u: [("Fest", LOGO), ("Arena", LOGO + "2")])
    assert "1: Fest" in out
    assert "2:" not in out


@pytest.mark.skipif(sys.platform != "linux", reason="uses xdg-open")
def test_viewer_is_silent_and_needs_a_screen(tmp_path, monkeypatch):
    calls = []
    monkeypatch.setattr(ls.subprocess, "Popen", lambda cmd, **kw: calls.append(kw))
    monkeypatch.delenv("DISPLAY", raising=False)
    monkeypatch.delenv("WAYLAND_DISPLAY", raising=False)
    ls._open_picture(tmp_path / "p.png")
    assert calls == []
    monkeypatch.setenv("DISPLAY", ":0")
    ls._open_picture(tmp_path / "p.png")
    assert calls[0]["stdout"] == calls[0]["stderr"] == ls.subprocess.DEVNULL


@pytest.fixture
def library(tmp_path, monkeypatch):
    """A library with one festival without a logo, and an artist of the same name."""
    from festival_organizer import cli

    (tmp_path / ".cratedigger").mkdir()
    (tmp_path / "a.mkv").touch()
    place = make_mediafile(
        source_path=Path("a.mkv"), festival="Fest", year="2025", tracklists_url="right"
    )
    artist = make_mediafile(
        source_path=Path("b.mkv"),
        place="Fest",
        place_kind="artist",
        year="2026",
        tracklists_url="wrong",
    )
    analyzed = [(Path("a.mkv"), place), (Path("b.mkv"), artist)]
    monkeypatch.setattr(cli, "_analyse_parallel", lambda *_a, **_k: analyzed)
    return tmp_path


def test_audit_without_suggest_makes_no_request(library, monkeypatch, capsys):
    from festival_organizer import cli

    monkeypatch.setattr(
        cli, "_run_logo_suggestions", lambda *_a, **_k: pytest.fail("called")
    )
    console = cli.make_console()
    assert cli._run_audit_logos(library, Config(TEST_CONFIG), console) == 0
    assert "Missing curated logo (1)" in capsys.readouterr().out


def test_suggest_uses_a_set_of_the_place(library, monkeypatch):
    from festival_organizer import cli
    from festival_organizer.tracklists import cli_handler

    asked = {}
    monkeypatch.setattr("sys.stdin", type("Tty", (), {"isatty": lambda _s: True})())
    monkeypatch.setattr(cli_handler, "_get_credentials", lambda _c: ("", ""))
    monkeypatch.setattr(
        ls, "suggest_logos", lambda places, *_a, **_k: asked.update(places) or []
    )
    console = cli.make_console()
    cli._run_audit_logos(library, Config(TEST_CONFIG), console, suggest=True)
    assert {k: v.tracklists_url for k, v in asked.items()} == {"Fest": "right"}


def test_suggest_needs_a_terminal(tmp_path, monkeypatch, capsys):
    from festival_organizer import cli

    (tmp_path / ".cratedigger").mkdir()
    monkeypatch.setattr("sys.stdin", io.StringIO(""))
    console = cli.make_console()
    assert (
        cli._run_audit_logos(tmp_path, Config(TEST_CONFIG), console, suggest=True) == 1
    )
    assert "terminal" in "".join(capsys.readouterr())
