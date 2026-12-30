"""Artwork of a place: its logo file and brand color, the user's own first.

Logging:
    Logger: 'festival_organizer.place_art'
    Key events:
        - enrich.curated_logo (INFO): Curated logo found for a place
    See docs/logging.md for full guidelines.
"""

import logging
from pathlib import Path

from festival_organizer import paths
from festival_organizer.config import Config
from festival_organizer.models import PLACE_KINDS, MediaFile

logger = logging.getLogger(__name__)


def find_curated_logo(
    config: Config,
    library_root: Path | None,
    place: str,
    edition: str = "",
    *,
    collection: bool = True,
) -> Path | None:
    """Find the logo of a place: the user's own, or else one from the collection.

    Library lookup checks ``.cratedigger/places/<name>/`` first, then the
    user-global :func:`paths.places_logo_dir`. Tries edition-specific path
    first (e.g. ``places/EDC Las Vegas/logo.png``), then falls back to the
    canonical name (e.g. ``places/EDC/logo.png``). Only when all of those are
    missing is the public collection asked, see :mod:`festival_organizer.logo_pack`.
    Leave *collection* off when *place* may be an artist with a festival's name.
    """
    canonical = config.resolve_place_alias(place) if place else ""
    if not canonical:
        return None

    names = []
    if edition:
        display = config.get_place_display(canonical, edition)
        if display != canonical:
            names.append(display)
    names.append(canonical)

    for name in names:
        search_dirs: list[Path] = []
        if library_root:
            search_dirs.append(library_root / ".cratedigger" / "places" / name)
        search_dirs.append(paths.places_logo_dir() / name)
        for d in search_dirs:
            for ext in ("jpg", "jpeg", "png", "webp"):
                candidate = d / f"logo.{ext}"
                if candidate.exists():
                    logger.info("enrich.curated_logo: path=%s", candidate)
                    return candidate
    if not collection or config.logo_pack is None:
        return None
    return config.logo_pack.logo(canonical, edition)


def place_brand_color(config: Config, mf: MediaFile) -> tuple[int, int, int] | None:
    """Brand color for mf's place/edition: places.json, or else the collection."""
    from festival_organizer.poster import _hex_to_rgb

    place = config.place_config.get(mf.place, {})
    color_hex = place.get("editions", {}).get(mf.edition, {}).get("color") or place.get(
        "color"
    )
    # Without a place, mf.place is the artist, who may share a festival's name.
    if not color_hex and config.logo_pack and mf.place_kind in PLACE_KINDS:
        color_hex = config.logo_pack.color(mf.place, mf.edition)
    return _hex_to_rgb(color_hex) if color_hex else None
