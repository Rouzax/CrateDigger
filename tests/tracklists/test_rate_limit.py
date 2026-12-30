"""A block by 1001Tracklists ends the requests, not the run."""

import io
import os
import time
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest
from rich.console import Console

from festival_organizer.config import Config
from festival_organizer.tracklists import api, cli_handler
from festival_organizer.tracklists.api import RateLimitError, TracklistSession
from festival_organizer.tracklists.page_cache import MAX_AGE_SECONDS, PageCache
from tests.conftest import TEST_CONFIG

BLOCK = "You have sent too many requests"
WAIT = "<h1>Please wait, you will be forwarded</h1>"
PAGE = (
    Path(__file__).parent / "fixtures" / "deadmau5_tomorrowland_brasil_2025.html"
).read_text(encoding="utf-8")


@pytest.fixture(autouse=True)
def pauses(monkeypatch):
    slept: list[float] = []
    monkeypatch.setattr(api.time, "sleep", slept.append)
    return slept


def _session(monkeypatch, tmp_path, answer, **kw) -> tuple[TracklistSession, list[str]]:
    session = TracklistSession(page_cache=PageCache(tmp_path / "pages"), **kw)
    asked: list[str] = []

    def get(url, **_kw):
        asked.append(url)
        text = answer(url)
        status, text = text if isinstance(text, tuple) else (200, text)
        return SimpleNamespace(status_code=status, text=text, url=url)

    monkeypatch.setattr(session._session, "get", get)
    return session, asked


def _pages(asked: list[str]) -> int:
    return sum("/tracklist/" in url for url in asked)


@pytest.mark.parametrize("refusal", [BLOCK, WAIT, (429, ""), (403, "")])
def test_after_a_block_the_site_is_left_alone(monkeypatch, tmp_path, pauses, refusal):
    session, asked = _session(monkeypatch, tmp_path, lambda _url: refusal)
    with pytest.raises(RateLimitError):
        session.export_tracklist("abc1")
    assert len(asked) == 5
    assert [p for p in pauses if p == 30] == [30] * 4
    with pytest.raises(RateLimitError):
        session.export_tracklist("abc2")
    assert len(asked) == 5
    assert session.rate_limited


def test_a_short_block_is_waited_out(monkeypatch, tmp_path):
    answers = iter([BLOCK])
    session, _ = _session(monkeypatch, tmp_path, lambda _url: next(answers, PAGE))
    assert session.export_tracklist("abc1").tracks
    assert not session.rate_limited


@pytest.mark.parametrize("refusal", [BLOCK, WAIT, (403, "")])
def test_a_block_on_an_artist_page_stores_no_empty_profile(
    monkeypatch, tmp_path, refusal
):
    djs = MagicMock()
    djs.get.return_value = None
    session, _ = _session(
        monkeypatch,
        tmp_path,
        lambda url: refusal if "/artist/" in url else PAGE,
        dj_cache=djs,
    )
    with pytest.raises(RateLimitError):
        session.export_tracklist("abc1")
    djs.put.assert_not_called()


@pytest.mark.parametrize("refusal", [BLOCK, (429, "")])
def test_a_block_while_signing_in_is_noticed(monkeypatch, tmp_path, refusal):
    session, asked = _session(monkeypatch, tmp_path, lambda _url: refusal)
    monkeypatch.setattr(session, "_restore_cookies", lambda _email: False)
    with pytest.raises(RateLimitError):
        session.login("a", "b")
    assert session.rate_limited
    assert set(asked) == {"https://www.1001tracklists.com/"}


def test_a_second_copy_of_a_set_needs_no_request(monkeypatch, tmp_path):
    session, asked = _session(monkeypatch, tmp_path, lambda _url: PAGE)
    big, small = tmp_path / "Video/a.mkv", tmp_path / "Small/a.webm"
    first = session.export_tracklist("abc1", for_file=big)
    # The second folder is identified by a new process.
    djs = MagicMock()
    djs.get.return_value = {"artwork_url": first.dj_artwork_url}
    session, later = _session(monkeypatch, tmp_path, lambda _url: BLOCK, dj_cache=djs)
    second = session.export_tracklist("abc1", for_file=small)
    assert second == first and len(second.tracks) > 5
    assert (_pages(asked), later) == (1, [])


def test_the_same_file_always_gets_the_current_page(monkeypatch, tmp_path):
    version = ["old"]
    session, asked = _session(
        monkeypatch,
        tmp_path,
        lambda _url: PAGE.replace("<title>", f"<title>{version[0]} ", 1),
    )
    big, small = tmp_path / "a.mkv", tmp_path / "a.webm"

    def title(file, **kw):
        return session.export_tracklist("abc1", for_file=file, **kw).title.split()[0]

    assert (title(big), _pages(asked)) == ("old", 1)
    version[0] = "new"
    assert (title(small), _pages(asked)) == ("old", 1)
    assert (title(small), _pages(asked)) == ("new", 2)
    assert (title(big), _pages(asked)) == ("new", 2)
    version[0] = "forced"
    assert (title(big, refresh=True), _pages(asked)) == ("forced", 3)
    assert (title(small), _pages(asked)) == ("forced", 3)


