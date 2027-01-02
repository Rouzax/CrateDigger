"""The number 1001Tracklists gives every track, kept for the Kodi add-on's index.

The number is in the address of a track's page and belongs to one version of a song: a
remix and an acappella have their own. It is kept per tracklist outside the videos, so no
video is rewritten for it, and the copies of a set share it.

Logging:
    Logger: 'festival_organizer.tracklists.song_numbers'
    Key events:
        - song_numbers.failed (DEBUG): Numbers could not be read or stored
    See docs/logging.md for full guidelines.
"""

import contextlib
import json
import logging
import re
import unicodedata
import uuid
from collections.abc import Iterable
from pathlib import Path
from typing import Any

from festival_organizer import paths
from festival_organizer.tracklists.api import Track, split_artist_title
from festival_organizer.tracklists.overlays import AssembledChapter, merge_chapter_tags

logger = logging.getLogger(__name__)

_ID = re.compile(r"[A-Za-z0-9]{1,32}")
_FEATURING = re.compile(r"\s\(?(?:ft|feat)\.?\s", re.IGNORECASE)
# Other brackets are part of the title: "Calling (Lose My Mind)".
_VERSION = re.compile(
    r"\s*\(([^()]*\b(?:remix|rmx|acap+ell?a|accap+ell?a|edit|mix|rework|bootleg|version"
    r"|vip|remake|flip|instrumental|cover|extended)(?:\s\d{4})?)\)",
    re.IGNORECASE,
)
_MASHUP = re.compile(r"\svs\.?\s|\bmashup\)", re.IGNORECASE)
UNRELEASED = re.compile(r"ID(\s*(\([^()]*\)|\[[^\[\]]*\]))?")


def _folder() -> Path:
    return paths.state_dir() / "song_numbers"


def _songs_of(chapter: AssembledChapter) -> tuple[list[Track], bool]:
    """The rows that are songs, and whether they are combined into one track.

    A mashup row gives way to its parts.
    """
    members = ([chapter.primary] if chapter.primary else []) + chapter.contributors
    parts = [t for t in members if t.is_subcomponent]
    rows = [t for t in members if not t.is_subcomponent and t.raw_text.strip()]
    if parts:
        leads = bool(rows) and rows[0].is_mashup
        rows = [t for t in rows if not t.is_mashup]
        rows = parts + rows if leads else rows + parts
    songs = list({(t.track_id, t.raw_text, t.qualifier): t for t in rows}.values())
    return songs, bool(parts) or len(songs) > 1


def store(tracklist_id: str, player: int, chapters: Iterable[AssembledChapter]) -> None:
    """Keep the numbers of a set, or of the source of it that ``player`` names."""
    if not _ID.fullmatch(tracklist_id):
        return
    entries: list[dict[str, Any]] = []
    for chapter in chapters:
        songs, combined = _songs_of(chapter)
        if not any(song.track_id for song in songs):
            continue
        tags = merge_chapter_tags(chapter.primary, chapter.contributors)
        entry: dict[str, Any] = {
            "start": chapter.start_ms,
            "title": tags.get("CRATEDIGGER_TRACK_TITLE", "").strip(),
            "combined": combined,
            "songs": [],
        }
        for song in songs:
            artist, title = split_artist_title(song.raw_text)
            paired = len(song.artist_names) == len(song.artist_slugs)
            entry["songs"].append(
                {
                    "number": song.track_id,
                    "artist": artist,
                    "title": title,
                    "note": song.qualifier,
                    "names": song.artist_names if paired else [],
                    "slugs": song.artist_slugs if paired else [],
                    "label": song.label,
                }
            )
        entries.append(entry)
    # The prefix keeps an ID such as "con" from being a device name on Windows.
    target = _folder() / f"tl-{tracklist_id}-{player}.json"
    partial = target.with_name(f"{target.name}.{uuid.uuid4().hex}")
    try:
        target.parent.mkdir(parents=True, exist_ok=True)
        partial.write_text(json.dumps(entries, ensure_ascii=False), encoding="utf-8")
        partial.replace(target)
    except (OSError, UnicodeError) as e:
        logger.debug(
            'song_numbers.failed: step=write id=%s error="%s"', tracklist_id, e
        )
        with contextlib.suppress(OSError):
            partial.unlink(missing_ok=True)


def _plain(text: str) -> str:
    folded = unicodedata.normalize("NFKD", text).casefold()
    return " ".join(
        re.findall(r"\w+", "".join(c for c in folded if not unicodedata.combining(c)))
    )


