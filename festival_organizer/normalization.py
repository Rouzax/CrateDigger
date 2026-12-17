"""Text normalization: filename safety, scene tag stripping, alias resolution."""

import re
import unicodedata

import ftfy

# Characters illegal in Windows filenames
ILLEGAL_CHARS = re.compile(r'[<>:"/\\|?*\x00-\x1f]')

# Unicode characters that look like slashes but aren't (e.g. KI⧸KI)
UNICODE_SLASHES = re.compile(r"[\u2044\u2215\u29F8\u29F9\uFF0F]")

# Fullwidth pipe ｜ (U+FF5C) used in YouTube titles as separator
FULLWIDTH_PIPE = re.compile(r"\uFF5C")

# Fullwidth colon ： (U+FF1A) used in YouTube filenames where : is illegal
FULLWIDTH_COLON = re.compile(r"\uFF1A")

# Sub-event weekend designator ("Weekend 1") used by multi-weekend festivals
# (Tomorrowland, Coachella). Shared by the 1001TL location-suppression rule
# (api.py) and the WE<n> set_title derivation (parsers.weekend_set_title) so
# both layers agree on what counts as a weekend designator.
SUB_EVENT_WEEKEND = re.compile(r"weekend\s+(\d+)", re.IGNORECASE)

# Scene-release technical tags
SCENE_TAGS = re.compile(
    r"\b("
    r"1080[pi]|720[pi]|2160[pi]|4K|UHD|"
    r"HDTV|PDTV|WEB-?DL|WEBRip|BluRay|Blu-?Ray|BDRip|DVDRip|"
    r"x264|x265|H[\.\s]?264|H[\.\s]?265|HEVC|AVC|VP9|AV1|"
    r"AAC|AC3|EAC3|E-AC-3|DTS|TrueHD|Atmos|DDP?\d?[\.\s]\d|FLAC|Opus|"
    r"AMZN|NF|PROPER|REPACK|REMUX|"
    r"[A-Z0-9]+-[A-Z]{2,}[A-Z0-9]*"
    r")\b",
    re.IGNORECASE,
)

# YouTube video ID: [xCvaCI5GN1g]
YT_ID_PATTERN = re.compile(r"\s*\[([A-Za-z0-9_-]{11})\]\s*")

# Noise words to strip from filenames
NOISE_WORDS = re.compile(
    r"\b(Full\s+Set|Live\s+Set|Full\s+DJ\s+Set|DJ\s+Set|Official|"
    r"HD|HQ|4K\s+HD|Preview|US\s+Debut|Hardstyle\s+Exclusive|"
    r"Live\s+From|"
    r"LIVE(?=\s+[@|]|\s*$))\b",
    re.IGNORECASE,
)


def fix_mojibake(text: str) -> str:
    """Fix Latin-1/cp1252 mojibake and other encoding issues in tag values.

    Idempotent: calling on already-clean text returns it unchanged. Safe on
    empty strings and non-Latin text. Applied at every external read boundary
    (mkvextract XML, ffprobe JSON) so downstream code always sees
    proper Unicode.

    Example: "KÃ¶lsch" -> "Kölsch", "Ã©dition" -> "édition".
    """
    if not text:
        return text
    return ftfy.fix_text(text)


_GENRE_SLASH = re.compile(r"\s*/\s*")


def normalize_genre(genre: str) -> str:
    """Normalize spacing in a genre label to a compact slash form.

    1001Tracklists emits compound genre labels with inconsistent spacing around
    the slash ("Melodic House/Techno" vs "Dance / Electro Pop"). Collapse any
    surrounding whitespace so the slash form is uniform ("Dance/Electro Pop").
    The slash is preserved: these are single genre labels, not two genres to
    split. Idempotent; safe on empty strings and slash-free genres.
    """
    if not genre:
        return genre
    return _GENRE_SLASH.sub("/", genre).strip()


