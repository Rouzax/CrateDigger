"""fanart.tv and MusicBrainz integration for artist artwork.

Downloads HD ClearLOGOs and artist backgrounds from fanart.tv.
Artist images provided by fanart.tv (https://fanart.tv).
"""

import json
import logging
import re
import time
from collections.abc import Callable
from pathlib import Path

import requests

from festival_organizer import paths
from festival_organizer.cache_ttl import is_fresh, jittered_ttl_seconds
from festival_organizer.normalization import strip_diacritics

logger = logging.getLogger(__name__)

unresolved_artist_names: set[str] = set()

FANART_BASE_URL = "https://webservice.fanart.tv/v3.2"
MB_BASE_URL = "https://musicbrainz.org/ws/2"
USER_AGENT = "CrateDigger/1.0 (festival set organizer)"


# --- Exceptions ---


# MusicBrainz frequently stores typographic punctuation where a tracklist
# uses the ASCII equivalent: its canonical spelling of A-Trak, Ne-Yo and
# D-Block & S-te-Fan all use U+2010 HYPHEN rather than U+002D. No Unicode
# normal form unifies those (NFKD leaves U+2010 alone), so the fold is
# explicit. Kept deliberately narrow: punctuation only, never letters.
_PUNCT_FOLD = {
    **dict.fromkeys(map(ord, "‐‑‒–—―−"), "-"),
    ord("‘"): "'",
    ord("’"): "'",
    ord("“"): '"',
    ord("”"): '"',
}


def fold_artist_name(name: str) -> str:
    """Casefold a name for comparison, ignoring diacritics and punctuation style.

    Used only to compare a query against MusicBrainz's own candidate names,
    never to rewrite a name we store.
    """
    return strip_diacritics(name).translate(_PUNCT_FOLD).casefold().strip()


def is_unidentified_artist(name: str) -> bool:
    """True when a credit is 1001Tracklists' "nobody knows" placeholder.

    Matched exactly, because MusicBrainz contains real artists whose names
    merely start with it: searching "ID" returns an exact score-100 hit for
    the techno producer Eddy L., and "ID ID" is a Brazilian producer. A
    prefix or substring rule would stamp every unidentified track in the
    library with one of those people's identities.
    """
    return name.strip().casefold() == "id"


class FanartError(Exception):
    """Base error for fanart operations."""


class MusicBrainzError(FanartError):
    """MusicBrainz lookup failed."""


class FanartAPIError(FanartError):
    """fanart.tv API call failed."""


# --- MBID Cache ---

# Bump whenever a change to _mb_search can turn a previous miss into a hit.
# Negative entries stamped with an older version are ignored so the improved
# lookup runs for them instead of waiting out the TTL. Positive entries are
# always kept: better matching cannot improve an MBID we already hold.
#
# 2: punctuation-folded name matching (U+2010 vs ASCII hyphen) and alias
#    matching, which resolve names that previously cached as misses.
# 3: 1001TL country tags ("Yuna (US)") searched without the tag.
MBID_RESOLVER_VERSION = 3


