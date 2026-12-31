"""Portrait posters per festival and per edition, for the CrateDigger add-on for Kodi.

An edition ("EDC Las Vegas 2026") usually spans many artist folders, so its poster has
no folder to live in and is not a folder.jpg. It goes to the library's marker folder.
The festival itself ("EDC Las Vegas") gets the same poster without a year.

Logging:
    Logger: 'festival_organizer.edition_posters'
    Key events:
        - edition_poster.write (INFO): Poster drawn
        - edition_poster.remove (INFO): Poster no longer in use deleted
        - edition_poster.write (WARNING): Poster could not be drawn or saved
        - edition_poster.cleanup (WARNING): Unused posters could not be handled
    See docs/logging.md for full guidelines.
"""

import contextlib
import hashlib
import logging
import re
import uuid
from collections import defaultdict
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field
from pathlib import Path

from festival_organizer.config import Config
from festival_organizer.library import MARKER_DIR
from festival_organizer.models import MediaFile, festival_album
from festival_organizer.normalization import strip_diacritics
from festival_organizer.place_art import find_curated_logo, place_brand_color
from festival_organizer.poster import (
    EDITION_POSTER_VERSION,
    FESTIVAL_POSTER_VERSION,
    generate_edition_poster,
)

logger = logging.getLogger(__name__)

OUTPUT_SUBDIR = Path(MARKER_DIR) / "kodi" / "festivals"

# Names of posters that the previous run no longer needed.
_UNUSED_LIST = ".unused"
# Only files named the way this module names them are ever deleted.
_OWN_FILE = re.compile(r"[a-z0-9-]+-[0-9a-f]{12}\.jpg")


@dataclass
class EditionPosterResult:
    """Outcome of one run, counting both kinds of poster.

    ``posters`` maps an edition's album name to its file, ``festivals`` the name that
    all editions of a festival share.
    """

    drawn: int = 0
    current: int = 0
    failed: int = 0
    posters: dict[str, Path] = field(default_factory=dict)
    festivals: dict[str, Path] = field(default_factory=dict)


def edition_key(mf: MediaFile, config: Config) -> str:
    """The album name that identifies the set's festival edition, "" without one."""
    if mf.content_type != "festival_set":
        return ""
    album = festival_album(mf, config)[1]
    # A bare year names no event.
    return album if album != mf.year else ""


def edition_name(mf: MediaFile, album: str) -> str:
    """The edition's name as shown, without the year."""
    return album.removesuffix(f" {mf.year}") if mf.year else album


def _pick_photo(sets: list[tuple[Path, MediaFile]]) -> Path | None:
    """Thumb of a main stage set, else of the earliest; stable as sets are added."""

    def rank(item: tuple[Path, MediaFile]) -> tuple[bool, str, str]:
        path, mf = item
        main = "mainstage" in mf.stage.casefold().replace(" ", "")
        return (not main, mf.date or "9999", path.name)

    for path, _mf in sorted(sets, key=rank):
        thumb = path.with_name(f"{path.stem}-thumb.jpg")
        if thumb.exists():
            return thumb
    return None


def _file_name(album: str, inputs: list[str]) -> str:
    """Name carrying a hash of all inputs.

    The hash tells whether a poster is up to date, and gives a changed poster a new
    path: Kodi caches images by path and would keep showing the old one.
    """
    slug = re.sub(r"[^a-z0-9]+", "-", strip_diacritics(album).lower()).strip("-")
    digest = hashlib.sha256("\x1f".join(inputs).encode("utf-8")).hexdigest()[:12]
    return f"{slug[:80].strip('-') or 'edition'}-{digest}.jpg"


def remove_unused(folder: Path, wanted: set[str]) -> None:
    """Delete posters that were already unused in the previous run.

    Waiting one run keeps the images that a Kodi box still showing the previous list
    refers to.
    """
    unused_list = folder / _UNUSED_LIST
    try:
        before = (
            set(unused_list.read_text(encoding="utf-8").splitlines())
            if unused_list.exists()
            else set()
        )
        remaining = []
        for poster in sorted(folder.glob("*.jpg")):
            if poster.name in wanted or not _OWN_FILE.fullmatch(poster.name):
                continue
            if poster.name in before:
                try:
                    poster.unlink()
                    logger.info("edition_poster.remove: file=%s", poster.name)
                    continue
                except OSError as e:
                    # Windows refuses while a player has the file open; retry next run.
                    logger.warning(
                        'edition_poster.cleanup: status=failed file=%s error="%s"',
                        poster.name,
                        e,
                    )
            remaining.append(poster.name)
        if remaining:
            unused_list.write_text("\n".join(remaining) + "\n", encoding="utf-8")
        else:
            unused_list.unlink(missing_ok=True)
    except (OSError, UnicodeDecodeError) as e:
        logger.warning('edition_poster.cleanup: status=failed error="%s"', e)


