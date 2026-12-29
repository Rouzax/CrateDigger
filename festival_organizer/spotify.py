"""Artist photos named by Spotify's public artist pages. Off unless the user turns it on.

Logging:
    Logger: 'festival_organizer.spotify'
    Key events:
        - enrich.spotify_lookup (INFO): what an artist's page gave
        - enrich.spotify_lookup (WARNING): Spotify or MusicBrainz did not answer; the
          rest of the run does not ask again (logged by the caller)
        - spotify.cache, spotify.overrides (WARNING): file could not be read
    See docs/logging.md for full guidelines.
"""

import json
import logging
import re
import time
from pathlib import Path

import requests
from bs4 import BeautifulSoup

from festival_organizer import paths
from festival_organizer.cache_ttl import is_fresh, jittered_ttl_seconds
from festival_organizer.fanart import USER_AGENT

logger = logging.getLogger(__name__)

_INTERVAL = 2.0
_ID_RE = re.compile(r"[A-Za-z0-9]{22}")
_LINK_RE = re.compile(r"open\.spotify\.com/(?:intl-[a-z]+/)?artist/([A-Za-z0-9]{22})")
# Pictures have a hex id; the page's generic share image has a file name instead.
_PHOTO_RE = re.compile(
    r"https://[a-z0-9.-]+\.(?:scdn\.co|spotifycdn\.com)/image/[0-9a-f]{40}"
)

_last_request = 0.0
# Set when Spotify or MusicBrainz did not answer. Posters and the refresh at the end of
# enrich both look photos up, and neither may go on after the other was refused.
_stopped = False


class SpotifyUnavailable(Exception):
    """Spotify or MusicBrainz could not or would not answer; stop asking this run."""


def stop(reason: object) -> SpotifyUnavailable:
    """Stop all lookups in this process; returns the error to raise."""
    global _stopped
    _stopped = True
    return SpotifyUnavailable(str(reason))


def check_available() -> None:
    """Raise SpotifyUnavailable when an earlier lookup was refused."""
    if _stopped:
        raise SpotifyUnavailable("stopped earlier in this run")


def spotify_id_from_url(url: str) -> str:
    """The artist id in an open.spotify.com link, or ""."""
    found = _LINK_RE.search(url)
    return found.group(1) if found else ""


def find_photo(artist_id: str) -> str:
    """Address of the photo on the artist's page, or "" when it names none.

    Asks once, without retries: a refusal (403, 429) is Spotify's answer to being
    asked by a program. Raises SpotifyUnavailable for it and for other failures.
    """
    global _last_request
    check_available()
    wait = _last_request + _INTERVAL - time.monotonic()
    if wait > 0:
        time.sleep(wait)
    _last_request = time.monotonic()
    try:
        resp = requests.get(
            f"https://open.spotify.com/artist/{artist_id}",
            headers={"User-Agent": USER_AGENT},
            timeout=20,
        )
        if resp.status_code == 404:
            return ""
        resp.raise_for_status()
    except requests.RequestException as e:
        raise stop(e) from e
    el = BeautifulSoup(resp.text, "html.parser").select_one('meta[property="og:image"]')
    url = str(el.get("content") or "") if el else ""
    return url if _PHOTO_RE.fullmatch(url) else ""


class SpotifyMisses:
    """Artists without a Spotify link or photo, remembered until their TTL passes.

    Keyed by MBID or Spotify artist id. Finds are not stored: the saved photo's own
    age decides when the page is read again.
    """

    def __init__(self, cache_dir: Path | None = None, ttl_days: int = 90):
        directory = cache_dir if cache_dir is not None else paths.cache_dir()
        self._path = directory / "spotify_cache.json"
        self._ttl_days = ttl_days
        self._data: dict[str, dict] = {}
        if self._path.exists():
            try:
                raw = json.loads(self._path.read_text(encoding="utf-8"))
                if isinstance(raw, dict):
                    self._data = {k: v for k, v in raw.items() if isinstance(v, dict)}
            except (ValueError, OSError) as e:
                logger.warning('spotify.cache: status=load_error error="%s"', e)

    def has(self, key: str) -> bool:
        entry = self._data.get(key)
        return entry is not None and is_fresh(entry, self._ttl_days * 86400)

    def add(self, key: str) -> None:
        self._data[key] = {
            "ts": time.time(),
            "ttl": jittered_ttl_seconds(self._ttl_days),
        }
        paths.ensure_parent(self._path).write_text(
            json.dumps(self._data, indent=2), encoding="utf-8"
        )


class SpotifyOverrides:
    """User-curated artist-name-to-Spotify-id pins; null means "no Spotify photo"."""

    def __init__(self, overrides_dir: Path | None = None):
        path = (
            overrides_dir / "artist_spotify_ids.json"
            if overrides_dir is not None
            else paths.artist_spotify_ids_file()
        )
        self._data: dict[str, str | None] = {}
        if not path.exists():
            return
        try:
            raw = json.loads(path.read_text(encoding="utf-8"))
        except (ValueError, OSError) as e:
            logger.warning('spotify.overrides: status=load_error error="%s"', e)
            return
        if not isinstance(raw, dict):
            logger.warning("spotify.overrides: status=invalid_format expected=dict")
            return
        for name, value in raw.items():
            if value is None or (isinstance(value, str) and _ID_RE.fullmatch(value)):
                self._data[name.lower()] = value
            else:
                logger.warning('spotify.overrides: status=invalid_id artist="%s"', name)

    def has(self, artist_name: str) -> bool:
        return artist_name.lower() in self._data

    def get(self, artist_name: str) -> str | None:
        return self._data.get(artist_name.lower())
