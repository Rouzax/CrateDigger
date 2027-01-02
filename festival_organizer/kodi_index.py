"""The index of the library for the CrateDigger add-on for Kodi.

One JSON file, always about the whole library. Its form is agreed with the add-on: a key
that is removed or gets another meaning needs a higher SCHEMA and an add-on that can
read both.

Logging:
    Logger: 'festival_organizer.kodi_index'
    Key events:
        - kodi_index.write (INFO): The index was replaced
        - kodi_index.write (WARNING): The index could not be written
        - kodi_index.picture (WARNING): A background or artist poster could not be made
        - kodi_index.set (WARNING): A set is kept from the previous index, or left out
        - kodi_index.previous (WARNING): The previous index cannot be used
"""

import contextlib
import hashlib
import json
import logging
import os
import re
import subprocess
import tempfile
import time
import uuid
import xml.etree.ElementTree as ET
from collections import Counter
from collections.abc import Callable, Iterable
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from datetime import UTC, date, datetime
from itertools import chain
from pathlib import Path
from typing import Any

from PIL import Image

from festival_organizer import metadata
from festival_organizer.cache_maintenance import PORTRAIT_FILE
from festival_organizer.config import Config
from festival_organizer.edition_posters import (
    edition_key,
    edition_name,
    remove_unused,
)
from festival_organizer.kodi_art import (
    ACCENT_VERSION,
    ARTISTS,
    BACKGROUNDS,
    accent_color,
    artist_poster,
    background_path,
    open_image,
    write_background,
)
from festival_organizer.library import MARKER_DIR
from festival_organizer.mkv_tags import MATROSKA_EXTS, chapter_tags_from_root
from festival_organizer.models import MediaFile, build_display_title
from festival_organizer.normalization import slugify
from festival_organizer.paths import artist_cache_dir, artist_cache_folder_key
from festival_organizer.subprocess_utils import tracked_run
from festival_organizer.tracklists.dj_cache import DjCache
from festival_organizer.tracklists.song_numbers import UNRELEASED, SongNumbers

logger = logging.getLogger(__name__)

SCHEMA = 1
INDEX_FILE = Path(MARKER_DIR) / "kodi" / "index.json"
_IMAGES_FILE = Path(MARKER_DIR) / "kodi" / "image-hashes.json"

_TRACKLIST_ID = re.compile(r"/tracklist/([^/?#]+)")
_WEEKEND = re.compile(r"WE\d+")
_SET_KEYS = frozenset(
    [
        "id",
        "title",
        "artist",
        "artists",
        "groups",
        "edition",
        "stage",
        "weekend",
        "venue",
        "country",
        "date",
        "added",
        "duration",
        "genres",
        "accent",
        "video",
        "poster",
        "thumb",
        "fanart",
        "background",
        "tracks",
    ]
)
_CHAPTER_TIME = re.compile(r"(\d+):(\d\d):(\d\d)(?:\.(\d+))?")


@dataclass
class IndexResult:
    """Outcome of one run. ``kept`` and ``left_out`` are paths of unreadable videos."""

    written: bool = False
    sets: int = 0
    kept: list[str] = field(default_factory=list)
    left_out: list[str] = field(default_factory=list)
    # Pictures made for the add-on that the index refers to, and whether any failed.
    pictures: set[str] = field(default_factory=set)
    pictures_failed: int = 0


def _mkvextract(video: Path) -> tuple[ET.Element | None, ET.Element | None]:
    """The tags and the chapters of a video, each None when it has none.

    Raises OSError, SubprocessError or ParseError when they cannot be read.
    """
    if not metadata.MKVEXTRACT_PATH:
        raise OSError("mkvextract not found")
    with tempfile.TemporaryDirectory() as folder:
        files = [Path(folder, name) for name in ("tags", "chapters")]
        command = [metadata.MKVEXTRACT_PATH, str(video)]
        for file in files:
            command += [file.name, str(file)]
        # 1 means it finished with warnings.
        result = tracked_run(command, capture_output=True, timeout=60)
        if result.returncode not in (0, 1):
            raise OSError(f"mkvextract exit code {result.returncode}")
        # It writes an empty file, or none, for what is not there.
        tags, chapters = (
            ET.parse(f).getroot() if f.exists() and f.read_bytes().strip() else None
            for f in files
        )
        return tags, chapters


