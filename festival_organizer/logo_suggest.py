"""Find logos for places that have none, and let the user approve each one.

Nothing found here is used until the user picks it: a page can show a poster, a cropped
picture or another event's logo, and only a person can tell.

Logging:
    Logger: 'festival_organizer.logo_suggest'
    Key events:
        - logo_suggest.saved (INFO): Approved logo stored
        - logo_suggest.fetch (INFO): Page or image could not be used, with the reason
    See docs/logging.md for full guidelines.
"""

import contextlib
import io
import json
import logging
import os
import re
import subprocess
import sys
import tempfile
import time
import uuid
from collections.abc import Callable
from pathlib import Path
from urllib.parse import quote_plus, urljoin

import requests
from bs4 import BeautifulSoup
from PIL import Image, ImageDraw, ImageOps

from festival_organizer import paths
from festival_organizer.config import Config
from festival_organizer.fanart import USER_AGENT
from festival_organizer.models import MediaFile
from festival_organizer.place_art import place_brand_color
from festival_organizer.poster import generate_edition_poster, get_font
from festival_organizer.tracklists.api import RateLimitError, TracklistError

logger = logging.getLogger(__name__)

MAX_BYTES = 5_000_000
MIN_SIDE = 150
MAX_CANDIDATES = 4
MAX_ATTEMPTS = 10
MAX_REDIRECTS = 5
MAX_SECONDS = 30
MAX_RATIO = 10
MAX_PIXELS = 40_000_000
EXTENSIONS = {"JPEG": "jpg", "PNG": "png", "WEBP": "webp"}


def _skipped(url: str, reason: str) -> None:
    logger.info("logo_suggest.fetch: url=%s status=skipped reason=%s", url, reason)


def download(url: str) -> tuple[bytes, str] | None:
    """Fetch url; its content and final address, or None.

    Every address on the way must be https, and is checked before it is contacted.
    """
    deadline = time.monotonic() + MAX_SECONDS
    try:
        for _hop in range(MAX_REDIRECTS):
            if not url.startswith("https://"):
                _skipped(url, "not_https")
                return None
            with requests.get(
                url,
                headers={"User-Agent": USER_AGENT},
                timeout=15,
                stream=True,
                allow_redirects=False,
            ) as resp:
                if resp.is_redirect:
                    url = urljoin(url, resp.headers["location"])
                    continue
                resp.raise_for_status()
                body = b""
                for chunk in resp.iter_content(65536):
                    body += chunk
                    if len(body) > MAX_BYTES or time.monotonic() > deadline:
                        _skipped(url, "too_large_or_slow")
                        return None
                return body, url
        _skipped(url, "too_many_redirects")
    except (requests.RequestException, ValueError) as e:
        _skipped(url, type(e).__name__)
    return None


def image_extension(data: bytes) -> str:
    """File extension for a usable logo image, or "" when it cannot serve as one."""
    try:
        with Image.open(io.BytesIO(data), formats=list(EXTENSIONS)) as img:
            width, height = img.size
            if (
                max(width, height) < MIN_SIDE
                or max(width, height) > MAX_RATIO * min(width, height)
                or width * height > MAX_PIXELS
            ):
                return ""
            alpha = img.convert("RGBA").getchannel("A").getextrema()
            return "" if alpha == (0, 0) else EXTENSIONS.get(img.format or "", "")
    except (OSError, ValueError, SyntaxError, Image.DecompressionBombError):
        return ""


def _structured_logos(node: object) -> list[str]:
    if isinstance(node, list):
        return [url for item in node for url in _structured_logos(item)]
    if not isinstance(node, dict):
        return []
    logo = node.get("logo")
    if isinstance(logo, dict):
        logo = logo.get("url")
    found = [logo] if isinstance(logo, str) else []
    return found + [u for v in node.values() for u in _structured_logos(v)]