class MBIDCache:
    """Persistent artist-name-to-MBID mapping with TTL-based expiry.

    Keys are lowercased artist names. Values are dicts with "mbid" and "ts"
    fields. Migrates transparently from the old bare-string format.
    """

    def __init__(self, cache_dir: Path | None = None, ttl_days: int = 90):
        self._dir = cache_dir if cache_dir is not None else paths.cache_dir()
        self._path = self._dir / "mbid_cache.json"
        self._ttl_days = ttl_days
        self._ttl_seconds = ttl_days * 86400
        self._data: dict[str, dict] = {}
        self._load()

    def _load(self) -> None:
        if self._path.exists():
            try:
                raw = json.loads(self._path.read_text(encoding="utf-8"))
            except (json.JSONDecodeError, OSError) as e:
                logger.warning('fanart.mbid_cache: status=load_error error="%s"', e)
                return
            for key, value in raw.items():
                if isinstance(value, dict) and "ts" in value:
                    self._data[key] = value
                else:
                    self._data[key] = {"mbid": value, "ts": 0}
            logger.debug(
                "fanart.mbid_cache: status=loaded path=%s entries=%d",
                self._path,
                len(self._data),
            )
        else:
            logger.debug("fanart.mbid_cache: status=not_found path=%s", self._path)

    def _save(self) -> None:
        paths.ensure_parent(self._path)
        self._path.write_text(
            json.dumps(self._data, indent=2, ensure_ascii=False),
            encoding="utf-8",
        )

    def _is_fresh(self, entry: dict) -> bool:
        return is_fresh(entry, self._ttl_seconds)

    def _is_usable(self, entry: dict) -> bool:
        """Fresh, and not a miss recorded by a superseded resolver."""
        if not self._is_fresh(entry):
            return False
        return not (
            entry.get("mbid") is None and entry.get("rv", 0) < MBID_RESOLVER_VERSION
        )

    def get(self, artist: str) -> str | None:
        """Return cached MBID or None. Raises KeyError if not usable."""
        key = artist.lower()
        entry = self._data.get(key)
        if entry is None or not self._is_usable(entry):
            raise KeyError(artist)
        return entry["mbid"]

    def has(self, artist: str) -> bool:
        """True if artist is cached, unexpired, and not a superseded miss."""
        key = artist.lower()
        entry = self._data.get(key)
        return entry is not None and self._is_usable(entry)

    def put(self, artist: str, mbid: str | None) -> None:
        """Cache an artist-to-MBID mapping. None = not found (negative cache)."""
        self._data[artist.lower()] = {
            "mbid": mbid,
            "ts": time.time(),
            "ttl": jittered_ttl_seconds(self._ttl_days),
            "rv": MBID_RESOLVER_VERSION,
        }
        self._save()


class ArtistMbidOverrides:
    """User-curated artist-name-to-MBID pins, read-only and never expiring.

    Keys are artist display names, matched case-insensitively. This file is
    owned by the user: the code never writes to it and never promotes
    entries into MBIDCache, keeping curated pins separate from disposable
    cache data.
    """

    _FILENAME = "artist_mbids.json"

    def __init__(self, overrides_dir: Path | None = None):
        if overrides_dir is not None:
            self._path = overrides_dir / self._FILENAME
        else:
            self._path = paths.artist_mbids_file()
        self._data: dict[str, str] = {}
        self._load()

    def _load(self) -> None:
        if not self._path.exists():
            logger.debug("fanart.overrides: status=not_found path=%s", self._path)
            return
        try:
            raw = json.loads(self._path.read_text(encoding="utf-8"))
        except (json.JSONDecodeError, OSError) as e:
            logger.warning('fanart.overrides: status=load_error error="%s"', e)
            return
        if not isinstance(raw, dict):
            logger.warning("fanart.overrides: status=invalid_format expected=dict")
            return
        self._data = {k.lower(): v for k, v in raw.items() if isinstance(v, str) and v}
        logger.debug(
            "fanart.overrides: status=loaded path=%s entries=%d",
            self._path,
            len(self._data),
        )

    def get(self, artist_name: str) -> str | None:
        """Return the pinned MBID for an artist, or None when not pinned."""
        return self._data.get(artist_name.lower())

    def has(self, artist_name: str) -> bool:
        """True when the artist has a pinned MBID override."""
        return artist_name.lower() in self._data


# --- MusicBrainz Client ---

_last_mb_request: float = 0.0


def _mb_rate_limit() -> None:
    """Enforce MusicBrainz 1 req/sec rate limit."""
    global _last_mb_request
    elapsed = time.monotonic() - _last_mb_request
    if elapsed < 1.0:
        time.sleep(1.0 - elapsed)
    _last_mb_request = time.monotonic()


