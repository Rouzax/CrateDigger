"""1001Tracklists API: session management, search, and tracklist export.

Logging:
    Logger: 'festival_organizer.tracklists.api'
    Key events:
        - identify.search.params (DEBUG): Search parameters sent to API
        - identify.search.response (DEBUG): Search response status and size
        - identify.lines.synthesized (DEBUG): Lines rebuilt from page rows
        - identify.export.genres (INFO): Genres extracted from tracklist page
        - identify.cache.source (INFO): Source page metadata cached
        - identify.cache.dj (INFO): DJ profile cached
        - identify.export.dj_artwork (INFO): DJ artwork URL found
        - identify.canary.suppressed (DEBUG): Duplicate canary breakage suppressed
        - identify.dj.fetch_failed (DEBUG): DJ profile page request failed
        - session.expired (INFO): Page rendered for a visitor; signing in again once
        - session.cookie_save_failed (DEBUG): Could not persist cookies
        - session.cookie_restore_failed (DEBUG): Could not load cached cookies
        - session.cookie_not_found (DEBUG): Cookie file does not exist at path
        - session.cookie_restored (DEBUG): Session cookies restored from path
        - session.cookie_chmod_failed (DEBUG): Could not chmod cookie file
        - session.rate_limit (DEBUG): 429 rate limit, retrying
        - session.http_error (DEBUG): Transient HTTP error, retrying
        - session.network_error (DEBUG): Network error, retrying
    See docs/logging.md for full guidelines.
"""

import html as html_mod
import json
import logging
import os
import random
import re
import sys
import time
from collections import Counter
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import TYPE_CHECKING
from urllib.parse import urlsplit

import requests

from festival_organizer import paths
from festival_organizer.normalization import (
    SUB_EVENT_WEEKEND,
    _artist_key,
    artist_slug_from_name,
    fix_mojibake,
    normalize_genre,
)
from festival_organizer.tracklists import canary
from festival_organizer.tracklists.page_cache import PageCache
from festival_organizer.tracklists.scoring import SearchResult

if TYPE_CHECKING:
    from bs4 import BeautifulSoup

logger = logging.getLogger(__name__)

USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64; rv:145.0) Gecko/20100101 Firefox/145.0"
)
BASE_URL = "https://www.1001tracklists.com"

# Artist href since the 2026 site redesign: /artist/{slug}/{leaf}.html, the
# leaf varying (tracklists.html on h1/profile links, tracks.html on track
# rows). Slugs are hyphenated and may contain '&' (matisse-&-sadko) or doubled
# hyphens (third--party). Id-prefixed /artist/{id}/{slug}/... hrefs do not
# match (the extra '/' breaks the leaf pattern); see _ARTIST_ID_HREF_RE.
_ARTIST_HREF_RE = re.compile(r"/artist/([^/]+)/[^/]+\.html$")

# Id-prefixed artist href, /artist/{id}/{slug}/tracks.html. 1001TL still uses
# it for the whole-credit slug it links artists without a page of their own to
# (see _is_whole_credit_slug); the pre-redesign site used it, ending in
# index.html, for every artist.
_ARTIST_ID_HREF_RE = re.compile(r"/artist/[^/]+/([^/]+)/")

# The artist's Spotify page as linked from their 1001TL profile. The site's own
# footer links open.spotify.com/user/1001tracklists, which this skips.
_SPOTIFY_ARTIST_HREF_RE = re.compile(
    r'href="https?://open\.spotify\.com/artist/([A-Za-z0-9]+)'
)

# Short pause between consecutive 1001TL requests inside one file's processing
# (page GET, per-source and per-DJ fetches). Keeps the post-selection burst
# modest without dominating wall-clock time on fresh caches. Between-files
# politeness is handled by the CLI orchestrator, not here, so this value is
# deliberately much smaller than the user-configurable tracklists.delay_seconds.
INTRA_REQUEST_DELAY = 2.0

_RATE_LIMITED = "Rate limited: solve captcha at 1001tracklists.com in your browser"


class TracklistError(Exception):
    """Base error for tracklist operations."""


class AuthenticationError(TracklistError):
    """Login failed or session expired."""


class RateLimitError(TracklistError):
    """Too many requests, captcha required."""


@dataclass
class Track:
    """A single track on a 1001TL tracklist.

    start_ms: chapter start in milliseconds
    raw_text: the visible track label, as exported by 1001TL (e.g. 'Artist - Title (Remix) [Label]')
    artist_slugs: 1001TL slugs for every linked artist on the track row, in link order
    artist_names: HTML display text for every linked artist, paired by index with artist_slugs
    title: track title portion only, without artist prefix or label brackets
    label: record label as plain text (e.g. "WALL"), empty if not listed
    genres: per-track <meta itemprop="genre"> values for this row
    is_overlay: True for concurrent ("con") rows that layer over a main
        (timed "w/" overlays and positionless component acappellas/samples)
    is_subcomponent: True for "tlpSubTog" rows (a mashup main's component
        breakdown); these are metadata contributors, never their own chapter
    qualifier: page-only annotation spans appended to the export text:
        span.trackStatus ("(ID Remix)") and span.trackEditData
        ("(Intro Edit)", "(Bad Girls)"), joined in document order
    cue_unset: True when the row's visible cue display div is empty, i.e.
        nobody has cued this row yet. The hidden cue_seconds input reads
        "0" in that case, indistinguishable from a genuine 00:00 cue,
        so the display div is the discriminator.
    label_full: every span.trackLabel on the row joined with "/", as the
        export renders multi-label rows. `label` keeps first-span-only
        semantics because CRATEDIGGER_TRACK_LABEL is written from it.
    pageless_slugs: the slugs in artist_slugs built from a name because 1001TL
        links that artist to the whole credit's page, having none of its own.
    duration_ms: the released track's length from <meta itemprop="duration">
        (ISO 8601, "PT5M8S"); 0 when 1001TL gives none. This is the release,
        not how long the DJ played it.
    track_id: the number in the address of the track's own page; empty when 1001TL
        has none, as for an unknown track. Every version of a song has its own.
    """

    start_ms: int
    raw_text: str
    artist_slugs: list[str]
    genres: list[str]
    artist_names: list[str] = field(default_factory=list)
    title: str = ""
    label: str = ""
    is_mashup: bool = False
    player: int = 0  # 1001TL "Player N" ordinal; 0 when no per-player marker
    is_overlay: bool = False
    is_subcomponent: bool = False
    qualifier: str = ""
    cue_unset: bool = False
    label_full: str = ""
    duration_ms: int = 0
    pageless_slugs: frozenset[str] = frozenset()
    track_id: str = ""


@dataclass
class PlayerInfo:
    """One YouTube source a tracklist is cued against.

    ordinal matches the "Player N" markers in the export and HTML (and the
    ytPlayer-block order they share). youtube_id is the source's YouTube id;
    duration_seconds is that video's length, used to match a downloaded file
    to its source. A single-source tracklist yields exactly one PlayerInfo
    (ordinal 1), so we can still capture/persist its source id; multi-source
    chaptering logic keys on ``len(players) >= 2``.
    """

    ordinal: int
    youtube_id: str
    duration_seconds: int


@dataclass
class TracklistExport:
    """Exported tracklist data."""

    lines: list[str]
    url: str
    title: str
    genres: list[str] = field(default_factory=list)
    dj_artists: list[tuple[str, str]] = field(default_factory=list)
    dj_artwork_url: str = ""
    stage_text: str = ""
    sources_by_type: dict[str, list[str]] = field(default_factory=dict)
    country: str = ""
    location: str = ""
    source_type: str = ""
    tracks: list[Track] = field(default_factory=list)
    date: str = ""
    players: list[PlayerInfo] = field(default_factory=list)


def top_genres_by_frequency(tracks: list["Track"], n: int = 5) -> list[str]:
    """Return the top-n most frequent per-track genres across the set.

    Each genre counts once per track it appears on (so a track tagged with
    three genres contributes one to each). Ties are broken by first-appearance
    order so the result is deterministic across runs.
    """
    counts: dict[str, int] = {}
    first_seen: dict[str, int] = {}
    idx = 0
    for track in tracks:
        for g in track.genres:
            if not g:
                continue
            if g not in counts:
                first_seen[g] = idx
                idx += 1
            counts[g] = counts.get(g, 0) + 1
    ordered = sorted(counts, key=lambda g: (-counts[g], first_seen[g]))
    return ordered[:n]


