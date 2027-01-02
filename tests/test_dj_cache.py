"""Tests for DJ cache and DJ profile parsing."""

from festival_organizer.tracklists.api import _parse_dj_profile
from festival_organizer.tracklists.dj_cache import DjCache

# -- DjCache tests --


def _write_cache(path, entries):
    import json

    path.write_text(json.dumps(entries, indent=2) + "\n", encoding="utf-8")


def test_dedupe_removes_old_slug_form_duplicate(tmp_path):
    """The 2026 slug-form change leaves 'martingarrix' and 'martin-garrix'
    entries for the same artist; the freshest (new-form) one wins."""
    path = tmp_path / "dj_cache.json"
    _write_cache(
        path,
        {
            "martingarrix": {"name": "Martin Garrix", "ts": 100, "ttl": 999999},
            "martin-garrix": {"name": "Martin Garrix", "ts": 200, "ttl": 999999},
        },
    )
    cache = DjCache(path)
    removed = cache.dedupe_by_name()
    assert removed == ["martingarrix"]
    assert cache.slugs() == {"martin-garrix"}
    # Persisted: a reload sees only the survivor.
    assert DjCache(path).slugs() == {"martin-garrix"}


def test_dedupe_prefers_hyphenated_key_on_ts_tie(tmp_path):
    path = tmp_path / "dj_cache.json"
    _write_cache(
        path,
        {
            "fredagain..": {"name": "Fred again..", "ts": 100, "ttl": 999999},
            "fred-again..": {"name": "Fred again..", "ts": 100, "ttl": 999999},
        },
    )
    cache = DjCache(path)
    assert cache.dedupe_by_name() == ["fredagain.."]
    assert cache.slugs() == {"fred-again.."}


def test_dedupe_groups_names_case_insensitively(tmp_path):
    """1001TL casing artifacts ('SOMETHING ELSE' vs 'Something Else') must
    not protect an obsolete key from removal."""
    path = tmp_path / "dj_cache.json"
    _write_cache(
        path,
        {
            "somethingelse": {"name": "SOMETHING ELSE", "ts": 100, "ttl": 999999},
            "something-else": {"name": "Something Else", "ts": 200, "ttl": 999999},
        },
    )
    cache = DjCache(path)
    assert cache.dedupe_by_name() == ["somethingelse"]


def test_dedupe_keeps_distinct_artists_sharing_display_name(tmp_path):
    """Two different artists with the same display name have keys that do not
    reduce to the same alphanumeric base; both must survive."""
    path = tmp_path / "dj_cache.json"
    _write_cache(
        path,
        {
            "omnya": {"name": "Omnya", "ts": 100, "ttl": 999999},
            "omnya-il": {"name": "Omnya", "ts": 200, "ttl": 999999},
        },
    )
    cache = DjCache(path)
    assert cache.dedupe_by_name() == []
    assert cache.slugs() == {"omnya", "omnya-il"}


def test_dedupe_noop_does_not_rewrite_file(tmp_path):
    path = tmp_path / "dj_cache.json"
    _write_cache(path, {"tiesto": {"name": "Tiesto", "ts": 100, "ttl": 999999}})
    before = path.read_bytes()
    cache = DjCache(path)
    assert cache.dedupe_by_name() == []
    assert path.read_bytes() == before


def test_dj_cache_put_get(tmp_path):
    cache = DjCache(tmp_path / "dj_cache.json")
    cache.put(
        "tiesto",
        {
            "name": "Tiesto",
            "artwork_url": "https://example.com/tiesto.jpg",
            "aliases": [{"slug": "verwest", "name": "VER:WEST"}],
            "member_of": [],
        },
    )
    entry = cache.get("tiesto")
    assert entry is not None
    assert entry["name"] == "Tiesto"
    assert entry["aliases"][0]["name"] == "VER:WEST"


def test_dj_cache_entry_without_spotify_url_is_refetched(tmp_path):
    # Written before profiles recorded the Spotify link: a miss, so identify
    # fetches the profile again and the link reaches the MBID lookup.
    import time

    path = tmp_path / "dj_cache.json"
    _write_cache(
        path,
        {"argy": {"name": "Argy", "artwork_url": "", "ts": time.time(), "ttl": 9e6}},
    )
    assert DjCache(path).get("argy") is None


