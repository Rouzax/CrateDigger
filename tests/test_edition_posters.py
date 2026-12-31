"""Festival edition posters for the Kodi add-on."""

import json
import logging
from pathlib import Path

import numpy as np
import pytest
from PIL import Image

from festival_organizer import edition_posters, kodi_index
from festival_organizer.config import Config
from festival_organizer.edition_posters import OUTPUT_SUBDIR, write_edition_posters
from festival_organizer.models import festival_album
from festival_organizer.poster import generate_edition_poster
from tests.conftest import TEST_CONFIG, make_mediafile


@pytest.fixture
def config():
    return Config(TEST_CONFIG)


def _image(path: Path, color, size=(1280, 720)) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    Image.new("RGB", size, color).save(path)
    return path


def _set(root: Path, artist: str, festival="Head Trip", year="2026", color=None, **kw):
    path = root / artist / f"{year} - {artist} - {festival}.mkv"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(b"video")
    if color:
        _image(path.with_name(f"{path.stem}-thumb.jpg"), color)
    kw.setdefault("content_type", "festival_set")
    mf = make_mediafile(
        source_path=path, artist=artist, festival=festival, year=year, **kw
    )
    return path, mf


def _jpgs(root: Path) -> set[str]:
    return {p.name for p in (root / OUTPUT_SUBDIR).glob("*.jpg")}


def _logo(root: Path, place: str, color=(200, 30, 30)) -> Path:
    return _image(
        root / ".cratedigger" / "places" / place / "logo.png", color, (550, 550)
    )


def test_festival_album_matches_the_nfo_album(tmp_path, config):
    from festival_organizer.nfo import generate_nfo_xml

    path, mf = _set(tmp_path, "A")
    assert festival_album(mf, config) == ("Head Trip", "Head Trip 2026")
    assert "<album>Head Trip 2026</album>" in generate_nfo_xml(mf, path, config)


def test_one_poster_per_edition_and_year(tmp_path, config):
    files = [
        _set(tmp_path, "A", color="red"),
        _set(tmp_path, "B", color="blue"),
        _set(tmp_path, "A", year="2025", color="red"),
    ]
    result = write_edition_posters(files, config, tmp_path)
    assert set(result.posters) == {"Head Trip 2026", "Head Trip 2025"}
    assert (result.drawn, result.current, result.failed) == (3, 0, 0)
    for poster in result.posters.values():
        assert poster.parent == tmp_path / OUTPUT_SUBDIR
        with Image.open(poster) as im:
            assert (im.size, im.format) == ((1000, 1500), "JPEG")
    assert result.posters["Head Trip 2026"].name.startswith("head-trip-2026-")


def test_a_festival_gets_one_poster_from_its_newest_edition(tmp_path, config):
    files = [
        _set(tmp_path, "A", year="2024", color="red"),
        _set(tmp_path, "B", year="2025", color="blue"),
        _set(tmp_path, "C", "Other Fest", color="green"),
    ]
    result = write_edition_posters(files, config, tmp_path)
    assert set(result.festivals) == {"Head Trip", "Other Fest"}
    poster = result.festivals["Head Trip"]
    assert poster.name.startswith("head-trip-") and "2025" not in poster.name[:15]
    with Image.open(poster) as im:
        red, _green, blue = im.convert("RGB").getpixel((500, 200))
    assert blue > red

    # An older year changes nothing, a newer one gives the poster its photo.
    files.append(_set(tmp_path, "D", year="2023", color="red"))
    assert write_edition_posters(files, config, tmp_path).festivals == result.festivals
    files.append(_set(tmp_path, "E", year="2026", color="red"))
    after = write_edition_posters(files, config, tmp_path).festivals
    assert after["Head Trip"] != poster
    assert after["Other Fest"] == result.festivals["Other Fest"]
    assert poster.exists()
    write_edition_posters(files, config, tmp_path)
    assert not poster.exists() and after["Head Trip"].exists()


def test_without_a_year_the_name_sits_lower(tmp_path):
    def lowest_text(year):
        out = generate_edition_poster(tmp_path / "p.jpg", "Head Trip", year)
        with Image.open(out) as im:
            rows = np.asarray(im.convert("L")).max(axis=1) > 230
        return int(np.flatnonzero(rows)[0])

    assert lowest_text("") - lowest_text("2026") == 165