def strip_diacritics(text: str) -> str:
    """Remove diacritics for fuzzy matching. 'Tiesto' matches 'Tiësto'."""
    nfkd = unicodedata.normalize("NFD", text)
    return "".join(c for c in nfkd if not unicodedata.combining(c))


def slugify(name: str) -> str:
    """Legacy /dj/-era 1001TL slug from a display name: ASCII-fold, '&'->'and', keep [a-z0-9].

    Mirrors how 1001TL formed /dj/<slug>/ before the 2026 redesign
    (lowercase, ampersand expanded, punctuation dropped). The site now
    serves hyphenated /artist/ slugs that are taken verbatim from hrefs,
    but this function remains the deterministic fallback cache key for
    artists with no embedded slug, so pre-redesign cache folders stay
    reachable, and it still normalises display names when matching them
    to cached slugs. TrackSplit must keep an identical implementation.
    """
    folded = strip_diacritics(name).lower()
    folded = folded.replace("&", "and")
    return re.sub(r"[^a-z0-9]", "", folded)


# Letters Unicode NFD does not decompose to ASCII, with the transliteration
# 1001TL applies when forming /artist/ slugs. Confirmed across real sets:
# Ø/ø -> o ("MARTEN HØRGER" -> "...horger...", "ZALEØN" -> "zaleon"). NFD alone
# DROPS these (giving "hrger"/"zalen"), so they need an explicit map. The rest
# are standard transliterations; if 1001TL ever differs the row just falls back.
_ARTIST_TRANSLIT = str.maketrans(
    {
        "ø": "o",
        "Ø": "o",
        "ł": "l",
        "Ł": "l",
        "đ": "d",
        "Đ": "d",
        "ı": "i",
        "æ": "ae",
        "Æ": "ae",
        "œ": "oe",
        "Œ": "oe",
        "ß": "ss",
    }
)

_ARTIST_DISAMBIG = re.compile(r"\s*\([^)]*\)\s*$")


def _artist_key(text: str) -> str:
    """Normalized match-key for reconciling a rendered artist name against its
    1001TL /artist/ href slug.

    This is intentionally NOT :func:`slugify` and must stay separate. ``slugify``
    mirrors the retired /dj/ slug form (and TrackSplit keeps a byte-identical
    copy of it), whereas ``_artist_key`` adds the expansions 1001TL applies to
    /artist/ slugs that ``slugify`` omits, so the display text of a
    feature-credit member can be matched to its anchor slug. Hyphens are
    stripped by the final character filter on both sides, so the key is
    indifferent to the 2026 switch to hyphenated slugs:

    - explicit transliteration for letters NFD drops (``HØRGER`` -> ``horger``;
      ``slugify``/``strip_diacritics`` use NFD and would give ``hrger``);
    - 1001TL's letter expansions ``&`` -> ``and``, ``/`` -> ``slash``,
      ``$`` -> ``s`` (``W&W`` -> ``wandw``, ``AC/DC`` -> ``acslashdc``,
      ``A$AP`` -> ``asap``);
    - a trailing ``(XX)`` disambiguator is stripped (``Omnya (IL)`` -> ``omnya``).

    Applied to BOTH the candidate name and the slug, then all remaining
    non-``[a-z0-9]`` is dropped. Returns ``""`` for empty/punctuation-only input.
    """
    s = _ARTIST_DISAMBIG.sub("", text)
    s = s.translate(_ARTIST_TRANSLIT)
    s = strip_diacritics(s).lower()
    s = s.replace("&", "and").replace("/", "slash").replace("$", "s")
    return re.sub(r"[^a-z0-9]", "", s)


# Path separators, characters Windows rejects in a file name, and the pipe that
# separates entries in the slug tags.
_SLUG_UNSAFE = re.compile(r'[\\/:*?"<>|\x00-\x1f]')


