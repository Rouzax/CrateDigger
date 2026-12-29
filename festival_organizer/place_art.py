"""Curated artwork of a place: its logo file and brand color.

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
from festival_organizer.models import MediaFile

logger = logging.getLogger(__name__)


def find_curated_logo(
    config: Config, library_root: Path | None, place: str, edition: str = ""
) -> Path | None:
    """Find curated logo for a place from library or user-level folders.

    Library lookup checks ``.cratedigger/places/<name>/`` first, then the
    user-global :func:`paths.places_logo_dir`. Tries edition-specific path
    first (e.g. ``places/EDC Las Vegas/logo.png``), then falls back to the
    canonical name (e.g. ``places/EDC/logo.png``).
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
    return None


def place_brand_color(config: Config, mf: MediaFile) -> tuple[int, int, int] | None:
    """Brand color for mf's place/edition from places.json, or None."""
    from festival_organizer.poster import _hex_to_rgb

    place = config.place_config.get(mf.place, {})
    color_hex = place.get("editions", {}).get(mf.edition, {}).get("color") or place.get(
        "color"
    )
    return _hex_to_rgb(color_hex) if color_hex else None
