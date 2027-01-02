"""Logos and colors from the public CrateDigger-logos collection.

Asked only for places the user has no logo or color for. What was downloaded is
kept, so posters do not lose their logo while GitHub cannot be reached.

Logging:
    Logger: 'festival_organizer.logo_pack'
    Key events:
        - logo_pack.index (DEBUG): the list of logos was refreshed
        - logo_pack.download (INFO): a logo was stored
        - logo_pack.unavailable (WARNING): GitHub did not answer properly; nothing
          more is requested in this run
    See docs/logging.md for full guidelines.
"""

import hashlib
import io
import json
import logging
import os
import re
import threading
import time
import uuid
from pathlib import Path
from typing import Any

import requests
from PIL import Image

from festival_organizer import paths
from festival_organizer.fanart import USER_AGENT
from festival_organizer.normalization import strip_diacritics

logger = logging.getLogger(__name__)

BASE_URL = "https://raw.githubusercontent.com/Rouzax/CrateDigger-logos/main/"
SCHEMA = 1
MAX_AGE_SECONDS = 7 * 86400
_MAX_INDEX_BYTES = 5_000_000
_MAX_LOGO_BYTES = 1_000_000
_MAX_SIDE = 2000
# Names multiply with editions, so a small file could otherwise fill the memory.
_MAX_NAMES = 50_000
_LOGO_PATH = re.compile(r"places/([a-z0-9-]+(?:/[a-z0-9-]+)?)/logo\.(png|jpg|webp)")
_SHA256 = re.compile(r"[0-9a-f]{64}")
_COLOR = re.compile(r"#[0-9a-fA-F]{6}")


def _fold(name: str) -> str:
    return strip_diacritics(name).casefold().strip()


def download(url: str, limit: int) -> bytes:
    """Download one file, or raise RequestException/ValueError."""
    with requests.get(
        url,
        headers={"User-Agent": USER_AGENT},
        timeout=10,
        stream=True,
        allow_redirects=False,
    ) as response:
        if response.status_code != 200:
            raise ValueError(f"status {response.status_code} for {url}")
        data = b""
        for chunk in response.iter_content(65536):
            data += chunk
            if len(data) > limit:
                raise ValueError(f"{url} is too large")
        return data


def _fetch(path: str, limit: int) -> bytes:
    """Download one file of the collection, or raise like :func:`download`."""
    return download(BASE_URL + path, limit)


def write_file(target: Path, data: bytes, *, fixed_time: bool = False) -> None:
    """Store a file completely or not at all.

    Posters compare the time of their logo. With *fixed_time*, downloading the same
    logo again is no change.
    """
    target.parent.mkdir(parents=True, exist_ok=True)
    partial = target.with_name(f"{uuid.uuid4().hex}.tmp")
    try:
        partial.write_bytes(data)
        if fixed_time:
            os.utime(partial, (86400, 86400))
        os.replace(partial, target)
    finally:
        partial.unlink(missing_ok=True)


def _read_index(data: bytes) -> dict[str, dict[str, Any]]:
    """Map every folded name to its logo and color; ValueError when unusable.

    Single entries that make no sense are left out, so one mistake in the
    collection does not take away all logos.
    """
    try:
        index = json.loads(data)
    except RecursionError as error:
        raise ValueError("index is nested too deeply") from error
    if not isinstance(index, dict) or index.get("schema") != SCHEMA:
        raise ValueError("unknown index format")
    if not isinstance(index.get("places"), list):
        raise ValueError("index without places")

    def logo_of(item: dict[str, Any]) -> dict[str, str] | None:
        logo = item.get("logo")
        if not isinstance(logo, dict):
            return None
        path, sha256 = str(logo.get("path")), str(logo.get("sha256"))
        match = _LOGO_PATH.fullmatch(path)
        if not match or not _SHA256.fullmatch(sha256):
            return None
        # An underscore cannot be part of a folder name, so no two paths share a file.
        file = f"{match[1].replace('/', '_')}-{sha256[:12]}.{match[2]}"
        return {"path": path, "sha256": sha256, "file": file}

    def color_of(item: dict[str, Any]) -> str | None:
        color = item.get("color")
        return color if isinstance(color, str) and _COLOR.fullmatch(color) else None

    def names_of(item: dict[str, Any]) -> list[str]:
        aliases = item.get("aliases")
        listed = aliases if isinstance(aliases, list) else []
        return [name for name in listed if isinstance(name, str) and name.strip()]

    exact: dict[str, dict[str, Any]] = {}
    derived: dict[str, dict[str, Any]] = {}
    for place in index["places"]:
        if not isinstance(place, dict) or not isinstance(place.get("name"), str):
            continue
        logo = logo_of(place)
        entry = {"logos": [logo] if logo else [], "color": color_of(place)}
        place_names = [place["name"], *names_of(place)]
        for name in place_names:
            exact.setdefault(_fold(name), entry)
        editions = place.get("editions")
        for edition in editions if isinstance(editions, list) else []:
            if not isinstance(edition, dict) or not isinstance(
                edition.get("name"), str
            ):
                continue
            logo = logo_of(edition)
            own = {
                "logos": [*([logo] if logo else []), *entry["logos"]],
                "color": color_of(edition) or entry["color"],
            }
            exact.setdefault(_fold(f"{place['name']} {edition['name']}"), own)
            for name in names_of(edition):
                exact.setdefault(_fold(name), own)
            for name in place_names[1:]:
                derived.setdefault(_fold(f"{name} {edition['name']}"), own)
            if len(exact) + len(derived) > _MAX_NAMES:
                raise ValueError("index has too many names")
    if not exact:
        raise ValueError("index without usable places")
    return {**derived, **exact}


