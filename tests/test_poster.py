"""Tests for poster generation module."""

from pathlib import Path

import numpy as np
import pytest
from PIL import Image, ImageDraw

from festival_organizer import poster
from festival_organizer.fonts import get_font_path
from festival_organizer.poster import (
    LINE_Y,
    POSTER_H,
    POSTER_W,
    _balanced_word_split,
    _darken_for_white_text,
    _extract_logo_color,
    _filter_venue_parts,
    _hex_to_rgb,
    _make_year_badge,
    _neutral_base_from_luminance,
    _resolve_artist_lines,
    _word_wrap_lines,
    auto_fit,
    format_date_display,
    generate_album_poster,
    generate_set_poster,
    get_accent_color,
    split_artist,
    wcag_contrast,
)

# --- split_artist tests ---


def test_split_artist_parenthetical():
    line1, line2 = split_artist("Everything Always (Dom Dolla & John Summit)")
    assert line1 == "Everything Always"
    assert line2 == "Dom Dolla & John Summit"


def test_split_artist_ampersand():
    line1, line2 = split_artist("Martin Garrix & Alesso")
    assert line1 == "Martin Garrix"
    assert line2 == "& Alesso"


def test_split_artist_b2b():
    line1, line2 = split_artist("Artist1 B2B Artist2")
    assert line1 == "Artist1"
    assert line2 == "B2B Artist2"


def test_split_artist_no_split():
    lines = split_artist("Swedish House Mafia")
    assert lines == ["Swedish House Mafia"]


def test_split_artist_single_name():
    lines = split_artist("Hardwell")
    assert lines == ["Hardwell"]


# --- _resolve_artist_lines tests ---


def test_resolve_artist_lines_single_act_one_line():
    # A single act renders on one line; an internal "&" is never split.
    assert _resolve_artist_lines(["Above & Beyond"], "ignored") == ["Above & Beyond"]


def test_resolve_artist_lines_b2b_two_acts():
    assert _resolve_artist_lines(["Martin Garrix", "Alesso"], "ignored") == [
        "Martin Garrix",
        "& Alesso",
    ]


def test_resolve_artist_lines_b2b_three_acts():
    assert _resolve_artist_lines(["A", "B", "C"], "ignored") == ["A", "& B", "& C"]


def test_resolve_artist_lines_duo_in_b2b_keeps_duo_together():
    # Left-field case: a duo (internal "&") inside a B2B stays one line.
    assert _resolve_artist_lines(
        ["Dimitri Vegas & Like Mike", "Martin Garrix"], "ignored"
    ) == ["Dimitri Vegas & Like Mike", "& Martin Garrix"]


def test_resolve_artist_lines_shows_alias_from_billed_list():
    # Text comes from the billed list (the alias); display is ignored when a list is present.
    assert _resolve_artist_lines(["SOMETHING ELSE", "R3HAB"], "WHATEVER") == [
        "SOMETHING ELSE",
        "& R3HAB",
    ]


def test_resolve_artist_lines_single_act_ignores_title_enrichment():
    # The billed list has no "(members)" enrichment; the enriched display is ignored.
    assert _resolve_artist_lines(
        ["Everything Always"], "Everything Always (Dom Dolla & John Summit)"
    ) == ["Everything Always"]


def test_resolve_artist_lines_no_list_falls_back_to_split_artist():
    assert _resolve_artist_lines(None, "Some DJ") == ["Some DJ"]
    assert _resolve_artist_lines([], "A & B") == ["A", "& B"]


# --- word-wrap tests ---


def test_balanced_word_split_even():
    result = _balanced_word_split("SWEDISH HOUSE MAFIA")
    assert result == ["SWEDISH", "HOUSE MAFIA"]


def test_balanced_word_split_single_word():
    assert _balanced_word_split("TIESTO") is None


def test_word_wrap_lines_short_lines_unchanged():
    result = _word_wrap_lines(["TIESTO", "HARDWELL"], 900, min_size=50)
    assert result == ["TIESTO", "HARDWELL"]


