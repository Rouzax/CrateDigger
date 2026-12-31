"""Data models for the festival organizer pipeline."""

from dataclasses import dataclass, field
from pathlib import Path

# Sets routed by a place; the others use artist artwork and have no logo.
PLACE_KINDS = ("festival", "venue", "location")


@dataclass
class MediaFile:
    """All known information about a single media file."""

    source_path: Path

    # Content metadata
    artist: str = ""
    display_artist: str = ""  # Full multi-artist name for filenames/titles
    festival: str = ""
    festival_full: str = ""  # Raw 1001TL festival name before alias resolution
    year: str = ""
    date: str = ""
    set_title: str = ""
    title: str = ""  # For concert films: the concert/show title
    stage: str = ""
    venue: str = ""  # Alias-resolved canonical venue name
    venue_full: str = ""  # Raw 1001TL venue name before alias resolution
    location: str = (
        ""  # Plain-text venue+city from 1001TL h1 tail (fallback when no linked source)
    )
    edition: str = ""
    content_type: str = ""  # "festival_set" | "concert_film" | "unknown"
    artists: list[str] = field(
        default_factory=list
    )  # Resolved (alias-canonical) per-act artists
    artist_slugs: list[str] = field(
        default_factory=list
    )  # 1001TL album-artist slugs, link order
    artists_1001tl: list[str] = field(
        default_factory=list
    )  # Raw billed 1001TL per-act names (alias-preserving); pairs with artist_slugs
    country: str = ""
    source_type: str = ""  # e.g. "Open Air / Festival", "Event Location"
    metadata_source: str = ""  # "1001tracklists" | "metadata" | "filename"
    place: str = ""  # Canonical resolved name used for folder routing
    place_kind: str = ""  # "festival" | "venue" | "location" | "artist"

    # Identifiers
    youtube_id: str = ""
    tracklists_url: str = ""
    tracklists_title: str = ""
    genres: list[str] = field(default_factory=list)
    dj_artwork_url: str = ""

    # Enrichment identifiers
    fanart_url: str = ""
    clearlogo_url: str = ""
    enriched_at: str = ""

    # Technical metadata
    metadata_read: bool = True  # False when ffprobe got nothing from the file
    extension: str = ""
    file_type: str = ""  # "video" | "audio"
    duration_seconds: float | None = None
    width: int | None = None
    height: int | None = None
    video_format: str = ""
    color_transfer: str = ""  # as ffprobe names it; tells HDR from SDR
    audio_format: str = ""
    audio_channels: int | None = None
    audio_bitrate: str = ""
    overall_bitrate: str = ""

    @property
    def resolution(self) -> str:
        if self.width and self.height:
            return f"{self.width}x{self.height}"
        return ""

    @property
    def duration_formatted(self) -> str:
        if self.duration_seconds is not None:
            total = int(self.duration_seconds)
            mins = total // 60
            secs = total % 60
            return f"{mins}m{secs:02d}s"
        return ""


def build_display_title(mf: MediaFile, config=None) -> str:
    """Build a display title for Kodi browse views and MKV TITLE tag.

    Format:
        With stage:    Artist @ Stage, Place [SetTitle]
        Without stage: Artist @ Place [SetTitle]
        No place:      Artist

    "Place" here is the canonical resolved name from `mf.place` when the
    routing chain matched a festival, venue, or location. The "artist"
    fallback case (place_kind == "artist") intentionally suppresses the
    "@ Place" segment so the title doesn't render as `Artist @ Artist`.
    """
    if mf.content_type == "festival_set":
        artist = mf.display_artist or mf.artist or "Unknown Artist"
        place = ""
        if mf.place_kind in ("festival", "venue", "location") and mf.place:
            if config and mf.edition:
                place = config.get_place_display(mf.place, mf.edition)
            else:
                place = mf.place
            if mf.set_title:
                place = f"{place} {mf.set_title}"
        if mf.stage:
            parts = [f"{artist} @ {mf.stage}"]
            if place:
                parts.append(place)
            return ", ".join(parts)
        if place:
            return f"{artist} @ {place}"
        return artist
    return mf.title or mf.artist or "Unknown"


def festival_album(mf: MediaFile, config) -> tuple[str, str]:
    """Return (place display name, album) for a festival set.

    The album names the festival edition ("EDC Las Vegas 2026"). It is the NFO's
    ``<album>`` and the key of the Kodi edition posters, so both must come from here.
    """
    # Route through the resolved place like build_display_title, so
    # venue- and location-routed sets (empty mf.festival) still get a
    # named album. The mf.festival fallback covers MediaFile instances
    # built without the analyzer's place resolution. Stage is the last
    # resort before a bare year, mirroring TrackSplit's album fallback.
    if mf.place_kind in ("festival", "venue", "location") and mf.place:
        place_name = config.get_place_display(mf.place, mf.edition)
    else:
        place_name = (
            config.get_place_display(mf.festival, mf.edition) if mf.festival else ""
        )
    base = place_name or mf.stage
    if base and mf.year and mf.year not in base:
        return place_name, f"{base} {mf.year}"
    return place_name, base or mf.year


@dataclass
class FileAction:
    """A planned move/copy/rename operation."""

    source: Path
    target: Path
    media_file: MediaFile
    action: str = "move"  # "move" | "copy" | "rename"
    status: str = "pending"  # "pending" | "done" | "skipped" | "error"
    error: str = ""