def split_artist_title(raw_text: str) -> tuple[str, str]:
    """Split a 1001TL ``"Artist - Title"`` row into ``(artist, title)``.

    The boundary is the FIRST ``" - "``. 1001TL titles frequently contain their
    own ``" - "`` (subtitles, ``- Extended Mix``, ``- Radio Edit``,
    ``... reimagined``), so splitting on the last separator spills title text
    into the artist field. Mashup acts are joined with ``" vs. "`` rather than
    ``" - "``, so the first separator is still the artist/title boundary for
    composites such as ``"A vs. B - Title (Mashup)"``. Both parts are stripped.
    With no ``" - "`` the artist is empty and the whole (stripped) text is the
    title (e.g. ``"ID"`` or a label-less acapella).
    """
    artist, sep, title = raw_text.partition(" - ")
    if not sep:
        return "", raw_text.strip()
    return artist.strip(), title.strip()


# Joining words between artists in a credit. Dropped from both sides when a
# slug is compared against a whole credit, because 1001TL's credit slugs keep
# some ("&", "vs.") and spell others differently ("+" becomes "and").
_CREDIT_CONNECTORS = frozenset(
    {"&", "and", "+", "vs", "vs.", "ft", "ft.", "feat", "feat.", "x"}
)


def _credit_key(text: str) -> str:
    """Match-key for a whole artist credit or a slug made from one."""
    words = re.split(r"[\s-]+", text.lower())
    return _artist_key(" ".join(w for w in words if w not in _CREDIT_CONNECTORS))


def _slug_matching_run(text: str, slug: str) -> str:
    """The shortest run of words in ``text`` that names ``slug``, or ``""``.

    1001TL can render more than the linked artist in one span: "Marlon
    Hoffstadt aka DJ Daddy Trance" is a single span linked only to
    ``dj-daddy-trance``. The words that match the slug are that artist's
    name. Returns ``""`` when the whole text already matches the slug (keep it
    as rendered) or when no run matches (a name 1001TL spells differently
    from its slug, such as ``Storm`` for ``storm-(de)``, is kept whole).
    """
    slug_key = _artist_key(slug)
    if not slug_key or _artist_key(text) == slug_key:
        return ""
    words = text.split()
    for size in range(1, len(words)):
        for start in range(len(words) - size + 1):
            run = " ".join(words[start : start + size])
            if _artist_key(run) == slug_key:
                return run
    return ""


# Keys of the words 1001TL's renderer splits a credit on, as they appear inside
# a slug's _artist_key ("&" becomes "and"; "Ricchi E Poveri" keeps its "e").
_JOINER_KEYS = ("and", "pres", "with", "und", "et", "vs", "x", "e", "y")


def _spells_slug(names: list[str], slug: str) -> bool:
    """True when ``names``, in order and joined by joining words, spell ``slug``.

    "Ricchi" + "Poveri" spell ``ricchi-e-poveri``; "Dick Dale" + "His
    Del-Tones" spell ``dick-dale-&-his-del-tones``. "Lauren Bennett" +
    "Goonrock" do not spell a whole-credit slug that also names LMFAO.
    """
    rest = _artist_key(slug)
    for i, name in enumerate(names):
        key = _artist_key(name)
        if not key:
            return False
        if i and not rest.startswith(key):
            joiner = next((j for j in _JOINER_KEYS if rest.startswith(j + key)), None)
            if joiner is None:
                return False
            rest = rest[len(joiner) :]
        if not rest.startswith(key):
            return False
        rest = rest[len(key) :]
    return rest == ""


def _resolve_row_artists(
    anchors: list[tuple[str, str]], credit: str
) -> tuple[list[str], list[str], frozenset[str]]:
    """Turn a row's ``(slug, name)`` anchors into aligned slug and name lists.

    1001TL's renderer splits a credit on joining words into separate names
    even when every part links to one page. When the distinct names linked to
    a page spell its slug, that page is one act ("Ricchi E Poveri"), named as
    the credit writes it. Otherwise a name linked to the row's whole-credit
    slug keeps its own name with a slug made from it. Repeats of a slug (an
    artist credited again for its own remix or mashup) keep the first. The
    third value holds the slugs made from a name.
    """
    names_by_slug: dict[str, list[str]] = {}
    for slug, name in anchors:
        group = names_by_slug.setdefault(slug, [])
        if name not in group:
            group.append(name)
    slugs: list[str] = []
    names: list[str] = []
    pageless: set[str] = set()
    for slug, name in anchors:
        group = names_by_slug[slug]
        if len(group) > 1 and _spells_slug(group, slug):
            start = credit.find(group[0])
            end = credit.find(group[-1], start + 1) if start >= 0 else -1
            name = (
                credit[start : end + len(group[-1])]
                if start >= 0 and end >= 0
                else " & ".join(group)
            )
        elif _is_whole_credit_slug(slug, name, credit):
            slug = artist_slug_from_name(name)
            pageless.add(slug)
        if slug in slugs:
            continue
        slugs.append(slug)
        names.append(name)
    return slugs, names, frozenset(pageless)


def _is_whole_credit_slug(slug: str, display: str, credit: str) -> bool:
    """True when an anchor's slug is the row's whole artist credit, not one artist.

    1001TL links an artist that has no page of its own to a slug built from
    the entire credit (``lmfao-&-lauren-bennett-&-goonrock-vs.-matisse-...``),
    on plain, mashup and component rows alike. The anchor's own visible name
    is then just one artist in that credit. An act whose visible name IS the
    whole credit (``Matisse & Sadko`` alone, or a combined ``A & B pres. C``
    act) keeps its slug: that page is the act's own.
    """
    if not credit or not display:
        return False
    credit_key = _credit_key(credit)
    return _credit_key(slug) == credit_key and _credit_key(display) != credit_key