def _tracklist_id(mf: MediaFile) -> str:
    match = _TRACKLIST_ID.search(mf.tracklists_url)
    return match.group(1) if match else ""


def _split(value: str | None) -> list[str]:
    return [part.strip() for part in (value or "").split("|") if part.strip()]


def _start_ms(text: str | None) -> int | None:
    match = _CHAPTER_TIME.match((text or "").strip())
    if not match:
        return None
    hours, minutes, seconds, fraction = match.groups()
    whole = (int(hours) * 60 + int(minutes)) * 60 + int(seconds)
    return whole * 1000 + int((fraction or "0")[:3].ljust(3, "0"))


def _people(names: str | None, slugs: str | None) -> list[dict[str, Any]]:
    """Pair names with slugs; the slugs count only when there is one for each name."""
    # Empty places are kept until after the pairing, or it would shift.
    all_names = [n.strip() for n in (names or "").split("|")]
    all_slugs = [s.strip() for s in (slugs or "").split("|")]
    if len(all_names) != len(all_slugs):
        all_slugs = [""] * len(all_names)
    return [
        {"name": name, "slug": slug or None}
        for name, slug in zip(all_names, all_slugs, strict=True)
        if name
    ]


def read_tracks(video: Path) -> list[dict[str, Any]]:
    """The tracks of a video from its chapters, in playing order.

    Raises like _mkvextract, so an unreadable video is never taken for one without
    tracks.
    """
    if video.suffix.lower() not in MATROSKA_EXTS:
        return []
    tag_root, chapter_root = _mkvextract(video)
    if chapter_root is None:
        return []
    tags = chapter_tags_from_root(tag_root) if tag_root is not None else {}
    tracks: list[dict[str, Any]] = []
    for atom in chapter_root.iter("ChapterAtom"):
        uid = (atom.findtext("ChapterUID") or "").strip()
        block = tags.get(int(uid), {}) if uid.isdecimal() else {}
        name = (atom.findtext("ChapterDisplay/ChapterString") or "").strip()
        title = (block.get("CRATEDIGGER_TRACK_TITLE") or "").strip() or name
        start = _start_ms(atom.findtext("ChapterTimeStart"))
        if not title or start is None:
            continue
        tracks.append(
            {
                "start": start,
                "title": title,
                "artist": (block.get("CRATEDIGGER_TRACK_PERFORMER") or "").strip()
                or None,
                "artists": _people(
                    block.get("CRATEDIGGER_TRACK_PERFORMER_NAMES"),
                    block.get("CRATEDIGGER_TRACK_PERFORMER_SLUGS"),
                ),
                "labels": _split(block.get("CRATEDIGGER_TRACK_LABEL")),
                "genres": _split(block.get("CRATEDIGGER_TRACK_GENRE")),
                "version": None,
                "unreleased": bool(UNRELEASED.fullmatch(title)),
                "song_id": None,
                "components": [],
            }
        )
    tracks.sort(key=lambda t: t["start"])
    return [{"id": i, **track} for i, track in enumerate(tracks, start=1)]


def _plain_name(name: str) -> str:
    """A name without signs, accents and case: "KI/KI" can also be stored as "KIKI"."""
    return re.sub(r"[^a-z0-9]", "", slugify(name)) or name.casefold()


