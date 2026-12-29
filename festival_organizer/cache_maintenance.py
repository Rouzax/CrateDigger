"""Structural artwork-cache hygiene.

Logging:
    Logger: 'festival_organizer.cache_maintenance'
    Key events:
        - cache.reconcile.removed (DEBUG): an orphaned artist dir was deleted
        - cache.reconcile.summary (INFO): count of dirs removed this run
        - cache.warm.summary (INFO): count of artist dirs newly populated this run
        - enrich.dj_artwork_download (INFO): a DJ artwork image was downloaded
        - enrich.dj_artwork (DEBUG): crop/resize applied to a downloaded image
        - enrich.dj_artwork_cache (DEBUG): a cached image is stale and is fetched again
        - enrich.deezer_download, enrich.deezer, enrich.deezer_cache: the same
          three for a Deezer artist photo; enrich.spotify* for a Spotify one
        - cache.portrait (DEBUG): an artist's portrait.jpg was written or removed;
          WARNING when it could not be written
"""

import contextlib
import logging
import os
import shutil
import time
import uuid
from pathlib import Path

from festival_organizer import spotify
from festival_organizer.cache_ttl import path_jitter_factor
from festival_organizer.deezer import DeezerUnavailable, resolve_deezer_photo
from festival_organizer.fanart import MusicBrainzError, lookup_mbid, mb_url_relations
from festival_organizer.normalization import folder_slug
from festival_organizer.spotify import (
    SpotifyUnavailable,
    find_photo,
    spotify_id_from_url,
)

logger = logging.getLogger(__name__)


# Each artist image source's file in an artist's cache directory, keyed by its
# token in artist_background_priority.
ARTIST_IMAGE_FILES = {
    "deezer": "deezer-artist.jpg",
    "spotify": "spotify-artist.jpg",
    "dj_artwork": "dj-artwork.jpg",
    "fanart_tv": "fanart.jpg",
}


def preferred_artist_image(artist_dir: Path, priority: list[str]) -> Path | None:
    """The first cached image in ``priority`` order, or None.

    Tokens without a cached file (``gradient``, place sources) are skipped.
    """
    for source in priority:
        name = ARTIST_IMAGE_FILES.get(source)
        if name and (artist_dir / name).exists():
            return artist_dir / name
    return None


def _is_fresh_image(dest: Path, ttl_days: float) -> bool:
    if not dest.exists():
        return False
    age_days = (time.time() - dest.stat().st_mtime) / 86400
    return age_days <= ttl_days * path_jitter_factor(dest)


def _cache_square_image(
    url: str,
    dest: Path,
    ttl_days: float,
    *,
    event: str,
    artist_label: str,
    log: logging.Logger,
) -> Path | None:
    """Download an artist image to ``dest``: center-crop to square, cap at 550, JPEG.

    Both artist covers (CrateDigger's poster tile and TrackSplit's photo) are
    drawn 550 px square, so a larger source gains nothing. Honours a jittered
    TTL: a fresh cached file is reused as-is; a stale one is replaced once the
    new image has been read, and stays when that fails, because its source may
    be gone for good. Returns ``dest`` when it holds an image, else None. Log
    events are ``enrich.<event>_download``, ``enrich.<event>`` and
    ``enrich.<event>_cache``.
    """
    import io

    if not url:
        return None
    if dest.exists():
        if _is_fresh_image(dest, ttl_days):
            return dest
        age_days = (time.time() - dest.stat().st_mtime) / 86400
        log.debug(
            "enrich.%s_cache: status=stale age_days=%d ttl=%.1f artist=%s",
            event,
            int(age_days),
            ttl_days * path_jitter_factor(dest),
            artist_label,
        )
    try:
        import requests
        from PIL import Image

        resp = requests.get(url, timeout=15)
        resp.raise_for_status()
        dest.parent.mkdir(parents=True, exist_ok=True)
        with Image.open(io.BytesIO(resp.content)) as img:
            img = img.convert("RGB")
            w, h = img.size
            if w != h:
                side = min(w, h)
                left = (w - side) // 2
                top = (h - side) // 2
                img = img.crop((left, top, left + side, top + side))
                log.debug(
                    "enrich.%s: action=crop from=%dx%d to=%dx%d",
                    event,
                    w,
                    h,
                    side,
                    side,
                )
            max_side = 550
            if img.width > max_side:
                img = img.resize((max_side, max_side), Image.Resampling.LANCZOS)
                log.debug(
                    "enrich.%s: action=resize to=%dx%d", event, max_side, max_side
                )
            # Written aside, so a failed save cannot damage the cached image.
            partial = dest.with_name(f"{dest.name}.{uuid.uuid4().hex}.part")
            try:
                img.save(partial, "JPEG", quality=90)
                os.replace(partial, dest)
            finally:
                partial.unlink(missing_ok=True)
        log.info(
            "enrich.%s_download: status=ok artist=%s target=%s",
            event,
            artist_label,
            dest,
        )
        return dest
    except Exception as e:
        log.debug(
            'enrich.%s_download: status=failed artist=%s error="%s"',
            event,
            artist_label,
            e,
        )
        refused = getattr(getattr(e, "response", None), "status_code", None)
        if event == "spotify" and refused in (403, 429):
            raise spotify.stop(e) from e
        return dest if dest.exists() else None