def _parse_tracks(html) -> list["Track"]:
    """Extract chapter-aligned per-track rows from a 1001TL tracklist page.

    Accepts raw HTML or an already-parsed BeautifulSoup so export_tracklist
    can share one parse with the other tracklist-page parsers.

    Every row carrying a cue_seconds input is returned, flagged by row class
    so downstream overlay assembly can place it:
      - 'con' rows are concurrent overlays (Track.is_overlay). A non-zero cue
        is a timed "w/" overlay or mashup main; a zero cue is a positionless
        component (acappella/sample) that folds into its host.
      - 'tlpSubTog' rows are a mashup main's component breakdown
        (Track.is_subcomponent, always 'con' with cue 0). They are metadata
        contributors, linked to their parent mashup row by page order (they
        directly follow it), and never become chapters themselves.
    Returns Track objects in page order with start_ms taken from the row's
    cue_seconds input (float seconds * 1000).
    """
    soup = _to_soup(html)
    tracks: list[Track] = []
    # Multi-source pages interleave "Player N" headers (div.bItmH) between
    # track rows to mark which video the following rows are cued against.
    # Walk rows and headers in document order, tracking the current player
    # ordinal so each Track records the source it belongs to. Single-source
    # pages have no such headers, so every Track keeps player=0.
    current_player = 0
    player_re = re.compile(r"^Player (\d+)$")
    for el in soup.select("div.tlpItem, div.bItmH"):
        el_classes = set(_attr_classes(el))
        if "bItmH" in el_classes:
            m = player_re.match(el.get_text(strip=True))
            if m:
                current_player = int(m.group(1))
            continue
        row = el
        classes = el_classes
        # Main rows carry 'tlpTog'; mashup sub-component rows carry 'tlpSubTog'
        # instead (no 'tlpTog'). Accept both so sub-components are captured as
        # metadata contributors; everything else (non-track tlpItem markup) is
        # skipped.
        if "tlpTog" not in classes and "tlpSubTog" not in classes:
            continue
        cue_el = row.select_one("input[id$='_cue_seconds']")
        if cue_el is None:
            continue
        try:
            start_ms = int(float(_attr_str(cue_el, "value", "0")) * 1000)
        except ValueError:
            continue
        name_meta = row.select_one('meta[itemprop="name"]')
        raw_text = fix_mojibake(_attr_str(name_meta, "content")) if name_meta else ""
        if not raw_text:
            # Un-ID'd rows (e.g. "ID - ID") carry no itemprop="name" meta, so the
            # line above leaves raw_text empty. Recover the visible track text;
            # otherwise the row is silently blanked and assemble would drop the
            # chapter title (ID mains) or dangle a "vs." (folded ID overlays).
            raw_text = _visible_track_text(row)
        elif len(raw_text) >= _META_NAME_CAP:
            # 1001TL stores only the last _META_NAME_CAP characters, cutting a
            # long mashup credit mid-word at the front. The visible text is
            # whole; it differs only in case where 1001TL has since restyled a
            # name ("POPOF" for "Popof"). Anything else means the two are not
            # the same text, so the meta name stays.
            visible = _visible_track_text(row)
            if len(visible) > len(raw_text) and visible.casefold().endswith(
                raw_text.casefold()
            ):
                raw_text = visible
        genres = [
            normalize_genre(fix_mojibake(_attr_str(m, "content")))
            for m in row.select('meta[itemprop="genre"]')
            if _attr_str(m, "content")
        ]
        # Walk artist anchors in document order; capture (slug, display_name)
        # pairs. Display name is the stripped text of the nearest ancestor
        # <span class="notranslate"> that wraps the anchor.
        credit, _ = split_artist_title(raw_text)
        anchors: list[tuple[str, str]] = []
        for a in row.select("a[href^='/artist/']"):
            href = _attr_str(a, "href")
            m = _ARTIST_ID_HREF_RE.match(href) or _ARTIST_HREF_RE.match(href)
            if not m:
                continue
            slug = m.group(1)
            # Extract the per-artist display name. 1001TL renders three
            # distinct shapes around artist anchors and we handle each:
            #
            # 1. Primary artist (left side of track): the anchor lives inside
            #    <span class="tgHid spL"> inside <span class="notranslate
            #    blueTxt">NAME<tgHid/></span>. The walk-up below picks up
            #    "NAME" from that outer blueTxt wrapper.
            #
            # 2. Remix-credit artist (right side, inside parentheses): the
            #    anchor lives inside <span class="tgHid spR"> and the NAME
            #    is the preceding sibling <span class="blueTxt">NAME</span>.
            #    This path preserves casing and punctuation exactly (LAWTON,
            #    Kø:lab, Armin van Buuren with lowercase "van", etc.) rather
            #    than losing it to a slug-derived fallback.
            #
            # 3. Feature-prefix inline (e.g. " ft. Caroline Roxy<a/>"): the
            #    anchor is a direct child of a notranslate span whose text
            #    carries a feature prefix. Falls into the walk-up below; the
            #    ft./feat. prefix is stripped afterwards.
            #
            # Parenthetical credits where 1001TL wraps the anchor itself
            # inside a <span class="notranslate">( NAME Mashup )</span>
            # (Afrojack-as-mashup-credit) are rejected: the text is an edit
            # annotation, not a clean name. Slug-fallback wins in that case.
            display = ""
            parent_wrapper = a.parent
            wrapper_classes = _attr_classes(parent_wrapper)
            if (
                parent_wrapper is not None
                and "tgHid" in wrapper_classes
                and "spR" in wrapper_classes
            ):
                prev = parent_wrapper.previous_sibling
                while prev is not None and getattr(prev, "name", None) is None:
                    if str(prev).strip():
                        break
                    prev = prev.previous_sibling
                if (
                    prev is not None
                    and getattr(prev, "name", None) == "span"
                    and "blueTxt" in _attr_classes(prev)
                ):
                    display = prev.get_text(" ", strip=True)
            if not display:
                # Feature-credit members share one wrapper, e.g.
                #   <span class="notranslate"> ft. Ne-Yo<a/> &amp; Akon<a/></span>
                # The text node immediately before each anchor holds
                # "<connector> <name>" (" ft. Ne-Yo", " & Akon"). Pick the
                # SHORTEST trailing word-run whose key equals this anchor's slug
                # key, so the connector is excluded without a language-specific
                # connector list. Only fires on anchors with a preceding text
                # node: primary (spL) and remix (spR) anchors are the first child
                # of their wrapper (previous_sibling is None), so this leaves
                # them to the existing paths. The slug_key guard stops a junk run
                # from matching an empty-keyed slug.
                slug_key = _artist_key(slug)
                prev_text = a.previous_sibling
                if (
                    slug_key
                    and prev_text is not None
                    and getattr(prev_text, "name", None) is None
                ):
                    words = str(prev_text).split()
                    for k in range(1, len(words) + 1):
                        run = " ".join(words[-k:])
                        if _artist_key(run) == slug_key:
                            display = run
                            break
            if not display:
                parent = a
                for _ in range(4):
                    parent = parent.parent if parent else None
                    if parent is None:
                        break
                    parent_classes = _attr_classes(parent)
                    if (
                        "notranslate" in parent_classes
                        and "trackValue" not in parent_classes
                    ):
                        candidate = parent.get_text(" ", strip=True)
                        if not (candidate.startswith("(") and candidate.endswith(")")):
                            display = _slug_matching_run(candidate, slug) or candidate
                        break
            display = re.sub(
                r"^(ft\.?\s+|feat\.?\s+)", "", display, flags=re.IGNORECASE
            )
            if not display:
                display = slug.replace("-", " ").title()
            anchors.append((slug, fix_mojibake(display)))
        slugs, names, pageless_slugs = _resolve_row_artists(anchors, credit)
        # Title: the part after the FIRST " - " (see split_artist_title). 1001TL
        # titles can carry their own " - " (subtitles, remix suffixes), so the
        # first separator is the artist/title boundary, not the last.
        _, title = split_artist_title(raw_text)
        # Label: `label` keeps the first <span class="trackLabel"> only (it
        # feeds CRATEDIGGER_TRACK_LABEL); `label_full` joins every label span
        # the way the export renders multi-label rows. Some rows omit labels.
        label_texts = _label_span_texts(row)
        label = label_texts[0] if label_texts else ""
        label_full = "/".join(label_texts)
        # Export-only annotations: trackStatus carries un-ID remix status
        # ("(ID Remix)"), trackEditData carries editor notes ("(Intro
        # Edit)", "(Bad Girls)"). Neither reaches meta itemprop=name, but
        # the export appends both to the visible label text.
        qualifier = fix_mojibake(
            " ".join(
                s.get_text(" ", strip=True)
                for s in row.select("span.trackStatus, span.trackEditData")
                if s.get_text(strip=True)
            )
        )
        # cue_seconds defaults to "0" when nobody cued the row; the empty
        # visible display div is the only uncued signal. Fail open (False)
        # when the div is missing so markup drift keeps rows instead of
        # dropping them; the canary flags the drift.
        duration_meta = row.select_one('meta[itemprop="duration"]')
        duration_ms = (
            _iso_duration_ms(_attr_str(duration_meta, "content"))
            if duration_meta
            else 0
        )
        page_meta = row.select_one('meta[itemprop="url"]')
        page = _TRACK_HREF_RE.match(
            _attr_str(page_meta, "content") if page_meta else ""
        )
        cue_display = row.select_one("div[onclick*='toggleCue']")
        cue_unset = cue_display is not None and not cue_display.get_text(strip=True)
        tracks.append(
            Track(
                start_ms=start_ms,
                raw_text=raw_text,
                artist_slugs=slugs,
                genres=genres,
                artist_names=names,
                title=title,
                label=label,
                is_mashup="subPosTog" in classes,
                player=current_player,
                is_overlay="con" in classes,
                is_subcomponent="tlpSubTog" in classes,
                qualifier=qualifier,
                cue_unset=cue_unset,
                label_full=label_full,
                duration_ms=duration_ms,
                pageless_slugs=pageless_slugs,
                track_id=page.group(1) if page else "",
            )
        )
    return tracks


_TRACK_HREF_RE = re.compile(r"/track/([A-Za-z0-9]+)(?:/|$)")
_ISO_DURATION_RE = re.compile(r"^PT(?:(\d+)H)?(?:(\d+)M)?(?:(\d+)S)?$")


def _iso_duration_ms(value: str) -> int:
    """``PT1H2M3S`` -> milliseconds; 0 for anything else, including ``PT``."""
    m = _ISO_DURATION_RE.match(value.strip())
    if not m:
        return 0
    hours, minutes, seconds = (int(g) if g else 0 for g in m.groups())
    return ((hours * 60 + minutes) * 60 + seconds) * 1000


# 1001TL truncates meta itemprop="name" to this many characters, keeping the end.
_META_NAME_CAP = 255


def _visible_track_text(row) -> str:
    """A row's span.trackValue text in the meta-name form, or "" without one.

    The span renders inner padding such as "Title ( Remix )", collapsed here to
    "Title (Remix)" so it compares and reads like the meta name.
    """
    value_el = row.select_one("span.trackValue")
    if value_el is None:
        return ""
    text = re.sub(r"\s+", " ", value_el.get_text(" ", strip=True))
    text = text.replace("( ", "(").replace(" )", ")")
    text = text.replace("[ ", "[").replace(" ]", "]")
    return fix_mojibake(text.strip())