@pytest.mark.parametrize(
    "page",
    [
        PAGE[: len(PAGE) // 2],
        '<a href="/logout.html"></a><title>A set</title></html>',
    ],
)
def test_an_incomplete_page_is_not_kept_for_another_file(monkeypatch, tmp_path, page):
    session, _ = _session(monkeypatch, tmp_path, lambda _url: page)
    session.export_tracklist("abc1", for_file=tmp_path / "a.mkv")
    assert not list((tmp_path / "pages").glob("*"))


@pytest.mark.parametrize("status", [404, 500])
def test_an_error_page_is_not_read_as_a_tracklist(monkeypatch, tmp_path, status):
    session, _ = _session(monkeypatch, tmp_path, lambda _url: (status, PAGE))
    with pytest.raises(api.TracklistError):
        session.export_tracklist("abc1", for_file=tmp_path / "a.mkv")


def test_every_request_waits_for_the_one_before(monkeypatch, tmp_path, pauses):
    session, asked = _session(monkeypatch, tmp_path, lambda _url: PAGE)
    clock = [100.0]
    monkeypatch.setattr(api.time, "monotonic", lambda: clock[0])
    session._request("GET", "https://x/1")
    session.export_tracklist("abc1")
    assert len(asked) >= 3
    assert pauses == [api.INTRA_REQUEST_DELAY] * (len(asked) - 1)


def test_old_damaged_and_oddly_named_pages_are_not_used(tmp_path):
    folder = tmp_path / "pages"
    cache = PageCache(folder)
    a, b = tmp_path / "a", tmp_path / "b"
    cache.put("abc1", a, "u", "html")
    file = folder / "tl-abc1.json.gz"
    whole = file.read_bytes()
    for damaged in (b"not gzip", whole[:12] + b"\xff" * 20, whole[:-9], b""):
        file.write_bytes(damaged)
        assert cache.get("abc1", b) is None
    cache.put("../x", a, "u", "html")
    assert cache.get("../x", b) is None
    assert not (tmp_path / "x.json.gz").exists()
    old = time.time() - MAX_AGE_SECONDS - 10
    os.utime(file, (old, old))
    PageCache(folder)
    assert not file.exists()


def test_a_page_goes_stale_during_a_long_run(tmp_path, monkeypatch):
    cache = PageCache(tmp_path)
    cache.put("abc1", tmp_path / "a", "u", "html")
    now = time.time()
    monkeypatch.setattr(time, "time", lambda: now + MAX_AGE_SECONDS + 10)
    assert cache.get("abc1", tmp_path / "b") is None


class _Run:
    """run_identify over fake files, with a chosen outcome per file."""

    def __init__(
        self,
        monkeypatch,
        tmp_path,
        outcomes,
        auto=True,
        login=None,
        last_request=float("inf"),
    ):
        for name in outcomes:
            (tmp_path / name).write_bytes(b"x")
        self.seen: list[str] = []
        session = MagicMock(
            rate_limited=False, signed_out=False, last_request_time=last_request
        )
        self.session = session

        def refuse(*_a):
            session.rate_limited = True
            raise RateLimitError("Rate limited")

        def process(filepath: Path, **_kw):
            self.seen.append(filepath.name)
            if outcomes[filepath.name] == "refused":
                refuse()
            return outcomes[filepath.name], "up-to-date", ""

        if login == "refused":
            session.login.side_effect = refuse
        monkeypatch.setattr(cli_handler, "TracklistSession", lambda **_kw: session)
        monkeypatch.setattr(cli_handler, "_get_credentials", lambda _c: ("a", "b"))
        monkeypatch.setattr(cli_handler, "_process_file", process)
        monkeypatch.setattr(
            cli_handler, "scan_folder", lambda *_a: [tmp_path / n for n in outcomes]
        )
        monkeypatch.setattr(
            cli_handler, "extract_stored_tracklist_info", lambda _p: None
        )
        out = io.StringIO()
        args = SimpleNamespace(root=str(tmp_path), auto_select=auto, delay=7)
        self.code = cli_handler.run_identify(
            args, Config(TEST_CONFIG), Console(file=out, width=200)
        )
        self.text = out.getvalue()


def test_identify_goes_on_with_files_that_need_no_request(monkeypatch, tmp_path):
    run = _Run(
        monkeypatch,
        tmp_path,
        {"a.mkv": "refused", "b.mkv": "up_to_date", "c.mkv": "refused"},
    )
    assert run.code == 0
    assert run.seen == ["a.mkv", "b.mkv", "c.mkv"]
    assert run.text.count("is refusing requests") == 1
    assert "not_checked: 2" in run.text and "error: 0" in run.text
    assert "Not checked: 2 (a.mkv, c.mkv)" in run.text
    assert "Unmatched" not in run.text


def test_no_questions_about_files_that_cannot_be_looked_up(monkeypatch, tmp_path):
    run = _Run(
        monkeypatch, tmp_path, {"a.mkv": "refused", "b.mkv": "refused"}, auto=False
    )
    assert run.seen == ["a.mkv"]
    assert "Not checked: 2" in run.text


def test_a_block_at_sign_in_still_uses_stored_pages(monkeypatch, tmp_path):
    run = _Run(monkeypatch, tmp_path, {"a.mkv": "up_to_date"}, login="refused")
    assert run.code == 0
    assert run.seen == ["a.mkv"]
    assert run.text.count("is refusing requests") == 1


def test_no_pause_after_a_file_that_asked_nothing(monkeypatch, tmp_path, pauses):
    files = {"a.mkv": "up_to_date", "b.mkv": "up_to_date"}
    _Run(monkeypatch, tmp_path, files)
    assert [round(p) for p in pauses] == [7]
    pauses.clear()
    _Run(monkeypatch, tmp_path, files, last_request=0.0)
    assert pauses == []