class _Slugs:
    """Gives every artist one slug, whatever name or old spelling a video has.

    ``fixed`` has the slugs and names of entries that stay as they were; others follow.
    """

    def __init__(self, config: Config, dj_cache: DjCache, fixed: dict[str, str]):
        self._config = config
        self._dj = dj_cache
        self._main = self._dj.alias_slugs()
        self._seen: dict[tuple[str, str], str] = {}
        for slug, name in fixed.items():
            self._one(slug, name)
        for slug in sorted(self._dj.slugs()):
            self._one(slug, self._dj.canonical_name(slug))

    def _one(self, slug: str, name: str) -> str:
        # 1001Tracklists spells signs in different ways: "aboveandbeyond" and
        # "above-&-beyond", "kiandki" and "kislashki". The name is part of the key:
        # other artists can have slugs that look alike.
        plain = re.sub(r"and|slash|[^a-z0-9]", "", slug.lower())
        return self._seen.setdefault((plain, _plain_name(name)), slug)

    def main(self, slug: str, name: str) -> tuple[str, str]:
        """(slug, name) of the artist behind a credited slug and name."""
        slug = self._main.get(slug, slug)
        name = self._dj.canonical_name(slug, fallback=name)
        return self._one(slug, name), name

    def credited(self, slug: str, name: str, billed: str) -> tuple[str, str]:
        """As main, for a set's own artist; ``billed`` is the name on the tracklist.

        An alias goes by its main name, as the artist's folder does. An unknown slug
        with the same name is left alone: it can be another artist of that name.
        """
        resolved = self._config.resolve_artist(name) or name
        renamed = resolved != name
        alias = renamed or _plain_name(billed) != _plain_name(resolved)
        found = slug
        if not slug or renamed or (alias and slug not in self._dj.slugs()):
            found = self._dj.slug_for_name(resolved) or slugify(resolved)
            if not found:
                # A name without Latin letters.
                digest = hashlib.sha256(resolved.encode("utf-8")).hexdigest()
                found = f"artist-{digest[:12]}"
        main = self.main(found, resolved)
        if slug and slug != main[0]:
            # Tracks credit the artist by the same slug.
            self._main[slug] = main[0]
        return main


class _Images:
    """Image entries, with a hash of the content that is only read when needed."""

    def __init__(self, root: Path):
        self._root = root
        self._file = root / _IMAGES_FILE
        self._known: dict[str, list] = {}
        self._used: dict[str, list] = {}
        self._known_accents: dict[str, str | None] = {}
        self._accents: dict[str, str | None] = {}
        with contextlib.suppress(OSError, ValueError, RecursionError):
            state = json.loads(self._file.read_text(encoding="utf-8"))
            if isinstance(state, dict):
                if isinstance(state.get("files"), dict):
                    self._known = state["files"]
                accents = state.get("accents")
                if isinstance(accents, dict) and state.get("version") == ACCENT_VERSION:
                    self._known_accents = accents

    def entry(self, path: Path) -> dict[str, str] | None:
        """The entry of a picture whose name stays the same when it changes."""
        rel = path.relative_to(self._root).as_posix()
        known = self._known.get(rel)
        if not (
            isinstance(known, list)
            and len(known) == 3
            and re.fullmatch("[0-9a-f]{12}", str(known[2]))
        ):
            known = None
        try:
            stat = path.stat()
            state = [stat.st_size, stat.st_mtime_ns]
            if known is None or known[:2] != state:
                digest = hashlib.sha256(path.read_bytes()).hexdigest()[:12]
                known = [*state, digest]
        except FileNotFoundError:
            return None
        except OSError as e:
            logger.debug('kodi_index.image: status=failed path=%s error="%s"', rel, e)
            if known is None:
                return None
        self._used[rel] = known
        return {"path": rel, "hash": known[2]}

    def look(self, source: dict[str, str]) -> tuple[str | None, Path]:
        """The accent colour and the blurred background made from a picture.

        Raises OSError when the picture cannot be read or the background not written.
        """
        digest = source["hash"]
        target = background_path(self._root, digest)
        accents = self._accents if digest in self._accents else self._known_accents
        if digest not in accents or not target.exists():
            image = open_image((self._root / source["path"]).read_bytes())
            if not target.exists():
                write_background(image, target)
            accents = {digest: accent_color(image)}
        self._accents[digest] = accents[digest]
        return accents[digest], target

    def save(self) -> None:
        state = {
            "version": ACCENT_VERSION,
            "files": self._used,
            "accents": self._accents,
        }
        # Losing this file only costs reading the pictures once more.
        with contextlib.suppress(OSError):
            _replace(self._file, json.dumps(state))


def _replace(target: Path, text: str) -> None:
    """Write a file in one step, so a reader never sees half of it."""
    target.parent.mkdir(parents=True, exist_ok=True)
    partial = target.with_name(f"{uuid.uuid4().hex}.tmp")
    try:
        # A damaged character must not cost the whole file.
        partial.write_bytes(text.encode("utf-8", "replace"))
        for attempts_left in (3, 2, 1, 0):
            try:
                os.replace(partial, target)
                return
            except PermissionError:
                # Windows refuses while a Kodi box is reading the old file.
                if not attempts_left:
                    raise
                time.sleep(1)
    finally:
        with contextlib.suppress(OSError):
            partial.unlink(missing_ok=True)