def lookup_mbid(
    artist_name: str,
    cache: MBIDCache,
    overrides: "ArtistMbidOverrides | None" = None,
    spotify_url: str = "",
) -> str | None:
    """Look up MusicBrainz ID for an artist name.

    Precedence: user override (never expires, never written to) > the
    artist's Spotify page, when their 1001TL profile links one > local
    cache (TTL-bound) > MusicBrainz search. Overrides are returned as-is
    and are NOT promoted into the cache: that keeps the curated file the
    single source of truth and prevents a TTL refresh from stomping a pin.

    A name search cannot tell same-named artists apart (MusicBrainz ranks the
    Welsh "Argy" above the Greek one), while the Spotify page belongs to one
    artist. Its answer is cached under the page, not the name, since two
    artists of one name each have their own page. A page MusicBrainz does not
    know falls back to the name.
    """
    if overrides is not None:
        pinned = overrides.get(artist_name)
        if pinned:
            logger.debug(
                'fanart.mbid: source=override artist="%s" mbid=%s', artist_name, pinned
            )
            return pinned

    # A placeholder is not a name to look up. Checked after overrides so an
    # explicit pin still wins, and before the cache so no search is issued
    # and no entry is written for it.
    if is_unidentified_artist(artist_name):
        logger.debug('fanart.mbid: source=placeholder artist="%s"', artist_name)
        return None

    if spotify_url:
        mbid = _lookup_by_spotify(artist_name, spotify_url, cache)
        if mbid:
            return mbid

    if cache.has(artist_name):
        mbid = cache.get(artist_name)
        if not mbid:
            logger.debug('fanart.mbid: source=cache_negative artist="%s"', artist_name)
        return mbid

    logger.info('fanart.mbid_lookup: artist="%s" status=searching', artist_name)
    try:
        mbid = _mb_search(artist_name)
    except MusicBrainzError as e:
        # Degrade rather than abort the run, and deliberately do not cache:
        # a lookup we could not complete must be retried next time, not
        # remembered as "no such artist" for the TTL.
        logger.warning(
            'fanart.mbid_lookup: artist="%s" status=unavailable error="%s"',
            artist_name,
            e,
        )
        return None
    cache.put(artist_name, mbid)
    if mbid:
        logger.info(
            'fanart.mbid_lookup: artist="%s" status=found mbid=%s', artist_name, mbid
        )
    else:
        logger.info('fanart.mbid_lookup: artist="%s" status=not_found', artist_name)
    return mbid


def _lookup_by_spotify(
    artist_name: str, spotify_url: str, cache: MBIDCache
) -> str | None:
    """MBID linked to the artist's Spotify page, from cache or MusicBrainz.

    None means none is known for the page; an outage is logged and not
    cached, so the next run asks again.
    """
    key = f"spotify:{spotify_url.rstrip('/').rsplit('/', 1)[-1]}"
    if cache.has(key):
        return cache.get(key)
    try:
        mbid = _mb_by_spotify(spotify_url, artist_name)
    except MusicBrainzError as e:
        logger.warning(
            'fanart.mbid_lookup: artist="%s" route=spotify status=unavailable error="%s"',
            artist_name,
            e,
        )
        return None
    cache.put(key, mbid)
    logger.info(
        'fanart.mbid_lookup: artist="%s" route=spotify status=%s mbid=%s',
        artist_name,
        "found" if mbid else "not_found",
        mbid or "",
    )
    return mbid


# 1001TL tells same-named artists apart with a trailing country code ("Yuna
# (US)", "FOLEY (UK)"). MusicBrainz stores names without it and records the
# country as ISO 3166-1 alpha-2, which spells two of 1001TL's codes differently.
_COUNTRY_TAG_RE = re.compile(r"^(.*\S)\s+\(([A-Z]{2,3})\)$")
_COUNTRY_TAG_TO_ISO = {"UK": "GB", "USA": "US"}


def _split_country_tag(name: str) -> tuple[str, str | None]:
    """``"Yuna (US)"`` -> ``("Yuna", "US")``; a name without a tag is unchanged."""
    m = _COUNTRY_TAG_RE.match(name)
    if not m:
        return name, None
    return m.group(1), _COUNTRY_TAG_TO_ISO.get(m.group(2), m.group(2))