def test_word_wrap_lines_long_line_splits():
    result = _word_wrap_lines(["EXTREMELY LONG ARTIST NAME HERE"], 900, min_size=50)
    assert len(result) == 2
    assert " ".join(result) == "EXTREMELY LONG ARTIST NAME HERE"


# --- accent color tests ---


def test_get_accent_color_returns_rgb():
    img = Image.new("RGB", (100, 100), (200, 50, 50))
    color = get_accent_color(img)
    assert isinstance(color, tuple)
    assert len(color) == 3
    assert all(0 <= c <= 255 for c in color)


# --- format_date_display tests ---


def test_format_date_full():
    assert format_date_display("2025-03-28", "2025") == "28 March 2025"


def test_format_date_year_only():
    assert format_date_display("", "2025") == "2025"


def test_format_date_no_data():
    assert format_date_display("", "") == ""


# --- auto_fit tests ---


def test_auto_fit_short_name():
    font, size = auto_fit("HI", "bold", 900, start=130, minimum=50)
    assert size == 130  # short text fits at max size
    assert font.size == size  # returned font matches the returned size


def test_auto_fit_long_name():
    font, size = auto_fit("A" * 50, "bold", 900, start=130, minimum=50)
    assert size <= 130  # long text should be smaller
    assert font.size == size


def test_pad_line_to_artist_matches_fest():
    """Padding from accent line should be symmetric."""
    from festival_organizer.poster import PAD_LINE_TO_ARTIST, PAD_LINE_TO_FEST

    assert PAD_LINE_TO_ARTIST == PAD_LINE_TO_FEST == 30


def test_auto_fit_hero_range_unified():
    """Hero auto-fit uses 130-50 range for both short and long text."""
    font_short, size_short = auto_fit("AMF", "bold", 900, start=130, minimum=50)
    assert size_short == 130
    assert font_short.size == size_short
    font_long, size_long = auto_fit("A" * 50, "bold", 900, start=130, minimum=50)
    assert size_long == 50
    assert font_long.size == size_long


# --- generate_set_poster tests ---


def test_generate_set_poster_creates_file(tmp_path):
    src = tmp_path / "source.png"
    Image.new("RGB", (1280, 720), (100, 50, 200)).save(str(src))

    output = tmp_path / "poster.jpg"
    result = generate_set_poster(
        source_image_path=src,
        output_path=output,
        artist="Martin Garrix",
        festival="AMF",
        date="2024-10-19",
        year="2024",
        detail="Johan Cruijff ArenA",
    )

    assert result == output
    assert output.exists()
    with Image.open(output) as img:
        assert img.size == (POSTER_W, POSTER_H)


def test_generate_set_poster_with_b2b(tmp_path):
    src = tmp_path / "source.png"
    Image.new("RGB", (1920, 1080), (50, 100, 200)).save(str(src))

    output = tmp_path / "poster.jpg"
    generate_set_poster(
        source_image_path=src,
        output_path=output,
        artist="Martin Garrix & Alesso",
        festival="Red Rocks",
        year="2025",
    )

    assert output.exists()
    with Image.open(output) as img:
        assert img.size == (POSTER_W, POSTER_H)


# --- generate_album_poster tests ---


def test_generate_album_poster_creates_file(tmp_path):
    output = tmp_path / "album_poster.jpg"
    result = generate_album_poster(
        output_path=output,
        festival="AMF",
        date_or_year="19 October 2024",
        detail="Johan Cruijff ArenA, Amsterdam",
        override_color=(40, 80, 180),
    )

    assert result == output
    assert output.exists()
    with Image.open(output) as img:
        assert img.size == (POSTER_W, POSTER_H)


def test_generate_album_poster_with_thumbs(tmp_path):
    thumbs = []
    for i in range(3):
        t = tmp_path / f"thumb_{i}.png"
        Image.new("RGB", (320, 180), (100 + i * 30, 50, 200)).save(str(t))
        thumbs.append(t)

    output = tmp_path / "album_poster.jpg"
    generate_album_poster(
        output_path=output,
        festival="Tomorrowland Belgium",
        date_or_year="2025",
        thumb_paths=thumbs,
    )

    assert output.exists()
    with Image.open(output) as img:
        assert img.size == (POSTER_W, POSTER_H)