def _made(picture: Path, root: Path) -> dict[str, str]:
    """The entry of a picture whose name ends in a hash of what it was made from."""
    return {"path": picture.relative_to(root).as_posix(), "hash": picture.stem[-12:]}


def _utc(moment: datetime) -> str:
    return moment.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def _added(video: Path) -> str:
    """When the set was added: the NFO's date, else the modified time of the video.

    Raises OSError when the NFO is there but cannot be read: another date would move
    the set to the top of the recently added ones.
    """
    with contextlib.suppress(FileNotFoundError, ET.ParseError, ValueError, LookupError):
        text = ET.parse(video.with_suffix(".nfo")).findtext("dateadded") or ""
        # The NFO has the local time of the computer that wrote it.
        return _utc(datetime.strptime(text.strip(), "%Y-%m-%d %H:%M:%S"))
    return _utc(datetime.fromtimestamp(video.stat().st_mtime))


def _date(text: str) -> str | None:
    with contextlib.suppress(ValueError):
        if re.fullmatch(r"\d{4}-\d\d-\d\d", text):
            return date.fromisoformat(text).isoformat()
    return None


def _media(mf: MediaFile) -> dict[str, int | str | None]:
    """Picture and sound as ffprobe names them; None for what the file does not say."""
    return {
        "width": mf.width or None,
        "height": mf.height or None,
        "video_codec": mf.video_format or None,
        "audio_codec": mf.audio_format or None,
        "audio_channels": mf.audio_channels or None,
        "color_transfer": mf.color_transfer or None,
    }


def _artist_folder(video: Path, root: Path, name: str, template: str) -> Path | None:
    """The folder that holds all of this artist's videos, None without one.

    Only the folder style can tell: in "{place}/{year}/{artist}" the artist's folder is
    about one festival, and its picture too.
    """
    folder = root
    parts = video.relative_to(root).parts[:-1]
    for segment, part in zip(template.split("/"), parts, strict=False):
        folder /= part
        if segment.strip() == "{artist}":
            return folder if _plain_name(part) == _plain_name(name) else None
        if "{" in segment:
            return None
    return None


def _is_text(value: object) -> bool:
    return isinstance(value, str) and bool(value)


def _is_moment(value: object) -> bool:
    try:
        datetime.strptime(str(value), "%Y-%m-%dT%H:%M:%SZ")
    except ValueError:
        return False
    # strptime also takes "2026-1-2".
    return len(str(value)) == 20


def _is_image(value: object) -> bool:
    return value is None or (
        isinstance(value, dict)
        and _is_text(value.get("path"))
        and _is_text(value.get("hash"))
    )


def _is_list(value: object, valid: Callable[[Any], bool]) -> bool:
    return isinstance(value, list) and all(valid(item) for item in value)


def _is_set(entry: dict[str, Any]) -> bool:
    return (
        entry.keys() >= _SET_KEYS
        and all(_is_text(entry[k]) for k in ("id", "title", "artist", "video"))
        and _is_moment(entry["added"])
        and bool(entry["artists"])
        and _is_list(entry["artists"], _is_text)
        and _is_list(entry["groups"], _is_text)
        and (entry["edition"] is None or _is_text(entry["edition"]))
        and _is_list(entry["tracks"], lambda t: isinstance(t, dict))
        and all(
            _is_image(entry[k]) for k in ("poster", "thumb", "fanart", "background")
        )
    )


def _is_person(value: object) -> bool:
    return (
        isinstance(value, dict)
        and _is_text(value.get("name"))
        and (value.get("slug") is None or _is_text(value["slug"]))
    )


# Part of the index, the key of its entries, and what makes an entry fit to be kept.
_PARTS: tuple[tuple[str, str, Callable[[dict[str, Any]], bool]], ...] = (
    ("sets", "video", _is_set),
    (
        "editions",
        "key",
        lambda e: _is_text(e.get("name")) and _is_image(e.get("poster")),
    ),
    (
        "festivals",
        "name",
        lambda e: _is_image(e.get("poster")),
    ),
    (
        "artists",
        "slug",
        lambda e: _is_text(e.get("name")) and _is_image(e.get("poster")),
    ),
    ("groups", "slug", lambda e: _is_list(e.get("members"), _is_person)),
)