def test_dj_cache_spotify_url(tmp_path):
    cache = DjCache(tmp_path / "dj_cache.json")
    cache.put(
        "argy", {"name": "Argy", "spotify_url": "https://open.spotify.com/artist/x"}
    )
    assert cache.get("argy") is not None
    assert cache.spotify_url("argy") == "https://open.spotify.com/artist/x"
    assert cache.spotify_url("unknown") == ""


def test_dj_cache_persistence(tmp_path):
    path = tmp_path / "dj_cache.json"
    cache1 = DjCache(path)
    cache1.put(
        "tiesto", {"name": "Tiesto", "artwork_url": "", "aliases": [], "member_of": []}
    )
    entry = DjCache(path).get("tiesto")
    assert entry is not None
    assert entry["name"] == "Tiesto"


def test_dj_cache_derive_aliases(tmp_path):
    cache = DjCache(tmp_path / "dj_cache.json")
    cache.put(
        "tiesto",
        {
            "name": "Tiesto",
            "artwork_url": "",
            "aliases": [
                {"slug": "verwest", "name": "VER:WEST"},
                {"slug": "allurenl", "name": "Allure"},
            ],
            "member_of": [],
        },
    )
    aliases = cache.derive_artist_aliases()
    assert aliases["VER:WEST"] == "Tiesto"
    assert aliases["Allure"] == "Tiesto"


def test_dj_cache_derive_groups(tmp_path):
    cache = DjCache(tmp_path / "dj_cache.json")
    cache.put(
        "arminvanbuuren",
        {
            "name": "Armin van Buuren",
            "artwork_url": "",
            "aliases": [],
            "member_of": [{"slug": "gaia-nl", "name": "Gaia"}],
        },
    )
    groups = cache.derive_artist_groups()
    assert "gaia" in groups


def test_dj_cache_empty(tmp_path):
    cache = DjCache(tmp_path / "dj_cache.json")
    assert cache.get("nonexistent") is None
    assert cache.derive_artist_aliases() == {}
    assert cache.derive_artist_groups() == set()


def test_dj_cache_all_artwork_urls(tmp_path):
    cache = DjCache(tmp_path / "dj_cache.json")
    cache.put(
        "tiesto",
        {
            "name": "Tiesto",
            "artwork_url": "https://x/tiesto.jpg",
            "aliases": [],
            "member_of": [],
        },
    )
    cache.put(
        "nourl", {"name": "No URL", "artwork_url": "", "aliases": [], "member_of": []}
    )
    cache.put(
        "kevindevries",
        {
            "name": "Kevin de Vries",
            "artwork_url": "https://x/kdv.jpg",
            "aliases": [],
            "member_of": [],
        },
    )
    urls = cache.all_artwork_urls()
    assert urls == {
        "tiesto": "https://x/tiesto.jpg",
        "kevindevries": "https://x/kdv.jpg",
    }


def test_dj_cache_all_artwork_urls_includes_stale(tmp_path):
    """Freshness-agnostic: a stale entry's URL is still returned for warming."""
    cache = DjCache(tmp_path / "dj_cache.json", ttl_days=90)
    cache.put(
        "romanmesser",
        {
            "name": "Roman Messer",
            "artwork_url": "https://x/rm.jpg",
            "aliases": [],
            "member_of": [],
        },
    )
    # Force the entry stale: get() would now return None, but the URL must remain visible.
    cache._data["romanmesser"]["ts"] = 0
    assert cache.get("romanmesser") is None
    assert cache.all_artwork_urls() == {"romanmesser": "https://x/rm.jpg"}


def test_dj_cache_expired_entry_is_miss(tmp_path):
    """Expired entry should return None on get()."""
    cache = DjCache(tmp_path / "dj_cache.json", ttl_days=0)
    cache.put(
        "tiesto", {"name": "Tiesto", "artwork_url": "", "aliases": [], "member_of": []}
    )
    assert cache.get("tiesto") is None


def test_dj_cache_old_entries_without_ts_expire(tmp_path):
    """Entries without ts field (from old cache) should be treated as expired."""
    import json

    path = tmp_path / "dj_cache.json"
    path.write_text(
        json.dumps(
            {
                "tiesto": {
                    "name": "Tiesto",
                    "artwork_url": "",
                    "aliases": [],
                    "member_of": [],
                }
            }
        )
    )
    cache = DjCache(path, ttl_days=90)
    assert cache.get("tiesto") is None