def _song_key(song: dict[str, Any]) -> tuple[str, str]:
    """What the versions of one song have in common."""
    credit = _FEATURING.split(song["artist"])[0]
    title = _FEATURING.split(_VERSION.sub("", song["title"]))[0]
    return _plain(credit), _plain(title)


def _full_title(song: dict[str, Any]) -> str:
    return f"{song['title']} {song['note']}".strip()


def _usable(entry: Any) -> bool:
    def texts(value: Any) -> bool:
        return isinstance(value, list) and all(isinstance(v, str) for v in value)

    return (
        isinstance(entry, dict)
        and type(entry.get("start")) is int
        and isinstance(entry.get("title"), str)
        and isinstance(entry.get("combined"), bool)
        and isinstance(entry.get("songs"), list)
        and all(
            isinstance(song, dict)
            and all(
                isinstance(song.get(key), str)
                for key in ("number", "artist", "title", "note", "label")
            )
            and texts(song.get("names"))
            and texts(song.get("slugs"))
            and len(song["names"]) == len(song["slugs"])
            for song in entry["songs"]
        )
    )


class SongNumbers:
    """Tells which tracks of the given tracklists are the same song."""

    def __init__(self, tracklist_ids: Iterable[str]) -> None:
        self._chapters: dict[tuple[str, int, str], dict[str, Any]] = {}
        # Every number points to another one of the same song, in the end the lowest.
        self._same: dict[str, str] = {}
        first: dict[tuple[str, str], str] = {}
        for tracklist_id in sorted({i for i in tracklist_ids if _ID.fullmatch(i)}):
            for entry in self._read(tracklist_id):
                key = (tracklist_id, entry["start"], entry["title"])
                self._chapters[key] = entry
                for song in entry["songs"]:
                    number = song["number"]
                    if not number:
                        continue
                    self._same.setdefault(number, number)
                    song_key = _song_key(song)
                    # Without an artist or a title, nothing says it is the same song.
                    if all(song_key):
                        self._join(number, first.setdefault(song_key, number))

    def _read(self, tracklist_id: str) -> list[dict[str, Any]]:
        entries: list[dict[str, Any]] = []
        try:
            for file in sorted(_folder().glob(f"tl-{tracklist_id}-*.json")):
                stored = json.loads(file.read_text(encoding="utf-8"))
                if not isinstance(stored, list) or not all(map(_usable, stored)):
                    raise ValueError("unknown form")
                entries += stored
        except (OSError, ValueError, RecursionError) as e:
            logger.debug(
                'song_numbers.failed: step=read id=%s error="%s"', tracklist_id, e
            )
        return entries

    def _join(self, one: str, other: str) -> None:
        low, high = sorted((self.song_id(one), self.song_id(other)))
        self._same[high] = low

    def song_id(self, number: str) -> str:
        """The number that stands for the song of this one."""
        while (lower := self._same.get(number, number)) != number:
            number = lower
        return number

    def refresh(self, track: dict[str, Any]) -> None:
        """Bring the songs of a track from an older index in line with this one."""
        components = track.get("components")
        for item in [track, *(components if isinstance(components, list) else [])]:
            if isinstance(item, dict) and isinstance(item.get("song_id"), str):
                item["song_id"] = self.song_id(item["song_id"])

    def apply(self, tracklist_id: str, track: dict[str, Any]) -> None:
        """Fill in ``song_id``, ``version`` and ``components`` of an index track.

        Only when start and title are those of the video: after an identify that could
        not change the video, the page may have another song at that place.
        """
        entry = self._chapters.get((tracklist_id, track["start"], track["title"]))
        if entry is None:
            return
        songs = [self._component(song) for song in entry["songs"]]
        if entry["combined"]:
            track["components"] = songs
        elif songs:
            track["song_id"] = songs[0]["song_id"]
            track["version"] = songs[0]["version"]

    def _component(self, song: dict[str, Any]) -> dict[str, Any]:
        title = _full_title(song)
        unreleased = bool(UNRELEASED.fullmatch(title))
        unknown = unreleased or not song["number"] or bool(_MASHUP.search(title))
        versions = [match.strip() for match in _VERSION.findall(title)]
        return {
            "title": title,
            "artist": song["artist"] or None,
            "artists": [
                {"name": name, "slug": slug or None}
                for name, slug in zip(song["names"], song["slugs"], strict=True)
                if name
            ],
            "labels": [song["label"]] if song["label"] else [],
            "version": None if unknown else ", ".join(versions) or None,
            "unreleased": unreleased,
            "song_id": None if unknown else self.song_id(song["number"]),
        }