def _match_candidate(
    candidates: list[dict], name: str, country: str | None = None
) -> tuple[dict, str] | None:
    """The best acceptable candidate for ``name``, as ``(candidate, tier)``.

    Tiers run from most to least certain: exact name, case-insensitive,
    diacritics- and punctuation-folded, then exact alias, so any canonical-name
    hit beats an alias. Without ``country`` the first candidate of the first
    matching tier wins.

    ``country`` comes from a 1001TL tag ("Yuna (US)"), which means several
    artists share this name, so case or accents cannot tell them apart. The
    first candidate from that country wins, in tier order. Failing that, a
    candidate with no country on record is accepted when it is the only one
    whose name (not merely an alias) matches without being placed elsewhere:
    search results often omit an artist's country, so a missing country is no
    mismatch, but an alias alone is too weak to tell same-named artists apart.
    """
    lower = name.lower()
    folded = fold_artist_name(name)

    def alias_match(a: dict) -> bool:
        # Compared whole, never as a substring: MusicBrainz lists
        # '¥$, Kanye West & Ty Dolla $ign' as an alias of the duo '¥$', and a
        # substring rule would bind Kanye West to it.
        return any(
            fold_artist_name(alias.get("name") or "") == folded
            for alias in a.get("aliases") or []
        )

    name_tiers = (
        ("exact", lambda a: a.get("name") == name),
        ("case_insensitive", lambda a: a.get("name", "").lower() == lower),
        ("folded", lambda a: fold_artist_name(a.get("name", "")) == folded),
    )
    tiers = (*name_tiers, ("alias", alias_match))
    if country is None:
        for tier, matches in tiers:
            for a in candidates:
                if matches(a):
                    return a, tier
        return None

    for tier, matches in tiers:
        for a in candidates:
            if matches(a) and a.get("country") == country:
                return a, tier
    unplaced = [
        a
        for a in candidates
        if not a.get("country") and any(m(a) for _, m in name_tiers)
    ]
    if len(unplaced) == 1:
        only = unplaced[0]
        return only, next(t for t, m in name_tiers if m(only))
    return None


def _mb_candidates(search_name: str, artist_name: str) -> list[dict]:
    """Artist-like MusicBrainz search hits for ``search_name`` scoring >= 80.

    Raises MusicBrainzError when MusicBrainz cannot be reached; an empty list
    means it answered and nothing qualified.
    """

    # Query without a type filter, then post-filter in code. An AND type:...
    # clause would drop MB entries whose type field is null, which is common
    # for mid-profile DJs whose MB entry has never been type-tagged (e.g.
    # Hannah Laing, score 100 exact match, but type:null -> excluded).
    # Search names AND aliases. MusicBrainz renames artists but keeps the
    # old name as an alias, so an artist:-only query misses them entirely:
    # artist:"Kanye West" returns a tribute band and a collaboration, while
    # alias:"Kanye West" returns "Ye", the artist actually wanted.
    query = f'artist:"{search_name}" OR alias:"{search_name}"'
    data = _mb_get(
        f"{MB_BASE_URL}/artist/",
        {"query": query, "fmt": "json", "limit": "25"},
        artist_name,
    )
    artists = (data or {}).get("artists", [])

    # Reject explicit non-artist types so results don't include record labels,
    # orchestras, characters, etc. Missing type ("" or None) is allowed because
    # real artists often have no type set on MB.
    non_artist_types = {"Orchestra", "Choir", "Character", "Other"}
    candidates = [
        a
        for a in artists
        if a.get("score", 0) >= 80 and (a.get("type") or "") not in non_artist_types
    ]
    if artists and not candidates:
        logger.debug(
            'fanart.mb_search: status=low_score best=%d artist="%s"',
            artists[0].get("score", 0),
            artist_name,
        )
    return candidates