def test_dj_cache_derive_group_members(tmp_path):
    """derive_group_members builds group -> [member] mapping."""
    cache = DjCache(tmp_path / "dj_cache.json")
    cache.put(
        "arminvanbuuren",
        {
            "name": "Armin van Buuren",
            "artwork_url": "",
            "aliases": [],
            "member_of": [{"slug": "gaia-nl", "name": "Gaia"}],
        },
    )
    cache.put(
        "rank1",
        {
            "name": "Rank 1",
            "artwork_url": "",
            "aliases": [],
            "member_of": [{"slug": "gaia-nl", "name": "Gaia"}],
        },
    )
    members = cache.derive_group_members()
    assert "gaia-nl" in members
    assert sorted(members["gaia-nl"]) == ["Armin van Buuren", "Rank 1"]


def test_dj_cache_derive_group_members_empty(tmp_path):
    """derive_group_members returns empty dict when no groups."""
    cache = DjCache(tmp_path / "dj_cache.json")
    cache.put(
        "tiesto",
        {
            "name": "Tiesto",
            "artwork_url": "",
            "aliases": [],
            "member_of": [],
        },
    )
    assert cache.derive_group_members() == {}


def test_dj_cache_derive_group_members_includes_expired(tmp_path):
    """derive_group_members uses all data including expired entries."""
    cache = DjCache(tmp_path / "dj_cache.json", ttl_days=0)
    cache.put(
        "arminvanbuuren",
        {
            "name": "Armin van Buuren",
            "artwork_url": "",
            "aliases": [],
            "member_of": [{"slug": "gaia-nl", "name": "Gaia"}],
        },
    )
    members = cache.derive_group_members()
    assert members == {"gaia-nl": ["Armin van Buuren"]}


def test_dj_cache_derive_group_members_multi_group(tmp_path):
    """DJ in multiple groups appears in each group's member list."""
    cache = DjCache(tmp_path / "dj_cache.json")
    cache.put(
        "axwell",
        {
            "name": "Axwell",
            "artwork_url": "",
            "aliases": [],
            "member_of": [
                {"slug": "swedishhousemafia", "name": "Swedish House Mafia"},
                {"slug": "axwellandingrosso", "name": "Axwell Ingrosso"},
            ],
        },
    )
    members = cache.derive_group_members()
    assert members["swedishhousemafia"] == ["Axwell"]
    assert members["axwellandingrosso"] == ["Axwell"]


def test_dj_cache_derive_aliases_includes_expired(tmp_path):
    """derive_artist_aliases uses all data including expired entries."""
    cache = DjCache(tmp_path / "dj_cache.json", ttl_days=0)
    cache.put(
        "tiesto",
        {
            "name": "Tiesto",
            "artwork_url": "",
            "aliases": [{"name": "VER:WEST"}],
            "member_of": [],
        },
    )
    # Entry is expired for get(), but derive still uses it
    aliases = cache.derive_artist_aliases()
    assert aliases["VER:WEST"] == "Tiesto"


# -- _parse_dj_profile tests --


def test_parse_dj_profile_aliases():
    html = """<meta property="og:image" content="https://example.com/art.jpg">
    <div class="h">Aliases</div>
    <div class="c ptb5"><a href="/dj/verwest/index.html" class="notranslate ">VER:WEST</a> <img src="/images/flags/nl.png"></div>
    <div class="c ptb5"><a href="/dj/allurenl/index.html" class="notranslate ">Allure</a> <img src="/images/flags/nl.png"></div>
    <div class="h">Hosted Shows / Podcasts</div>"""
    result = _parse_dj_profile(html)
    assert result["artwork_url"] == "https://example.com/art.jpg"
    assert result["aliases"] == [
        {"slug": "verwest", "name": "VER:WEST"},
        {"slug": "allurenl", "name": "Allure"},
    ]
    assert result["member_of"] == []


def test_parse_dj_profile_member_of():
    html = """<meta property="og:image" content="https://example.com/art.jpg">
    <div class="h">Member Of</div>
    <div class="c ptb5"><a href="/dj/gaia-nl/index.html" class="notranslate ">Gaia</a></div>
    <div class="h">Hosted Shows / Podcasts</div>"""
    result = _parse_dj_profile(html)
    assert result["member_of"] == [{"slug": "gaia-nl", "name": "Gaia"}]
    assert result["aliases"] == []


