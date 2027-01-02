"""Pictures and colours that CrateDigger makes for its Kodi add-on, next to the posters.

Every file name ends in a hash of what the picture was made from: Kodi caches images by
path and would keep showing the old one.

Logging:
    Logger: 'festival_organizer.kodi_art'
    Key events:
        - kodi_art.write (DEBUG): A picture was made
"""

import contextlib
import hashlib
import io
import logging
import re
import uuid
from collections.abc import Callable
from colorsys import hsv_to_rgb
from pathlib import Path

import numpy as np
from PIL import Image, ImageFilter

from festival_organizer.library import MARKER_DIR
from festival_organizer.normalization import slugify
from festival_organizer.poster import (
    FOLDER_POSTER_VERSION,
    generate_album_poster,
    wcag_contrast,
)

logger = logging.getLogger(__name__)

BACKGROUNDS = Path(MARKER_DIR) / "kodi" / "backgrounds"
ARTISTS = Path(MARKER_DIR) / "kodi" / "artists"

# Raise when backgrounds or accents would come out different from the same picture.
BACKGROUND_VERSION = 1
ACCENT_VERSION = 1

# Text on a near-black screen, seen from the couch: above the 4.5 that WCAG asks.
_ACCENT_CONTRAST = 5.5


def _write(target: Path, make: Callable[[Path], object]) -> None:
    """Let ``make`` write a picture aside, then put it in place at once."""
    target.parent.mkdir(parents=True, exist_ok=True)
    partial = target.with_name(f"{uuid.uuid4().hex}.tmp.jpg")
    try:
        make(partial)
        partial.replace(target)
    finally:
        with contextlib.suppress(OSError):
            partial.unlink(missing_ok=True)
    logger.debug("kodi_art.write: file=%s", target.name)


def _digest(*parts: object) -> str:
    return hashlib.sha256("\x1f".join(map(str, parts)).encode()).hexdigest()[:12]


def background_path(root: Path, source_hash: str) -> Path:
    """Where the blurred version of the picture with this hash belongs."""
    name = f"set-{_digest(BACKGROUND_VERSION, source_hash)}.jpg"
    return root / BACKGROUNDS / name


def write_background(image: Image.Image, target: Path) -> None:
    """Blur a picture until text in it cannot be read."""
    blurred = (
        image.convert("RGB")
        .resize((640, 360), Image.Resampling.LANCZOS)
        .filter(ImageFilter.GaussianBlur(28))
        .resize((1280, 720), Image.Resampling.BICUBIC)
    )
    _write(target, lambda partial: blurred.save(partial, "JPEG", quality=85))


def accent_color(image: Image.Image) -> str | None:
    """The main colour of a picture as RRGGBB, readable on near-black; None if grey.

    Takes the strongest group of hues. An average over all of them can give a colour
    that is not in the picture at all.
    """
    small = image.convert("RGB").resize((160, 90), Image.Resampling.BOX)
    hsv = np.asarray(small.convert("HSV"), dtype=float).reshape(-1, 3)
    hue = hsv[:, 0] * 360 / 256
    saturation, value = hsv[:, 1] / 255, hsv[:, 2] / 255
    # Dark and grey pixels have a hue too, but nobody sees it.
    weight = np.where((saturation > 0.23) & (value > 0.19), saturation * value, 0)
    if weight.sum() < 0.01 * len(weight):
        return None
    groups = np.bincount((hue // 10).astype(int), weights=weight, minlength=36)
    groups = groups + 0.6 * (np.roll(groups, 1) + np.roll(groups, -1))
    middle = groups.argmax() * 10 + 5
    distance = (hue - middle + 180) % 360 - 180
    near = (np.abs(distance) <= 20) & (weight > 0)
    main_hue = (middle + np.average(distance[near], weights=weight[near])) % 360
    main_saturation = float(np.average(saturation[near], weights=weight[near]))
    main_saturation = min(0.85, max(0.45, main_saturation))
    while True:
        rgb = hsv_to_rgb(main_hue / 360, main_saturation, 1.0)
        red, green, blue = (round(part * 255) for part in rgb)
        if wcag_contrast(red, green, blue) >= _ACCENT_CONTRAST:
            return f"{red:02X}{green:02X}{blue:02X}"
        main_saturation *= 0.95


def _readable(path: Path) -> bytes:
    """The content of a picture file; empty when it is damaged."""
    data = path.read_bytes()
    try:
        open_image(data)
    except (OSError, ValueError, Image.DecompressionBombError):
        return b""
    return data


def artist_poster(
    root: Path, slug: str, name: str, portrait: Path, thumb: Path | None
) -> Path:
    """The poster of an artist who has no folder; drawn when it is not there yet.

    Shows the artist's stored photo, else ``thumb`` (a picture of a set) blurred.
    Raises OSError when a picture cannot be read or written.
    """
    photo = _readable(portrait) if portrait.exists() else b""
    set_photo = _readable(thumb) if thumb and not photo else b""
    digest = _digest(
        FOLDER_POSTER_VERSION,
        name,
        hashlib.sha256(photo or set_photo).hexdigest(),
        *(["blurred"] if set_photo else []),
    )
    safe = re.sub(r"[^a-z0-9]+", "-", slugify(slug)).strip("-")[:80]
    target = root / ARTISTS / f"{safe.strip('-') or 'artist'}-{digest}.jpg"
    if not target.exists():
        _write(
            target,
            lambda partial: generate_album_poster(
                output_path=partial,
                festival=name,
                date_or_year="",
                set_photo=thumb if set_photo else None,
                background_image_path=portrait if photo else None,
                background_source="portrait",
                hero_text=name,
            ),
        )
    return target


def open_image(data: bytes) -> Image.Image:
    """Decode a picture completely, so a damaged one fails here."""
    image = Image.open(io.BytesIO(data))
    image.load()
    return image
