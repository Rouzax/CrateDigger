"""Noto fonts for the characters that the poster font does not have.

Together they are far too large to ship, so a font is downloaded when a name on a
poster first needs it, at a pinned version, and kept.

Logging:
    Logger: 'festival_organizer.backup_fonts'
    Key events:
        - backup_font.download (INFO): a font was stored
        - backup_font.unavailable (WARNING): a font could not be downloaded; it is
          not requested again in this run
        - backup_font.missing (WARNING): no font has this character, so it is drawn
          as an empty box
    See docs/logging.md for full guidelines.
"""

import hashlib
import logging
import threading
import time
from functools import lru_cache
from pathlib import Path
from urllib.parse import quote

import requests
from PIL import Image, ImageDraw, ImageFont

from festival_organizer import logo_pack, paths

logger = logging.getLogger(__name__)

_BASE_URL = (
    "https://raw.githubusercontent.com/google/fonts/"
    "d50d12f162efc7bde4ce60f64b03949c56c9f317/ofl/"
)
_MAX_BYTES = 20_000_000
# Path below _BASE_URL and SHA-256 of each font.
_FONTS = {
    "arabic": (
        "notosansarabic/NotoSansArabic[wdth,wght].ttf",
        "63111b5b2e074dd48cc67692e0a2726d86ee94c1c37fe8598257b7b4e87e869e",
    ),
    "hebrew": (
        "notosanshebrew/NotoSansHebrew[wdth,wght].ttf",
        "7ef36a2c3593758cdb622e1bdef4f84523e92fbc3ccc667438dd80ff54c2de88",
    ),
    "thai": (
        "notosansthai/NotoSansThai[wdth,wght].ttf",
        "5a1c559bb539583c8a1fd99d1c5b9491e5e14478c9cd2bd0970d5c3096cc9ef8",
    ),
    "korean": (
        "notosanskr/NotoSansKR[wght].ttf",
        "194018e6b2b293a7964f037b25c0249ce1418bc9ab3c971060a03aa57861e252",
    ),
    "japanese": (
        "notosansjp/NotoSansJP[wght].ttf",
        "c2f3b4d463500a2ddcd3849cded1fceeb9fd6d1c32e6cbecd568453ba50fc68f",
    ),
    "chinese": (
        "notosanssc/NotoSansSC[wght].ttf",
        "a3041811a78c361b1de50f953c805e0244951c21c5bd412f7232ef0d899af0da",
    ),
    "symbols": (
        "notosanssymbols2/NotoSansSymbols2-Regular.ttf",
        "7d5fb73b7ca67a6798101741f5d280a3d016a56a197afcd4199dbb57b4b82a21",
    ),
    "math": (
        "notosansmath/NotoSansMath-Regular.ttf",
        "3f495fe933c06786e4d5f6d86b8ee70b6753a68ee3b9d87528726de0f6e2c47d",
    ),
}
# First and last character, and the fonts to try in order.
_SCRIPTS = (
    (0x0590, 0x05FF, ("hebrew",)),
    (0x0600, 0x08FF, ("arabic",)),
    (0x0E00, 0x0E7F, ("thai",)),
    (0x1100, 0x11FF, ("korean",)),
    (0x2000, 0x2BFF, ("symbols", "math")),
    (0x2E80, 0x312F, ("japanese", "chinese")),
    (0x3130, 0x318F, ("korean",)),
    (0x3190, 0x9FFF, ("japanese", "chinese")),
    (0xA960, 0xD7FF, ("korean",)),
    (0xF900, 0xFAFF, ("japanese", "chinese")),
    (0xFB1D, 0xFB4F, ("hebrew",)),
    (0xFB50, 0xFDFF, ("arabic",)),
    (0xFE70, 0xFEFF, ("arabic",)),
    (0xFF00, 0xFFEF, ("japanese", "korean")),
    (0x1D400, 0x1D7FF, ("math",)),
    (0x1F000, 0x1FBFF, ("symbols",)),
    (0x20000, 0x3FFFF, ("japanese", "chinese")),
)
_WEIGHTS = {"Light": 300, "SemiBold": 600, "Semi Bold": 600, "Bold": 700}