def test_generate_album_poster_with_transparent_png(tmp_path):
    """Album poster handles transparent PNG logos (RGBA) without artifacts."""
    logo = tmp_path / "logo.png"
    img = Image.new("RGBA", (500, 500), (0, 0, 0, 0))
    # Draw a colored circle on transparent background
    from PIL import ImageDraw

    d = ImageDraw.Draw(img)
    d.ellipse([50, 50, 450, 450], fill=(200, 50, 100, 255))
    img.save(str(logo))

    output = tmp_path / "poster.jpg"
    generate_album_poster(
        output_path=output,
        festival="Test Festival",
        date_or_year="2025",
        background_image_path=logo,
        hero_text="Test",
    )
    assert output.exists()
    with Image.open(output) as result:
        assert result.size == (POSTER_W, POSTER_H)
        assert result.mode == "RGB"


def test_generate_album_poster_with_edition(tmp_path):
    """Album poster accepts edition parameter for two-line text layout."""
    logo = tmp_path / "logo.png"
    Image.new("RGB", (500, 500), (150, 30, 90)).save(str(logo))

    output = tmp_path / "poster.jpg"
    generate_album_poster(
        output_path=output,
        festival="Tomorrowland",
        date_or_year="2025",
        edition="Belgium",
        background_image_path=logo,
    )
    assert output.exists()
    with Image.open(output) as img:
        assert img.size == (POSTER_W, POSTER_H)


def test_generate_album_poster_no_edition(tmp_path):
    """Album poster works without edition (single-line text)."""
    output = tmp_path / "poster.jpg"
    generate_album_poster(
        output_path=output,
        festival="AMF",
        date_or_year="2025",
        override_color=(234, 0, 0),
    )
    assert output.exists()


def test_generate_album_poster_dark_logo_uses_override(tmp_path):
    """Dark logo with config color override produces a visible poster."""
    logo = tmp_path / "logo.png"
    # Black on transparent
    img = Image.new("RGBA", (500, 500), (0, 0, 0, 0))
    from PIL import ImageDraw

    d = ImageDraw.Draw(img)
    d.rectangle([100, 100, 400, 400], fill=(0, 0, 0, 255))
    img.save(str(logo))

    output = tmp_path / "poster.jpg"
    generate_album_poster(
        output_path=output,
        festival="Dark Fest",
        date_or_year="2025",
        background_image_path=logo,
        hero_text="Dark",
        override_color=(100, 50, 200),
    )
    assert output.exists()
    with Image.open(output) as result:
        import numpy as np

        arr = np.array(result)
        mean_brightness = arr.mean()
        assert mean_brightness > 10, f"Poster too dark ({mean_brightness:.1f})"


def test_generate_album_poster_no_logo_gradient_only(tmp_path):
    """Festival without logo gets gradient-only poster (no collage)."""
    thumbs = []
    for i in range(4):
        t = tmp_path / f"thumb_{i}.png"
        Image.new("RGB", (320, 180), (100 + i * 20, 50, 200)).save(str(t))
        thumbs.append(t)

    output = tmp_path / "poster.jpg"
    generate_album_poster(
        output_path=output,
        festival="Mysteryland",
        date_or_year="2025",
        thumb_paths=thumbs,
        override_color=(255, 255, 123),
    )
    assert output.exists()
    with Image.open(output) as img:
        assert img.size == (POSTER_W, POSTER_H)


def test_set_poster_with_venue(tmp_path):
    """Poster generates without error when venue is provided."""
    source = tmp_path / "source.png"
    Image.new("RGB", (1280, 720), (100, 50, 200)).save(str(source))
    output = tmp_path / "poster.jpg"
    generate_set_poster(
        source_image_path=source,
        output_path=output,
        artist="Armin van Buuren",
        festival="A State Of Trance Festival",
        date="2026-02-27",
        detail="25 Years Celebration Set, Area One",
        venue="Ahoy Rotterdam",
    )
    assert output.exists()
    img = Image.open(output)
    assert img.size == (POSTER_W, POSTER_H)