def cache_dj_artwork(
    url: str,
    dest: Path,
    ttl_days: float,
    *,
    artist_label: str = "",
    log: logging.Logger | None = None,
) -> Path | None:
    """Download DJ artwork to ``dest`` (``.../artists/<slug>/dj-artwork.jpg``).

    See :func:`_cache_square_image`. ``log`` lets callers route the
    ``enrich.dj_artwork*`` events through their own logger so existing
    per-file logging output is preserved; defaults to this module's logger.
    """
    return _cache_square_image(
        url,
        dest,
        ttl_days,
        event="dj_artwork",
        artist_label=artist_label,
        log=log or logger,
    )


def cache_deezer_artwork(
    url: str, dest: Path, ttl_days: float, *, artist_label: str = ""
) -> Path | None:
    """Download a Deezer artist photo to ``dest`` (``.../deezer-artist.jpg``)."""
    return _cache_square_image(
        url, dest, ttl_days, event="deezer", artist_label=artist_label, log=logger
    )


def fetch_deezer_artwork(
    artist_name: str,
    dest: Path,
    *,
    spotify_url: str,
    mbid_cache,
    mbid_overrides,
    deezer_cache,
    deezer_overrides,
    ttl_days: float,
) -> Path | None:
    """The artist's Deezer photo cached at ``dest``, resolving it when needed.

    A fresh cached photo is used without any request. Otherwise the artist's
    MBID (through their Spotify page when known) leads to their Deezer photo.
    A definite "no photo" (a null pin, or Deezer's answer) removes a cached
    one, since it would otherwise keep winning portrait.jpg. An artist
    without an MBID keeps what is cached: lookup_mbid also returns None while
    MusicBrainz is down. Raises DeezerUnavailable when Deezer or MusicBrainz
    could not answer, leaving the cached photo in place.
    """
    if (
        deezer_overrides is not None
        and deezer_overrides.has(artist_name)
        and deezer_overrides.get(artist_name) is None
    ):
        dest.unlink(missing_ok=True)
        return None
    if _is_fresh_image(dest, ttl_days):
        return dest
    mbid = lookup_mbid(
        artist_name, mbid_cache, overrides=mbid_overrides, spotify_url=spotify_url
    )
    if not mbid:
        return dest if dest.exists() else None
    url = resolve_deezer_photo(artist_name, mbid, deezer_cache, deezer_overrides)
    if url is None:
        raise DeezerUnavailable(artist_name)
    if not url:
        dest.unlink(missing_ok=True)
        return None
    return cache_deezer_artwork(url, dest, ttl_days, artist_label=artist_name)


def fetch_spotify_artwork(
    artist_name: str,
    dest: Path,
    *,
    spotify_url: str,
    mbid_cache,
    mbid_overrides,
    spotify_misses,
    spotify_overrides,
    ttl_days: float,
) -> Path | None:
    """The photo on the artist's Spotify page cached at ``dest``, fetched when needed.

    The page is a pinned one, the one their 1001TL profile links, or the one their
    MusicBrainz entry links; never the result of a search by name. Only a null pin
    removes a cached photo: a page that names no photo may just have been redesigned,
    and that would look the same for every artist. Raises SpotifyUnavailable when
    Spotify or MusicBrainz did not answer, leaving the cached photo in place.
    """
    artist_id: str | None = spotify_id_from_url(spotify_url)
    if spotify_overrides is not None and spotify_overrides.has(artist_name):
        artist_id = spotify_overrides.get(artist_name)
        if artist_id is None:
            dest.unlink(missing_ok=True)
            return None
    if _is_fresh_image(dest, ttl_days):
        return dest
    spotify.check_available()
    kept = dest if dest.exists() else None
    mbid = None
    if not artist_id:
        mbid = lookup_mbid(artist_name, mbid_cache, overrides=mbid_overrides)
        if not mbid or spotify_misses.has(mbid):
            return kept
        try:
            links = mb_url_relations(mbid)
        except MusicBrainzError as e:
            raise spotify.stop(e) from e
        artist_id = next((i for u in links if (i := spotify_id_from_url(u))), "")
        if not artist_id:
            spotify_misses.add(mbid)
            return kept
    if spotify_misses.has(artist_id):
        return kept
    url = find_photo(artist_id)
    logger.info(
        'enrich.spotify_lookup: artist="%s" spotify_id=%s status=%s',
        artist_name,
        artist_id,
        "found" if url else "no_photo",
    )
    if not url:
        spotify_misses.add(artist_id)
        if mbid:
            spotify_misses.add(mbid)
        return kept
    return _cache_square_image(
        url, dest, ttl_days, event="spotify", artist_label=artist_name, log=logger
    )