def _mb_get(url: str, params: dict[str, str], artist_name: str) -> dict | None:
    """GET a MusicBrainz web-service URL, retrying a busy server.

    Returns the JSON body, or None when MusicBrainz answers 404 (it knows no
    such resource). Raises MusicBrainzError when it cannot be reached.
    """
    _mb_rate_limit()
    headers = {"User-Agent": USER_AGENT}
    for attempt in range(3):
        try:
            resp = requests.get(url, params=params, headers=headers, timeout=30)
            if resp.status_code == 503:
                wait = 2**attempt + 1
                logger.debug("fanart.mb_retry: code=503 wait=%ds", wait)
                time.sleep(wait)
                continue
            if resp.status_code == 404:
                return None
            resp.raise_for_status()
            return resp.json()
        except requests.RequestException as e:
            if attempt < 2:
                time.sleep(2**attempt + 1)
                continue
            raise MusicBrainzError(
                f"MusicBrainz lookup failed for '{artist_name}': {e}"
            ) from e
    # Every attempt returned 503. This is "we do not know", not "no such
    # artist": returning None here would let the caller negative-cache a
    # rate limit for the full TTL.
    raise MusicBrainzError(
        f"MusicBrainz unavailable (503) after retries for '{artist_name}'"
    )


def mb_url_relations(mbid: str) -> list[str]:
    """Every external link MusicBrainz records for the artist.

    Raises MusicBrainzError when MusicBrainz cannot be reached; an unknown
    MBID has no links.
    """
    data = _mb_get(
        f"{MB_BASE_URL}/artist/{mbid}", {"inc": "url-rels", "fmt": "json"}, mbid
    )
    return [
        rel["url"]["resource"]
        for rel in (data or {}).get("relations", [])
        if isinstance(rel.get("url"), dict) and rel["url"].get("resource")
    ]


def _mb_by_spotify(spotify_url: str, artist_name: str) -> str | None:
    """MBID of the artist MusicBrainz links to this Spotify page, or None.

    Several artists can share a Spotify link (a duo and a member, a renamed
    act); then the one named like the 1001TL artist is taken, else none.
    Raises MusicBrainzError when MusicBrainz cannot be reached.
    """
    data = _mb_get(
        f"{MB_BASE_URL}/url",
        {"resource": spotify_url, "inc": "artist-rels", "fmt": "json"},
        artist_name,
    )
    linked = [
        rel["artist"] for rel in (data or {}).get("relations", []) if rel.get("artist")
    ]
    if len(linked) == 1:
        return linked[0]["id"]
    match = _match_candidate(linked, artist_name)
    return match[0]["id"] if match else None


def _mb_search(artist_name: str) -> str | None:
    """Query MusicBrainz search API. Returns best-match MBID or None.

    Uses tiered name matching across candidates (score >= 80):
    1. Exact case match
    2. Case-insensitive match
    3. Diacritics-insensitive match
    4. Exact alias match

    A name carrying a 1001TL country tag ("FOLEY (UK)") is searched as written
    first, because MusicBrainz names some artists that way ("Foley (UK)").
    Only when that finds nothing is it searched without the tag, picking
    between same-named artists by their MusicBrainz country.
    """
    searches: list[tuple[str, str | None]] = [(artist_name, None)]
    bare, country = _split_country_tag(artist_name)
    if country is not None:
        searches.append((bare, country))

    candidates: list[dict] = []
    for search_name, search_country in searches:
        candidates = _mb_candidates(search_name, artist_name)
        match = _match_candidate(candidates, search_name, search_country)
        if match is not None:
            chosen, tier = match
            logger.debug(
                'fanart.mb_match: artist="%s" mbid=%s tier=%s country=%s',
                chosen["name"],
                chosen["id"],
                tier,
                search_country or "",
            )
            return chosen["id"]

    logger.debug(
        'fanart.mb_search: status=no_match candidates=%d artist="%s"',
        len(candidates),
        artist_name,
    )
    return None


# --- fanart.tv Client ---