def _load_previous(file: Path) -> dict[str, dict[str, Any]]:
    """The entries of the previous index by their key, damaged ones left out.

    Raises OSError when the file is there but cannot be read: it may hold the only
    entry of a video that cannot be read now.
    """
    usable: dict[str, dict[str, Any]] = {part: {} for part, _key, _valid in _PARTS}
    damaged = 0
    try:
        index = json.loads(file.read_text(encoding="utf-8"))
        if not isinstance(index, dict) or index.get("schema") != SCHEMA:
            raise ValueError("no index with this schema")
    except FileNotFoundError:
        return usable
    except (ValueError, RecursionError) as e:
        logger.warning('kodi_index.previous: status=unusable error="%s"', e)
        return usable
    for part, key, valid in _PARTS:
        if part == "festivals" and part not in index:
            continue  # An index from before this list existed.
        entries = index.get(part)
        for entry in entries if isinstance(entries, list) else [None]:
            if isinstance(entry, dict) and _is_text(entry.get(key)) and valid(entry):
                if part in ("editions", "festivals", "artists"):
                    entry.setdefault("poster", None)
                if part == "sets":
                    # An older index has no picture and sound, or fewer keys of it.
                    media = entry.get("media")
                    entry["media"] = _media(MediaFile(source_path=Path())) | (
                        media if isinstance(media, dict) else {}
                    )
                for member in entry["members"] if part == "groups" else ():
                    member.setdefault("slug", None)
                usable[part][entry[key]] = entry
            else:
                damaged += 1
    if damaged:
        logger.warning("kodi_index.previous: status=damaged entries=%d", damaged)
    return usable


def _read_all(
    files: list[tuple[Path, MediaFile]],
) -> list[tuple[list[dict[str, Any]], str] | None]:
    """Tracks and date added of every video; None for one that cannot be read."""

    def read(item: tuple[Path, MediaFile]) -> tuple[list[dict[str, Any]], str] | None:
        video, mf = item
        try:
            if mf.metadata_read:
                return read_tracks(video), _added(video)
        except (OSError, subprocess.SubprocessError, ET.ParseError) as e:
            logger.debug('kodi_index.read: file=%s error="%s"', video.name, e)
        return None

    with ThreadPoolExecutor(4) as pool:
        return list(pool.map(read, files))