def artist_slug_from_name(name: str) -> str:
    """Build a 1001TL-style /artist/ slug from a display name.

    Mirrors the 2026 slug form: transliterated, diacritics folded, lowercased,
    whitespace runs turned into single hyphens, punctuation such as ``&`` and
    ``.`` kept (``Matisse & Sadko`` -> ``matisse-&-sadko``, ``Arsnøvä`` ->
    ``arsnova``). Characters that cannot be part of a folder name or a
    pipe-separated tag entry become hyphens (``AC/DC`` -> ``ac-dc``). Only used for
    an artist 1001TL gives no page of its own, so there is no real slug to
    prefer.
    """
    s = strip_diacritics(name.translate(_ARTIST_TRANSLIT)).lower()
    return _SLUG_UNSAFE.sub("-", re.sub(r"\s+", "-", s.strip()))


def folder_slug(slug: str) -> str:
    """Make a 1001TL slug safe as a single directory name.

    Windows silently strips trailing dots/spaces, so a slug like 'fredagain..'
    must become the folder 'fredagain'. A real slug needs nothing else, but
    slugs are also read back from file tags, so separators are replaced to keep
    the folder inside its parent.
    """
    return _SLUG_UNSAFE.sub("-", slug).rstrip(" .")


def normalize_pipes(text: str) -> str:
    """Normalize fullwidth pipe (U+FF5C) to regular pipe.

    YouTube titles from official festival channels use fullwidth pipes
    as separators (e.g. "Alesso WE2 ｜ Tomorrowland 2024").
    """
    return FULLWIDTH_PIPE.sub("|", text)


def normalize_colons(text: str) -> str:
    """Replace fullwidth colon (U+FF1A) with a space.

    YouTube filenames replace : with ： for filesystem safety.
    We use space (not colon) because colons in search queries add noise.
    """
    return FULLWIDTH_COLON.sub(" ", text)


def safe_filename(name: str) -> str:
    """Make a string safe for use as a Windows filename component."""
    name = UNICODE_SLASHES.sub("", name)
    name = ILLEGAL_CHARS.sub("", name)
    name = re.sub(r"\s+", " ", name).strip()
    name = name.rstrip(". ")
    if len(name) > 200:
        name = name[:200].rstrip(". ")
    return name


def normalise_name(name: str) -> str:
    """Clean up a name: trim, collapse spaces, remove illegal chars."""
    if not name:
        return ""
    name = UNICODE_SLASHES.sub("", name)
    name = ILLEGAL_CHARS.sub("", name)
    name = re.sub(r"\s+", " ", name).strip()
    name = name.strip(" -\u2013\u2014.,")
    return name


def strip_scene_tags(text: str) -> str:
    """Remove scene-release technical tags and clean up residue."""
    result = SCENE_TAGS.sub("", text)
    # Remove orphaned scene group suffixes like "-NTG", "-verum"
    result = re.sub(r"\s*-[A-Za-z]{2,}[A-Za-z0-9]*\s*$", "", result)
    # Clean up leftover separators and whitespace
    result = re.sub(r"[\s\-]+$", "", result)
    result = re.sub(r"\s+", " ", result).strip()
    return result


def strip_noise_words(text: str) -> str:
    """Remove noise words like 'Full Set', 'Live Set', etc."""
    result = NOISE_WORDS.sub("", text)
    result = re.sub(r"\s+", " ", result).strip()
    return result


def extract_youtube_id(stem: str) -> tuple[str, str]:
    """Extract and remove YouTube video ID from a filename stem.
    Returns (cleaned_stem, youtube_id). youtube_id is "" if not found."""
    match = YT_ID_PATTERN.search(stem)
    if match:
        yt_id = match.group(1)
        cleaned = YT_ID_PATTERN.sub("", stem)
        return cleaned, yt_id
    return stem, ""


def scene_dots_to_spaces(stem: str) -> str:
    """Convert scene-style dot-separated names to spaces.
    Only converts if there are many dots and few spaces (heuristic)."""
    if stem.count(".") > 3 and stem.count(" ") < 2:
        return stem.replace(".", " ")
    return stem
