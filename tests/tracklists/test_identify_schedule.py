"""identify looks up only the sets that are due, and signs in only when it must."""

import io
import logging
from datetime import date
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest
from rich.console import Console

from festival_organizer.config import Config
from festival_organizer.tracklists import api, cli_handler
from festival_organizer.tracklists.api import (
    AuthenticationError,
    TracklistError,
    TracklistSession,
)
from festival_organizer.tracklists.page_cache import PageCache
from tests.conftest import TEST_CONFIG

PAGE = (
    Path(__file__).parent / "fixtures" / "deadmau5_tomorrowland_brasil_2025.html"
).read_text(encoding="utf-8")
VISITOR = "<html><title>A set</title><body>Log in</body></html>"
NEW, RECENT, OLD = "new.mkv", "recent.mkv", "old.mkv"


@pytest.fixture(autouse=True)
def _no_pauses(monkeypatch):
    monkeypatch.setattr(api.time, "sleep", lambda _s: None)


@pytest.fixture
def library(monkeypatch, tmp_path):
    """run(outcome=..., **options) over a new, a recent and an old set."""
    today = date.today().isoformat()
    stored = {
        NEW: None,
        RECENT: {"url": "https://x/tracklist/rec1/a.html", "date": today},
        OLD: {"url": "u", "id": "old1", "date": "2010-01-01"},
    }
    folder = tmp_path / "library"
    folder.mkdir()
    for name in stored:
        (folder / name).write_bytes(b"x")
    monkeypatch.setattr(cli_handler, "_get_credentials", lambda _c: ("a", "b"))
    monkeypatch.setattr(
        cli_handler, "extract_stored_tracklist_info", lambda p: stored[p.name]
    )
    monkeypatch.setattr(
        cli_handler,
        "scan_folder",
        lambda *_a: [folder / n for n in (OLD, RECENT, NEW) if n in stored],
    )

    def run(outcome=("up_to_date", "up-to-date", ""), root=folder, weeks=None, **args):
        seen: list[str] = []
        session = MagicMock(rate_limited=False, signed_out=False, last_request_time=0.0)

        def process(filepath, **_kw):
            seen.append(filepath.name)
            if isinstance(outcome, Exception):
                raise outcome
            return outcome

        monkeypatch.setattr(cli_handler, "TracklistSession", lambda **_kw: session)
        monkeypatch.setattr(cli_handler, "_process_file", process)
        out = io.StringIO()
        options = {"root": str(root), "auto_select": True, "delay": 0, **args}
        # A huge interval keeps the old set out of its fixed week.
        config = {**TEST_CONFIG, "tracklists": {"recheck_weeks": weeks or [1, 1, 9**9]}}
        code = cli_handler.run_identify(
            SimpleNamespace(**options), Config(config), Console(file=out, width=200)
        )
        assert code == 0
        return SimpleNamespace(seen=seen, session=session, text=out.getvalue())

    run.stored, run.folder = stored, folder
    return run


def test_only_what_is_due_and_new_files_first(library):
    run = library()
    assert run.seen == [NEW, RECENT]
    assert "not_due: 1" in run.text and "2 of 3 due" in run.text
    # The recent set was checked just now; the new file still has no tracklist.
    assert library().seen == [NEW]


@pytest.mark.parametrize(
    "options",
    [
        {"check_all": True},
        {"ignore_stored_url": True},
        {"tracklist": "query"},
        {"auto_select": False},
        {"weeks": [0, 0, 0]},
    ],
)
def test_everything_is_looked_up_when_asked(library, options):
    library()
    run = library(**options)
    assert sorted(run.seen) == sorted([NEW, RECENT, OLD])
    assert "not_due" not in run.text


def test_a_file_named_on_the_command_line_is_always_looked_up(library):
    assert library(root=library.folder / OLD).seen == [OLD]


def test_nothing_due_means_no_sign_in(library):
    library()
    del library.stored[NEW]
    run = library()
    assert run.seen == []
    run.session.login.assert_not_called()
    assert "not_due: 2" in run.text


def test_a_check_of_everything_counts_too(library):
    library(("skipped", "skipped", "only 1 chapter"), check_all=True)
    assert RECENT not in library().seen


@pytest.mark.parametrize(
    ("outcome", "options", "still_due"),
    [
        (("updated", "updated", ""), {}, False),
        (("skipped", "skipped", "only 1 chapter"), {}, False),
        (("skipped", "skipped", cli_handler._EMPTY_PAGE), {}, True),
        (("skipped", "skipped", "user skipped"), {}, True),
        (("skipped", "skipped", "low confidence (gap 3)"), {}, True),
        (("error", "error", "mkvpropedit failed"), {}, True),
        (("updated", "updated", ""), {"preview": True}, True),
        (TracklistError("Server error 500"), {}, True),
        (AuthenticationError("signed out"), {}, True),
        (api.RateLimitError("captcha"), {}, True),
    ],
)
def test_only_a_finished_check_counts(library, outcome, options, still_due):
    library(outcome, **options)
    assert (RECENT in library().seen) is still_due