def build_index(
    media_files: Iterable[tuple[Path, MediaFile]],
    config: Config,
    root: Path,
    edition_posters: dict[str, Path],
    festival_posters: dict[str, Path],
    version: str,
) -> tuple[dict[str, Any], IndexResult]:
    """The index for the whole library, and what could not be read for it."""
    result = IndexResult()
    files = sorted(media_files, key=lambda item: item[0].as_posix())
    previous = _load_previous(root / INDEX_FILE)
    dj_cache = config.dj_cache or DjCache()
    all_facts = _read_all(files)
    fixed: dict[str, str] = {}
    for (video, _mf), facts in zip(files, all_facts, strict=True):
        entry = previous["sets"].get(video.relative_to(root).as_posix())
        if facts is None and entry:
            kept_groups = [previous["groups"].get(slug) for slug in entry["groups"]]
            people = [p for g in kept_groups if g for p in g["members"]]
            for track in entry["tracks"]:
                credited = track.get("artists")
                if isinstance(credited, list):
                    people += [p for p in credited if _is_person(p)]
            fixed.update({p["slug"]: p["name"] for p in people if p.get("slug")})
            for slug in entry["artists"]:
                if slug in previous["artists"]:
                    fixed[slug] = previous["artists"][slug]["name"]
    slugs = _Slugs(config, dj_cache, fixed)
    images = _Images(root)
    # The cache may still know a group by an old spelling of its slug.
    group_members = {
        slugs.main(slug, slug)[0]: members
        for slug, members in dj_cache.group_members().items()
    }

    sets: list[dict[str, Any]] = []
    editions: dict[str, dict[str, Any]] = {}
    artists: dict[str, dict[str, Any]] = {}
    groups: dict[str, dict[str, Any]] = {}
    # A picture of a set for every credited artist and group member, for the poster of
    # one without a photo. A set of their own goes before one of their group.
    thumbs: dict[str, Path] = {}

    def add_artist(slug: str, name: str) -> None:
        artists.setdefault(slug, {"slug": slug, "name": name, "poster": None})

    def poster_of(part: str, key: str, now: dict[str, Path]) -> dict[str, str] | None:
        """The poster of this run, else the previous one when it is still there."""
        if key in now:
            return _made(now[key], root)
        old = previous[part].get(key, {}).get("poster")
        return old if old and (root / old["path"]).exists() else None

    # All sets before any track, so tracks get the slugs that the sets settle on.
    credits_of: dict[Path, dict[str, str]] = {}
    for video, mf in files:
        names = mf.artists or [mf.artist or "Unknown Artist"]
        own = mf.artist_slugs if len(mf.artist_slugs) == len(names) else []
        billed = mf.artists_1001tl if len(mf.artists_1001tl) == len(names) else names
        credits_of[video] = dict(
            slugs.credited(own[i] if own else "", name, billed[i])
            for i, name in enumerate(names)
        )

    songs = SongNumbers(_tracklist_id(mf) for _video, mf in files)
    for (video, mf), facts in zip(files, all_facts, strict=True):
        rel = video.relative_to(root).as_posix()
        if facts is None:
            if rel in previous["sets"]:
                sets.append(previous["sets"][rel])
                for track in previous["sets"][rel]["tracks"]:
                    songs.refresh(track)
                result.kept.append(rel)
            else:
                result.left_out.append(rel)
            logger.warning(
                "kodi_index.set: status=unreadable action=%s file=%s",
                "kept_previous" if rel in previous["sets"] else "left_out",
                rel,
            )
            continue
        tracks, added = facts
        for track in tracks:
            songs.apply(_tracklist_id(mf), track)
            parts = track.get("components", [])
            for person in chain(track["artists"], *(p["artists"] for p in parts)):
                if person["slug"]:
                    person["slug"] = slugs.main(person["slug"], person["name"])[0]

        credits = credits_of[video]
        template = config.get_layout_template(mf.content_type)
        for slug, name in credits.items():
            add_artist(slug, name)
            folder = _artist_folder(video, root, name, template)
            if folder and not artists[slug]["poster"]:
                artists[slug]["poster"] = images.entry(folder / "folder.jpg")

        credited_groups = []
        for slug in credits:
            members = group_members.get(slug)
            if not members:
                continue
            credited_groups.append(slug)
            entry = groups.setdefault(slug, {"slug": slug, "members": []})
            if entry["members"]:
                continue
            for member in members:
                member_slug, member_name = None, member["name"]
                if member["slug"]:
                    member_slug, member_name = slugs.main(member["slug"], member_name)
                    add_artist(member_slug, member_name)
                entry["members"].append({"name": member_name, "slug": member_slug})

        edition = edition_key(mf, config)
        if edition and edition not in editions:
            editions[edition] = {
                "key": edition,
                "name": edition_name(mf, edition),
                "year": int(mf.year) if mf.year.isdecimal() else None,
                "poster": poster_of("editions", edition, edition_posters),
            }

        pictures = {
            kind: images.entry(video.with_name(f"{video.stem}-{kind}.jpg"))
            for kind in ("poster", "thumb", "fanart")
        }
        accent, background = None, None
        if landscape := pictures["fanart"] or pictures["thumb"]:
            picture = root / landscape["path"]
            thumbs.update(dict.fromkeys(credits, picture))
            for slug in credited_groups:
                for member in groups[slug]["members"]:
                    if member["slug"]:
                        thumbs.setdefault(member["slug"], picture)
            try:
                accent, blurred = images.look(landscape)
                background = _made(blurred, root)
            except (OSError, ValueError, Image.DecompressionBombError) as e:
                logger.warning(
                    'kodi_index.picture: status=failed file=%s error="%s"', rel, e
                )
                result.pictures_failed += 1

        sets.append(
            {
                "id": _tracklist_id(mf),
                "title": build_display_title(mf, config),
                "artist": mf.display_artist or mf.artist or "Unknown Artist",
                "artists": list(credits),
                "groups": credited_groups,
                "edition": edition or None,
                "stage": mf.stage or None,
                "weekend": mf.set_title if _WEEKEND.fullmatch(mf.set_title) else None,
                "venue": mf.venue or None,
                "country": mf.country or None,
                "date": _date(mf.date),
                "added": added,
                "duration": round(mf.duration_seconds * 1000)
                if mf.duration_seconds
                else None,
                "media": _media(mf),
                "genres": [g for g in mf.genres if g],
                "accent": accent,
                "video": rel,
                **pictures,
                "background": background,
                "tracks": tracks,
            }
        )

    used = Counter(s["id"] for s in sets)
    for entry in sets:
        if not entry["id"] or used[entry["id"]] > 1:
            digest = hashlib.sha256(entry["video"].encode("utf-8")).hexdigest()
            entry["id"] = f"p-{digest[:12]}"

    # What a kept set refers to must be there too.
    kept = [previous["sets"][rel] for rel in result.kept]
    for entry in kept:
        for slug in entry["groups"]:
            if slug not in groups and slug in previous["groups"]:
                groups[slug] = previous["groups"][slug]
        members = [
            member["slug"]
            for slug in entry["groups"]
            for member in groups.get(slug, {"members": []})["members"]
            if member["slug"]
        ]
        for slug in [*entry["artists"], *members]:
            if slug not in artists and slug in previous["artists"]:
                artists[slug] = previous["artists"][slug]
        key = entry["edition"]
        if key and key not in editions and key in previous["editions"]:
            editions[key] = previous["editions"][key]

    # After the kept sets, whose editions need their festival too.
    festivals = [
        {"name": name, "poster": poster_of("festivals", name, festival_posters)}
        for name in dict.fromkeys(e["name"] for e in editions.values())
    ]

    for slug, artist in artists.items():
        if artist["poster"]:
            continue
        folder = artist_cache_dir(artist_cache_folder_key(artist["name"], slug))
        try:
            poster = artist_poster(
                root, slug, artist["name"], folder / PORTRAIT_FILE, thumbs.get(slug)
            )
            artist["poster"] = _made(poster, root)
        except (OSError, ValueError, Image.DecompressionBombError) as e:
            logger.warning(
                'kodi_index.picture: status=failed artist="%s" error="%s"',
                artist["name"],
                e,
            )
            result.pictures_failed += 1

    images.save()
    result.sets = len(sets)
    result.pictures = {
        entry[kind]["path"].rsplit("/", 1)[-1]
        for entries, kind in ((sets, "background"), (artists.values(), "poster"))
        for entry in entries
        if entry[kind]
    }
    index = {
        "schema": SCHEMA,
        "generated": _utc(datetime.now()),
        "cratedigger": version,
        "sets": sets,
        "editions": list(editions.values()),
        "festivals": festivals,
        "artists": list(artists.values()),
        "groups": list(groups.values()),
    }
    return index, result