def spotify_lookup_deps(config) -> dict:
    """The caches and overrides :func:`fetch_spotify_artwork` needs."""
    from festival_organizer.fanart import ArtistMbidOverrides, MBIDCache
    from festival_organizer.spotify import SpotifyMisses, SpotifyOverrides

    ttl_days = config.cache_ttl.get("mbid_days", 90)
    return {
        "mbid_cache": MBIDCache(ttl_days=ttl_days),
        "mbid_overrides": ArtistMbidOverrides(),
        "spotify_misses": SpotifyMisses(ttl_days=ttl_days),
        "spotify_overrides": SpotifyOverrides(),
    }


def _refresh_spotify(artists_root: Path, dj_cache, config, priority: list[str]) -> None:
    """Fetch the Spotify photo of each cached DJ no earlier source has a photo of."""
    earlier = priority[: priority.index("spotify")]
    deps = spotify_lookup_deps(config)
    # Blocks hold for every artist, also those not looked up below: their saved photo
    # would come back once the better one is gone.
    overrides = deps["spotify_overrides"]
    for slug in dj_cache.slugs():
        name = dj_cache.canonical_name(slug)
        if overrides.has(name) and overrides.get(name) is None:
            blocked = artists_root / folder_slug(slug) / ARTIST_IMAGE_FILES["spotify"]
            with contextlib.suppress(OSError):
                blocked.unlink(missing_ok=True)
    slugs = [
        slug
        for slug in sorted(dj_cache.slugs())
        if preferred_artist_image(artists_root / folder_slug(slug), earlier) is None
    ]
    for i, slug in enumerate(slugs):
        name = dj_cache.canonical_name(slug)
        try:
            fetch_spotify_artwork(
                name,
                artists_root / folder_slug(slug) / ARTIST_IMAGE_FILES["spotify"],
                spotify_url=dj_cache.spotify_url(slug),
                ttl_days=config.cache_ttl.get("images_days", 90),
                **deps,
            )
        except SpotifyUnavailable as e:
            logger.warning(
                'enrich.spotify_lookup: artist="%s" status=unavailable skipped=%d error="%s"',
                name,
                len(slugs) - i - 1,
                e,
            )
            break
        except (OSError, KeyError, ValueError) as e:
            logger.warning(
                'enrich.spotify_lookup: artist="%s" status=failed error="%s"', name, e
            )


# The artist's preferred image under artist_background_priority, read first by
# TrackSplit for its artist covers. Not "artist.jpg": TrackSplit writes its own
# artist.jpg cover into album folders.
PORTRAIT_FILE = "portrait.jpg"


def write_portrait(artist_dir: Path, priority: list[str]) -> Path | None:
    """Copy the chain's winning image to ``portrait.jpg``; None when there is none.

    An unchanged winner leaves the file untouched, so TrackSplit (which
    rebuilds a cover when its source's hash changes) does no needless work. A
    portrait whose sources are all gone is removed.
    """
    portrait = artist_dir / PORTRAIT_FILE
    source = preferred_artist_image(artist_dir, priority)
    if source is None:
        if portrait.exists():
            portrait.unlink()
            logger.debug("cache.portrait: status=removed dir=%s", artist_dir)
        return None
    data = source.read_bytes()
    if not portrait.exists() or portrait.read_bytes() != data:
        # Written aside and renamed into place, so TrackSplit never reads a
        # half-written portrait.
        partial = artist_dir / (PORTRAIT_FILE + ".part")
        partial.write_bytes(data)
        os.replace(partial, portrait)
        logger.debug(
            "cache.portrait: status=written dir=%s source=%s", artist_dir, source.name
        )
    return portrait