def test_generate_set_poster_with_rgba_source(tmp_path):
    """Set poster handles RGBA source images."""
    source = tmp_path / "cover.png"
    img = Image.new("RGBA", (800, 600), (100, 150, 200, 200))
    img.save(str(source))

    output = tmp_path / "poster.jpg"
    from festival_organizer.poster import generate_set_poster

    generate_set_poster(
        source_image_path=source,
        output_path=output,
        artist="Test Artist",
        festival="Test Fest",
        year="2025",
    )
    assert output.exists()
    with Image.open(output) as result:
        assert result.mode == "RGB"


# --- font resolver tests ---


def test_get_font_path_returns_bundled():
    """Bundled font path exists and is a real file."""
    path = get_font_path("bold")
    assert Path(path).is_file()


def test_get_font_path_all_weights():
    """All four font weights resolve to existing files."""
    for weight in ("bold", "light", "semilight", "regular"):
        path = get_font_path(weight)
        assert Path(path).is_file(), f"Missing font for weight: {weight}"


def test_get_font_path_config_override(tmp_path):
    """Config override takes priority over bundled fonts."""
    fake_font = tmp_path / "custom.ttf"
    fake_font.write_bytes(b"fake")
    overrides = {"bold": str(fake_font)}
    path = get_font_path("bold", overrides=overrides)
    assert path == str(fake_font)


def test_get_font_path_config_override_missing_falls_back():
    """Missing config override file falls back to bundled."""
    overrides = {"bold": "/nonexistent/font.ttf"}
    path = get_font_path("bold", overrides=overrides)
    # Falls back to bundled — must be a real file
    assert Path(path).is_file()


def test_set_poster_venue_dedup_exact_match(tmp_path):
    """Venue identical to detail line should not appear twice."""
    source = tmp_path / "source.png"
    Image.new("RGB", (1280, 720), (100, 50, 200)).save(str(source))
    output = tmp_path / "poster.jpg"
    # Tiësto case: stage and venue are the same string
    generate_set_poster(
        source_image_path=source,
        output_path=output,
        artist="Tiësto",
        festival="We Belong Here",
        date="2026-03-01",
        detail="Historic Virginia Key Park",
        venue="Historic Virginia Key Park",
    )
    assert output.exists()


def test_set_poster_venue_dedup_substring(tmp_path):
    """Venue that is a substring of a detail part should be deduplicated."""
    source = tmp_path / "source.png"
    Image.new("RGB", (1280, 720), (100, 50, 200)).save(str(source))
    output = tmp_path / "poster.jpg"
    # AMF case: detail has "Johan Cruijff ArenA", venue has "Johan Cruijff ArenA Amsterdam"
    generate_set_poster(
        source_image_path=source,
        output_path=output,
        artist="Martin Garrix",
        festival="AMF",
        date="2024-10-19",
        detail="Johan Cruijff ArenA, Amsterdam Dance Event",
        venue="Johan Cruijff ArenA Amsterdam",
    )
    assert output.exists()


def test_set_poster_venue_no_dedup_when_different(tmp_path):
    """Venue unrelated to detail renders normally."""
    source = tmp_path / "source.png"
    Image.new("RGB", (1280, 720), (100, 50, 200)).save(str(source))
    output = tmp_path / "poster.jpg"
    generate_set_poster(
        source_image_path=source,
        output_path=output,
        artist="Armin van Buuren",
        festival="ASOT",
        date="2026-02-27",
        detail="Mainstage",
        venue="Ahoy Rotterdam",
    )
    assert output.exists()


# --- _filter_venue_parts tests ---


def test_filter_venue_parts_exact_duplicate():
    """Exact duplicate venue part is filtered out."""
    assert (
        _filter_venue_parts("Historic Virginia Key Park", "Historic Virginia Key Park")
        == []
    )


def test_filter_venue_parts_detail_substring_of_venue():
    """Venue containing a detail part as substring is filtered."""
    assert (
        _filter_venue_parts(
            "Johan Cruijff ArenA Amsterdam",
            "Johan Cruijff ArenA, Amsterdam Dance Event",
        )
        == []
    )


def test_filter_venue_parts_unrelated():
    """Unrelated venue parts pass through."""
    assert _filter_venue_parts("Ahoy Rotterdam", "Mainstage") == ["Ahoy Rotterdam"]