def fetch_artist_images(
    mbid: str,
    project_api_key: str,
    personal_api_key: str = "",
) -> dict | None:
    """Fetch artist images from fanart.tv API v3.2. Returns parsed JSON or None on 404."""
    url = f"{FANART_BASE_URL}/music/{mbid}"
    headers = {"api-key": project_api_key}
    if personal_api_key:
        headers["client-key"] = personal_api_key

    for attempt in range(3):
        try:
            resp = requests.get(url, headers=headers, timeout=30)
            if resp.status_code == 404:
                return None
            if resp.status_code >= 500:
                wait = 2**attempt + 1
                logger.debug(
                    "fanart.api: source=fanart_tv status=retry code=%d wait=%ds",
                    resp.status_code,
                    wait,
                )
                time.sleep(wait)
                continue
            resp.raise_for_status()
            return resp.json()
        except requests.RequestException as e:
            if attempt < 2:
                wait = 2**attempt + 1
                logger.debug(
                    'fanart.api: source=fanart_tv status=failed attempt=%d error="%s" wait=%ds',
                    attempt + 1,
                    e,
                    wait,
                )
                time.sleep(wait)
                continue
            raise FanartAPIError(
                f"fanart.tv request failed for MBID {mbid}: {e}"
            ) from e
    return None


# --- Image Selection ---


def _image_sort_key(img: dict) -> tuple[int, str]:
    """Sort key: likes first, then newest added date as tiebreaker."""
    return (int(img.get("likes", "0")), img.get("added", ""))


def pick_best_logo(images: list[dict]) -> dict | None:
    """Pick the best HD ClearLOGO — prefer English or language-neutral, highest likes, newest."""
    if not images:
        return None
    preferred = [img for img in images if img.get("lang") in ("en", "")]
    pool = preferred if preferred else images
    return max(pool, key=_image_sort_key)


def pick_best_background(images: list[dict]) -> dict | None:
    """Pick the best artist background — highest likes, newest as tiebreaker."""
    if not images:
        return None
    return max(images, key=_image_sort_key)


# --- Picked URL record ---

# The fanart.tv URLs picked for an artist, kept beside the downloaded images.
# The images are cached across runs and the fanart.tv lookup is made once per
# artist, so the tags step reads the URLs from here for every file of that
# artist rather than depending on which file triggered the lookup.
ARTWORK_URLS_FILE = "artwork_urls.json"


def save_artwork_urls(artist_dir: Path, fanart_url: str, clearlogo_url: str) -> None:
    """Record the picked fanart.tv URLs; empty strings mean fanart.tv has none."""
    artist_dir.mkdir(parents=True, exist_ok=True)
    (artist_dir / ARTWORK_URLS_FILE).write_text(
        json.dumps({"fanart_url": fanart_url, "clearlogo_url": clearlogo_url}),
        encoding="utf-8",
    )


def load_artwork_urls(artist_dir: Path) -> tuple[str, str] | None:
    """Return (fanart_url, clearlogo_url), or None when no usable record exists."""
    try:
        raw = json.loads((artist_dir / ARTWORK_URLS_FILE).read_text(encoding="utf-8"))
        return str(raw["fanart_url"]), str(raw["clearlogo_url"])
    except (OSError, ValueError, KeyError, TypeError):
        return None


# --- TheAudioDB Client (fallback) ---

AUDIODB_BASE_URL = "https://www.theaudiodb.com/api/v1/json/123"


def fetch_audiodb_artist(mbid: str) -> dict | None:
    """Fetch artist data from TheAudioDB by MusicBrainz ID. Returns artist dict or None."""
    url = f"{AUDIODB_BASE_URL}/artist-mb.php"
    params = {"i": mbid}

    try:
        resp = requests.get(url, params=params, timeout=30)
        resp.raise_for_status()
        data = resp.json()
        artists = data.get("artists")
        if artists:
            return artists[0]
        return None
    except requests.RequestException as e:
        logger.debug('fanart.audiodb: status=failed mbid=%s error="%s"', mbid, e)
        return None


def _audiodb_best_fanart(artist: dict) -> str | None:
    """Pick the best fanart URL from TheAudioDB artist data.

    Priority: strArtistFanart (1280px) > strArtistThumb (700px square).
    """
    for field in (
        "strArtistFanart",
        "strArtistFanart2",
        "strArtistFanart3",
        "strArtistThumb",
    ):
        url = artist.get(field)
        if url:
            return url
    return None