def _label_span_texts(row) -> list[str]:
    """Plain text of every span.trackLabel on a row, in document order.

    Nested icon <a> elements are dropped and the remaining text nodes are
    concatenated with no added separator: a space separator would insert a
    stray gap where the icon anchor sat ('KONTOR )' instead of 'KONTOR)').
    Whitespace already present in the markup is kept (collapsed to single
    spaces), because the export preserves it: a parent-label row reads
    'ARMIND (ARMADA)', not 'ARMIND(ARMADA)'.
    """
    from bs4 import BeautifulSoup

    texts: list[str] = []
    for span in row.select("span.trackLabel"):
        copy = BeautifulSoup(str(span), "html.parser").select_one("span.trackLabel")
        if copy is None:
            continue
        for sub in copy.select("a"):
            sub.decompose()
        text = fix_mojibake(re.sub(r"\s+", " ", copy.get_text()).strip())
        if text:
            texts.append(text)
    return texts


def _line_text(t: "Track") -> str:
    """Visible label text of a row as the export API rendered it."""
    text = t.raw_text
    if t.qualifier:
        text = f"{text} {t.qualifier}"
    if t.label_full:
        text = f"{text} [{t.label_full}]"
    return text


def _format_cue(ms: int) -> str:
    """Milliseconds to HH:MM:SS.mmm, the format parse_tracklist_lines eats."""
    total_s, millis = divmod(ms, 1000)
    hours, rem = divmod(total_s, 3600)
    minutes, seconds = divmod(rem, 60)
    return f"{hours:02d}:{minutes:02d}:{seconds:02d}.{millis:03d}"


def _synthesize_export_lines(tracks: list["Track"]) -> list[str]:
    """Rebuild export_data.php-format lines from parsed page tracks.

    Replaces the retired AJAX export call (1001TL put a 30/month quota on
    it in 2026-07). Validated against real exports on seven paired
    snapshots at timed-row parity: same player bucket, same second, same
    visible text. The rules below mirror the export exactly:

      - mains only (mashup mains included; overlays and tlpSubTog
        sub-components never appear as timed lines)
      - the document-first main is emitted at 00:00 even when uncued (a
        set's opening track implicitly starts at zero); every later
        uncued main is dropped, regardless of player
      - a fully uncued tracklist yields numbered lines so
        parse_tracklist_lines raises its "no timestamps yet" ValueError
      - "Player N" marker lines are emitted on ordinal transitions, but
        only when the page actually partitions the timeline (any
        Track.player != 0)
    """
    mains = [t for t in tracks if not t.is_overlay and not t.is_subcomponent]
    if not mains:
        return []
    if all(t.cue_unset for t in mains):
        return [f"{i + 1}. {_line_text(t)}" for i, t in enumerate(mains)]

    multi = any(t.player for t in mains)
    lines: list[str] = []
    prev_player = 0
    for i, t in enumerate(mains):
        if t.cue_unset and i > 0:
            continue
        if multi and t.player and t.player != prev_player:
            lines.append(f"Player {t.player}")
        prev_player = t.player
        start_ms = 0 if t.cue_unset else t.start_ms
        lines.append(f"[{_format_cue(start_ms)}] {_line_text(t)}")
    return lines


def _parse_players(html: str) -> list["PlayerInfo"]:
    """Build the ordered YouTube-source list from a tracklist page.

    Sources come from the per-video ``ytPlayer.idPlayer/duration`` JS blocks,
    which are present for single- AND multi-source pages (the media-tab
    elements only exist when there are 2+). Ordinal is block order, which
    matches the "Player N" markers in the export and HTML. Returns one
    PlayerInfo for a single-source page (so its id can still be persisted),
    and [] only when the page has no YouTube source at all (e.g. an
    audio-only tracklist).
    """
    blocks = re.findall(
        r'ytPlayer\.idPlayer\s*=\s*"([^"]+)";\s*ytPlayer\.cue\s*=\s*"[^"]*";'
        r'\s*ytPlayer\.source\s*=\s*"[^"]*";\s*ytPlayer\.duration\s*=\s*"(\d+)"',
        html,
    )
    return [
        PlayerInfo(ordinal=i, youtube_id=ytid, duration_seconds=int(dur))
        for i, (ytid, dur) in enumerate(blocks, start=1)
    ]