def test_filter_venue_parts_empty_detail():
    """Empty detail means all venue parts pass through."""
    assert _filter_venue_parts("Ahoy Rotterdam", "") == ["Ahoy Rotterdam"]


def test_filter_venue_parts_empty_venue():
    """Empty venue returns empty list."""
    assert _filter_venue_parts("", "Mainstage") == []


def test_filter_venue_parts_festival_duplicate():
    """Venue matching festival name is filtered out."""
    assert (
        _filter_venue_parts("[UNVRS] Ibiza", "Galactic Circus", "[UNVRS] Ibiza") == []
    )


def test_filter_venue_parts_festival_no_false_positive():
    """Unrelated venue is not filtered by festival name."""
    assert _filter_venue_parts("Ahoy Rotterdam", "Mainstage", "ASOT") == [
        "Ahoy Rotterdam"
    ]


# --- hex parsing tests ---


def test_hex_to_rgb_with_hash():
    assert _hex_to_rgb("#EA0000") == (234, 0, 0)


def test_hex_to_rgb_without_hash():
    assert _hex_to_rgb("1C99D8") == (28, 153, 216)


# --- logo color extraction tests ---


def test_extract_logo_color_saturated():
    """Saturated logo returns a dark/moody color in the correct hue range."""
    img = Image.new("RGB", (100, 100), (200, 0, 0))
    color = _extract_logo_color(img)
    r, g, b = color
    assert r > g and r > b, f"Expected reddish, got {color}"
    assert r < 150, f"Expected dark, got {color}"


def test_extract_logo_color_with_alpha():
    """Transparent logo ignores invisible pixels."""
    img = Image.new("RGBA", (100, 100), (0, 0, 0, 0))
    from PIL import ImageDraw

    d = ImageDraw.Draw(img)
    d.ellipse([10, 10, 90, 90], fill=(0, 0, 200, 255))
    color = _extract_logo_color(img)
    r, g, b = color
    assert b > r and b > g, f"Expected bluish, got {color}"


def test_extract_logo_color_unsaturated_returns_neutral():
    """Grayscale logo returns a neutral gray base instead of raising."""
    img = Image.new("RGB", (100, 100), (128, 128, 128))
    r, g, b = _extract_logo_color(img)
    assert r == g == b
    assert round(0.40 * 255) <= r <= round(0.55 * 255)


def test_extract_logo_color_white_returns_neutral():
    """White logo returns a neutral gray base instead of raising."""
    img = Image.new("RGB", (100, 100), (255, 255, 255))
    r, g, b = _extract_logo_color(img)
    assert r == g == b
    assert round(0.40 * 255) <= r <= round(0.55 * 255)


def test_extract_logo_color_empty_raises():
    """A fully transparent image has nothing to show and still raises."""
    img = Image.new("RGBA", (100, 100), (0, 0, 0, 0))
    with pytest.raises(ValueError, match="No visible pixels"):
        _extract_logo_color(img)


def test_neutral_base_from_luminance_is_pure_gray():
    """A mid-gray image yields a pure gray base (r == g == b)."""
    img = Image.new("RGB", (50, 50), (120, 120, 120))
    r, g, b = _neutral_base_from_luminance(img)
    assert r == g == b


def test_neutral_base_from_luminance_clamps_dark():
    """A near-black image is clamped up to the bottom of the moody band."""
    img = Image.new("RGB", (50, 50), (10, 10, 10))
    r, _, _ = _neutral_base_from_luminance(img)
    assert r == round(0.40 * 255)  # 102


def test_neutral_base_from_luminance_clamps_light():
    """A white image is clamped down to the top of the moody band."""
    img = Image.new("RGB", (50, 50), (255, 255, 255))
    r, _, _ = _neutral_base_from_luminance(img)
    assert r == round(0.55 * 255)  # 140


def test_neutral_base_from_luminance_darker_image_darker_base():
    """Within the band, a darker image yields a darker base than a lighter one."""
    dark = _neutral_base_from_luminance(Image.new("RGB", (50, 50), (110, 110, 110)))
    light = _neutral_base_from_luminance(Image.new("RGB", (50, 50), (135, 135, 135)))
    assert dark[0] < light[0]