def refresh_artist_images(artists_root: Path, dj_cache, config) -> None:
    """Fetch the cached DJs' Deezer and Spotify photos, then write the portraits.

    Runs at the end of enrich, after the per-file steps, so TrackSplit finds
    a portrait for every artist even when no poster was regenerated. Deezer
    lookups are TTL-gated, so a repeat run makes no requests for artists
    already resolved. Once Deezer or MusicBrainz stops answering, the rest of
    the sweep is skipped rather than timing out per artist. A failure for
    one artist is logged and the sweep goes on: this runs unattended.
    """
    priority = config.artist_background_priority
    if "deezer" in priority:
        from festival_organizer.deezer import DeezerCache, DeezerOverrides
        from festival_organizer.fanart import ArtistMbidOverrides, MBIDCache

        ttl = config.cache_ttl
        deps = {
            "mbid_cache": MBIDCache(ttl_days=ttl.get("mbid_days", 90)),
            "mbid_overrides": ArtistMbidOverrides(),
            "deezer_cache": DeezerCache(ttl_days=ttl.get("deezer_days", 90)),
            "deezer_overrides": DeezerOverrides(),
        }
        slugs = sorted(dj_cache.slugs())
        for i, slug in enumerate(slugs):
            name = dj_cache.canonical_name(slug)
            try:
                fetch_deezer_artwork(
                    name,
                    artists_root / folder_slug(slug) / ARTIST_IMAGE_FILES["deezer"],
                    spotify_url=dj_cache.spotify_url(slug),
                    ttl_days=ttl.get("images_days", 90),
                    **deps,
                )
            except DeezerUnavailable:
                logger.warning(
                    'enrich.deezer_lookup: artist="%s" status=unavailable skipped=%d',
                    name,
                    len(slugs) - i - 1,
                )
                break
            except (OSError, KeyError, ValueError) as e:
                logger.warning(
                    'enrich.deezer_lookup: artist="%s" status=failed error="%s"',
                    name,
                    e,
                )
    if "spotify" in priority:
        _refresh_spotify(artists_root, dj_cache, config, priority)
    if artists_root.is_dir():
        for artist_dir in sorted(p for p in artists_root.iterdir() if p.is_dir()):
            try:
                write_portrait(artist_dir, priority)
            except OSError as e:
                logger.warning(
                    'cache.portrait: status=failed dir=%s error="%s"', artist_dir, e
                )


def warm_artist_cache_from_dj_cache(
    artists_root: Path, dj_cache, ttl_days: float
) -> list[Path]:
    """Ensure ``artists/<folder_slug(slug)>/dj-artwork.jpg`` exists for every cached DJ.

    Iterates :meth:`DjCache.all_artwork_urls` and downloads artwork for any cached
    DJ that has an ``artwork_url`` but a missing/stale image. This is the CREATE
    counterpart to :func:`reconcile_artist_cache`: it keys directories by
    ``folder_slug(slug)`` exactly like the reconcile valid set, so warmed dirs are
    never reaped. Downloads are TTL-gated, so repeat runs are cheap. Idempotent.

    Returns the list of artist directories that were newly populated this run.
    """
    created: list[Path] = []
    for slug, url in dj_cache.all_artwork_urls().items():
        dest = artists_root / folder_slug(slug) / "dj-artwork.jpg"
        existed = dest.exists()
        result = cache_dj_artwork(url, dest, ttl_days, artist_label=slug)
        if result is not None and not existed:
            created.append(dest.parent)
    if created:
        logger.info("cache.warm.summary: created=%d", len(created))
    return created


def reconcile_artist_cache(
    artists_root: Path, valid_folder_slugs: set[str]
) -> list[Path]:
    """Delete cache/artists/* dirs whose name is not a valid folder-ified slug.

    The canonical set is the folder_slug() of every known dj_cache slug. Old
    display-name dirs, mojibake variants and truncations are removed; enrich
    re-populates the canonical slug dirs on the same run. Idempotent.

    Returns the list of removed directories.
    """
    if not artists_root.exists():
        return []
    removed: list[Path] = []
    for child in artists_root.iterdir():
        if not child.is_dir():
            continue
        if child.name in valid_folder_slugs:
            continue
        try:
            shutil.rmtree(child)
            removed.append(child)
            logger.debug("cache.reconcile.removed: dir=%s", child.name)
        except OSError as exc:
            logger.debug('cache.reconcile.failed: dir=%s error="%s"', child.name, exc)
    if removed:
        logger.info("cache.reconcile.summary: removed=%d", len(removed))
    return removed
