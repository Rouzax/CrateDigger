"""Older sets are looked up less often, and none is forgotten."""

from datetime import date, timedelta
from pathlib import Path

import pytest

from festival_organizer.config import Config
from festival_organizer.tracklists.recheck import RecheckSchedule
from tests.conftest import TEST_CONFIG

MONDAY = date(2026, 11, 30)
WEEKS = (1, 4, 12)
IDS = [f"id{n}" for n in range(240)]


def _at(folder: Path, day: date, weeks=WEEKS) -> RecheckSchedule:
    return RecheckSchedule(weeks, folder, day)


def _old(day: date, days: int) -> str:
    return (day - timedelta(days=days)).isoformat()


@pytest.mark.parametrize(
    ("age", "times"), [(0, 12), (100, 3), (300, 3), (500, 1), (5000, 1)]
)
def test_every_set_gets_its_checks_and_the_load_is_level(tmp_path, age, times):
    # Twelve Mondays, over New Year.
    set_date = {i: _old(MONDAY, age) for i in IDS}
    counts = dict.fromkeys(IDS, 0)
    per_run = []
    for n in range(12):
        day = MONDAY + timedelta(weeks=n)
        # Keep the age group the same during the whole period.
        when = _old(day, age)
        plan = _at(tmp_path, day)
        due = [i for i in IDS if plan.is_due(Path(f"/{i}.mkv"), i, when)]
        for i in due:
            counts[i] += 1
            plan.checked(Path(f"/{i}.mkv"), i)
        per_run.append(len(due))
    assert set(counts.values()) == {times}
    expected = len(set_date) * times / 12
    assert all(expected * 0.4 <= n <= expected * 1.8 for n in per_run)


def test_a_run_a_day_early_or_late_misses_nothing(tmp_path):
    shifts = [0, 1, -1, 1, 0, -1, 0, 1, -2, 0, 1, -1]
    checks = 0
    for n, shift in enumerate(shifts):
        day = MONDAY + timedelta(weeks=n, days=shift)
        plan = _at(tmp_path, day)
        if plan.is_due(Path("/a.mkv"), "abc1", _old(day, 5)):
            checks += 1
            plan.checked(Path("/a.mkv"), "abc1")
    assert checks == 12


def _fixed_week(tracklist_id: str, age: int, folder: Path) -> date:
    for n in range(12):
        day = MONDAY + timedelta(weeks=n)
        if _at(folder / f"probe{n}", day).is_due(
            Path("/p"), tracklist_id, _old(day, age)
        ):
            return day
    raise AssertionError("never due")


def test_two_copies_are_due_in_the_same_week(tmp_path):
    for i in IDS[:40]:
        day = _fixed_week(i, 500, tmp_path / i)
        plan = _at(tmp_path / "x", day)
        assert plan.is_due(Path("/Video/a.mkv"), i, _old(day, 500))
        assert plan.is_due(Path("/Small/a.webm"), i, _old(day, 500))


def test_a_failed_check_stays_due_and_then_the_fixed_week_applies(tmp_path):
    video, week = Path("/a.mkv"), timedelta(weeks=1)
    day = _fixed_week("abc1", 100, tmp_path)
    state = tmp_path / "state"

    def due(when: date) -> bool:
        return _at(state, when).is_due(video, "abc1", _old(when, 100))

    assert due(day)
    assert due(day + week)
    _at(state, day + week).checked(video, "abc1")
    assert [due(day + n * week) for n in range(1, 5)] == [False, False, False, True]


def test_a_check_in_between_does_not_move_the_fixed_week(tmp_path):
    day = _fixed_week("abc1", 100, tmp_path)
    state = tmp_path / "state"
    earlier = day - timedelta(weeks=1)
    _at(state, earlier).checked(Path("/a.mkv"), "abc1")
    assert _at(state, day).is_due(Path("/a.mkv"), "abc1", _old(day, 100))


def test_a_renamed_file_keeps_its_week(tmp_path):
    day = _fixed_week("abc1", 100, tmp_path)
    state = tmp_path / "state"
    _at(state, day).checked(Path("/a.mkv"), "abc1")
    later = day + timedelta(weeks=1)
    assert not _at(state, later).is_due(Path("/b.mkv"), "abc1", _old(later, 100))


@pytest.mark.parametrize("content", [b"", b"nonsense", b"\xff\xfe", b"2999-01-01"])
def test_a_damaged_or_future_record_counts_as_none(tmp_path, content):
    day = _fixed_week("abc1", 100, tmp_path)
    state = tmp_path / "state"
    _at(state, day).checked(Path("/a.mkv"), "abc1")
    (record,) = state.iterdir()
    record.write_bytes(content)
    assert _at(state, day).is_due(Path("/a.mkv"), "abc1", _old(day, 100))


def test_looking_without_remembering_writes_nothing(tmp_path):
    plan = _at(tmp_path / "state", MONDAY)
    plan.is_due(Path("/a.mkv"), "abc1", "2020-01-01", remember=False)
    assert not (tmp_path / "state").exists()


def test_a_folder_that_cannot_be_written_is_no_error(tmp_path):
    (tmp_path / "state").write_text("a file")
    plan = _at(tmp_path / "state", MONDAY)
    plan.checked(Path("/a.mkv"), "abc1")
    assert plan.is_due(Path("/a.mkv"), "abc1", _old(MONDAY, 3))


def test_no_date_is_the_middle_group_and_zero_is_every_run(tmp_path):
    assert _at(tmp_path, MONDAY, (12, 0, 12)).is_due(Path("/a.mkv"), "abc1", "2024")
    plan = _at(tmp_path, MONDAY, (0, 0, 0))
    plan.checked(Path("/a.mkv"), "abc1")
    assert plan.is_due(Path("/a.mkv"), "abc1", "2020-01-01")


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        ([1, 8, 26], (1, 8, 26)),
        ([0, 0, 0], (0, 0, 0)),
        ([1, 4], WEEKS),
        ([1, 4, -1], WEEKS),
        ([1, 4, True], WEEKS),
        ("weekly", WEEKS),
        (4, WEEKS),
    ],
)
def test_the_setting(value, expected):
    data = {**TEST_CONFIG, "tracklists": {"recheck_weeks": value}}
    assert Config(data).recheck_weeks == expected
    assert Config(TEST_CONFIG).recheck_weeks == WEEKS


@pytest.mark.parametrize("boundary", [60, 365])
def test_a_failed_check_survives_the_move_to_an_older_group(tmp_path, boundary):
    week = timedelta(weeks=1)
    for i in IDS[:60]:
        state = tmp_path / f"{boundary}{i}"
        # Three days short of the boundary on the first Monday, past it on the next.
        set_date = _old(MONDAY, boundary - 3)
        if not _at(state, MONDAY).is_due(Path("/a.mkv"), i, set_date):
            continue
        for n in (1, 2, 3):
            assert _at(state, MONDAY + n * week).is_due(Path("/a.mkv"), i, set_date)
        _at(state, MONDAY + 3 * week).checked(Path("/a.mkv"), i)
        assert not _at(state, MONDAY + 3 * week).is_due(Path("/a.mkv"), i, set_date)


def test_a_run_missed_for_weeks_is_made_up_for(tmp_path):
    day = _fixed_week("abc1", 500, tmp_path)
    state = tmp_path / "state"
    _at(state, day - timedelta(weeks=1)).checked(Path("/a.mkv"), "abc1")
    later = day + timedelta(weeks=5)
    assert _at(state, later).is_due(Path("/a.mkv"), "abc1", _old(later, 535))