def test_neutral_base_from_luminance_respects_alpha():
    """Only visible (alpha > 128) pixels contribute to the luminance mean."""
    img = Image.new("RGBA", (50, 50), (0, 0, 0, 0))  # fully transparent
    from PIL import ImageDraw

    d = ImageDraw.Draw(img)
    d.rectangle([0, 0, 24, 49], fill=(200, 200, 200, 255))  # visible light patch
    r, g, b = _neutral_base_from_luminance(img)
    assert r == g == b
    # Mean of the visible patch only (~200 luma -> clamped to 0.55), not diluted
    # toward black by the transparent half.
    assert r == round(0.55 * 255)  # 140


def test_neutral_base_from_luminance_empty_pixels_midband():
    """An image with no pixels falls back to the mid-band gray (V=0.5)."""
    img = Image.new("RGB", (0, 5))  # zero-area image -> empty pixel array
    r, g, b = _neutral_base_from_luminance(img)
    assert r == g == b
    assert r == round(0.5 * 255)  # 128


def test_generate_album_poster_edition_text_layout(tmp_path):
    """Festival poster with edition renders edition below accent line."""
    logo = tmp_path / "logo.png"
    img = Image.new("RGBA", (500, 500), (0, 0, 0, 0))
    from PIL import ImageDraw

    d = ImageDraw.Draw(img)
    d.ellipse([50, 50, 450, 450], fill=(155, 27, 90, 255))
    img.save(str(logo))

    output = tmp_path / "poster.jpg"
    generate_album_poster(
        output_path=output,
        festival="Tomorrowland",
        date_or_year="2025",
        edition="Belgium",
        background_image_path=logo,
    )
    assert output.exists()
    with Image.open(output) as result:
        assert result.size == (POSTER_W, POSTER_H)
        import numpy as np

        arr = np.array(result)
        below_line_strip = arr[LINE_Y + 20 : LINE_Y + 80, 300:700]
        max_brightness = below_line_strip.max()
        assert max_brightness > 50, "Edition text not visible below accent line"


def test_album_poster_renders_monochrome_background(tmp_path):
    """A monochrome background image still renders the portrait, so the poster
    differs pixel-wise from a bare-gradient poster with no background."""
    bg = tmp_path / "dj-artwork.jpg"
    Image.new("RGB", (500, 500), (180, 180, 180)).save(bg)

    with_bg = tmp_path / "with_bg.jpg"
    no_bg = tmp_path / "no_bg.jpg"
    generate_album_poster(
        with_bg, "Hardwell", "2025", hero_text="Hardwell", background_image_path=bg
    )
    generate_album_poster(no_bg, "Hardwell", "2025", hero_text="Hardwell")

    a = np.asarray(Image.open(with_bg).convert("RGB"))
    b = np.asarray(Image.open(no_bg).convert("RGB"))
    assert not np.array_equal(a, b)


def test_generate_album_poster_brand_color_darkened(tmp_path):
    """Bright brand color override is darkened for gradient, not used raw."""
    logo = tmp_path / "logo.png"
    Image.new("RGB", (500, 500), (150, 30, 90)).save(str(logo))

    output = tmp_path / "poster.jpg"
    generate_album_poster(
        output_path=output,
        festival="AMF",
        date_or_year="2025",
        override_color=(234, 0, 0),
        background_image_path=logo,
        hero_text="AMF",
    )
    assert output.exists()
    with Image.open(output) as result:
        import numpy as np

        arr = np.array(result)
        top_strip = arr[50:150, 300:700]
        mean_r = top_strip[:, :, 0].mean()
        assert mean_r < 150, (
            f"Gradient too bright ({mean_r:.0f}), brand color not darkened"
        )


def test_make_gradient_bg_custom_dimensions():
    """Explicit width/height override defaults; used by the thumb fallback tier."""
    from festival_organizer.poster import _make_gradient_bg

    bg = _make_gradient_bg((60, 90, 140), width=1920, height=1080)
    assert bg.size == (1920, 1080)
    assert bg.mode == "RGB"