def website_image_urls(html: str, base_url: str) -> list[str]:
    """Images a site presents as its own mark, best first.

    Images that merely have "logo" in their name are left out: those are as often
    a sponsor or an app store button.
    """
    soup = BeautifulSoup(html, "html.parser")
    found: list[str] = []
    for script in soup.select('script[type="application/ld+json"]'):
        with contextlib.suppress(ValueError, RecursionError):
            found += _structured_logos(json.loads(script.get_text()))
    touch = 'link[rel~="apple-touch-icon"], link[rel~="apple-touch-icon-precomposed"]'
    found += [str(e.get("href") or "") for e in soup.select(touch)]
    share = soup.select('meta[property="og:image"]')
    found += [str(e.get("content") or "") for e in share]
    ordered = []
    for url in found:
        # A malformed address must not cost the others.
        with contextlib.suppress(ValueError):
            if url:
                ordered.append(urljoin(base_url, url))
    return list(dict.fromkeys(ordered))


def fetch_website_images(url: str) -> list[str]:
    """Candidate image addresses on the website at url; empty when it cannot be read."""
    page = download(url)
    if page is None:
        return []
    return website_image_urls(page[0].decode("utf-8", "replace"), page[1])


def save_logo(logo_dir: Path, place: str, data: bytes) -> Path:
    """Store data as the place's logo; refuses to replace one that is there."""
    if place in ("", ".", "..") or re.search(r'[<>:"/\\|?*]', place):
        raise ValueError(f"not usable as a folder name: {place}")
    folder = logo_dir / place
    if any((folder / f"logo.{ext}").exists() for ext in ("jpg", "jpeg", "png", "webp")):
        raise FileExistsError(f"{folder} already has a logo")
    folder.mkdir(parents=True, exist_ok=True)
    target = folder / f"logo.{image_extension(data)}"
    partial = folder / f".{uuid.uuid4().hex}.tmp"
    try:
        partial.write_bytes(data)
        partial.replace(target)
    finally:
        partial.unlink(missing_ok=True)
    logger.info("logo_suggest.saved: path=%s", target)
    return target