class TracklistSession:
    """Manages authenticated session with 1001tracklists.com."""

    def __init__(
        self,
        cookie_cache_path: Path | None = None,
        source_cache=None,
        dj_cache=None,
        page_cache: PageCache | None = None,
    ):
        self._cookie_path = (
            cookie_cache_path if cookie_cache_path is not None else paths.cookies_file()
        )
        self._source_cache = source_cache
        self._dj_cache = dj_cache
        self._page_cache = page_cache
        self._last_request_time: float = 0
        # Set once the site keeps refusing. It then wants a captcha, so asking again
        # cannot help and would only keep the block alive.
        self.rate_limited = False
        self._session = requests.Session()
        self._session.headers.update(
            {
                "User-Agent": USER_AGENT,
                "Accept-Language": "en-US,en;q=0.9",
            }
        )
        # Set when signing in again did not help either; no further requests then.
        self.signed_out = False
        self._credentials: tuple[str, str] | None = None
        # Requests to the site by the first part of the address.
        self.requests: Counter[str] = Counter()
        # (page_type, frozenset(missing)) pairs already reported at
        # WARNING this session. See _run_canary.
        self._canary_seen: set[tuple[str, frozenset[str]]] = set()

    def _run_canary(
        self, page_type: str, missing: list[str], url: str, *extras: str
    ) -> None:
        """Emit a WARNING when a scraped page is structurally broken.

        Dedupes by (page_type, frozenset(missing)) for the lifetime of
        this session so a bulk run over many pages with the same
        breakage emits one WARNING, not hundreds. Subsequent identical
        failures log at DEBUG so --debug still shows the full scope.
        """
        if not missing:
            return
        key = (page_type, frozenset(missing))
        if key in self._canary_seen:
            logger.debug(
                "identify.canary.suppressed: page_type=%s url=%s",
                page_type,
                url,
            )
            return
        self._canary_seen.add(key)
        extras_str = " ".join(extras)
        logger.warning(
            "identify.canary.warning: page_type=%s missing=%s url=%s detail=%s",
            page_type,
            missing,
            url,
            extras_str,
        )

    @property
    def last_request_time(self) -> float:
        """When the site was last asked for something, on the monotonic clock."""
        return self._last_request_time

    def throttle(self) -> None:
        """Short pause between consecutive 1001TL requests within one file.

        Every request goes through here, so the cascade for one file does not
        hit 1001TL as a single unbroken burst. Sleeps only the remainder of
        INTRA_REQUEST_DELAY since the last request; returns immediately if the
        previous request's network time already covered it.

        Between-files pacing is orchestrated by the CLI identify loop, not
        here, so this method stays intentionally short.
        """
        if self._last_request_time:
            elapsed = time.monotonic() - self._last_request_time
            remaining = INTRA_REQUEST_DELAY - elapsed
            if remaining > 0:
                time.sleep(remaining)

    def login(self, email: str, password: str) -> None:
        """Login or restore cached session. Raises AuthenticationError on failure.

        Restored cookies are taken as good without asking the site. The first page
        that shows otherwise makes export_tracklist sign in again.
        """
        self._credentials = (email, password)
        if not self._restore_cookies(email):
            self._sign_in(email, password)

    def _sign_in(self, email: str, password: str) -> None:
        # One attempt per session: when the next page is still a visitor's page,
        # another attempt would not change that.
        self._credentials = None

        # Visit site first to get initial cookies (guid)
        self._request("GET", f"{BASE_URL}/", signing_in=True)

        # Fresh login
        resp = self._request(
            "POST",
            f"{BASE_URL}/action/login.html",
            data={
                "email": email,
                "password": password,
                "referer": f"{BASE_URL}/",
            },
            signing_in=True,
        )

        if resp.status_code != 200:
            raise AuthenticationError(f"Login returned status {resp.status_code}")

        # Verify we got session cookies
        cookies = {c.name: c for c in self._session.cookies}
        if "sid" not in cookies or "uid" not in cookies:
            raise AuthenticationError("Login succeeded but missing session cookies")

        self._save_cookies(email)

    def search(self, query: str, year: str | None = None) -> list[SearchResult]:
        """Search 1001Tracklists for matching tracklists.

        Returns list of unscored SearchResult objects.
        """
        data = {
            "main_search": query,
            "search_selection": "9",
            "filterObject": "9",
            "orderby": "added",
        }

        if year:
            data["startDate"] = f"{year}-01-01"
            data["endDate"] = f"{year}-12-31"

        logger.debug(
            "identify.search.params: year=%s order=%s filter=%s",
            data.get("startDate", ""),
            data.get("orderby", ""),
            bool(data.get("filterObject")),
        )

        resp = self._request(
            "POST",
            f"{BASE_URL}/search/result.php",
            data=data,
            headers={"Referer": f"{BASE_URL}/search/"},
        )

        logger.debug(
            "identify.search.response: status=%d length=%d has_results=%s",
            resp.status_code,
            len(resp.text),
            "bItm" in resp.text,
        )

        self._run_canary(
            "search results",
            canary.check_search_results(resp.text),
            f"{BASE_URL}/search/result.php",
            f"(query='{query}')",
        )

        results = self._parse_search_results(resp.text)
        return results

    def fetch_tracklist_page(self, url: str, max_retries: int = 5) -> tuple[str, str]:
        """(address after redirects, html) of a tracklist page.

        When the session turns out to have ended, signs in again, once per session.
        The page returned can still be a visitor's page.
        """
        address, html = self._get_page(url, max_retries)
        if self._credentials and _is_signed_out(html, html):
            logger.info("session.expired: action=sign_in")
            self._session.cookies.clear()
            try:
                self._sign_in(*self._credentials)
            except RateLimitError:
                raise
            except TracklistError:
                self.signed_out = True
                raise
            address, html = self._get_page(url, max_retries)
        return address, html

    def _get_page(self, url: str, max_retries: int) -> tuple[str, str]:
        resp = self._request("GET", url, max_retries=max_retries)
        if resp.status_code >= 400:
            raise TracklistError(
                f"Tracklist page not available (status {resp.status_code})"
            )
        return resp.url, resp.text

    def export_tracklist(
        self,
        tracklist_id: str | None,
        full_url: str | None = None,
        on_progress: Callable[[str], None] | None = None,
        for_file: Path | None = None,
        refresh: bool = False,
    ) -> TracklistExport:
        """Fetch the tracklist page and derive all tracklist data from it.

        Lines are synthesized from the page's track rows in the retired
        export API's format, so downstream parsing is unchanged.

        If *on_progress* is provided it's invoked exactly once, after the
        tracklist page HTML has been parsed and the linked DJ list is known,
        before any per-DJ profile fetch. The message format is
        "Fetching tracklist ({N} DJs)".

        With *for_file*, a page fetched shortly before for another file is used
        instead of asking the site again, unless *refresh* is set.
        """
        # First fetch the tracklist page to get the actual URL
        page_url = full_url or f"{BASE_URL}/tracklist/{tracklist_id}/"
        stored = None
        if self._page_cache and for_file and tracklist_id and not refresh:
            stored = self._page_cache.get(tracklist_id, for_file)
        if stored:
            actual_url, page_html = stored
        else:
            actual_url, page_html = self.fetch_tracklist_page(page_url)

        # Parse the page once; all four tracklist-page parsers share this soup.
        page_soup = _to_soup(page_html)

        # Fail loudly instead of skipping file after file with empty chapters.
        if _is_signed_out(page_html, page_soup):
            self.signed_out = True
            raise AuthenticationError(
                "1001Tracklists session is not logged in; tracklist pages "
                "render without track data"
            )

        # Structural canary: flag up-front if 1001TL changed the markup
        # in ways that would silently drain data from the parsers below.
        missing = canary.check_tracklist_page(page_html)
        self._run_canary("tracklist page", missing, actual_url)

        # Tracklist lines come from the page itself. The AJAX export API
        # (/ajax/export_data.php) was retired here in 2026-07 when 1001TL
        # capped it at 30 calls/month; _synthesize_export_lines rebuilds
        # its timed rows exactly from the parsed rows.
        tracks = _parse_tracks(page_soup)
        lines = _synthesize_export_lines(tracks)

        # Only a sound page may stand in for a second file's own request.
        if (
            self._page_cache
            and for_file
            and tracklist_id
            and not stored
            and tracks
            and not missing
            and page_html.rstrip().endswith("</html>")
            and f"/tracklist/{tracklist_id}/" in actual_url
        ):
            self._page_cache.put(tracklist_id, for_file, actual_url, page_html)
        uncued_dropped = sum(
            1
            for t in tracks
            if t.cue_unset and not t.is_overlay and not t.is_subcomponent
        )
        logger.debug(
            "identify.lines.synthesized: tracks=%d lines=%d uncued=%d",
            len(tracks),
            len(lines),
            uncued_dropped,
        )

        # Extract title from first line or page
        title_match = re.search(r"<title>([^<]+)</title>", page_html)
        title = title_match.group(1).strip() if title_match else ""
        # Clean up common suffixes
        title = re.sub(r"\s*\|.*$", "", title)
        title = re.sub(r"\s*-\s*1001Tracklists$", "", title)
        title = _html_decode(title)

        # Normalize URL to short form
        short_url = f"{BASE_URL}/tracklist/{tracklist_id}/"

        # Extract enrichment metadata from page HTML
        genres = _extract_genres(page_soup)
        if genres:
            logger.info(
                "identify.export.genres: count=%d genres=%s",
                len(genres),
                "|".join(genres),
            )

        # Parse structured h1 for stage, source, and DJ artist metadata
        h1_el = page_soup.find("h1")
        stage_text = ""
        dj_artists: list[tuple[str, str]] = []
        dj_slugs: list[str] = []
        sources_by_type: dict[str, list[str]] = {}
        country = ""
        location = ""
        source_type_str = ""
        h1_date = ""
        if h1_el is not None:
            h1_info = _parse_h1_structure(h1_el.decode_contents())
            stage_text = h1_info["stage_text"]
            dj_artists = h1_info["dj_artists"]
            dj_slugs = h1_info["profile_slugs"]
            if h1_info.get("country"):
                country = h1_info["country"]
            if h1_info.get("location"):
                location = h1_info["location"]
            if h1_info.get("date"):
                h1_date = h1_info["date"]

            if h1_info["sources"] and self._source_cache:
                for sid, slug, display_name in h1_info["sources"]:
                    if not self._source_cache.get(sid):
                        info = self.fetch_source_info(sid, slug)
                        self._source_cache.put(sid, info)
                        logger.info(
                            'identify.cache.source: name="%s" type="%s" country=%s',
                            display_name,
                            info["type"],
                            info["country"],
                        )

                sources_by_type = self._source_cache.group_by_type(
                    [s[0] for s in h1_info["sources"]]
                )

                # Derive source_type from the primary source, and the country
                # too unless the h1 tail names one. A source's country is its
                # home country, but a touring edition filed under the main
                # source (Tomorrowland Thailand under the Belgian
                # "Tomorrowland") is only told apart by the h1 tail.
                h1_country = country
                for stype in (
                    "Open Air / Festival",
                    "Event Location",
                    "Club",
                    "Conference",
                    "Concert / Live Event",
                    "Event Promoter",
                ):
                    if stype in sources_by_type:
                        source_type_str = stype
                        for sid, _slug, _name in h1_info["sources"]:
                            cached = self._source_cache._data.get(sid)
                            if cached and cached.get("type") == stype:
                                country = h1_country or cached.get("country", "")
                                break
                        break

        # Fetch DJ profiles and populate cache (skip already-cached DJs)
        dj_artwork_url = ""
        dj_name_map = dict(dj_artists)
        if on_progress:
            on_progress(f"Fetching tracklist ({len(dj_slugs)} DJs)")
        for i, dj_slug in enumerate(dj_slugs):
            cached = self._dj_cache.get(dj_slug) if self._dj_cache else None
            if cached:
                profile = cached
            else:
                profile = self._fetch_dj_profile(dj_slug)
                if self._dj_cache:
                    display_name = dj_name_map.get(dj_slug, dj_slug)
                    entry = {"name": display_name, **profile}
                    self._dj_cache.put(dj_slug, entry)
                    logger.info(
                        'identify.cache.dj: slug=%s name="%s"', dj_slug, display_name
                    )
            if i == 0 and profile.get("artwork_url"):
                dj_artwork_url = profile["artwork_url"]
                logger.info("identify.export.dj_artwork: url=%s", dj_artwork_url)

        # Suppress the h1-derived location when a linked source already
        # carries authoritative location info (festival, venue, conference,
        # radio channel). The cached source entry wins in those cases.
        # Exception: a sub-event weekend designator ("Weekend 1") is NOT
        # redundant with the linked source; multi-weekend festivals repeat
        # artist and stage across weekends, so the designator must survive
        # into CRATEDIGGER_1001TL_LOCATION to disambiguate the sets.
        if any(
            t in sources_by_type for t in LOCATION_BEARING_TYPES
        ) and not SUB_EVENT_WEEKEND.fullmatch(location.strip()):
            location = ""

        players = _parse_players(page_html)

        return TracklistExport(
            lines=lines,
            url=short_url,
            title=title,
            genres=genres,
            dj_artists=dj_artists,
            dj_artwork_url=dj_artwork_url,
            stage_text=stage_text,
            sources_by_type=sources_by_type,
            country=country,
            location=location,
            source_type=source_type_str,
            tracks=tracks,
            date=h1_date,
            players=players,
        )

    def _request(
        self,
        method: str,
        url: str,
        data: dict | None = None,
        headers: dict | None = None,
        max_retries: int = 5,
        signing_in: bool = False,
    ) -> requests.Response:
        """Make HTTP request with retry logic and rate limit handling.

        A page that refuses is never returned: parsers would read it as an empty one,
        and that would end up in caches and tags. Only while *signing_in* is a
        challenge page accepted, since visitors without a session can get one.
        """
        if self.rate_limited:
            raise RateLimitError(_RATE_LIMITED)
        if self.signed_out:
            raise AuthenticationError("Not signed in to 1001Tracklists")
        self.throttle()
        for attempt in range(max_retries):
            kind = urlsplit(url).path.strip("/").split("/")[0] or "home"
            self.requests[kind] += 1
            try:
                self._last_request_time = time.monotonic()
                if method.upper() == "GET":
                    resp = self._session.get(url, headers=headers, timeout=30)
                else:
                    resp = self._session.post(
                        url, data=data, headers=headers, timeout=30
                    )

                # Every redirect was a request to the site as well.
                self.requests[kind] += len(getattr(resp, "history", ()))

                # Rate limit detection
                if reason := _refusal(resp, signing_in):
                    if attempt < max_retries - 1:
                        wait = 30
                        logger.debug(
                            "session.rate_limit: reason=%s page=%s retry=%d/%d wait=%.1fs",
                            reason,
                            kind,
                            attempt + 1,
                            max_retries,
                            wait,
                        )
                        time.sleep(wait)
                        continue
                    self.rate_limited = True
                    logger.info(
                        "session.refused: reason=%s page=%s requests=%d",
                        reason,
                        kind,
                        sum(self.requests.values()),
                    )
                    raise RateLimitError(_RATE_LIMITED)

                # Transient errors
                if resp.status_code >= 500:
                    if attempt < max_retries - 1:
                        wait = min(2**attempt + random.uniform(0, 3), 30)
                        logger.debug(
                            "session.http_error: status=%d retry=%d/%d wait=%.1fs",
                            resp.status_code,
                            attempt + 1,
                            max_retries,
                            wait,
                        )
                        time.sleep(wait)
                        continue
                    raise TracklistError(
                        f"Server error {resp.status_code} after {max_retries} attempts"
                    )

                # Force UTF-8 decoding for every 1001TL response. The server
                # serves UTF-8 but does not always include an explicit
                # charset= on Content-Type, which makes requests default to
                # ISO-8859-1 per RFC 7231. On Windows that default produces
                # mojibake in chapter titles and per-chapter tags.
                resp.encoding = "utf-8"
                self._last_request_time = time.monotonic()
                return resp

            except requests.RequestException as e:
                if attempt < max_retries - 1:
                    wait = min(2**attempt + random.uniform(0, 3), 30)
                    logger.debug(
                        'session.network_error: error="%s" retry=%d/%d wait=%.1fs',
                        e,
                        attempt + 1,
                        max_retries,
                        wait,
                    )
                    time.sleep(wait)
                    continue
                raise TracklistError(
                    f"Request failed after {max_retries} attempts: {e}"
                ) from e

        raise TracklistError("Request failed: max retries exceeded")

    def _parse_search_results(self, html: str) -> list[SearchResult]:
        """Parse search result HTML into SearchResult objects."""
        from bs4 import BeautifulSoup

        soup = BeautifulSoup(html, "html.parser")
        results: list[SearchResult] = []
        seen_ids: set[str] = set()

        for card in soup.select(".bItm:not(.bItmH)"):
            link = card.select_one('a[href^="/tracklist/"]')
            if link is None:
                continue
            href_raw = link.get("href", "")
            href = href_raw if isinstance(href_raw, str) else ""
            m = re.match(r"/tracklist/([^/]+)/", href)
            if not m:
                continue
            tl_id = m.group(1)
            title = _html_decode(link.get_text(strip=True))

            if tl_id in seen_ids:
                continue
            if title in ("Previous", "Next", "First", "Last"):
                continue
            seen_ids.add(tl_id)

            duration_mins = None
            dur_el = card.select_one('[title="play time"]')
            if dur_el is not None:
                dur_text = dur_el.get_text(" ", strip=True)
                duration_mins = _parse_duration_string(dur_text)

            date = None
            date_el = card.select_one('[title="tracklist date"]')
            if date_el is not None:
                date_str = date_el.get_text(" ", strip=True)
                date = _normalize_date(date_str)

            results.append(
                SearchResult(
                    id=tl_id,
                    title=title,
                    url=f"{BASE_URL}{href}",
                    duration_mins=duration_mins,
                    date=date,
                )
            )

        return results

    def fetch_source_info(self, source_id: str, slug: str) -> dict:
        """Fetch metadata from a /source/ page. Returns {name, slug, type, country}."""
        from bs4 import BeautifulSoup

        url = f"{BASE_URL}/source/{source_id}/{slug}/index.html"
        resp = self._request("GET", url, max_retries=2)
        self._run_canary(
            "source info",
            canary.check_source_info(resp.text),
            url,
            f"(source='{source_id}/{slug}')",
        )
        soup = BeautifulSoup(resp.text, "html.parser")

        type_el = soup.select_one("div.cRow > div.mtb5")
        source_type = type_el.get_text(strip=True) if type_el else ""

        flag_img = soup.select_one('img[src*="flags/"]')
        country = ""
        if flag_img is not None:
            alt = flag_img.get("alt", "")
            country = (alt if isinstance(alt, str) else "").strip()

        name_el = soup.select_one("div.h")
        if name_el:
            first_text = name_el.find(string=True, recursive=False)
            name = first_text.strip() if first_text else slug.replace("-", " ").title()
        else:
            name = slug.replace("-", " ").title()

        return {"name": name, "slug": slug, "type": source_type, "country": country}

    def fetch_event_logos(self, tracklist_url: str) -> list[tuple[str, str]]:
        """(event or venue name, image address) for the pages a tracklist links to."""
        from bs4 import BeautifulSoup

        # The address comes from a video's tags, so it can be anything.
        if not tracklist_url.startswith(f"{BASE_URL}/tracklist/"):
            return []
        _, page = self.fetch_tracklist_page(tracklist_url, max_retries=2)
        h1 = BeautifulSoup(page, "html.parser").find("h1")
        if h1 is None:
            return []
        found: list[tuple[str, str]] = []
        for sid, slug, name in _parse_h1_structure(h1.decode_contents())["sources"]:
            url = f"{BASE_URL}/source/{sid}/{slug}/index.html"
            logo = event_logo_url(self._request("GET", url, max_retries=2).text)
            if logo:
                found.append((name, logo))
        return found

    def _fetch_dj_profile(self, dj_slug: str) -> dict:
        """Fetch and parse an /artist/ profile page for artwork, aliases, and groups.

        New-form hyphenated slugs are canonical since the 2026 redesign. A
        legacy concatenated slug may 404 here; the except branch degrades to
        empty defaults, and after a re-identify pass all embedded slugs are
        new-form.

        Returns the _parse_dj_profile dict. On failure returns empty defaults.
        """
        empty = {
            "artwork_url": "",
            "spotify_url": "",
            "aliases": [],
            "member_of": [],
            "members": [],
        }
        url = f"{BASE_URL}/artist/{dj_slug}/tracklists.html"
        try:
            resp = self._request("GET", url, max_retries=2)
            self._run_canary(
                "DJ profile",
                canary.check_dj_profile(resp.text),
                url,
                f"(slug='{dj_slug}')",
            )
            return _parse_dj_profile(resp.text)
        except (RateLimitError, AuthenticationError):
            # The caller stores what it gets for months; empty is not the truth here.
            raise
        except TracklistError:
            logger.debug("identify.dj.fetch_failed: slug=%s", dj_slug)
        return empty

    def _save_cookies(self, email: str) -> None:
        """Save session cookies to cache file."""
        try:
            cookies_list = []
            for cookie in self._session.cookies:
                cookies_list.append(
                    {
                        "Name": cookie.name,
                        "Value": cookie.value,
                        "Domain": cookie.domain,
                        "Path": cookie.path,
                        "Expires": cookie.expires,
                    }
                )

            cache = {
                "Email": email,
                "Timestamp": time.strftime("%Y-%m-%dT%H:%M:%S.000Z", time.gmtime()),
                "Cookies": cookies_list,
            }

            paths.ensure_parent(self._cookie_path)
            self._cookie_path.write_text(json.dumps(cache, indent=2), encoding="utf-8")
            # Lock cookie file to owner read/write. Contains live 1001TL session tokens.
            if sys.platform != "win32":
                try:
                    os.chmod(self._cookie_path, 0o600)
                except OSError as exc:
                    logger.debug('session.cookie_chmod_failed: error="%s"', exc)
        except (OSError, TypeError) as e:
            logger.debug('session.cookie_save_failed: error="%s"', e)

    def _restore_cookies(self, email: str) -> bool:
        """Restore cookies from cache. Returns True if cache was valid."""
        try:
            if not self._cookie_path.exists():
                logger.debug("session.cookie_not_found: path=%s", self._cookie_path)
                return False

            cache = json.loads(self._cookie_path.read_text(encoding="utf-8"))

            if cache.get("Email") != email:
                return False

            # Check expiration
            for cookie_data in cache.get("Cookies", []):
                expires = cookie_data.get("Expires")
                if (
                    expires
                    and isinstance(expires, int | float)
                    and time.time() > expires
                ):
                    return False

            # Restore cookies
            for cookie_data in cache.get("Cookies", []):
                self._session.cookies.set(
                    cookie_data["Name"],
                    cookie_data["Value"],
                    domain=cookie_data.get("Domain", ""),
                    path=cookie_data.get("Path", "/"),
                )

            # Verify required cookies exist
            names = {c.name for c in self._session.cookies}
            valid = "sid" in names and "uid" in names
            if valid:
                logger.debug("session.cookie_restored: path=%s", self._cookie_path)
            return valid

        except (OSError, json.JSONDecodeError, KeyError, TypeError) as e:
            logger.debug('session.cookie_restore_failed: error="%s"', e)
            return False