def _write_poster(
    album: str,
    sets: list[tuple[Path, MediaFile]],
    config: Config,
    library_root: Path,
    force: bool,
    with_year: bool = True,
) -> tuple[Path, bool]:
    """Return the edition's poster and whether it was drawn now.

    Without its year it is the poster of the festival.

    Raises OSError when an image or the folder cannot be accessed, so a share that
    drops out never leaves a plain poster under the name of the proper one.
    """
    mf = sets[0][1]
    place_name = festival_album(mf, config)[0]
    name = edition_name(mf, album)
    year = mf.year if with_year else ""
    logo_path = None
    color = None
    # Without a place name, mf.place is the artist, whose art is not the event's.
    if place_name:
        logo_path = find_curated_logo(
            config, library_root, mf.place or mf.festival, mf.edition
        )
        color = place_brand_color(config, mf)
    photo_path = None if logo_path else _pick_photo(sets)
    # Read once: the hash must describe the very bytes that are drawn.
    logo = logo_path.read_bytes() if logo_path else None
    photo = photo_path.read_bytes() if photo_path else None

    folder = library_root / OUTPUT_SUBDIR
    target = folder / _file_name(
        album if with_year else name,
        [
            str(EDITION_POSTER_VERSION) if year else FESTIVAL_POSTER_VERSION,
            name,
            year,
            "logo" if logo else "photo",
            hashlib.sha256(logo or photo or b"").hexdigest(),
            repr(color),
        ],
    )
    if target.exists() and not force:
        return target, False
    folder.mkdir(parents=True, exist_ok=True)
    partial = folder / f"{uuid.uuid4().hex}.tmp"
    try:
        generate_edition_poster(
            output_path=partial,
            name=name,
            year=year,
            logo=logo,
            photo=photo,
            brand_color=color,
        )
        partial.replace(target)
    finally:
        with contextlib.suppress(OSError):
            partial.unlink(missing_ok=True)
    logger.info(
        'edition_poster.write: edition="%s" file=%s',
        album if with_year else name,
        target.name,
    )
    return target, True


def write_edition_posters(
    media_files: Iterable[tuple[Path, MediaFile]],
    config: Config,
    library_root: Path,
    force: bool = False,
    complete: bool = True,
    publish: Callable[[EditionPosterResult], bool] | None = None,
) -> EditionPosterResult:
    """Bring the posters of editions and festivals in line with the library.

    A festival's poster shows the logo or photo of its newest edition.

    ``media_files`` must cover the whole library: editions missing from it count as
    removed. An empty library is taken for an unreachable one and changes nothing. With
    ``complete`` False the scan missed files, so no poster is treated as unused.

    ``publish`` gets the posters before unused ones are removed. False means that what
    it wrote earlier still counts, posters included, so nothing is removed.
    """
    editions: dict[str, list[tuple[Path, MediaFile]]] = defaultdict(list)
    seen_any = False
    for path, mf in media_files:
        seen_any = True
        if not mf.metadata_read:
            # Its edition is a guess from the file name, or missing altogether.
            complete = False
            continue
        if album := edition_key(mf, config):
            editions[album].append((path, mf))

    newest: dict[str, str] = {}
    for album in sorted(
        editions, key=lambda album: (editions[album][0][1].year, album)
    ):
        newest[edition_name(editions[album][0][1], album)] = album

    result = EditionPosterResult()
    jobs = [(result.posters, album, album) for album in sorted(editions)]
    jobs += [(result.festivals, name, newest[name]) for name in sorted(newest)]
    for posters, key, album in jobs:
        try:
            poster, drawn = _write_poster(
                album,
                editions[album],
                config,
                library_root,
                force,
                with_year=posters is result.posters,
            )
        except (OSError, ValueError) as e:
            logger.warning(
                'edition_poster.write: status=failed edition="%s" error="%s"', key, e
            )
            result.failed += 1
            continue
        posters[key] = poster
        if drawn:
            result.drawn += 1
        else:
            result.current += 1

    if publish and not publish(result):
        complete = False
    # After a failure the old poster may be the only one there is.
    if complete and seen_any and not result.failed:
        remove_unused(
            library_root / OUTPUT_SUBDIR,
            {p.name for p in (*result.posters.values(), *result.festivals.values())},
        )
    return result