def test_make_gradient_bg_defaults_to_poster_size():
    """Default call path (used by generate_album_poster) still produces poster-sized gradient."""
    from festival_organizer.poster import _make_gradient_bg

    bg = _make_gradient_bg((60, 90, 140))
    assert bg.size == (POSTER_W, POSTER_H)


def test_set_poster_hero_has_no_accent_stroke(tmp_path):
    """Set poster hero text is plain white with no accent-colored stroke."""
    src = tmp_path / "source.png"
    Image.new("RGB", (1280, 720), (100, 50, 200)).save(str(src))
    output = tmp_path / "poster.jpg"
    generate_set_poster(
        source_image_path=src,
        output_path=output,
        artist="Test",
        festival="Fest",
        year="2025",
    )
    assert output.exists()
    with Image.open(output) as img:
        import numpy as np

        arr = np.array(img)
        hero_strip = arr[LINE_Y - 120 : LINE_Y - 30, 200:800]
        bright = hero_strip[hero_strip.max(axis=2) > 200]
        if len(bright) > 0:
            r, g, b = bright.mean(axis=0)
            assert abs(r - g) < 30 and abs(r - b) < 30, (
                f"Hero text has colored pixels (mean RGB {r:.0f},{g:.0f},{b:.0f}), expected white"
            )


def test_draw_centered_accepts_stroke_params():
    """_draw_centered renders text with stroke without error."""
    from PIL import Image, ImageDraw

    from festival_organizer.poster import POSTER_H, POSTER_W, _draw_centered, get_font

    bg = Image.new("RGB", (POSTER_W, POSTER_H), (0, 0, 0))
    draw = ImageDraw.Draw(bg)
    font = get_font("bold", 80)
    _draw_centered(
        draw, 500, "TEST", font, "white", stroke_width=2, stroke_fill=(100, 50, 200)
    )
    import numpy as np

    arr = np.array(bg)
    assert arr.max() > 0, "Nothing was drawn"


def test_generate_set_poster_accepts_artists_1001tl_kwarg(tmp_path):
    from PIL import Image

    from festival_organizer.poster import generate_set_poster

    src = tmp_path / "thumb.jpg"
    Image.new("RGB", (1920, 1080), (40, 40, 40)).save(src)
    out = tmp_path / "poster.jpg"

    result = generate_set_poster(
        source_image_path=src,
        output_path=out,
        artist="Dimitri Vegas & Like Mike & Martin Garrix",
        festival="Tomorrowland",
        year="2024",
        artists_1001tl=["Dimitri Vegas & Like Mike", "Martin Garrix"],
    )
    assert result.exists()


def test_cover_poster_version_is_3():
    """Tripwire: bumping the version regenerates every poster on the next
    enrich, so it must be a deliberate act. v3 = accent-slot comma split."""
    from festival_organizer.poster import COVER_POSTER_VERSION

    assert COVER_POSTER_VERSION == 3


# --- year badge tests (Phase A) ---


def test_year_badge_dimensions_and_rounding():
    import numpy as np

    badge = _make_year_badge("2025", (237, 56, 149), size=300)
    assert badge.size == (300, 300)
    assert badge.mode == "RGBA"
    arr = np.array(badge)  # (h, w, 4)
    assert arr[0, 0, 3] == 0  # rounded corner -> transparent
    assert arr[150, 150, 3] == 255  # centre -> opaque


def test_year_badge_full_draws_white_digits():
    import numpy as np

    arr = np.array(_make_year_badge("2025", (40, 80, 180), size=300))
    band = arr[110:190, 40:260]
    white = (
        (band[:, :, 0] > 230)
        & (band[:, :, 1] > 230)
        & (band[:, :, 2] > 230)
        & (band[:, :, 3] > 0)
    )
    assert white.any(), "no white digit pixels found in badge centre band"


def test_generate_album_poster_year_badge_smoke(tmp_path):
    output = tmp_path / "folder.jpg"
    result = generate_album_poster(
        output_path=output,
        festival="EDC Las Vegas",
        date_or_year="2025",
        override_color=(237, 56, 149),
        hero_text=None,
        year_badge="2025",
    )
    assert result == output
    with Image.open(output) as img:
        assert img.size == (POSTER_W, POSTER_H)