LOCATION_BEARING_TYPES: tuple[str, ...] = (
    "Open Air / Festival",
    "Event Location",
    "Club",
    "Conference",
    "Radio Channel",
)
"""Source types that carry authoritative location information. When any of
these appears in sources_by_type, the h1-derived location string is
suppressed because the source cache entry is the canonical source."""


_H1_FALLBACK_COUNTRIES: frozenset[str] = frozenset(
    {
        "United States",
        "USA",
        "United Kingdom",
        "UK",
        "Netherlands",
        "Germany",
        "Belgium",
        "Spain",
        "France",
        "Italy",
        "Portugal",
        "Switzerland",
        "Austria",
        "Poland",
        "Czech Republic",
        "Hungary",
        "Romania",
        "Bulgaria",
        "Greece",
        "Turkey",
        "Sweden",
        "Norway",
        "Denmark",
        "Finland",
        "Iceland",
        "Ireland",
        "Croatia",
        "Serbia",
        "Slovenia",
        "Slovakia",
        "Ukraine",
        "Russia",
        "Australia",
        "New Zealand",
        "Japan",
        "South Korea",
        "China",
        "India",
        "Thailand",
        "Vietnam",
        "Indonesia",
        "Singapore",
        "Malaysia",
        "Philippines",
        "Canada",
        "Mexico",
        "Brazil",
        "Argentina",
        "Chile",
        "Colombia",
        "Peru",
        "Uruguay",
        "Ecuador",
        "Venezuela",
        "South Africa",
        "Egypt",
        "Morocco",
        "United Arab Emirates",
        "UAE",
        "Israel",
        "Lebanon",
        "Saudi Arabia",
    }
)


