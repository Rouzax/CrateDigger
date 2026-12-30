"""Tracklist pages kept for a few hours, so a second copy of a set needs no request.

A library can hold the same set twice, such as a full and a smaller version in two
folders that are identified one after the other. 1001Tracklists blocks a client that
asks for too many pages.

Logging:
    Logger: 'festival_organizer.tracklists.page_cache'
    Key events:
        - page_cache.reuse (DEBUG): Stored page used for another file
        - page_cache.failed (DEBUG): Page could not be read, stored or cleaned up
    See docs/logging.md for full guidelines.
"""

import contextlib
import gzip
import json
import logging
import re
import time
import uuid
import zlib
from pathlib import Path
from typing import Any

from festival_organizer import paths

logger = logging.getLogger(__name__)

MAX_AGE_SECONDS = 6 * 3600
_ID = re.compile(r"[A-Za-z0-9]{1,32}")


class PageCache:
    """Pages by tracklist ID, each remembering which files already used it.

    A file never gets the same stored page twice: identifying it again must see the
    site's current page, since that is how corrections reach it.
    """

    def __init__(self, folder: Path | None = None):
        self._folder = folder or paths.cache_dir() / "tracklist_pages"
        self._remove_old()

    def _path(self, tracklist_id: str) -> Path | None:
        # The ID comes from a file's tags or from user input.
        if not _ID.fullmatch(tracklist_id):
            return None
        # The prefix keeps an ID such as "con" from being a device name on Windows.
        return self._folder / f"tl-{tracklist_id}.json.gz"

    def _remove_old(self) -> None:
        try:
            for file in self._folder.glob("*.json.gz*"):
                if not 0 <= time.time() - file.stat().st_mtime <= MAX_AGE_SECONDS:
                    file.unlink(missing_ok=True)
        except OSError as e:
            logger.debug('page_cache.failed: step=clean error="%s"', e)

    def get(self, tracklist_id: str, video: Path) -> tuple[str, str] | None:
        """(address, html) of a page that another file fetched recently, or None."""
        path = self._path(tracklist_id)
        if path is None:
            return None
        try:
            entry: dict[str, Any] = json.loads(gzip.decompress(path.read_bytes()))
            used_by = entry["used_by"]
            address, html = str(entry["url"]), str(entry["html"])
            fresh = 0 <= time.time() - entry["ts"] <= MAX_AGE_SECONDS
            user = str(video.absolute())
            if not fresh or user in used_by:
                return None
            entry["used_by"] = [*used_by, user]
        except FileNotFoundError:
            return None
        except (OSError, EOFError, zlib.error, ValueError, KeyError, TypeError) as e:
            logger.debug('page_cache.failed: step=read id=%s error="%s"', path.stem, e)
            return None
        if not self._write(path, entry):
            return None
        logger.debug("page_cache.reuse: id=%s file=%s", tracklist_id, video.name)
        return address, html

    def put(self, tracklist_id: str, video: Path, address: str, html: str) -> None:
        """Store the page that was just fetched for ``video``."""
        path = self._path(tracklist_id)
        if path is not None:
            self._write(
                path,
                {
                    "ts": time.time(),
                    "url": address,
                    "used_by": [str(video.absolute())],
                    "html": html,
                },
            )

    def _write(self, path: Path, entry: dict[str, Any]) -> bool:
        partial = path.with_name(f"{path.name}.{uuid.uuid4().hex}")
        try:
            self._folder.mkdir(parents=True, exist_ok=True)
            partial.write_bytes(gzip.compress(json.dumps(entry).encode(), 6))
            partial.replace(path)
            return True
        except OSError as e:
            logger.debug('page_cache.failed: step=write id=%s error="%s"', path.stem, e)
            with contextlib.suppress(OSError):
                partial.unlink(missing_ok=True)
            return False