# --- _darken_for_white_text (WCAG safeguard) tests (Phase A) ---


def test_darken_for_white_text_darkens_light_color():
    light = (245, 215, 110)
    assert (
        wcag_contrast(255, 255, 255, bg=light) < 3.0
    )  # precondition: too light for white
    out = _darken_for_white_text(light)
    assert wcag_contrast(255, 255, 255, bg=out) >= 3.0


def test_darken_for_white_text_keeps_dark_color():
    dark = (20, 20, 40)
    assert _darken_for_white_text(dark) == dark


def test_darken_for_white_text_preserves_hue_family():
    # Lowering value only: a light yellow stays yellow-ish after darkening.
    r, g, b = _darken_for_white_text((245, 215, 110))
    assert r >= b and g >= b


# --- folder-poster stamp tests (Phase B) ---


def test_folder_poster_version_is_2():
    from festival_organizer.poster import FOLDER_POSTER_VERSION

    assert FOLDER_POSTER_VERSION == 2


def test_build_folder_stamp_distinct_fields():
    from festival_organizer.poster import build_folder_stamp

    base = build_folder_stamp(
        poster_type="year", name="EDC Las Vegas", year="2025", edition=""
    )
    # Identical inputs -> identical bytes.
    assert (
        build_folder_stamp(
            poster_type="year", name="EDC Las Vegas", year="2025", edition=""
        )
        == base
    )
    # Any field change -> different bytes.
    assert (
        build_folder_stamp(
            poster_type="festival", name="EDC Las Vegas", year="2025", edition=""
        )
        != base
    )
    assert (
        build_folder_stamp(poster_type="year", name="EDC", year="2025", edition="")
        != base
    )
    assert (
        build_folder_stamp(
            poster_type="year", name="EDC Las Vegas", year="2024", edition=""
        )
        != base
    )
    assert (
        build_folder_stamp(
            poster_type="year", name="EDC Las Vegas", year="2025", edition="Winter"
        )
        != base
    )


def test_build_folder_stamp_version_bump(monkeypatch):

    before = poster.build_folder_stamp(
        poster_type="year", name="N", year="2025", edition=""
    )
    monkeypatch.setattr(
        poster, "FOLDER_POSTER_VERSION", poster.FOLDER_POSTER_VERSION + 1
    )
    after = poster.build_folder_stamp(
        poster_type="year", name="N", year="2025", edition=""
    )
    assert before != after


# --- accent-slot comma split ---


def test_split_accent_slot_splits_free_text_location():
    from festival_organizer.poster import _split_accent_slot

    head, tail = _split_accent_slot("Portal do Amanhã, Parque Villa-Lobos São Paulo")
    assert head == "Portal do Amanhã"
    assert tail == "Parque Villa-Lobos São Paulo"


def test_split_accent_slot_passes_official_names_through():
    from festival_organizer.poster import _split_accent_slot

    assert _split_accent_slot("Tomorrowland Winter") == ("Tomorrowland Winter", "")
    assert _split_accent_slot("") == ("", "")


def test_generate_set_poster_long_location_smoke(tmp_path):
    """A comma free-text location renders without error; the tail flows into
    the gray venue block (visual assertion covered by _split_accent_slot)."""
    src = tmp_path / "source.png"
    Image.new("RGB", (1280, 720), (100, 50, 200)).save(str(src))

    output = tmp_path / "poster.jpg"
    generate_set_poster(
        source_image_path=src,
        output_path=output,
        artist="ALOK",
        festival="Portal do Amanhã, Parque Villa-Lobos São Paulo",
        date="2026-05-01",
        year="2026",
    )
    assert output.exists()


def test_a_sign_the_font_lacks_is_drawn_as_its_lookalike():
    def drawn(text):
        image = Image.new("RGB", (poster.POSTER_W, 200))
        font = poster.get_font("bold", 80)
        poster._draw_centered(ImageDraw.Draw(image), 20, text, font, "white", 4)
        return image.tobytes()

    assert drawn("A \u2261 B") == drawn("A \u039e B") != drawn("A \uffff B")