def _parse_h1_structure(h1_html: str) -> dict:
    """Parse the structured <h1> content from a tracklist page.

    Returns dict with:
        dj_artists: list of (slug, display_name) tuples from the artist links
            before @. A credit printed as plain text (an act with no artist
            page) is one artist with a slug made from its name.
        profile_slugs: the dj_artists slugs that have an artist page to fetch
        stage_text: str, plain text between @ and first /source/ link
        sources: list of (id, slug, display_name) tuples from /source/ links
        country: str, country parsed from the trailing tail of the h1 (the
            text after the last /source/ link, or the whole post-@ string
            when no source links are present). Empty when the tail does not
            end in a known country name.
        location: str, the remaining middle text from the tail after
            country and trailing ISO date are stripped. Empty when the tail
            carries nothing other than country + date.
        date: str, ISO date (YYYY-MM-DD) captured from the trailing tail of
            the h1. Empty when the tail carries no date. Used as a fallback
            event-date source when the search-results "tracklist date" field
            is missing.
    """
    result: dict = {
        "stage_text": "",
        "sources": [],
        "dj_artists": [],
        "profile_slugs": [],
        "country": "",
        "location": "",
        "date": "",
    }

    if "@" not in h1_html:
        return result

    before_at, after_at = h1_html.split("@", 1)

    from bs4 import BeautifulSoup

    # DJ anchors in the before-@ fragment. The 2026 redesign moved DJ links
    # from /dj/{slug}/index.html to /artist/{slug}/tracklists.html; accept
    # both so cached/legacy pages keep parsing.
    before_soup = BeautifulSoup(before_at, "html.parser")
    for a in before_soup.select('a[href^="/dj/"], a[href^="/artist/"]'):
        href_raw = a.get("href", "")
        href = href_raw if isinstance(href_raw, str) else ""
        m = re.match(r"/dj/([^/]+)/", href) or _ARTIST_HREF_RE.match(href)
        if not m:
            continue
        result["dj_artists"].append((m.group(1), _html_decode(a.get_text(strip=True))))
    result["profile_slugs"] = [slug for slug, _name in result["dj_artists"]]

    # Only a credit without any link counts as plain text: links of an unknown
    # form mean the markup changed, which the canary reports. The text is never
    # split, since nothing tells "A & B" the duo from two artists.
    if before_soup.find("a") is None:
        credit = " ".join(before_soup.get_text().split())
        if credit:
            result["dj_artists"].append((artist_slug_from_name(credit), credit))

    # Source anchors in the after-@ fragment. BS4 gives us the data; a
    # lenient quote-style-agnostic regex over the raw after_at string
    # gives us the character offsets the tail/stage algorithm needs.
    after_soup = BeautifulSoup(after_at, "html.parser")
    sources: list[tuple[str, str, str]] = []
    for a in after_soup.select('a[href^="/source/"]'):
        href_raw = a.get("href", "")
        href = href_raw if isinstance(href_raw, str) else ""
        m = re.match(r"/source/([^/]+)/([^/]+)/", href)
        if not m:
            continue
        sources.append((m.group(1), m.group(2), _html_decode(a.get_text(strip=True))))
    result["sources"] = sources

    source_matches = list(
        re.finditer(
            r'<a[^>]*href=["\']/source/[^/"\']+/[^/"\']+/[^"\']*["\'][^>]*>[^<]+</a>',
            after_at,
        )
    )

    first_source = source_matches[0] if source_matches else None
    plain = after_at[: first_source.start()] if first_source else after_at

    plain = re.sub(r"<[^>]+>", "", plain).strip().rstrip(",").strip()

    if not plain and first_source:
        # The first content after @ is a source link (e.g. "Resistance").
        # The stage may be that source + trailing text before the next comma
        # (e.g. "Resistance Megastructure"). Strip all tags from after_at,
        # take the first comma-delimited segment, and check whether it
        # differs from any bare source display name. If it does, the source
        # link is part of a compound stage name.
        all_text = re.sub(r"<[^>]+>", "", after_at).strip()
        first_segment = all_text.split(",")[0].strip()
        source_names = {s[2] for s in sources}
        if first_segment and first_segment not in source_names:
            plain = first_segment

    # Tail parsing: text after the last /source/ link (or the full post-@
    # text when no source links are present). Strip HTML, a leading comma
    # left by the preceding link, and a trailing ISO date. If the final
    # comma-segment is a known country, lift it into result["country"];
    # whatever remains is result["location"].
    tail_raw = after_at[source_matches[-1].end() :] if source_matches else after_at

    tail = re.sub(r"<[^>]+>", "", tail_raw)
    tail = tail.lstrip().lstrip(",").strip()
    date_match = re.search(r"(\d{4}-\d{2}-\d{2})\s*$", tail)
    if date_match:
        result["date"] = date_match.group(1)
    tail = re.sub(r"[,\s]*\d{4}-\d{2}-\d{2}\s*$", "", tail).strip()

    if "," in tail:
        head, _, last = tail.rpartition(",")
        last = last.strip()
        if last in _H1_FALLBACK_COUNTRIES:
            result["country"] = last
            tail = head.strip().rstrip(",").strip()
    elif tail in _H1_FALLBACK_COUNTRIES:
        result["country"] = tail
        tail = ""

    result["location"] = _html_decode(tail)

    if not source_matches:
        plain = ""

    result["stage_text"] = _html_decode(plain)

    return result