def test_parse_dj_profile_both():
    html = """<meta property="og:image" content="https://example.com/art.jpg">
    <div class="h">Member Of</div>
    <div class="c ptb5"><a href="/dj/logica/index.html" class="notranslate ">Logica</a></div>
    <div class="h">Aliases</div>
    <div class="c ptb5"><a href="/dj/somethingelse-br/index.html" class="notranslate ">SOMETHING ELSE</a></div>
    <div class="h">Hosted Shows / Podcasts</div>"""
    result = _parse_dj_profile(html)
    assert result["aliases"] == [{"slug": "somethingelse-br", "name": "SOMETHING ELSE"}]
    assert result["member_of"] == [{"slug": "logica", "name": "Logica"}]


def test_parse_dj_profile_no_sections():
    html = '<meta property="og:image" content="https://example.com/art.jpg"><div class="h">Hosted Shows</div>'
    result = _parse_dj_profile(html)
    assert result["aliases"] == []
    assert result["member_of"] == []
    assert result["artwork_url"] == "https://example.com/art.jpg"


# The profile page's link row, as on /artist/argy/tracklists.html, plus the
# site footer's own Spotify link.
_SPOTIFY_ROW = (
    '<a href="https://soundcloud.com/argyofficial" target="_blank" '
    'title="SoundCloud Link">SoundCloud</a> &#32; '
    '<a href="https://open.spotify.com/artist/1NaQOKgddaJipUtmptb7GI" '
    'target="_blank" title="Spotify Link">Spotify</a>'
    '<a href="https://open.spotify.com/user/1001tracklists">1001TL on Spotify</a>'
)


def test_parse_dj_profile_spotify_url():
    result = _parse_dj_profile(_SPOTIFY_ROW)
    assert (
        result["spotify_url"]
        == "https://open.spotify.com/artist/1NaQOKgddaJipUtmptb7GI"
    )


def test_parse_dj_profile_spotify_url_drops_query_string():
    html = (
        '<a href="https://open.spotify.com/artist/1NaQOKgddaJipUtmptb7GI?si=abc">S</a>'
    )
    assert (
        _parse_dj_profile(html)["spotify_url"]
        == "https://open.spotify.com/artist/1NaQOKgddaJipUtmptb7GI"
    )


def test_parse_dj_profile_without_spotify_link():
    assert _parse_dj_profile("<div class='h'>Aliases</div>")["spotify_url"] == ""


def test_parse_dj_profile_two_spotify_artists_is_no_link():
    # Which of two is the artist's own cannot be told, so neither is used.
    html = (
        '<a href="https://open.spotify.com/artist/1NaQOKgddaJipUtmptb7GI">A</a>'
        '<a href="https://open.spotify.com/artist/1I3oulnGqrVHplhYRyJyE1">B</a>'
    )
    assert _parse_dj_profile(html)["spotify_url"] == ""


def test_parse_dj_profile_skip_placeholder_artwork():
    html = '<meta property="og:image" content="https://1001tl.com/images/static/placeholder.jpg">'
    result = _parse_dj_profile(html)
    assert result["artwork_url"] == ""


# --- Load logging tests ---


def test_dj_cache_load_logs_not_found(tmp_path, caplog):
    """New DJ cache logs 'not found' at DEBUG."""
    import logging

    with caplog.at_level(
        logging.DEBUG, logger="festival_organizer.tracklists.dj_cache"
    ):
        DjCache(tmp_path / "dj_cache.json")
    assert any("dj_cache.not_found:" in msg for msg in caplog.messages)


def test_dj_cache_load_logs_entry_count(tmp_path, caplog):
    """Existing DJ cache logs path and entry count at DEBUG."""
    import logging

    path = tmp_path / "dj_cache.json"
    c = DjCache(path)
    c.put(
        "tiesto", {"name": "Tiesto", "artwork_url": "", "aliases": [], "member_of": []}
    )
    with caplog.at_level(
        logging.DEBUG, logger="festival_organizer.tracklists.dj_cache"
    ):
        DjCache(path)
    assert any(
        "dj_cache.load:" in msg and "entries=1" in msg for msg in caplog.messages
    )


def test_photo_names_adds_the_members_of_groups(tmp_path):
    cache = DjCache(tmp_path / "dj_cache.json")
    members = [{"name": "ONE", "slug": "one"}, {"name": "Two", "slug": "two"}]
    cache.put("duo", {"name": "Duo", "members": [*members, {"name": "No page"}]})
    cache.put("one", {"name": "One"})
    assert cache.photo_names() == {"duo": "Duo", "one": "One", "two": "Two"}