def _draw_preview(
    target: Path,
    place: str,
    year: str,
    candidates: list[tuple[str, bytes]],
    color: tuple[int, int, int] | None,
) -> None:
    """One picture with each candidate above the poster made with it."""
    width, gap = 400, 30
    sheet = Image.new(
        "RGB", (gap + len(candidates) * (width + gap), 1130), (110, 110, 115)
    )
    draw = ImageDraw.Draw(sheet)
    font = get_font("bold", 40)
    for i, (_label, data) in enumerate(candidates):
        x = gap + i * (width + gap)
        poster = target.with_name(f"poster-{i}.jpg")
        generate_edition_poster(poster, place, year, logo=data, brand_color=color)
        draw.text((x, 15), str(i + 1), font=font, fill="white")
        with Image.open(io.BytesIO(data)) as img:
            logo = ImageOps.contain(img.convert("RGBA"), (width, 400))
        sheet.paste(logo, (x + (width - logo.width) // 2, 80), logo)
        with Image.open(poster) as img:
            sheet.paste(ImageOps.contain(img, (width, 600)), (x, 510))
    sheet.save(target)


def _open_picture(path: Path) -> None:
    """Show path in the default viewer; the address is printed for when that fails.

    The viewer is detached and gets no output: a browser that acts as viewer would
    otherwise write its messages over the question in the terminal.
    """
    if sys.platform == "win32":
        with contextlib.suppress(OSError):
            os.startfile(path)
        return
    if sys.platform != "darwin" and not (
        os.environ.get("DISPLAY") or os.environ.get("WAYLAND_DISPLAY")
    ):
        return
    opener = "open" if sys.platform == "darwin" else "xdg-open"
    with contextlib.suppress(OSError):
        subprocess.Popen(
            [opener, str(path)],
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            start_new_session=True,
        )


def _read_never(state_file: Path) -> set[str]:
    try:
        stored = json.loads(state_file.read_text(encoding="utf-8"))
        return {str(p) for p in stored["never"]}
    except (OSError, ValueError, KeyError, TypeError):
        return set()


def _collect(found: list[tuple[str, str]]) -> list[tuple[str, bytes]]:
    """Download (label, address) pairs; usable, different images only."""
    out: list[tuple[str, bytes]] = []
    for label, url in found[:MAX_ATTEMPTS]:
        if len(out) == MAX_CANDIDATES:
            break
        got = download(url)
        if got is None:
            continue
        if not image_extension(got[0]):
            _skipped(url, "not_a_usable_image")
        elif all(got[0] != data for _l, data in out):
            out.append((label, got[0]))
    return out


def suggest_logos(
    places: dict[str, MediaFile],
    config: Config,
    find: Callable[[str], list[tuple[str, str]]],
    *,
    logo_dir: Path,
    state_file: Path,
    ask: Callable[[str], str] = input,
    say: Callable[[str], None] = print,
) -> list[str]:
    """Offer logos for places, one at a time; returns the places that got one.

    Args:
        places: Display name of each place without a logo, with one of its videos
        find: Gives (label, image address) pairs for a tracklist address
        logo_dir: Folder that holds a folder with a logo per place
        state_file: Remembers the places the user does not want to be asked about
    """
    never = _read_never(state_file)
    saved: list[str] = []
    online = True
    with tempfile.TemporaryDirectory(
        prefix="cratedigger-", ignore_cleanup_errors=True
    ) as tmp:
        for number, (place, mf) in enumerate(places.items()):
            if place in never:
                continue
            say(f"\n{place}")
            found: list[tuple[str, str]] = []
            if online and mf.tracklists_url:
                try:
                    found = find(mf.tracklists_url)
                except RateLimitError as e:
                    online = False
                    say(f"  {e}. Not asking 1001Tracklists again in this run.")
                except TracklistError as e:
                    say(f"  1001Tracklists: {e}")
            answer = _ask_about(
                place, mf, config, found, Path(tmp) / str(number), ask, say
            )
            if answer == "quit":
                break
            if answer == "never":
                never.add(place)
                try:
                    paths.ensure_parent(state_file).write_text(
                        json.dumps({"never": sorted(never)}, ensure_ascii=False),
                        encoding="utf-8",
                    )
                except OSError as e:
                    say(f"  Could not remember that: {e}")
            elif isinstance(answer, bytes):
                try:
                    say(f"  Saved: {save_logo(logo_dir, place, answer)}")
                    saved.append(place)
                except (OSError, ValueError) as e:
                    say(f"  Not saved: {e}")
    return saved


def _ask_about(
    place: str,
    mf: MediaFile,
    config: Config,
    found: list[tuple[str, str]],
    folder: Path,
    ask: Callable[[str], str],
    say: Callable[[str], None],
) -> bytes | str:
    """The chosen image, or "skip", "never" or "quit"."""
    folder.mkdir()
    show = True
    round_no = 0
    candidates: list[tuple[str, bytes]] = []
    while True:
        if show:
            candidates = _collect(found)
            if candidates:
                round_no += 1
                sheet = folder / f"preview-{round_no}.png"
                color = place_brand_color(config, mf)
                _draw_preview(sheet, place, mf.year, candidates, color)
                for i, (label, _data) in enumerate(candidates, 1):
                    say(f"  {i}: {label}")
                say(f"  Preview: {sheet}")
                _open_picture(sheet)
            else:
                query = quote_plus(f"{place} logo site:ra.co")
                say("  No logo found. Search by hand on Resident Advisor:")
                say(f"  https://www.google.com/search?q={query}")
            show = False
        use = "number = use it, " if candidates else ""
        try:
            answer = ask(
                f"  {use}(w)ebsite, (s)kip, (n)ever ask again, (q)uit: "
            ).strip()
            if answer.lower() in ("w", "website"):
                address = ask("  Address of the website: ").strip()
                if address:
                    if "://" not in address:
                        address = f"https://{address}"
                    found = [(u, u) for u in fetch_website_images(address)]
                    show = True
                continue
        except (EOFError, KeyboardInterrupt):
            return "quit"
        word = {"s": "skip", "n": "never", "q": "quit"}.get(answer.lower()[:1])
        if word and answer.lower() in (word[0], word):
            return word
        if answer.isdecimal() and 1 <= int(answer) <= len(candidates):
            return candidates[int(answer) - 1][1]
        say("  Please answer with one of the choices.")