def _extract_genres(html) -> list[str]:
    """Extract genres from itemprop="genre" structured data on the page.

    Accepts raw HTML or an already-parsed BeautifulSoup so export_tracklist
    can share one parse with the other tracklist-page parsers.

    1001TL embeds genre metadata as <meta itemprop="genre" content="..."> tags:
    one tracklist-level genre (near numTracks), plus per-track genres.
    """
    soup = _to_soup(html)
    seen: set[str] = set()
    genres: list[str] = []
    for meta in soup.select('meta[itemprop="genre"]'):
        content = _attr_str(meta, "content")
        if not content:
            continue
        genre = _html_decode(content)
        lower = genre.lower()
        if lower in seen or lower == "tracklist":
            continue
        seen.add(lower)
        genres.append(genre)
    return genres


def _parse_dj_profile(html: str) -> dict:
    """Parse a DJ profile page HTML for artwork, aliases, and group memberships.

    Returns dict with:
        artwork_url: str, og:image URL (empty if placeholder)
        spotify_url: str, the artist's Spotify page (empty if none or ambiguous)
        aliases: list of {"slug": str, "name": str}
        member_of: list of {"slug": str, "name": str}
        members: list of {"slug": str, "name": str} (the group's lineup)
    """
    from bs4 import BeautifulSoup

    soup = BeautifulSoup(html, "html.parser")

    artwork_url = ""
    og = soup.select_one('meta[property="og:image"]')
    if og is not None:
        content = og.get("content", "")
        url = content if isinstance(content, str) else ""
        if (
            url
            and "/images/static/" not in url
            and "logo" not in url.lower()
            and "default" not in url
        ):
            artwork_url = _maximize_artwork_url(url)

    def _extract_section(section_header: str) -> list[dict]:
        """Collect artist links (legacy /dj/ or new /artist/ hrefs) from the
        siblings between this section's <div class="h">HEADER</div> and the
        next <div class="h">, which frames every section on the profile
        page."""
        header = None
        for h in soup.select("div.h"):
            if h.get_text(strip=True) == section_header:
                header = h
                break
        if header is None:
            return []
        entries: list[dict] = []
        seen: set[str] = set()
        for sib in header.find_next_siblings():
            if getattr(sib, "name", None) == "div" and "h" in (sib.get("class") or []):
                break
            for a in sib.select('a[href^="/dj/"], a[href^="/artist/"]'):
                href_raw = a.get("href", "")
                href = href_raw if isinstance(href_raw, str) else ""
                m = re.match(r"/dj/([^/]+)/index\.html", href) or _ARTIST_HREF_RE.match(
                    href
                )
                if not m:
                    continue
                slug = m.group(1)
                if slug in seen:
                    continue
                seen.add(slug)
                entries.append(
                    {
                        "slug": slug,
                        "name": _html_decode(a.get_text(strip=True)),
                    }
                )
        return entries

    def _first_nonempty(*headers: str) -> list[dict]:
        """Try each section header in order; the 2026 redesign renamed
        "Member Of" to "Member Of Projects" and "Group Members" to
        "Project Members", while archived /dj/ pages keep the old names."""
        for h in headers:
            entries = _extract_section(h)
            if entries:
                return entries
        return []

    # Two different Spotify artists on one profile leave no telling which is the
    # artist's own, so neither is used.
    spotify_ids = set(_SPOTIFY_ARTIST_HREF_RE.findall(html))
    spotify_url = (
        f"https://open.spotify.com/artist/{spotify_ids.pop()}"
        if len(spotify_ids) == 1
        else ""
    )

    return {
        "artwork_url": artwork_url,
        "spotify_url": spotify_url,
        "aliases": _extract_section("Aliases"),
        "member_of": _first_nonempty("Member Of Projects", "Member Of"),
        "members": _first_nonempty("Project Members", "Group Members"),
    }


def _extract_profile_slugs(html) -> list[str]:
    """Return the slugs of the credited DJs that have an artist page.

    Reads the h1 only: track rows link featured artists with the same
    tracklists.html leaf, so a page-wide search would promote them to DJs.
    """
    h1_el = _to_soup(html).find("h1")
    if h1_el is None:
        return []
    return _parse_h1_structure(h1_el.decode_contents())["profile_slugs"]


def _to_soup(value):
    """Return a BeautifulSoup for the given value.

    Accepts a raw HTML string or an already-parsed BeautifulSoup. When
    called with a soup, returns it unchanged so the tracklist-page
    parsers can share one parse across export_tracklist without paying
    the cost of reparsing 200 KB of HTML per parser.
    """
    from bs4 import BeautifulSoup

    if isinstance(value, str):
        return BeautifulSoup(value, "html.parser")
    return value


def _attr_str(el, name: str, default: str = "") -> str:
    """Read a single HTML attribute as a string.

    BeautifulSoup attribute access returns ``str | list[str] | None`` (a
    multi-valued attribute yields a list). This collapses that to a single
    string: lists are space-joined, missing attributes return *default*.
    """
    if el is None or not hasattr(el, "get"):
        return default
    value = el.get(name)
    if value is None:
        return default
    if isinstance(value, list):
        return " ".join(value)
    return value


def _attr_classes(el) -> list[str]:
    """Read an element's ``class`` attribute as a list of class names."""
    if el is None or not hasattr(el, "get"):
        return []
    value = el.get("class")
    if value is None:
        return []
    if isinstance(value, list):
        return value
    return value.split()


def _maximize_artwork_url(url: str) -> str:
    """Rewrite artwork URL to request the highest available resolution."""
    if not url:
        return url
    # SoundCloud: -t500x500.jpg -> -original.jpg (true source)
    if "sndcdn.com" in url:
        return re.sub(r"-t\d+x\d+\.", "-original.", url)
    # Squarespace: strip ?format=NNNw to get original
    if "squarespace-cdn.com" in url:
        return re.sub(r"\?format=\d+w$", "", url)
    return url


def event_logo_url(html: str) -> str:
    """Main image of a /source/ page; "" for the site's own placeholder."""
    from bs4 import BeautifulSoup

    el = BeautifulSoup(html, "html.parser").select_one('meta[property="og:image"]')
    url = str(el.get("content") or "") if el else ""
    return "" if "/images/static/" in url else url


def _is_signed_out(page_html: str, page: "str | BeautifulSoup") -> bool:
    """Whether a tracklist page was rendered for a visitor; *page* may be parsed.

    A visitor gets a page shell with no track rows at all. Every page for a signed-in
    user carries a logout link.
    """
    return (
        "logout.html" not in page_html
        and _to_soup(page).select_one("div.tlpItem.tlpTog") is None
    )


def _is_challenge(text: str) -> bool:
    """Whether this is the "Please wait, you will be forwarded" page."""
    return "you will be forwarded" in text and bool(canary.check_challenge_page(text))


def _refusal(resp: requests.Response, signing_in: bool) -> str:
    """Why this answer counts as a refusal; empty when it is a normal page."""
    if resp.status_code in (403, 429):
        return f"status_{resp.status_code}"
    if _is_rate_limited(resp.text):
        return "too_many_requests_page"
    if not signing_in and _is_challenge(resp.text):
        return "forwarding_page"
    return ""


def _is_rate_limited(text: str) -> bool:
    """Check response body for rate limit indicators."""
    lower = text.lower()
    return "sent too many requests" in lower or "captcha to unblock" in lower


def _parse_duration_string(dur_str: str | None) -> int | None:
    """Parse "1h 15m" or "58m" to minutes."""
    if not dur_str or not dur_str.strip():
        return None
    total = 0
    h_match = re.search(r"(\d+)h", dur_str)
    m_match = re.search(r"(\d+)m", dur_str)
    if h_match:
        total += int(h_match.group(1)) * 60
    if m_match:
        total += int(m_match.group(1))
    return total if total > 0 else None


def _html_decode(text: str) -> str:
    """Decode HTML entities (named, numeric, and hex)."""
    return html_mod.unescape(text)


def _normalize_date(date_str: str) -> str | None:
    """Try to normalize a date string to YYYY-MM-DD."""
    # Already in YYYY-MM-DD format
    if re.match(r"^\d{4}-\d{2}-\d{2}$", date_str):
        return date_str
    # Try common formats
    import datetime

    for fmt in ("%b %d, %Y", "%B %d, %Y", "%d %b %Y", "%d %B %Y", "%Y-%m-%d"):
        try:
            dt = datetime.datetime.strptime(date_str.strip(), fmt)
            return dt.strftime("%Y-%m-%d")
        except ValueError:
            continue
    return None