def test_a_lost_sign_in_is_said_once_and_ends_nothing_else(library):
    run = library(AuthenticationError("signed out"))
    assert run.seen == [NEW, RECENT]
    assert run.text.count("signing in again did not help") == 1
    assert "Not checked: 2" in run.text and "captcha" not in run.text


def _session(monkeypatch, tmp_path, pages, cookies=True):
    """A session whose tracklist pages are *pages*, the last one repeated."""
    djs = MagicMock()
    djs.get.return_value = {"artwork_url": ""}
    session = TracklistSession(page_cache=PageCache(tmp_path / "pages"), dj_cache=djs)
    asked: list[str] = []
    left = list(pages)

    def answer(url, **_kw):
        asked.append(url)
        text = ""
        if "/tracklist/" in url:
            text = left.pop(0) if len(left) > 1 else left[0]
        else:
            session._session.cookies.set("sid", "1")
            session._session.cookies.set("uid", "1")
        return SimpleNamespace(status_code=200, text=text, url=url)

    monkeypatch.setattr(session._session, "get", answer)
    monkeypatch.setattr(session._session, "post", answer)
    monkeypatch.setattr(session, "_restore_cookies", lambda _e: cookies)
    monkeypatch.setattr(session, "_save_cookies", lambda _e: None)
    return session, asked


def test_restored_cookies_are_not_asked_about(monkeypatch, tmp_path):
    session, asked = _session(monkeypatch, tmp_path, [PAGE])
    session.login("a", "b")
    assert asked == []
    assert session.export_tracklist("abc1").tracks
    assert session.requests["tracklist"] == 1


def test_an_ended_session_signs_in_again_once(monkeypatch, tmp_path, caplog):
    session, asked = _session(monkeypatch, tmp_path, [VISITOR, PAGE])
    session.login("a", "b")
    with caplog.at_level(logging.INFO):
        assert session.export_tracklist("abc1").tracks
    assert [u.rsplit(".com", 1)[1] for u in asked] == [
        "/tracklist/abc1/",
        "/",
        "/action/login.html",
        "/tracklist/abc1/",
    ]
    assert "session.expired" in caplog.text
    assert dict(session.requests) == {"tracklist": 2, "home": 1, "action": 1}


@pytest.mark.parametrize(("cookies", "expected"), [(True, 4), (False, 3)])
def test_when_that_does_not_help_the_site_is_left_alone(
    monkeypatch, tmp_path, cookies, expected
):
    session, asked = _session(monkeypatch, tmp_path, [VISITOR], cookies=cookies)
    session.login("a", "b")
    for tracklist in ("abc1", "abc2"):
        with pytest.raises(AuthenticationError):
            session.export_tracklist(tracklist)
    assert len(asked) == expected
    assert session.signed_out


@pytest.mark.parametrize("failure", [(500, ""), (200, "")])
def test_a_sign_in_that_breaks_off_also_ends_the_requests(
    monkeypatch, tmp_path, failure
):
    session, asked = _session(monkeypatch, tmp_path, [VISITOR])
    session.login("a", "b")
    status, text = failure

    def post(url, **_kw):
        asked.append(url)
        session._session.cookies.clear()
        return SimpleNamespace(status_code=status, text=text, url=url)

    monkeypatch.setattr(session._session, "post", post)
    with pytest.raises(TracklistError):
        session.export_tracklist("abc1")
    count = len(asked)
    with pytest.raises(AuthenticationError):
        session.export_tracklist("abc2")
    assert (session.signed_out, len(asked)) == (True, count)


def test_event_logos_sign_in_again_too(monkeypatch, tmp_path):
    session, asked = _session(monkeypatch, tmp_path, [VISITOR, PAGE])
    session.login("a", "b")
    session.fetch_event_logos("https://www.1001tracklists.com/tracklist/abc1/")
    assert any("login.html" in url for url in asked)
    assert any("/source/" in url for url in asked)


def test_redirects_are_counted(monkeypatch, tmp_path):
    session, _ = _session(monkeypatch, tmp_path, [PAGE])
    page = SimpleNamespace(status_code=200, text=PAGE, url="u", history=[1])
    monkeypatch.setattr(session._session, "get", lambda *_a, **_kw: page)
    session.fetch_tracklist_page("https://x/tracklist/abc1/")
    assert session.requests["tracklist"] == 2


def test_a_page_without_tracks_changes_nothing(monkeypatch, tmp_path):
    embed = MagicMock()
    monkeypatch.setattr(cli_handler, "embed_chapters", embed)
    page = '<a href="/logout.html"></a><title>A set</title></html>'
    session, _ = _session(monkeypatch, tmp_path, [page])
    result = cli_handler._fetch_and_embed(
        session,
        "https://x/tracklist/abc1/a.html",
        tmp_path / "a.mkv",
        Config(TEST_CONFIG),
        preview=False,
        quiet=True,
        language="eng",
    )
    assert result == ("skipped", "skipped", cli_handler._EMPTY_PAGE)
    embed.assert_not_called()


def test_a_lost_sign_in_stores_no_empty_profile(monkeypatch, tmp_path):
    session, _ = _session(monkeypatch, tmp_path, [PAGE])
    session.signed_out = True
    with pytest.raises(AuthenticationError):
        session._fetch_dj_profile("someone")