class LogoPack:
    """The collection as far as this machine needs it."""

    def __init__(self, folder: Path | None = None) -> None:
        # Not in the cache folder: posters are redrawn when their logo disappears.
        self.folder = folder or paths.state_dir() / "logo-pack"
        self._names: dict[str, dict[str, Any]] | None = None
        self._down = False
        self._lock = threading.Lock()

    def logo(self, place: str, edition: str = "") -> Path | None:
        """Return the logo of the edition or else of the place, downloaded if needed."""
        with self._lock:
            logos = self._entry(place, edition).get("logos", [])
            if not logos:
                return None
            # The place's own logo stands in when the edition's cannot be downloaded.
            return self._logo_file(logos[0]) or next(
                (file for logo in logos[1:] if (file := self._stored(logo))), None
            )

    def color(self, place: str, edition: str = "") -> str | None:
        """Return the color as #RRGGBB."""
        with self._lock:
            return self._entry(place, edition).get("color")

    def _entry(self, place: str, edition: str) -> dict[str, Any]:
        if self._names is None:
            self._names = self._load()
        for name in (f"{place} {edition}" if edition else "", place):
            if name and (entry := self._names.get(_fold(name))):
                return entry
        return {}

    def _unavailable(self, error: Exception) -> None:
        self._down = True
        logger.warning('logo_pack.unavailable: error="%s"', error)

    def _load(self) -> dict[str, dict[str, Any]]:
        """Read the index, refreshed when it is older than a week."""
        file = self.folder / "index.json"
        stored: dict[str, dict[str, Any]] | None = None
        age = MAX_AGE_SECONDS + 1.0
        try:
            stored = _read_index(file.read_bytes())
            age = time.time() - file.stat().st_mtime
        except (OSError, ValueError) as error:
            logger.debug('logo_pack.index: status=not_stored error="%s"', error)
        if stored is not None and 0 <= age < MAX_AGE_SECONDS:
            return stored
        try:
            data = _fetch("index.json", _MAX_INDEX_BYTES)
            fresh = _read_index(data)
            write_file(file, data)
        except (requests.RequestException, OSError, ValueError) as error:
            self._unavailable(error)
            return stored or {}
        self._remove_unlisted(fresh)
        logger.debug("logo_pack.index: status=refreshed names=%d", len(fresh))
        return fresh

    def _remove_unlisted(self, names: dict[str, dict[str, Any]]) -> None:
        """Delete logos the collection withdrew, for instance at an owner's request.

        A replaced logo stays until its successor is here. It is deleted at a later
        refresh and not right away, because another run may be drawing with it.
        """
        listed = {
            logo["file"].rpartition("-")[0]: logo["file"]
            for entry in names.values()
            for logo in entry["logos"]
        }
        for file in self.folder.glob("*-*.*"):
            successor = listed.get(file.stem.rpartition("-")[0])
            if file.name == successor or (
                successor and not (self.folder / successor).exists()
            ):
                continue
            try:
                file.unlink()
            except OSError as error:
                # Windows does not delete a file that is in use; next time then.
                logger.debug('logo_pack.remove: error="%s"', error)

    def _stored(self, logo: dict[str, str]) -> Path | None:
        """The logo as it is here, in an older version if need be."""
        target = self.folder / logo["file"]
        if target.exists():
            return target
        name = target.stem.rpartition("-")[0]
        older = self.folder.glob(f"{name}-*.*")
        return next(
            (file for file in older if file.stem.rpartition("-")[0] == name), None
        )

    def _logo_file(self, logo: dict[str, str]) -> Path | None:
        target = self.folder / logo["file"]
        if target.exists():
            return target
        if self._down:
            return self._stored(logo)
        try:
            data = _fetch(logo["path"], _MAX_LOGO_BYTES)
            if hashlib.sha256(data).hexdigest() != logo["sha256"]:
                raise ValueError(f"{logo['path']} is not the listed file")
            with Image.open(io.BytesIO(data)) as image:
                if max(image.size) > _MAX_SIDE:
                    raise ValueError(f"{logo['path']} is too large")
                image.load()
            write_file(target, data, fixed_time=True)
        except (
            requests.RequestException,
            OSError,
            ValueError,
            Image.DecompressionBombError,
        ) as error:
            self._unavailable(error)
            return self._stored(logo)
        logger.info("logo_pack.download: path=%s", target)
        return target
