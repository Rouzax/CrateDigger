import pytest

from festival_organizer.normalization import (
    artist_slug_from_name,
    folder_slug,
    slugify,
)


def test_slugify_matches_1001tl_style():
    assert slugify("Above & Beyond") == "aboveandbeyond"
    assert slugify("Tiësto") == "tiesto"
    assert slugify("Kölsch") == "kolsch"
    assert slugify("Cosmic Gate") == "cosmicgate"
    assert slugify("Fred again..") == "fredagain"
    assert slugify("Fred again") == "fredagain"


def test_slugify_empty_is_empty():
    assert slugify("") == ""
    assert slugify("   ") == ""


def test_folder_slug_strips_trailing_dots_and_spaces():
    # Windows cannot hold a dir named "fredagain.."
    assert folder_slug("fredagain..") == "fredagain"
    assert folder_slug("aboveandbeyond") == "aboveandbeyond"
    assert folder_slug("tiesto") == "tiesto"


@pytest.mark.parametrize(
    ("name", "slug"),
    [
        ("AC/DC", "ac-dc"),
        ("A|B", "a-b"),
        ("../../x", "..-..-x"),
        ("a\\b", "a-b"),
        ("Matisse & Sadko", "matisse-&-sadko"),
    ],
)
def test_artist_slug_from_name_is_one_path_and_tag_segment(name, slug):
    """The slug names a cache folder and is one entry of a pipe-separated tag."""
    assert artist_slug_from_name(name) == slug


@pytest.mark.parametrize("slug", ["../../x", "/etc/x", "a\\b", "c:x"])
def test_folder_slug_cannot_leave_its_parent(slug):
    """Slugs are read back from file tags, so they are not trusted."""
    assert not set(folder_slug(slug)) & set("/\\:")