def write_index(
    media_files: Iterable[tuple[Path, MediaFile]],
    config: Config,
    root: Path,
    edition_posters: dict[str, Path],
    festival_posters: dict[str, Path],
    version: str,
) -> IndexResult:
    """Replace the index; ``written`` is False when the old one is still there.

    ``media_files`` must cover the whole library. An empty library is taken for an
    unreachable one, and so is one of which no video can be read.
    """
    result = IndexResult()
    try:
        index, result = build_index(
            media_files, config, root, edition_posters, festival_posters, version
        )
        if result.sets > len(result.kept):
            text = json.dumps(index, ensure_ascii=False, separators=(",", ":"))
            _replace(root / INDEX_FILE, text)
            result.written = True
            # After a failure an older picture may be the only one there is.
            if not (result.kept or result.left_out or result.pictures_failed):
                for folder in (BACKGROUNDS, ARTISTS):
                    remove_unused(root / folder, result.pictures)
            logger.info(
                "kodi_index.write: status=ok sets=%d kept=%d left_out=%d",
                result.sets,
                len(result.kept),
                len(result.left_out),
            )
    except Exception as e:
        # The library itself is done by now, so nothing here may fail the whole run.
        logger.warning(
            'kodi_index.write: status=failed error="%s: %s"', type(e).__name__, e
        )
        logger.debug("kodi_index.write: status=failed", exc_info=True)
    return result