_lock = threading.Lock()
_unavailable: set[str] = set()
_reported: set[str] = set()


def _path(key: str) -> Path | None:
    """The stored font, downloaded when needed; None when that does not work now."""
    source, sha256 = _FONTS[key]
    target = paths.cache_dir() / "fonts" / f"{key}-{sha256[:12]}.ttf"
    with _lock:
        if target.is_file():
            return target
        if key in _unavailable:
            return None
        start = time.monotonic()
        try:
            data = logo_pack.download(_BASE_URL + quote(source), _MAX_BYTES)
            if hashlib.sha256(data).hexdigest() != sha256:
                raise ValueError("checksum does not match")
            logo_pack.write_file(target, data)
        except (OSError, ValueError, requests.RequestException) as error:
            _unavailable.add(key)
            logger.warning(
                'backup_font.unavailable: font=%s error="%s"; posters show an empty '
                "box for its characters",
                key,
                error,
            )
            return None
        logger.info(
            "backup_font.download: font=%s bytes=%d duration_ms=%d",
            key,
            len(data),
            (time.monotonic() - start) * 1000,
        )
        return target


@lru_cache(maxsize=64)
def _load(path: str, size: int, weight: int) -> ImageFont.FreeTypeFont:
    font = ImageFont.truetype(path, size)
    try:
        axes = font.get_variation_axes()
    except OSError:  # a font with one fixed weight
        return font
    values: list[float] = [
        # The other axis of these fonts is the width, which ends at 100.
        weight if (axis["maximum"] or 0) > 100 else axis["default"] or 0
        for axis in axes
    ]
    font.set_variation_by_axes(values)
    return font


@lru_cache(maxsize=4096)
def _has(path: str, char: str) -> bool:
    """Whether the font file can draw the character."""
    font = ImageFont.truetype(path, 40)

    def drawn(text: str) -> bytes:
        image = Image.new("L", (160, 120))
        ImageDraw.Draw(image).text((40, 20), text, font=font, fill=255)
        return image.tobytes()

    # A font draws one and the same sign for everything it does not have. U+FFFF is
    # never a character.
    return drawn(char) != drawn("\uffff")


def _backup(font: ImageFont.FreeTypeFont, char: str) -> ImageFont.FreeTypeFont | None:
    """The font to draw the character with; None for the poster font itself."""
    if char.isascii() or char.isspace() or _has(str(font.path), char):
        return None
    code = ord(char)
    keys = next((keys for lo, hi, keys in _SCRIPTS if lo <= code <= hi), ())
    for key in keys:
        path = _path(key)
        if path and _has(str(path), char):
            weight = _WEIGHTS.get(font.getname()[1] or "", 400)
            return _load(str(path), int(font.size), weight)
    if char not in _reported and not any(key in _unavailable for key in keys):
        _reported.add(char)
        logger.warning("backup_font.missing: character=U+%04X", code)
    return None


def split(
    font: ImageFont.FreeTypeFont, text: str
) -> list[tuple[ImageFont.FreeTypeFont, str]]:
    """Cut the text into parts that one font can draw, in order.

    Most text is a single part in *font*. Spaces and punctuation between words in a
    backup font stay with those words, because right-to-left text has to be drawn as
    a whole to come out in the right order.
    """
    parts: list[tuple[ImageFont.FreeTypeFont, str]] = []
    between = ""
    for char in text:
        chosen = _backup(font, char) or font
        last = parts[-1][0] if parts else font
        if chosen is font and last is not font and not char.isalnum():
            between += char
            continue
        if between and chosen is not last:
            parts.append((font, between))
        elif between:
            parts[-1] = (last, parts[-1][1] + between)
        between = ""
        if parts and parts[-1][0] is chosen:
            parts[-1] = (chosen, parts[-1][1] + char)
        else:
            parts.append((chosen, char))
    if between:
        parts.append((font, between))
    return parts
