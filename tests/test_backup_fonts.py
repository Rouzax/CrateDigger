import hashlib
import logging

import pytest
from PIL import Image, ImageDraw

from festival_organizer import backup_fonts, logo_pack, poster
from festival_organizer.backup_fonts import _path as real_path
from festival_organizer.fonts import get_font_path


@pytest.fixture(autouse=True)
def fresh(monkeypatch):
    monkeypatch.setattr(backup_fonts, "_unavailable", set())
    monkeypatch.setattr(backup_fonts, "_reported", set())


@pytest.fixture
def backup(monkeypatch):
    """A stand-in: the poster font lacks Hebrew letters, and the light font has them."""
    light = get_font_path("light")
    monkeypatch.setattr(backup_fonts, "_path", lambda _key: light)
    monkeypatch.setattr(
        backup_fonts, "_has", lambda path, char: path == light or char < "\u0590"
    )
    return light


def parts(text):
    font = poster.get_font("bold", 80)
    return [
        ("main" if part_font is font else "backup", part)
        for part_font, part in backup_fonts.split(font, text)
    ]


def test_text_the_poster_font_has_is_one_part():
    assert parts("Tiësto & Ørjan, Жанна Ψ") == [("main", "Tiësto & Ørjan, Жанна Ψ")]
    assert parts("") == []


def test_words_in_one_backup_font_stay_together(backup):
    assert parts("A \u05d0\u05d1 \u05d2 B") == [
        ("main", "A "),
        ("backup", "\u05d0\u05d1 \u05d2"),
        ("main", " B"),
    ]
    assert parts("\u05d0\u05d1!") == [("backup", "\u05d0\u05d1"), ("main", "!")]


def test_the_name_is_drawn_and_measured_with_the_backup_font(backup):
    font = poster.get_font("bold", 80)
    text = "AB \u05d0\u05d1"
    image = Image.new("RGB", (poster.POSTER_W, 200))
    poster._draw_centered(ImageDraw.Draw(image), 20, text, font, "white", 6)
    box = image.getbbox()
    assert box is not None
    left, _top, right, _bottom = box
    assert abs((left + right) // 2 - poster.POSTER_W // 2) < 15
    assert poster.measure_w(font, text) > poster.measure_w(font, "AB ")


def test_a_character_without_any_font_is_reported_once(caplog, monkeypatch):
    monkeypatch.setattr(backup_fonts, "_path", lambda _key: get_font_path("bold"))
    with caplog.at_level(logging.WARNING):
        assert parts("\u05d0") == parts("\u05d0") == [("main", "\u05d0")]
    assert caplog.text.count("backup_font.missing") == 1


def test_a_font_is_downloaded_once_and_checked(monkeypatch, caplog):
    calls = []
    data = b"a font"

    def download(url, _limit):
        calls.append(url)
        return data

    monkeypatch.setattr(logo_pack, "download", download)
    with caplog.at_level(logging.WARNING):
        assert real_path("thai") is None
        assert real_path("thai") is None
    assert len(calls) == 1 and caplog.text.count("backup_font.unavailable") == 1
    assert calls[0].endswith("/ofl/notosansthai/NotoSansThai%5Bwdth%2Cwght%5D.ttf")

    backup_fonts._unavailable.clear()
    digest = hashlib.sha256(data).hexdigest()
    monkeypatch.setitem(backup_fonts._FONTS, "thai", ("x.ttf", digest))
    first = real_path("thai")
    assert first is not None and first.read_bytes() == data
    assert real_path("thai") == first and len(calls) == 2
