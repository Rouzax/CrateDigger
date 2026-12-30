"""Which identified sets are due for another look at their tracklist page.

1001Tracklists blocks a client that asks for too many pages, and older tracklists rarely
change. So the older a set, the longer the wait between two checks.

Logging:
    Logger: 'festival_organizer.tracklists.recheck'
    Key events:
        - recheck.record_failed (DEBUG): Time of a check could not be read or stored
    See docs/logging.md for full guidelines.
"""

import hashlib
import logging
import os
import zlib
from datetime import date, timedelta
from pathlib import Path

from festival_organizer import paths

logger = logging.getLogger(__name__)

RECENT_DAYS = 60
OLD_DAYS = 365


def _week(day: date) -> int:
    """Number of the week, counted without a break over New Year.

    Weeks start on Thursday, so that a weekly run around the weekend that starts a
    few hours early or late stays in its own week.
    """
    return (day.toordinal() - 4) // 7


class RecheckSchedule:
    """Gives every tracklist a fixed week in its cycle, derived from its ID.

    That spreads the pages evenly, and keeps two copies of a set in the same week, so
    that they can share one page.
    """

    def __init__(
        self,
        weeks: tuple[int, int, int],
        folder: Path | None = None,
        today: date | None = None,
    ):
        self._weeks = weeks
        self._folder = folder or paths.state_dir() / "tracklist_checks"
        self._today = today or date.today()

    def _interval(self, set_date: str, day: date) -> int:
        recent, middle, old = self._weeks
        try:
            age = (day - date.fromisoformat(set_date)).days
        except ValueError:
            return middle
        if age < RECENT_DAYS:
            return recent
        return middle if age < OLD_DAYS else old

    def _record(self, video: Path, tracklist_id: str) -> Path:
        # One small file per video: two runs at once cannot overwrite each other's.
        key = f"{os.path.normcase(os.path.abspath(video))}\0{tracklist_id}"
        return self._folder / f"{hashlib.sha256(key.encode()).hexdigest()[:32]}.txt"

    def _last_check(self, record: Path) -> date | None:
        try:
            day = date.fromisoformat(record.read_text(encoding="utf-8").strip())
        except FileNotFoundError:
            return None
        except (OSError, ValueError) as e:
            logger.debug('recheck.record_failed: step=read error="%s"', e)
            return None
        # A clock that was wrong once must not postpone the next check for years.
        return day if day <= self._today else None

    def _store(self, record: Path, day: date) -> None:
        try:
            self._folder.mkdir(parents=True, exist_ok=True)
            record.write_text(day.isoformat(), encoding="utf-8")
        except OSError as e:
            logger.debug('recheck.record_failed: step=write error="%s"', e)

    def is_due(
        self, video: Path, tracklist_id: str, set_date: str, *, remember: bool = True
    ) -> bool:
        """Whether a fixed week has come since the last successful check.

        A video seen for the first time counts as checked last week: it waits for its
        fixed week, and *remember* keeps it due when that week's check fails.
        """
        if self._interval(set_date, self._today) == 0:
            return True
        record = self._record(video, tracklist_id)
        last = self._last_check(record)
        if last is None:
            last = self._today - timedelta(days=7)
            if remember:
                self._store(record, last)
        # Each week by the age the set had then: a check that failed stays due when the
        # set has since moved to a group with a longer interval.
        this_week = _week(self._today)
        offset = zlib.crc32(tracklist_id.encode())
        for ago in range(this_week - _week(last)):
            interval = self._interval(set_date, self._today - timedelta(weeks=ago))
            if interval == 0 or (this_week - ago - offset) % interval == 0:
                return True
        return False

    def checked(self, video: Path, tracklist_id: str) -> None:
        """Remember that the video now agrees with its tracklist page."""
        self._store(self._record(video, tracklist_id), self._today)