@pytest.mark.parametrize("year", ["", "2026"])
def test_the_logo_stays_in_place_whatever_the_name(tmp_path, year):
    logo = _image(tmp_path / "logo.png", (0, 255, 0), (550, 550)).read_bytes()

    def rows(name):
        """First and last row of the logo, and the first row of the name."""
        out = generate_edition_poster(
            tmp_path / "p.jpg", name, year, logo=logo, brand_color=(90, 20, 20)
        )
        with Image.open(out) as im:
            column = np.asarray(im.convert("RGB"), int)[:, 400:600]
        green = np.flatnonzero((column[..., 1] - column[..., 0] > 150).any(axis=1))
        white = np.flatnonzero((column.min(axis=2) > 230).any(axis=1))
        return int(green[0]), int(green[-1]), int(white[0])

    short, long = rows("AMF"), rows("Dreamstate Australia")
    assert short[:2] == long[:2]
    assert long[2] < short[2], "the second name has two lines"
    very_long = rows("One Festival Name That Really Needs Three Or More Lines Here")
    for _first, last, text in (short, long, very_long):
        assert last < text


def test_unchanged_input_leaves_the_file_alone(tmp_path, config):
    files = [_set(tmp_path, "A", color="red")]
    first = write_edition_posters(files, config, tmp_path).posters["Head Trip 2026"]
    before = first.stat().st_mtime_ns
    again = write_edition_posters(files, config, tmp_path)
    assert (again.drawn, again.current) == (0, 2)
    assert first.stat().st_mtime_ns == before
    assert write_edition_posters(files, config, tmp_path, force=True).drawn == 2


def test_photo_comes_from_main_stage_then_earliest_date(tmp_path, config):
    files = [
        _set(tmp_path, "Early", color=(0, 0, 250), date="2026-05-01", stage="Tent"),
        _set(tmp_path, "Main", color=(250, 0, 0), date="2026-05-03", stage="Mainstage"),
        _set(
            tmp_path, "Late", color=(0, 250, 0), date="2026-05-04", stage="Main Stage"
        ),
    ]
    poster = write_edition_posters(files, config, tmp_path).posters["Head Trip 2026"]
    with Image.open(poster) as im:
        r, g, b = im.convert("RGB").getpixel((500, 100))
    assert r > 150 and g < 60 and b < 60