def _audiodb_best_logo(artist: dict) -> str | None:
    """Pick the logo URL from TheAudioDB artist data."""
    return artist.get("strArtistLogo") or None


# --- Image Download ---


def _download_image(url: str, output_path: Path) -> bool:
    """Download an image URL to disk. Returns True on success."""
    try:
        resp = requests.get(url, timeout=60, stream=True)
        resp.raise_for_status()
        output_path.parent.mkdir(parents=True, exist_ok=True)
        with open(output_path, "wb") as f:
            for chunk in resp.iter_content(chunk_size=8192):
                f.write(chunk)
        logger.info("fanart.download: url=%s target=%s", url, output_path)
        return True
    except requests.RequestException as e:
        logger.warning('fanart.download: url=%s status=failed error="%s"', url, e)
        return False


# --- Artist Splitting ---

_SEPARATORS = re.compile(r"\s+(?:&|B2B|b2b|vs\.?|x)\s+", re.IGNORECASE)


def split_artists(name: str, groups: set[str] | None = None) -> list[str]:
    """Split B2B/duo artist names into individual artists for fanart lookup.

    "Martin Garrix & Alesso" -> ["Martin Garrix", "Alesso"]
    "Everything Always (Dom Dolla & John Summit)" -> ["Dom Dolla", "John Summit"]
    "Hardwell" -> ["Hardwell"]

    If *groups* is provided and the name (case-insensitive) is in the set,
    return it unsplit so the group is treated as a single artist.
    """
    if groups and name.lower() in groups:
        return [name]
    # Parenthetical: look up inner artists
    paren_match = re.match(r"^.+?\s*\((.+)\)\s*$", name)
    if paren_match:
        inner = paren_match.group(1)
        return _SEPARATORS.split(inner)
    parts = _SEPARATORS.split(name)
    return [p.strip() for p in parts if p.strip()]


# --- Download Orchestrator ---

_attribution_logged = False


def download_artist_images(
    artist_name: str,
    artist_dir: Path,
    project_api_key: str,
    personal_api_key: str = "",
    cache: MBIDCache | None = None,
    force: bool = False,
    prefetched_mbid: str | None = None,
    prefetched_data: dict | None = None,
) -> tuple[bool, bool]:
    """Download clearlogo and fanart for one artist.

    Source priority:
    1. fanart.tv (HD logos + 1920px backgrounds)
    2. TheAudioDB fallback (logos + 1280px fanart / 700px thumbs)

    Returns (logo_downloaded, bg_downloaded).

    Pass prefetched_mbid and prefetched_data to avoid redundant API calls
    when the caller has already looked up the MBID and fetched images.
    """
    global _attribution_logged
    if not _attribution_logged:
        logger.info(
            "Artist images provided by fanart.tv (https://fanart.tv) "
            "and TheAudioDB (https://www.theaudiodb.com)"
        )
        _attribution_logged = True

    logo_path = artist_dir / "clearlogo.png"
    fanart_path = artist_dir / "fanart.jpg"

    need_logo = force or not logo_path.exists()
    need_bg = force or not fanart_path.exists()

    if not need_logo and not need_bg:
        return (False, False)

    if cache is None:
        cache = MBIDCache()

    mbid = prefetched_mbid or lookup_mbid(artist_name, cache)
    if not mbid:
        return (False, False)

    logo_ok = False
    bg_ok = False

    # --- Source 1: fanart.tv ---
    data = prefetched_data or fetch_artist_images(
        mbid, project_api_key, personal_api_key
    )
    if data:
        if need_logo:
            logo = pick_best_logo(data.get("hdmusiclogo", []))
            if logo:
                logo_ok = _download_image(logo["url"], logo_path)

        if need_bg:
            bg = pick_best_background(data.get("artistbackground", []))
            if bg:
                bg_ok = _download_image(bg["url"], fanart_path)

    # --- Source 2: TheAudioDB fallback for anything still missing ---
    still_need_logo = need_logo and not logo_ok
    still_need_bg = need_bg and not bg_ok

    if still_need_logo or still_need_bg:
        logger.debug('fanart.audiodb_fallback: artist="%s"', artist_name)
        audiodb = fetch_audiodb_artist(mbid)
        if audiodb:
            if still_need_logo:
                logo_url = _audiodb_best_logo(audiodb)
                if logo_url:
                    logo_ok = _download_image(logo_url, logo_path)

            if still_need_bg:
                bg_url = _audiodb_best_fanart(audiodb)
                if bg_url:
                    bg_ok = _download_image(bg_url, fanart_path)

    return (logo_ok, bg_ok)


def spotify_urls_by_name(
    names: list[str], slugs: list[str], dj_cache
) -> dict[str, str]:
    """Each artist's Spotify page from their cached 1001TL profile, by name.

    ``names`` and ``slugs`` are a file's aligned name and slug tags; when their
    lengths differ the pairing is unknown and nothing is returned. Only artists
    whose profile identify fetched (headliners) have a page; the rest map to
    nothing and keep the name search.
    """
    if dj_cache is None or len(names) != len(slugs):
        return {}
    links: dict[str, str] = {}
    for name, slug in zip(names, slugs, strict=True):
        if name and slug and (url := dj_cache.spotify_url(slug)):
            links.setdefault(name, url)
    return links


def resolve_mbids_aligned(
    names: list[str],
    resolver: Callable[[str], str | None],
) -> list[str]:
    """Resolve artist names to MBIDs, preserving positional alignment.

    Resolver is called at most once per unique name. Missing MBIDs become
    empty strings so pipe-joined output stays slot-aligned with `names`.
    Unresolved names are logged once at INFO, not once per occurrence.

    Used by `compute_chapter_mbid_tags` (per-chapter
    CRATEDIGGER_TRACK_PERFORMER_NAMES) and by AlbumArtistMbidsOperation
    (album-level CRATEDIGGER_1001TL_ARTISTS).
    """
    unique: dict[str, str | None] = {}
    for name in names:
        if name and name not in unique:
            unique[name] = resolver(name)

    for name, mbid in unique.items():
        # A placeholder has no ID to find, so reporting it as unresolved
        # would invite a curated override for a track that has no artist.
        if mbid is None and not is_unidentified_artist(name):
            logger.info(
                'fanart.mbid_unresolved: artist="%s" overrides_path=%s',
                name,
                paths.artist_mbids_file(),
            )
            unresolved_artist_names.add(name)

    return ["" if (m := unique.get(name)) is None else m for name in names]


def compute_chapter_mbid_tags(
    chapter_tags: dict[int, dict[str, str]],
    resolver: Callable[[str], str | None],
) -> dict[int, dict[str, str]]:
    """Build a per-chapter MUSICBRAINZ_ARTISTIDS map from CRATEDIGGER_TRACK_PERFORMER_NAMES.

    Delegates the per-name dedupe / resolve / log-once / empty-slot logic
    to `resolve_mbids_aligned`. Retains the chapter-shape iteration so
    callers keep a simple per-uid contract.

    Chapters without CRATEDIGGER_TRACK_PERFORMER_NAMES are skipped (legacy
    files must be re-identified first, not half-enriched).
    """
    all_names = [
        name
        for entry in chapter_tags.values()
        for name in (entry.get("CRATEDIGGER_TRACK_PERFORMER_NAMES") or "").split("|")
        if name
    ]
    mbid_by_name = dict(
        zip(all_names, resolve_mbids_aligned(all_names, resolver), strict=True)
    )

    result: dict[int, dict[str, str]] = {}
    for uid, entry in chapter_tags.items():
        names_str = entry.get("CRATEDIGGER_TRACK_PERFORMER_NAMES")
        if not names_str:
            continue
        mbids = [mbid_by_name.get(name, "") for name in names_str.split("|")]
        result[uid] = {"MUSICBRAINZ_ARTISTIDS": "|".join(mbids)}
    return result