def test_photo_is_blurred_beyond_recognition(tmp_path):
    """A sharp photo makes the edition look like one set, and text in it gets cut off."""
    stripes = np.zeros((720, 1280, 3), np.uint8)
    stripes[:, np.arange(1280) // 40 % 2 == 0] = 255
    photo = tmp_path / "photo.png"
    Image.fromarray(stripes).save(photo)
    out = generate_edition_poster(
        tmp_path / "p.jpg", name="Head Trip", year="2026", photo=photo.read_bytes()
    )
    with Image.open(out) as im:
        row = np.asarray(im.convert("L"), int)[200, 200:800]
    assert row.mean() > 60
    assert row.max() - row.min() < 40


def test_logo_replaces_photo_and_old_poster_goes_one_run_later(tmp_path, config):
    files = [_set(tmp_path, "A", color="red")]
    old = write_edition_posters(files, config, tmp_path).posters["Head Trip 2026"]
    _logo(tmp_path, "Head Trip")
    result = write_edition_posters(files, config, tmp_path)
    new = result.posters["Head Trip 2026"]
    assert new != old
    assert old.exists() and new.exists()
    write_edition_posters(files, config, tmp_path)
    assert _jpgs(tmp_path) == {new.name, result.festivals["Head Trip"].name}


def test_poster_wanted_again_is_not_deleted(tmp_path, config):
    files = [_set(tmp_path, "A", color="red")]
    old = write_edition_posters(files, config, tmp_path).posters["Head Trip 2026"]
    logo = _logo(tmp_path, "Head Trip")
    write_edition_posters(files, config, tmp_path)
    logo.unlink()
    write_edition_posters(files, config, tmp_path)
    assert old.exists()


def test_removed_edition_goes_one_run_later(tmp_path, config):
    keep = _set(tmp_path, "A", color="red")
    gone = _set(tmp_path, "A", year="2025", color="red")
    first = write_edition_posters([keep, gone], config, tmp_path)
    write_edition_posters([keep], config, tmp_path)
    assert first.posters["Head Trip 2025"].exists()
    write_edition_posters([keep], config, tmp_path)
    assert not first.posters["Head Trip 2025"].exists()


def test_empty_scan_deletes_nothing(tmp_path, config):
    files = [_set(tmp_path, "A", color="red")]
    write_edition_posters(files, config, tmp_path)
    before = _jpgs(tmp_path)
    for _ in range(3):
        write_edition_posters([], config, tmp_path)
    assert _jpgs(tmp_path) == before


def test_incomplete_scan_neither_deletes_nor_marks(tmp_path, config):
    keep = _set(tmp_path, "A", color="red")
    missed = _set(tmp_path, "A", year="2025", color="red")
    write_edition_posters([keep, missed], config, tmp_path)
    before = _jpgs(tmp_path)
    for _ in range(3):
        write_edition_posters([keep], config, tmp_path, complete=False)
    # Had a partial run marked the poster, this first complete one would delete it.
    write_edition_posters([keep], config, tmp_path)
    assert _jpgs(tmp_path) == before


def test_video_whose_tags_cannot_be_read_costs_no_poster(tmp_path, config):
    keep = _set(tmp_path, "A", color="red")
    path, mf = _set(tmp_path, "A", year="2025", color="red")
    write_edition_posters([keep, (path, mf)], config, tmp_path)
    before = _jpgs(tmp_path)
    mf.content_type, mf.metadata_read = "unknown", False
    for _ in range(3):
        write_edition_posters([keep, (path, mf)], config, tmp_path)
    assert _jpgs(tmp_path) == before


def test_last_edition_goes_when_other_videos_remain(tmp_path, config):
    concert = _set(tmp_path, "C", content_type="concert_film")
    write_edition_posters([_set(tmp_path, "A"), concert], config, tmp_path)
    for _ in range(2):
        write_edition_posters([concert], config, tmp_path)
    assert _jpgs(tmp_path) == set()


def test_locked_file_does_not_stop_cleanup_of_the_others(tmp_path, config, monkeypatch):
    keep = _set(tmp_path, "A", color="red")
    old = [_set(tmp_path, "A", year=y, color="red") for y in ("2023", "2024")]
    first = write_edition_posters([keep, *old], config, tmp_path)
    write_edition_posters([keep], config, tmp_path)
    locked = first.posters["Head Trip 2023"]
    real = Path.unlink

    def unlink(self, *args, **kwargs):
        if self == locked:
            raise PermissionError("in use")
        real(self, *args, **kwargs)

    with monkeypatch.context() as m:
        m.setattr(Path, "unlink", unlink)
        write_edition_posters([keep], config, tmp_path)
    assert locked.exists() and not first.posters["Head Trip 2024"].exists()
    write_edition_posters([keep], config, tmp_path)
    assert not locked.exists()


def test_image_that_fails_to_read_keeps_the_poster_and_retries(
    tmp_path, config, monkeypatch
):
    files = [_set(tmp_path, "A", color="red"), _set(tmp_path, "B", "Other")]
    write_edition_posters(files, config, tmp_path)
    before = _jpgs(tmp_path)
    real = Path.read_bytes

    def read_bytes(self):
        if self.name.endswith("-thumb.jpg"):
            raise PermissionError("share is away")
        return real(self)

    with monkeypatch.context() as m:
        m.setattr(Path, "read_bytes", read_bytes)
        for _ in range(3):
            result = write_edition_posters(files, config, tmp_path)
            assert (result.current, result.failed) == (2, 2)
    assert _jpgs(tmp_path) == before
    assert write_edition_posters(files, config, tmp_path).current == 4


def test_invalid_color_fails_one_edition_only(tmp_path, config, monkeypatch):
    def color(_config, mf):
        if mf.festival == "Bad":
            raise ValueError("not a color")

    monkeypatch.setattr(edition_posters, "place_brand_color", color)
    files = [_set(tmp_path, "A", "Bad"), _set(tmp_path, "A", "Good")]
    result = write_edition_posters(files, config, tmp_path)
    assert (set(result.posters), result.failed) == ({"Good 2026"}, 2)


def test_oversized_image_gives_a_plain_poster(tmp_path, config, monkeypatch):
    monkeypatch.setattr(Image, "MAX_IMAGE_PIXELS", 400_000)
    result = write_edition_posters([_set(tmp_path, "A", color="red")], config, tmp_path)
    assert (result.drawn, result.failed) == (2, 0)


def test_transparent_palette_logo_stays_transparent(tmp_path):
    import io

    logo = Image.new("P", (550, 550), 0)
    logo.putpalette([0, 255, 0] + [255, 255, 255] * 255)
    buf = io.BytesIO()
    logo.save(buf, "PNG", transparency=0)
    out = generate_edition_poster(
        tmp_path / "p.jpg", "X", "2026", logo=buf.getvalue(), brand_color=(200, 0, 0)
    )
    with Image.open(out) as im:
        _r, g, _b = im.convert("RGB").getpixel((500, 400))
    assert g < 60


def test_files_of_others_are_never_deleted(tmp_path, config):
    files = [_set(tmp_path, "A", color="red")]
    write_edition_posters(files, config, tmp_path)
    mine = _image(tmp_path / OUTPUT_SUBDIR / "my own picture.jpg", "white", (10, 10))
    for _ in range(3):
        write_edition_posters(files, config, tmp_path)
    assert mine.exists()


def test_names_that_slug_alike_get_their_own_file(tmp_path, config):
    files = [
        _set(tmp_path, "A", festival="[UNVRS] Ibiza"),
        _set(tmp_path, "B", festival="UNVRS Ibiza"),
    ]
    names = [
        p.name for p in write_edition_posters(files, config, tmp_path).posters.values()
    ]
    assert len(set(names)) == 2
    assert all(n.startswith("unvrs-ibiza-2026-") for n in names)


def test_name_without_latin_letters_still_gets_a_file(tmp_path, config):
    files = [_set(tmp_path, "A", festival="東京", year="")]
    result = write_edition_posters(files, config, tmp_path)
    assert result.posters["東京"].exists()


@pytest.mark.parametrize("broken", ["photo", "logo"])
def test_unreadable_image_gives_plain_poster_and_warning(
    tmp_path, config, caplog, broken
):
    path, mf = _set(tmp_path, "A", color="red")
    if broken == "photo":
        path.with_name(f"{path.stem}-thumb.jpg").write_bytes(b"not an image")
    else:
        _logo(tmp_path, "Head Trip").write_bytes(b"not an image")
    with caplog.at_level(logging.WARNING):
        result = write_edition_posters([(path, mf)], config, tmp_path)
    assert (result.drawn, result.failed) == (2, 0)
    assert "poster.background" in caplog.text


def test_concerts_and_sets_without_an_event_name_are_left_out(tmp_path, config):
    files = [
        _set(tmp_path, "A", content_type="concert_film"),
        _set(tmp_path, "B", festival=""),
    ]
    assert write_edition_posters(files, config, tmp_path).posters == {}


def test_event_name_stored_as_stage_gets_a_poster_like_its_nfo_album(tmp_path, config):
    files = [_set(tmp_path, "A", festival="", stage="All Day Rave, H7 Warehouse")]
    posters = write_edition_posters(files, config, tmp_path).posters
    assert set(posters) == {"All Day Rave, H7 Warehouse 2026"}


def test_failed_write_is_reported_and_leaves_no_partial_file(
    tmp_path, config, monkeypatch, caplog
):
    def fail(output_path, **_kw):
        output_path.write_bytes(b"half")
        raise OSError("disk full")

    monkeypatch.setattr(edition_posters, "generate_edition_poster", fail)
    with caplog.at_level(logging.WARNING):
        result = write_edition_posters([_set(tmp_path, "A")], config, tmp_path)
    assert (result.failed, result.posters) == (2, {})
    assert "disk full" in caplog.text
    assert list((tmp_path / OUTPUT_SUBDIR).glob("*")) == []


def test_dark_brand_color_is_brightened_for_the_year(tmp_path):
    out = generate_edition_poster(
        tmp_path / "p.jpg", name="Laroc Club", year="2026", brand_color=(51, 5, 141)
    )
    with Image.open(out) as im:
        band = im.convert("RGB").crop((250, 1040, 750, 1260))
        brightest = np.asarray(band, dtype=int).sum(axis=2).max()
    assert brightest > 350


def test_long_and_comma_names_render(tmp_path):
    for name in (
        "Portal do Amanhã, Parque Villa-Lobos São Paulo",
        "Tomorrowland Around The World And A Very Long Extra Name Indeed",
    ):
        generate_edition_poster(tmp_path / "p.jpg", name=name, year="2026")
        with Image.open(tmp_path / "p.jpg") as im:
            assert im.size == (1000, 1500)


def test_setting_is_off_by_default():
    assert Config({}).kodi_addon_files is False
    assert Config({"kodi": {"addon_files": True}}).kodi_addon_files is True


@pytest.fixture
def cli_library(tmp_path, monkeypatch):
    """A two-artist library; returns run(*args, addon=True) -> (exit code, posters)."""
    from festival_organizer import cli

    lib = tmp_path / "lib"
    (lib / ".cratedigger").mkdir(parents=True)
    sets = dict(
        [_set(lib, "A", color="red"), _set(lib, "B", "Other Fest", color="blue")]
    )

    def analyse(files, _root, _config, **_kw):
        return [(f, sets[f.resolve()]) for f in files]

    monkeypatch.setattr(cli, "_analyse_parallel", analyse)
    monkeypatch.setattr(cli, "run_pipeline", lambda *_a, **_k: [])
    monkeypatch.setattr(kodi_index, "read_tracks", lambda _video: [])

    def run(*args, addon=True):
        cfg = lib / ".cratedigger" / "config.toml"
        cfg.write_text(f"[kodi]\naddon_files = {str(addon).lower()}\n")
        return cli.run(["enrich", *args]), _jpgs(lib)

    run.lib = lib
    return run


def test_enrich_writes_nothing_unless_turned_on(cli_library):
    assert cli_library(str(cli_library.lib), addon=False) == (0, set())
    assert not (cli_library.lib / ".cratedigger" / "kodi").exists()


def test_enrich_on_one_artist_covers_the_whole_library(cli_library, capsys):
    code, posters = cli_library(str(cli_library.lib / "A"))
    assert (code, len(posters)) == (0, 4)
    assert "Festival posters: 4 drawn, 0 up to date" in capsys.readouterr().out


def test_enrich_with_only_still_updates_the_addon_files(cli_library):
    code, posters = cli_library(str(cli_library.lib), "--only", "nfo")
    assert (code, len(posters)) == (0, 4)


def _index(lib: Path) -> dict:
    return json.loads((lib / kodi_index.INDEX_FILE).read_text(encoding="utf-8"))


def test_enrich_writes_the_index_of_the_whole_library(cli_library, capsys, monkeypatch):
    lib = cli_library.lib
    cli_library(str(lib / "A"))
    index = _index(lib)
    assert len(index["sets"]) == 2
    assert all((lib / e["poster"]["path"]).exists() for e in index["editions"])
    assert "Kodi add-on index: 2 sets" in capsys.readouterr().out
    monkeypatch.chdir(lib)
    assert cli_library(".")[0] == 0
    assert _index(lib)["sets"] == index["sets"]


def test_a_kept_set_keeps_its_older_poster(cli_library, monkeypatch):
    lib = cli_library.lib
    cli_library(str(lib))
    _logo(lib, "Other Fest")

    def read(video):
        if video.parent.name == "B":
            raise OSError("share gone")
        return []

    monkeypatch.setattr(kodi_index, "read_tracks", read)
    for _ in range(3):
        cli_library(str(lib))
        editions = _index(lib)["editions"]
        assert len(editions) == 2
        assert all((lib / e["poster"]["path"]).exists() for e in editions)


def test_posters_stay_when_the_index_cannot_be_replaced(tmp_path, config):
    files = [_set(tmp_path, "A", color="red")]
    old = write_edition_posters(files, config, tmp_path).posters["Head Trip 2026"]
    _logo(tmp_path, "Head Trip")
    for _ in range(3):
        write_edition_posters(files, config, tmp_path, publish=lambda _posters: False)
    assert old.exists()


def test_enrich_survives_a_folder_it_cannot_write(cli_library, capsys):
    (cli_library.lib / ".cratedigger" / "kodi").write_text("in the way")
    code, posters = cli_library(str(cli_library.lib))
    assert (code, posters) == (0, set())
    assert "4 failed" in capsys.readouterr().out


def test_enrich_keeps_posters_when_the_scan_missed_files(cli_library, monkeypatch):
    from festival_organizer import cli

    lib = str(cli_library.lib)
    _code, before = cli_library(lib)
    real = cli.scan_folder
    monkeypatch.setattr(cli, "scan_folder", lambda root, cfg: real(root, cfg)[:1])
    for _ in range(3):
        assert cli_library(lib) == (0, before)


def test_organize_with_enrich_covers_the_destination(cli_library, tmp_path):
    from festival_organizer import cli

    lib = cli_library.lib
    cli_library(str(lib), addon=True)
    before = _jpgs(lib)
    for poster in (lib / OUTPUT_SUBDIR).glob("*.jpg"):
        poster.unlink()
    # The source is a folder inside the library, so its files are known to the stub.
    assert cli.run(["organize", str(lib / "A"), "--output", str(lib), "--enrich"]) == 0
    assert _jpgs(lib) == before
