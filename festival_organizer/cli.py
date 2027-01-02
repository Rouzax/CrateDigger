"""Command-line interface with workflow-oriented subcommands."""

from __future__ import annotations

import logging
import sys
import time
import types
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor, as_completed
from enum import StrEnum
from pathlib import Path
from typing import TYPE_CHECKING, Annotated

if TYPE_CHECKING:
    from rich.console import Console

    from festival_organizer.config import Config
    from festival_organizer.models import MediaFile

import typer

from festival_organizer import metadata, paths
from festival_organizer.analyzer import analyse_file
from festival_organizer.classifier import classify
from festival_organizer.config import load_config
from festival_organizer.console import escape, make_console, print_error
from festival_organizer.library import init_library, resolve_library_root
from festival_organizer.log import setup_logging
from festival_organizer.metadata import configure_tools
from festival_organizer.models import PLACE_KINDS
from festival_organizer.operations import (
    AlbumArtistMbidsOperation,
    AlbumPosterOperation,
    ArtOperation,
    ChapterArtistMbidsOperation,
    CoverEmbedOperation,
    FanartOperation,
    NfoOperation,
    OrganizeOperation,
    PosterOperation,
    TagsOperation,
)
from festival_organizer.progress import (
    EnrichContractProgress,
    OrganizeContractProgress,
    OrganizeEnrichProgress,
    ProgressPrinter,
)
from festival_organizer.runner import run_pipeline
from festival_organizer.scanner import scan_folder, scan_is_complete
from festival_organizer.templates import render_filename, render_folder

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Constants for _run_check_impl
# ---------------------------------------------------------------------------

_CD_TOOLS: list[tuple[str, str, bool]] = [
    # (metadata attr name, display name, required)
    ("FFPROBE_PATH", "ffprobe", True),
    ("MKVEXTRACT_PATH", "mkvextract", True),
    ("MKVPROPEDIT_PATH", "mkvpropedit", True),
    ("MKVMERGE_PATH", "mkvmerge", True),
]

_CD_PACKAGES: list[str] = [
    "beautifulsoup4",
    "Pillow",
    "ftfy",
    "numpy",
    "requests",
    "rich",
    "typer",
]

# Asset probe for `--check`. Each entry is (label, resolver, description, severity).
# severity is "warning" (degrades a workflow) or "info" (genuinely optional, no count).
# The resolver is called at check time so tests can monkeypatch the paths
# module without needing to reload this list. Routed through
# ``festival_organizer.paths`` so the probe follows platformdirs layout.
_CD_ASSETS: list[tuple[str, Callable[[], Path], str, str]] = [
    ("config.toml", lambda: paths.config_file(), "user config", "warning"),
    ("places.json", lambda: paths.places_file(), "curated place aliases", "warning"),
    ("artists.json", lambda: paths.artists_file(), "curated artist aliases", "info"),
    (
        "artist_mbids.json",
        lambda: paths.artist_mbids_file(),
        "curated MBID overrides",
        "info",
    ),
    (
        "artist_deezer_ids.json",
        lambda: paths.artist_deezer_ids_file(),
        "curated Deezer artist overrides",
        "info",
    ),
    (
        "artist_spotify_ids.json",
        lambda: paths.artist_spotify_ids_file(),
        "curated Spotify artist overrides",
        "info",
    ),
]


# ---------------------------------------------------------------------------
# Shared type aliases (single source of truth for help text)
# ---------------------------------------------------------------------------

RootArg = Annotated[str, typer.Argument(help="File or folder to process")]
LibraryArg = Annotated[str, typer.Argument(help="Library folder to process")]
OutputOpt = Annotated[str | None, typer.Option("--output", "-o", help="Output folder")]
ConfigOpt = Annotated[str | None, typer.Option("--config", help="Path to config.toml")]
QuietOpt = Annotated[
    bool, typer.Option("--quiet", "-q", help="Suppress per-file progress")
]
VerboseOpt = Annotated[
    bool, typer.Option("--verbose", "-v", help="Show detailed progress and decisions")
]
DebugOpt = Annotated[
    bool,
    typer.Option("--debug", help="Show cache hits, retries, and internal mechanics"),
]


class Layout(StrEnum):
    artist_flat = "artist_flat"
    place_flat = "place_flat"
    artist_nested = "artist_nested"
    place_nested = "place_nested"


LayoutOpt = Annotated[Layout | None, typer.Option("--layout", help="Folder layout")]


# ---------------------------------------------------------------------------
# Typer app
# ---------------------------------------------------------------------------

app = typer.Typer(
    name="cratedigger",
    help="CrateDigger: Festival set & concert library manager\n\nWorkflow: identify -> organize -> enrich",
    rich_markup_mode="rich",
    no_args_is_help=False,
    add_completion=False,
)


def _print_version_with_freshness(console: Console) -> None:
    """Print 'cratedigger X.Y.Z' and an indented freshness annotation.

    Always performs a live fetch (force=True) when not env-suppressed, so the
    user gets a definitive answer for the moment they ran --version.
    """
    from importlib.metadata import PackageNotFoundError, version

    from festival_organizer.update_check import (
        _is_newer,
        _is_suppressed_explicit,
        _read_cache,
        _upgrade_command,
        refresh_update_cache,
    )

    logging.getLogger("festival_organizer.update_check").debug(
        "version freshness check requested via --version"
    )

    try:
        installed = version("cratedigger")
    except PackageNotFoundError:
        installed = "unknown"

    typer.echo(f"cratedigger {installed}")

    if installed == "unknown":
        return
    if _is_suppressed_explicit():
        return

    refresh_update_cache(force=True)
    entry = _read_cache()
    latest = entry.get("latest_version") if entry else None
    if latest is None:
        # Fetch failed; stay silent in --version output (matches implicit-notice
        # contract). --check surfaces this state instead.
        return
    if _is_newer(installed=installed, candidate=latest):
        cmd = _upgrade_command()
        # ASCII "->" on purpose: this line must survive cp1252 pipes
        # (scheduled runs capture output), where a Unicode arrow raises
        # UnicodeEncodeError.
        console.print(
            f"[yellow]![/yellow] A new cratedigger version is available: "
            f"{installed} -> {latest}"
        )
        console.print(f"  Upgrade: [cyan]{cmd}[/cyan]")
    else:
        console.print("  [dim](latest)[/dim]")


def _pick_version_line(output: str) -> str:
    """Return the most informative line from a tool's --version output.

    Prefers the first line that contains a digit (a version number). Falls back
    to the first non-empty line. Needed because some tools (mediainfo) print
    a banner on line 1 and the version on line 2.
    """
    lines = [ln.strip() for ln in output.splitlines() if ln.strip()]
    for ln in lines:
        if any(ch.isdigit() for ch in ln):
            return ln
    return lines[0] if lines else ""


def _run_email_test_impl(con: Console) -> int:
    """Send a sample email and report the outcome. Returns a process exit code."""
    from festival_organizer import notify
    from festival_organizer.config import load_config

    config = load_config()
    try:
        recipients = notify.notify_test(config)
    except ValueError as e:
        con.print(f"[red]✗[/red] Email not configured: {e}")
        return 1
    except Exception as e:
        con.print(f"[red]✗[/red] Email test failed: {e}")
        return 1
    con.print(f"[green]✓[/green] Test email sent to {', '.join(recipients)}")
    return 0


def _run_check_impl(con: Console) -> int:
    import subprocess
    from importlib.metadata import PackageNotFoundError
    from importlib.metadata import version as pkg_version

    from festival_organizer import metadata
    from festival_organizer.config import load_config
    from festival_organizer.frame_sampler import _HAS_CV2
    from festival_organizer.metadata import get_install_hint
    from festival_organizer.subprocess_utils import tracked_run

    errors = warnings = 0

    # --- Tools ---
    con.print("\n[bold]Tools[/bold]")
    for attr, display, required in _CD_TOOLS:
        path = getattr(metadata, attr, None)
        if path is None:
            marker = "[red]\u2717[/red]" if required else "[yellow]![/yellow]"
            con.print(f"  {marker} {display:<14} not found")
            hint = get_install_hint(display)
            if hint:
                con.print(f"    [cyan]{hint}[/cyan]")
            if required:
                errors += 1
            else:
                warnings += 1
        else:
            try:
                r = tracked_run(
                    [path, "--version"],
                    capture_output=True,
                    text=True,
                    timeout=5,
                    check=False,
                )
                version_line = _pick_version_line(r.stdout or r.stderr or "")
                if version_line:
                    con.print(f"  [green]\u2713[/green] {display:<14} {version_line}")
                else:
                    marker = "[red]\u2717[/red]" if required else "[yellow]![/yellow]"
                    con.print(
                        f"  {marker} {display:<14} version probe returned no output"
                    )
                    if required:
                        errors += 1
                    else:
                        warnings += 1
            except (OSError, subprocess.SubprocessError) as exc:
                marker = "[red]\u2717[/red]" if required else "[yellow]![/yellow]"
                con.print(f"  {marker} {display:<14} failed to run: {exc}")
                if required:
                    errors += 1
                else:
                    warnings += 1

    # cv2/numpy is genuinely optional: dim ~ marker, no warning count.
    if _HAS_CV2:
        con.print("  [green]\u2713[/green] cv2/numpy")
    else:
        con.print("  [dim]~[/dim] cv2/numpy      not found (optional, vision features)")
        con.print("    [cyan]Install with: pip install opencv-python numpy[/cyan]")

    # --- Config files ---
    # Marker convention:
    #   ✓ green:  configured and working
    #   ~ dim:    informational; genuinely optional, does not increment warnings
    #   ! yellow: missing and degrades a core workflow; increments warnings
    #   ✗ red:    hard failure; required thing missing or broken; increments errors
    con.print("\n[bold]Config[/bold]")
    for _label, resolve, desc, severity in _CD_ASSETS:
        p = resolve()
        if p.is_file():
            con.print(f"  [green]\u2713[/green] {p}")
        elif severity == "info":
            con.print(f"  [dim]~[/dim] {p}   not found (optional, {desc})")
        else:
            con.print(f"  [yellow]![/yellow] {p}   not found (optional, {desc})")
            warnings += 1

    # --- Credentials ---
    log_directory = paths.log_dir()
    con.print("\n[bold]Credentials[/bold]")
    try:
        config = load_config()
        log_directory = config.log_dir or log_directory

        email, password = config.tracklists_credentials
        if email and password:
            con.print(
                "  [green]\u2713[/green] 1001TL       email + password configured"
            )
        else:
            con.print(
                "  [yellow]![/yellow] 1001TL       email or password missing (optional, tracklist enrichment)"
            )
            warnings += 1

        cookie_path = paths.cookies_file()
        if cookie_path.is_file():
            con.print(f"  [green]\u2713[/green] 1001TL cookies  {cookie_path}")
        else:
            con.print(
                "  [dim]\u007e[/dim] 1001TL cookies  not found, will be created on first login"
            )

        fanart_key = config.fanart_personal_api_key or ""
        if fanart_key:
            con.print(
                "  [green]\u2713[/green] fanart.tv    project + personal API key configured"
            )
        else:
            con.print(
                "  [dim]\u007e[/dim] fanart.tv    using built-in project API key (personal key not set)"
            )

        if not config.kodi_enabled:
            con.print("  [dim]\u007e[/dim] Kodi         not configured, skipping")
        else:
            con.print(f"  [green]\u2713[/green] Kodi         host: {config.kodi_host}")

    except Exception as exc:
        con.print(f"  [red]\u2717[/red] Could not load config: {exc}")
        errors += 1

    # --- Update status ---
    con.print("\n[bold]Update status[/bold]")
    from festival_organizer.update_check import (
        PACKAGE_NAME,
        _is_newer,
        _is_suppressed_explicit,
        _read_cache,
        format_freshness_line,
        refresh_update_cache,
    )

    try:
        update_installed = pkg_version(PACKAGE_NAME)
    except PackageNotFoundError:
        update_installed = "unknown"

    if update_installed == "unknown":
        con.print(f"  [dim]~[/dim] {PACKAGE_NAME:<14} version not detected")
    elif _is_suppressed_explicit():
        con.print(
            f"  [dim]~[/dim] {PACKAGE_NAME:<14} {update_installed} "
            f"(update check suppressed)"
        )
    else:
        refresh_update_cache(force=True)
        update_entry = _read_cache()
        update_latest = update_entry.get("latest_version") if update_entry else None
        annotation = format_freshness_line(
            update_installed,
            update_latest,
            package_name=PACKAGE_NAME,
        )
        if update_latest is None:
            con.print(
                f"  [dim]~[/dim] {PACKAGE_NAME:<14} {update_installed} {annotation}"
            )
        elif _is_newer(installed=update_installed, candidate=update_latest):
            con.print(
                f"  [yellow]![/yellow] {PACKAGE_NAME:<14} {update_installed} "
                f"{annotation}"
            )
            warnings += 1
        else:
            con.print(
                f"  [green]✓[/green] {PACKAGE_NAME:<14} {update_installed} {annotation}"
            )

    # --- Python packages ---
    con.print("\n[bold]Python packages[/bold]")
    for pkg in _CD_PACKAGES:
        try:
            ver = pkg_version(pkg)
            con.print(f"  [green]\u2713[/green] {pkg:<20} {ver}")
        except PackageNotFoundError:
            con.print(f"  [red]\u2717[/red] {pkg:<20} not found")
            errors += 1

    # --- Log directory ---
    con.print("\n[bold]Log directory[/bold]")
    if log_directory.is_dir():
        log_count = sum(1 for f in log_directory.iterdir() if f.suffix == ".log")
        con.print(f"  [green]✓[/green] {log_directory} ({log_count} file(s))")
    else:
        con.print(f"  [dim]~[/dim] {log_directory} (not yet created)")

    # --- Summary ---
    con.print()
    if errors == 0 and warnings == 0:
        con.print("[green]All checks passed.[/green]")
    else:
        parts = []
        if errors:
            parts.append(f"[red]{errors} {'error' if errors == 1 else 'errors'}[/red]")
        if warnings:
            parts.append(
                f"[yellow]{warnings} {'warning' if warnings == 1 else 'warnings'}[/yellow]"
            )
        con.print(", ".join(parts) + ".")

    return 1 if errors else 0


@app.callback(invoke_without_command=True)
def main(
    ctx: typer.Context,
    version_flag: bool = typer.Option(
        False,
        "--version",
        help="Show version and check for updates, then exit.",
    ),
    check_flag: bool = typer.Option(
        False,
        "--check",
        help="Verify tools, config, credentials, and Python packages, then exit.",
    ),
    email_test_flag: bool = typer.Option(
        False,
        "--email-test",
        help="Send a sample email to verify SMTP and rendering, then exit.",
    ),
):
    """CrateDigger: Festival set & concert library manager."""
    if version_flag:
        from festival_organizer.log import setup_logging

        console = make_console()
        setup_logging(verbose=False, debug=False, console=console)
        _print_version_with_freshness(console)
        raise typer.Exit()
    if check_flag:
        from festival_organizer.log import setup_logging

        console = make_console()
        setup_logging(verbose=False, debug=False, console=console)
        raise typer.Exit(code=_run_check_impl(console))
    if email_test_flag:
        from festival_organizer.log import setup_logging

        console = make_console()
        setup_logging(verbose=False, debug=False, console=console)
        raise typer.Exit(code=_run_email_test_impl(console))
    if ctx.invoked_subcommand is None:
        typer.echo(ctx.get_help())
        raise SystemExit(1)
    from festival_organizer.update_check import print_cached_update_notice

    print_cached_update_notice(make_console())


# ---------------------------------------------------------------------------
# Helper: build namespace from command params and delegate to _run_command
# ---------------------------------------------------------------------------


def _dispatch(command: str, params: dict) -> int:
    params = {k: v for k, v in params.items() if k != "command"}
    ns = types.SimpleNamespace(command=command, **params)
    if hasattr(ns, "layout") and ns.layout is not None:
        ns.layout = ns.layout.value
    return _run_command(ns)


# ---------------------------------------------------------------------------
# Commands (in recommended workflow order)
# ---------------------------------------------------------------------------


@app.command()
def identify(
    root: RootArg,
    tracklist: Annotated[
        str | None,
        typer.Option("--tracklist", "-t", help="Tracklist URL, ID, or query"),
    ] = None,
    auto: Annotated[
        bool, typer.Option("--auto", help="Batch mode, no prompts")
    ] = False,
    preview: Annotated[
        bool, typer.Option("--preview", help="Show chapters without embedding")
    ] = False,
    regenerate: Annotated[
        bool,
        typer.Option(
            "--regenerate",
            "--fresh",
            help="Redo even if already done",
            show_default=False,
        ),
    ] = False,
    check_all: Annotated[
        bool,
        typer.Option(
            "--check-all",
            help="With --auto: also check sets that are not due yet",
        ),
    ] = False,
    delay: Annotated[
        int | None,
        typer.Option("--delay", help="Delay between files, seconds (default: 10)"),
    ] = None,
    config: ConfigOpt = None,
    quiet: QuietOpt = False,
    verbose: VerboseOpt = False,
    debug: DebugOpt = False,
    email: Annotated[
        bool | None,
        typer.Option(
            "--email/--no-email",
            help="Force or suppress the updated-sets email for this run (overrides config)",
        ),
    ] = None,
) -> int:
    """Match files on 1001Tracklists; embed metadata and chapters."""
    return _dispatch("identify", locals())


@app.command()
def organize(
    root: RootArg,
    output: OutputOpt = None,
    layout: LayoutOpt = None,
    config: ConfigOpt = None,
    quiet: QuietOpt = False,
    verbose: VerboseOpt = False,
    debug: DebugOpt = False,
    move: Annotated[
        bool,
        typer.Option(
            "--move",
            help="When importing (source != output): move files instead of copying. Ignored for in-place re-organize — in-place always uses atomic rename.",
        ),
    ] = False,
    dry_run: Annotated[
        bool,
        typer.Option(
            "--dry-run", help="Preview what would happen without making changes"
        ),
    ] = False,
    enrich: Annotated[
        bool,
        typer.Option(
            "--enrich",
            help="Run all enrichment after organizing (use enrich command for selective operations)",
        ),
    ] = False,
    yes: Annotated[
        bool, typer.Option("--yes", "-y", help="Skip confirmation prompts")
    ] = False,
    kodi_sync: Annotated[
        bool, typer.Option("--kodi-sync", help="Notify Kodi to refresh updated items")
    ] = False,
    email: Annotated[
        bool | None,
        typer.Option(
            "--email/--no-email",
            help="Force or suppress the new-sets summary email for this run (overrides config)",
        ),
    ] = None,
) -> int:
    """Organize files into the library layout.

    Action is chosen automatically:
      - in-place (source is the library or inside it): rename
      - importing (source disjoint from output): copy, or move with --move
      - --dry-run previews without changing anything
    """
    if dry_run and move:
        print("Error: --dry-run and --move cannot be used together.", file=sys.stderr)
        raise SystemExit(1)
    return _dispatch("organize", locals())


@app.command()
def enrich(
    root: LibraryArg,
    config: ConfigOpt = None,
    quiet: QuietOpt = False,
    verbose: VerboseOpt = False,
    debug: DebugOpt = False,
    only: Annotated[
        str | None,
        typer.Option(
            "--only",
            help="Comma-separated operations to run (nfo, art, fanart, posters, cover, tags, chapter_artist_mbids, album_artist_mbids)",
        ),
    ] = None,
    regenerate: Annotated[
        bool, typer.Option("--regenerate", help="Regenerate even if artifacts exist")
    ] = False,
    kodi_sync: Annotated[
        bool, typer.Option("--kodi-sync", help="Notify Kodi to refresh updated items")
    ] = False,
) -> int:
    """Add artwork, posters, NFO, and tags."""
    return _dispatch("enrich", locals())


@app.command(name="audit-logos")
def audit_logos(
    root: LibraryArg,
    suggest: Annotated[
        bool,
        typer.Option(
            "--suggest", help="Look online for missing logos and approve each one"
        ),
    ] = False,
    config: ConfigOpt = None,
    verbose: VerboseOpt = False,
    debug: DebugOpt = False,
) -> int:
    """Check curated festival logo coverage."""
    return _dispatch("audit-logos", locals())


# ---------------------------------------------------------------------------
# Console state helpers (Windows console mode corruption prevention)
# ---------------------------------------------------------------------------

_SAVED_CONSOLE_MODE: int | None = None


def _make_stdio_encoding_safe() -> None:
    """Degrade unencodable output to '?' instead of crashing.

    When stdout/stderr is a pipe on Windows, Python encodes with the legacy
    ANSI codepage (e.g. cp1252) rather than UTF-8, so any glyph outside it
    (the update notice's old arrow, track titles with exotic characters)
    raised UnicodeEncodeError from deep inside a print and killed the
    command. Unattended scheduled runs always capture output through a
    pipe, so replacement characters are strictly better than a crash.
    """
    import contextlib

    for stream in (sys.stdout, sys.stderr):
        reconfigure = getattr(stream, "reconfigure", None)
        if reconfigure is not None:
            with contextlib.suppress(OSError, ValueError):
                reconfigure(errors="replace")


def _save_win32_console_mode() -> None:
    """Snapshot the console output mode before Rich touches it."""
    global _SAVED_CONSOLE_MODE
    try:
        import ctypes
        from ctypes import wintypes

        kernel32 = ctypes.windll.kernel32  # type: ignore[attr-defined]  # Windows-only API
        handle = kernel32.GetStdHandle(-11)  # STD_OUTPUT_HANDLE
        mode = wintypes.DWORD()
        if kernel32.GetConsoleMode(handle, ctypes.byref(mode)):
            _SAVED_CONSOLE_MODE = mode.value
    except (OSError, AttributeError, ValueError):
        pass


def _restore_win32_console_mode() -> None:
    """Restore the original console output mode."""
    if _SAVED_CONSOLE_MODE is None:
        return
    try:
        import ctypes

        kernel32 = ctypes.windll.kernel32  # type: ignore[attr-defined]  # Windows-only API
        handle = kernel32.GetStdHandle(-11)  # STD_OUTPUT_HANDLE
        kernel32.SetConsoleMode(handle, _SAVED_CONSOLE_MODE)
    except (OSError, AttributeError, ValueError):
        pass


def _cleanup_console() -> None:
    """Reset terminal state to prevent cross-process console corruption on Windows."""
    try:
        sys.stdout.write("\033[?25h")  # Show cursor (Rich Status/Live may hide it)
        sys.stdout.flush()
        sys.stderr.flush()
    except OSError:
        pass

    if sys.platform == "win32":
        _restore_win32_console_mode()


# ---------------------------------------------------------------------------
# Entry point
# ---------------------------------------------------------------------------


def run(argv: list[str] | None = None) -> int:
    """Main entry point. Returns exit code."""
    _make_stdio_encoding_safe()
    if sys.platform == "win32":
        _save_win32_console_mode()
    try:
        result = app(args=argv, standalone_mode=False)
        return result if isinstance(result, int) else 0
    except SystemExit as e:
        return e.code if isinstance(e.code, int) else 0
    except KeyboardInterrupt:
        print("\nAborted.", file=sys.stderr)
        return 130
    except Exception as e:
        print(f"Error: {e}", file=sys.stderr)
        return 1
    finally:
        _cleanup_console()
        try:
            from festival_organizer.update_check import refresh_update_cache

            refresh_update_cache()
        except BaseException:
            pass


def resolve_action(
    *,
    source: Path,
    output: Path,
    move: bool,
    dry_run: bool,
) -> str:
    """Decide the organize action from flags plus the source/output relationship.

    Returns one of: "dry_run", "rename", "move", "copy".

    The rule:
      - --dry-run trumps everything; preview only.
      - If source equals output (or is a descendant): the user is re-organizing
        within a library. Use atomic rename (same filesystem guaranteed).
      - If source is disjoint from output: the user is importing. --move clears
        the inbox after transfer; otherwise copy (safe default, leaves source
        intact for verification).
    """
    if dry_run:
        return "dry_run"
    if source_inside_or_equals_output(source, output):
        return "rename"
    return "move" if move else "copy"


def source_inside_or_equals_output(source: Path, output: Path) -> bool:
    """True when ``source`` is ``output`` or any descendant of it — the
    "reorganize in-place" signal."""
    try:
        src = source.resolve()
        out = output.resolve()
    except OSError:
        src = source
        out = output
    if src == out:
        return True
    try:
        src.relative_to(out)
        return True
    except ValueError:
        return False


def _analysis_root(
    args: types.SimpleNamespace, root: Path, library: Path | None
) -> Path:
    """The folder that folder names are read from.

    `enrich` on one folder of a library has to give a file the same year and festival
    as `enrich` on the whole library, so it also reads the folders above.
    """
    if args.command != "enrich" or library is None:
        return root
    return library if root.absolute().is_relative_to(library) else root


def _analyse_parallel(
    files: list[Path],
    root: Path,
    config: Config,
    max_workers: int = 4,
    on_complete: Callable[[], None] | None = None,
) -> list[tuple[Path, MediaFile]]:
    """Analyse and classify files using a thread pool.

    Returns list of (Path, MediaFile) tuples in the same order as input.
    Spawns ffprobe subprocesses in parallel to overlap I/O.

    If on_complete is provided, it is called (from the main thread) each
    time a file finishes. Useful for progress reporting.
    """
    if not files:
        return []

    # Populate config._ext_cache (file I/O cache) so worker threads
    # only perform dict reads, avoiding redundant file loads.
    _ = config.known_places
    _ = config.artist_aliases
    _ = config.place_aliases

    results: list[tuple | None] = [None] * len(files)

    def _worker(idx: int, fp: Path):
        mf = analyse_file(fp, root, config)
        mf.content_type = classify(mf, root, config)
        return idx, fp, mf

    with ThreadPoolExecutor(max_workers=min(len(files), max_workers)) as pool:
        futures = [pool.submit(_worker, i, fp) for i, fp in enumerate(files)]
        for future in as_completed(futures):
            idx, fp, mf = future.result()
            results[idx] = (fp, mf)
            if on_complete:
                on_complete()

    return results  # type: ignore[return-value]


# ---------------------------------------------------------------------------
# Command logic (unchanged)
# ---------------------------------------------------------------------------


def _run_command(args: types.SimpleNamespace) -> int:
    start_time = time.monotonic()
    # Resolve config layers
    config_path = Path(args.config) if getattr(args, "config", None) else None
    root = Path(args.root)

    # Determine output early so we can search it for .cratedigger
    explicit_output = getattr(args, "output", None) is not None
    output_arg = Path(args.output) if explicit_output else None

    # Find library root: check output first (if given), fall back to source
    library_root = resolve_library_root(source=root, output=output_arg)
    library_config_dir = (library_root / ".cratedigger") if library_root else None

    config = load_config(
        config_path=config_path,
        library_config_dir=library_config_dir,
    )
    configure_tools(config)

    verbose = getattr(args, "verbose", False)
    debug = getattr(args, "debug", False)
    console = make_console()
    setup_logging(
        verbose=verbose,
        debug=debug,
        console=console,
        command=args.command,
        log_dir=config.log_dir,
    )

    config.log_load_summary()
    paths.warn_if_legacy_paths_exist()
    paths.warn_if_data_dir_is_source_checkout()

    # Layout override
    if getattr(args, "layout", None):
        config._data["default_layout"] = args.layout

    # Handle identify separately
    if args.command == "identify":
        from festival_organizer.tracklists.cli_handler import run_identify

        # Map new flag names to what cli_handler expects
        args.auto_select = getattr(args, "auto", False)
        args.ignore_stored_url = getattr(args, "regenerate", False)
        return run_identify(args, config, console=console)

    if args.command == "audit-logos":
        return _run_audit_logos(
            root,
            config,
            console,
            suggest=args.suggest,
            verbose=verbose,
            debug=debug,
        )

    if not root.exists():
        print_error(f"path does not exist: {root}", console)
        return 1

    if args.command == "enrich" and not library_root:
        print_error("not a CrateDigger library. Run organize first.", console)
        return 1

    # Determine output root
    output = output_arg
    if output is None:
        output = library_root if library_root else root

    # Resolve the organize action once from flags + source/output relationship.
    # This is the single source of truth the header, operation construction,
    # and post-pipeline cleanup all read.
    if args.command == "organize":
        action = resolve_action(
            source=root,
            output=output,
            move=getattr(args, "move", False),
            dry_run=getattr(args, "dry_run", False),
        )
    else:
        action = ""

    # Compute the human-readable action for the header. For dry-run, this is
    # what would happen if the user ran without --dry-run.
    if args.command == "organize":
        dry_run = getattr(args, "dry_run", False)
        header_action = (
            action
            if not dry_run
            else (
                "move"
                if getattr(args, "move", False)
                else "rename"
                if source_inside_or_equals_output(root, output)
                else "copy"
            )
        )
    else:
        header_action = ""

    if args.command == "organize":
        logger.debug(
            "organize.resolve: source=%s output=%s action=%s",
            root,
            output,
            header_action,
        )

    # Organize safety: confirm when source is inside existing library
    if (
        args.command == "organize"
        and not getattr(args, "dry_run", False)
        and library_root
        and not explicit_output
    ):
        try:
            root.resolve().relative_to(library_root.resolve())
            is_inside_library = True
        except ValueError:
            is_inside_library = False

        if is_inside_library and not getattr(args, "yes", False):
            print(
                f"Re-organizing library at {library_root} "
                f"with layout '{config.default_layout}'. "
                f"Files will be renamed in place to match the layout.",
                file=sys.stderr,
            )
            if sys.stdin.isatty():
                try:
                    answer = input("Continue? [y/N] ").strip().lower()
                except EOFError:
                    answer = ""
                if answer not in ("y", "yes"):
                    print("Aborted.", file=sys.stderr)
                    return 0
            else:
                print_error(
                    "re-organizing in-place requires confirmation. Use --yes to skip.",
                    console,
                )
                return 1

    # Initialize library marker on first organize
    if (
        args.command == "organize"
        and not getattr(args, "dry_run", False)
        and not library_root
    ):
        init_library(output, layout=config.default_layout)

    quiet = args.quiet

    # Scan
    if args.command == "organize" and not getattr(args, "enrich", False):
        progress = OrganizeContractProgress(
            total=0,
            console=console,
            quiet=quiet,
            verbose=verbose,
            output_root=output,
            dry_run=getattr(args, "dry_run", False),
            action=header_action,
            layout=config.default_layout,
        )
    elif args.command == "organize" and getattr(args, "enrich", False):
        organize_prog = OrganizeContractProgress(
            total=0,
            console=console,
            quiet=quiet,
            verbose=verbose,
            output_root=output,
            dry_run=getattr(args, "dry_run", False),
            action=header_action,
            layout=config.default_layout,
        )
        enrich_prog = EnrichContractProgress(
            total=0,
            console=console,
            quiet=quiet,
            verbose=verbose,
        )
        progress = OrganizeEnrichProgress(organize_prog, enrich_prog)
    elif args.command == "enrich":
        progress = EnrichContractProgress(
            total=0,
            console=console,
            quiet=quiet,
            verbose=verbose,
        )
    else:
        progress = ProgressPrinter(
            total=0, console=console, quiet=quiet, verbose=verbose
        )
    use_contract = isinstance(
        progress,
        OrganizeContractProgress | EnrichContractProgress | OrganizeEnrichProgress,
    )
    all_tools = {
        "ffprobe": metadata.FFPROBE_PATH,
        "mkvextract": metadata.MKVEXTRACT_PATH,
        "mkvpropedit": metadata.MKVPROPEDIT_PATH,
    }
    missing_tools = [name for name, path in all_tools.items() if not path]

    if not quiet:
        with console.status("Scanning files..."):
            files = scan_folder(root, config)
    else:
        files = scan_folder(root, config)

    # Build command-specific header rows
    if args.command == "enrich":
        command_label = "Enrich"
        header_rows = {}
        if root.resolve() != output.resolve():
            header_rows["Path"] = str(root)
        header_rows["Library"] = str(output)
        header_rows["Files"] = str(len(files))
        if getattr(args, "only", None):
            header_rows["Operations"] = args.only
        if getattr(args, "regenerate", False):
            header_rows["Regenerate"] = "yes"
    else:
        dry_run = getattr(args, "dry_run", False)
        command_label = (
            f"Organize (dry run, {header_action})" if dry_run else "Organize"
        )
        header_rows = {
            "Source": str(root),
            "Output": str(output),
            "Layout": config.default_layout,
            "Action": header_action,
            "Files": str(len(files)),
        }
        if getattr(args, "enrich", False):
            header_rows["Enrich"] = "yes"

    if args.command in ("enrich", "organize"):
        if getattr(args, "kodi_sync", False):
            header_rows["Kodi sync"] = "yes (flag)"
        elif config.kodi_enabled:
            header_rows["Kodi sync"] = "yes (config)"

    progress.print_header(
        command=command_label, rows=header_rows, missing_tools=missing_tools
    )

    if not files:
        console.print("Nothing to do.")
        return 0

    progress.total = len(files)

    # Analyze + classify (parallel)
    analysis_root = _analysis_root(args, root, library_root)
    if not quiet and not verbose and not debug:
        from rich.progress import BarColumn, MofNCompleteColumn, Progress, TextColumn

        with Progress(
            TextColumn("Analyzing"),
            BarColumn(),
            MofNCompleteColumn(),
            console=console,
            transient=True,
        ) as pbar:
            task_id = pbar.add_task("analyze", total=len(files))
            media_files = _analyse_parallel(
                files,
                analysis_root,
                config,
                on_complete=lambda: pbar.advance(task_id),
            )
    else:
        if not quiet and (verbose or debug):
            console.print(f"Analyzing {len(files)} files...")
        media_files = _analyse_parallel(files, analysis_root, config)

    # Build operations per file
    force = getattr(args, "regenerate", False)
    only = set()
    if getattr(args, "only", None):
        only = {v.strip() for v in args.only.split(",")}
        valid_ops = {
            "nfo",
            "art",
            "fanart",
            "posters",
            "cover",
            "tags",
            "chapter_artist_mbids",
            "album_artist_mbids",
        }
        unknown = only - valid_ops
        if unknown:
            print_error(
                f"unknown operation {', '.join(repr(u) for u in sorted(unknown))}. "
                f"Valid: {', '.join(sorted(valid_ops))}",
                console,
            )
            return 1
    pipeline_files = []

    # Shared operation instances (deduplicate across files)
    fanart_op = None
    album_poster_op = None
    should_album_poster = False
    mbid_cache = None
    mbid_overrides = None
    if args.command in ("enrich", "organize"):
        from festival_organizer.fanart import ArtistMbidOverrides, MBIDCache

        mbid_ttl = config.cache_ttl.get("mbid_days", 90)
        mbid_cache = MBIDCache(ttl_days=mbid_ttl)
        mbid_overrides = ArtistMbidOverrides()

        should_fanart = (
            args.command == "enrich" and (not only or "fanart" in only)
        ) or (args.command == "organize" and getattr(args, "enrich", False))
        if should_fanart and config.fanart_enabled and config.fanart_project_api_key:
            images_ttl = config.cache_ttl.get("images_days", 90)
            fanart_op = FanartOperation(
                config,
                library_root=output,
                force=force,
                ttl_days=images_ttl,
                mbid_cache=mbid_cache,
            )
        should_album_poster = (
            args.command == "enrich" and (not only or "posters" in only)
        ) or (args.command == "organize" and getattr(args, "enrich", False))
        if should_album_poster:
            images_ttl = config.cache_ttl.get("images_days", 90)
            album_poster_op = AlbumPosterOperation(
                config, force=force, library_root=output, ttl_days=images_ttl
            )

    # Reuse the Config-level DJ cache (already loaded as a cached_property)
    dj_cache = config.dj_cache

    # Log layout/filename templates once before the file loop
    for ct in ("festival_set", "concert_film"):
        folder_tpl = config.get_layout_template(ct)
        filename_tpl = config.get_filename_template(ct)
        if folder_tpl or filename_tpl:
            logger.debug(
                "organize.templates: content_type=%s folder_tpl=%s filename_tpl=%s",
                ct,
                folder_tpl,
                filename_tpl,
            )

    for fp, mf in media_files:
        ops: list = []

        if getattr(args, "dry_run", False):
            target_folder = render_folder(mf, config)
            target_name = render_filename(mf, config)
            target = output / target_folder / target_name
            logger.debug(
                "organize.template: file=%s folder=%s filename=%s place_kind=%s",
                fp.name,
                target_folder,
                target_name,
                mf.place_kind or "none",
            )
            try:
                src_rel = str(fp.relative_to(output))
            except ValueError:
                src_rel = fp.name
            tgt_rel = str(target.relative_to(output))
            logger.debug(
                "organize.target: file=%s source=%s target=%s match=%s",
                fp.name,
                src_rel,
                tgt_rel,
                src_rel == tgt_rel,
            )
            if isinstance(progress, OrganizeContractProgress | OrganizeEnrichProgress):
                # file_preview is only defined on the organize-side progress
                # types. The outer `args.dry_run` guard ensures we are in
                # `organize` here (enrich/identify/audit-logos have no
                # --dry-run flag), so this isinstance is always True in
                # practice; the explicit check documents the invariant for
                # type checkers and future refactors.
                progress.file_preview(source=fp, media_file=mf, target=target)
            elif isinstance(progress, ProgressPrinter):
                # Fallback for non-contract progress. Unreachable in practice
                # when args.dry_run=True (organize always installs one of the
                # contract types above), but kept for defensive completeness.
                progress.file_start(fp, target_folder + "/" + target_name)
                progress.file_done([])
            # EnrichContractProgress is not reachable in this branch: it only
            # ships with the `enrich` command, which has no --dry-run flag.
            continue

        if args.command == "organize":
            target_folder = render_folder(mf, config)
            target_name = render_filename(mf, config)
            target = output / target_folder / target_name
            logger.debug(
                "organize.template: file=%s folder=%s filename=%s place_kind=%s",
                fp.name,
                target_folder,
                target_name,
                mf.place_kind or "none",
            )
            ops.append(
                OrganizeOperation(target=target, action=action, output_root=output)
            )

            if getattr(args, "enrich", False):
                ops.append(NfoOperation(config, dj_cache=dj_cache))
                ops.append(ArtOperation())
                if fanart_op:
                    ops.append(fanart_op)
                ops.append(PosterOperation(config))
                ops.append(CoverEmbedOperation(config))
                if album_poster_op:
                    ops.append(album_poster_op)
                ops.append(TagsOperation(config))
                ops.append(
                    ChapterArtistMbidsOperation(
                        config=config,
                        force=force,
                        mbid_cache=mbid_cache,
                        mbid_overrides=mbid_overrides,
                    )
                )
                ops.append(
                    AlbumArtistMbidsOperation(
                        config=config,
                        force=force,
                        mbid_cache=mbid_cache,
                        mbid_overrides=mbid_overrides,
                    )
                )

        elif args.command == "enrich":
            if not only or "nfo" in only:
                ops.append(NfoOperation(config, force=force, dj_cache=dj_cache))
            if not only or "art" in only:
                ops.append(ArtOperation(force=force))
            if fanart_op:
                ops.append(fanart_op)
            if not only or "posters" in only:
                ops.append(PosterOperation(config, force=force))
                if album_poster_op:
                    ops.append(album_poster_op)
            if not only or "cover" in only:
                ops.append(CoverEmbedOperation(config, force=force))
            if not only or "tags" in only:
                ops.append(TagsOperation(config, force=force))
            if not only or "chapter_artist_mbids" in only:
                ops.append(
                    ChapterArtistMbidsOperation(
                        config=config,
                        force=force,
                        mbid_cache=mbid_cache,
                        mbid_overrides=mbid_overrides,
                    )
                )
            if not only or "album_artist_mbids" in only:
                ops.append(
                    AlbumArtistMbidsOperation(
                        config=config,
                        force=force,
                        mbid_cache=mbid_cache,
                        mbid_overrides=mbid_overrides,
                    )
                )

        pipeline_files.append((fp, mf, ops))

    if getattr(args, "dry_run", False):
        if isinstance(progress, OrganizeEnrichProgress):
            elapsed = time.monotonic() - start_time
            progress.organize.print_summary(elapsed_s=elapsed)
        elif use_contract:
            elapsed = time.monotonic() - start_time
            progress.print_summary(elapsed_s=elapsed)
        else:
            from festival_organizer.console import classification_summary_panel

            festival_count = sum(
                1 for _, mf in media_files if mf.content_type == "festival_set"
            )
            concert_count = sum(
                1 for _, mf in media_files if mf.content_type == "concert_film"
            )
            unrecognized = [
                fp.name for fp, mf in media_files if mf.content_type in ("unknown", "")
            ]
            console.print()
            console.print(
                classification_summary_panel(
                    total=len(media_files),
                    festival_sets=festival_count,
                    concerts=concert_count,
                    unrecognized=unrecognized,
                )
            )
        return 0

    # Run pipeline
    if isinstance(progress, EnrichContractProgress | OrganizeEnrichProgress):
        from festival_organizer.console import StepProgress, suppression_enabled

        suppressed = suppression_enabled(
            console, quiet=quiet, verbose=verbose, debug=debug
        )
        step = StepProgress(console, enabled=not suppressed)
        with step:
            all_results = run_pipeline(pipeline_files, progress, step_progress=step)
    else:
        all_results = run_pipeline(pipeline_files, progress)

    # Post-pipeline: folder-level integrity after organize.
    #   - "move" across libraries: remove emptied source folders (historical).
    #   - "rename" (in-place re-organize): when a file renames into a different
    #     folder and leaves its source folder empty of videos, follow
    #     folder.jpg/fanart.jpg to the new folder and then remove the empty
    #     source folder.
    if args.command == "organize" and action in ("move", "rename"):
        from festival_organizer.library import (
            cleanup_empty_dirs,
            migrate_folder_artefacts,
        )

        if action == "rename":
            moves: list[tuple[Path, Path]] = []
            for orig_path, _mf, ops in pipeline_files:
                for op in ops:
                    if op.name == "organize" and getattr(op, "target", None):
                        src_dir = orig_path.parent
                        tgt_dir = op.target.parent
                        if src_dir.resolve() != tgt_dir.resolve():
                            moves.append((src_dir, tgt_dir))
            if moves:
                migrate_folder_artefacts(moves, video_exts=set(config.video_extensions))
            cleanup_empty_dirs(output)
        elif root.resolve() != output.resolve():
            cleanup_empty_dirs(root)

    # Structural artwork-cache hygiene: keep cache/artists/ canonical every run.
    if args.command == "enrich" or getattr(args, "enrich", False):
        from festival_organizer import paths as _paths
        from festival_organizer.cache_maintenance import (
            reconcile_artist_cache,
            refresh_artist_images,
            warm_artist_cache_from_dj_cache,
        )
        from festival_organizer.normalization import folder_slug

        if dj_cache is not None:
            # Drop obsolete duplicate cache keys first (old /dj/-form slugs
            # superseded by hyphenated /artist/-form ones), so the valid set
            # below stops covering them and reconcile prunes their dirs.
            _removed = dj_cache.dedupe_by_name()
            if _removed:
                logger.info(
                    "enrich.dj_cache_dedupe: removed=%d slugs=%s",
                    len(_removed),
                    "|".join(_removed),
                )
            # Create the canonical per-artist dirs for every cached DJ that has
            # artwork (the CREATE counterpart to reconcile below). This makes the
            # cache self-healing: DJs identified after the last enrich, or whose
            # set resolves to a different artist via aliasing, still get a folder.
            _artists_root = _paths.cache_dir() / "artists"
            _images_ttl = config.cache_ttl.get("images_days", 90)
            warm_artist_cache_from_dj_cache(_artists_root, dj_cache, _images_ttl)
            valid = {folder_slug(s) for s in dj_cache.photo_names()}
            # Also preserve folder keys for artists processed this run, so a
            # non-1001TL artist's slugify(name) fallback dir is not churned.
            for _fp, _mf, _ops in pipeline_files:
                names = _mf.artists or ([_mf.artist] if _mf.artist else [])
                slugs = _mf.artist_slugs if len(_mf.artist_slugs) == len(names) else []
                for _i, _name in enumerate(names):
                    _slug = slugs[_i] if slugs else None
                    valid.add(
                        _paths.artist_cache_folder_key(
                            _name, slug=_slug, dj_cache=dj_cache
                        )
                    )
            reconcile_artist_cache(_artists_root, valid)
            refresh_artist_images(_artists_root, dj_cache, config)

    # Pass unresolved artist names to enrich progress for summary
    if isinstance(progress, EnrichContractProgress):
        from festival_organizer.fanart import unresolved_artist_names

        progress._unresolved_artists = unresolved_artist_names
    elif isinstance(progress, OrganizeEnrichProgress):
        from festival_organizer.fanart import unresolved_artist_names

        progress.enrich._unresolved_artists = unresolved_artist_names

    if isinstance(progress, OrganizeEnrichProgress):
        elapsed = time.monotonic() - start_time
        progress.organize.print_summary(elapsed_s=elapsed)
        progress.enrich.print_summary(elapsed_s=elapsed)
    elif use_contract:
        elapsed = time.monotonic() - start_time
        progress.print_summary(elapsed_s=elapsed)
    else:
        progress.print_summary()

    # Print curated logo summary if album posters were generated
    if album_poster_op:
        summary = album_poster_op.logo_summary()
        if summary:
            console.print()
            for line in summary:
                console.print(line)

    wrote_media_files = args.command == "enrich" or (
        args.command == "organize"
        and getattr(args, "enrich", False)
        and not getattr(args, "dry_run", False)
    )
    if config.kodi_addon_files and wrote_media_files:
        _write_addon_files(
            media_files,
            root,
            output,
            config,
            console,
            quiet,
            force=force and should_album_poster,
            moved=args.command == "organize",
        )

    # Post-pipeline: Kodi sync
    kodi_sync = getattr(args, "kodi_sync", False) or config.kodi_enabled
    if kodi_sync and args.command in ("enrich", "organize"):
        _run_kodi_sync(
            all_results,
            pipeline_files,
            config,
            console,
            quiet,
            verbose=verbose,
            debug=debug,
            album_poster_op=album_poster_op,
        )

    # Completion signal
    if not quiet and not use_contract:
        elapsed = time.monotonic() - start_time
        console.print(f"[dim]Completed in {elapsed:.1f}s[/dim]")

    # Post-pipeline: run-summary email
    if args.command == "organize":
        from festival_organizer import notify
        from festival_organizer.console import suppression_enabled
        from festival_organizer.tracklists.chapters import extract_existing_chapters

        def _count_chapters(path):
            try:
                chapters = extract_existing_chapters(path)
                return len(chapters) if chapters else None
            except Exception:
                return None

        organize_stats = (
            progress.organize._stats
            if isinstance(progress, OrganizeEnrichProgress)
            else getattr(progress, "_stats", {})
        )
        suppressed = suppression_enabled(
            console, quiet=quiet, verbose=verbose, debug=debug
        )
        notify.notify_new_sets(
            config,
            pipeline_files=pipeline_files,
            all_results=all_results,
            stats={
                "added": organize_stats.get("done", 0),
                "up_to_date": organize_stats.get("up_to_date", 0),
                "errors": organize_stats.get("error", 0),
            },
            flag=getattr(args, "email", None),
            count_chapters=_count_chapters,
            console=console,
            suppressed=suppressed,
        )
    elif args.command == "enrich":
        from festival_organizer import notify
        from festival_organizer.console import suppression_enabled

        suppressed = suppression_enabled(
            console, quiet=quiet, verbose=verbose, debug=debug
        )
        notify.maybe_send_update_reminder(
            config, content_email_sent=False, console=console, suppressed=suppressed
        )

    return 0


def _write_addon_files(
    media_files: list[tuple[Path, MediaFile]],
    root: Path,
    library_root: Path,
    config: Config,
    console: Console,
    quiet: bool,
    *,
    force: bool,
    moved: bool,
) -> None:
    """Write the edition posters and the index for the Kodi add-on.

    Both are about the whole library. An edition spans many artist folders, so a run on part of the library, or one that
    moved files, needs a fresh look at all of it.
    """
    from importlib.metadata import PackageNotFoundError, version

    from festival_organizer.edition_posters import (
        EditionPosterResult,
        write_edition_posters,
    )
    from festival_organizer.kodi_index import IndexResult, write_index
    from festival_organizer.library import find_library_root

    # Writing would otherwise create the marker and turn the folder into a library.
    if find_library_root(library_root) != library_root.resolve():
        return
    if moved or root.resolve() != library_root.resolve():
        scan_root = library_root
        media_files = _analyse_parallel(
            scan_folder(library_root, config), library_root, config
        )
    else:
        # The same folder can be written in two ways, such as "." and its full path.
        media_files = [
            (library_root / fp.relative_to(root), mf) for fp, mf in media_files
        ]
        scan_root = library_root
    complete = scan_is_complete(scan_root, config, [fp for fp, _mf in media_files])
    index = IndexResult()
    try:
        installed = version("cratedigger")
    except PackageNotFoundError:
        installed = "unknown"

    def publish(posters: EditionPosterResult) -> bool:
        nonlocal index
        videos = [
            (fp, mf)
            for fp, mf in media_files
            if fp.suffix.lower() in config.video_extensions
        ]
        if complete and videos:
            index = write_index(
                videos,
                config,
                library_root,
                posters.posters,
                posters.festivals,
                installed,
            )
        # A set that was kept may still show an older edition poster.
        return index.written and not index.kept

    result = write_edition_posters(
        media_files,
        config,
        library_root,
        force=force,
        complete=complete,
        publish=publish,
    )
    if quiet:
        return
    line = f"Festival posters: {result.drawn} drawn, {result.current} up to date"
    if result.failed:
        line += f", {result.failed} failed (see the log)"
    console.print(line)
    if index.written:
        line = f"Kodi add-on index: {index.sets} sets"
        if index.kept:
            line += f", {len(index.kept)} unreadable and kept as they were"
        if index.left_out:
            line += f", {len(index.left_out)} unreadable and left out"
        console.print(line + (" (see the log)" if index.kept or index.left_out else ""))
    else:
        console.print("[yellow]Kodi add-on index: not written (see the log)[/yellow]")


def _run_kodi_sync(
    all_results: list[list],
    pipeline_files: list[tuple],
    config: Config,
    console: Console,
    quiet: bool,
    verbose: bool = False,
    debug: bool = False,
    album_poster_op: AlbumPosterOperation | None = None,
) -> None:
    """Notify Kodi to refresh items that had changes affecting Kodi display."""
    from festival_organizer.kodi import KodiClient, sync_library

    RELEVANT_OPS = {"nfo", "art", "posters", "fanart"}
    ART_OPS = {"art", "posters", "fanart"}
    video_exts = config.video_extensions
    changed_paths: list[Path] = []
    art_changed_paths: set[Path] = set()
    album_poster_folders: set[Path] = set()
    kodi_logger = logging.getLogger("festival_organizer.kodi")

    for (fp, _mf, ops), results in zip(pipeline_files, all_results, strict=True):
        final_path = fp
        for op, result in zip(ops, results, strict=True):
            if op.name == "organize" and result.status == "done":
                final_path = op.target

        for r in results:
            if r.status != "done":
                continue
            if r.display_name == "album_poster":
                album_poster_folders.add(final_path.parent)
            elif r.name in RELEVANT_OPS:
                changed_paths.append(final_path)
                if r.name in ART_OPS:
                    art_changed_paths.add(final_path)

    # Per-level generation also (re)writes ancestor folder.jpg posters (place/year);
    # include every folder the album-poster op produced so their textures clear too.
    if album_poster_op is not None:
        album_poster_folders |= album_poster_op.generated_folders

    # Expand album_poster folders: all videos in that folder need refresh + texture clear
    for folder in album_poster_folders:
        for sibling in folder.iterdir():
            if sibling.is_file() and sibling.suffix.lower() in video_exts:
                changed_paths.append(sibling)
                art_changed_paths.add(sibling)

    if not changed_paths:
        kodi_logger.debug(
            "kodi.sync: status=skipped files=%d reason=no_changes",
            len(pipeline_files),
        )
        return

    try:
        client = KodiClient(
            host=config.kodi_host,
            port=config.kodi_port,
            username=config.kodi_username,
            password=config.kodi_password,
        )
        path_mapping = config.kodi_settings.get("path_mapping")
        from festival_organizer.console import suppression_enabled

        suppressed = suppression_enabled(
            console, quiet=quiet, verbose=verbose, debug=debug
        )
        sync_library(
            client,
            changed_paths,
            console,
            quiet,
            path_mapping=path_mapping,
            suppressed=suppressed,
            art_changed_paths=art_changed_paths,
            album_poster_folders=album_poster_folders,
        )
    except Exception as e:
        logging.getLogger("festival_organizer.kodi").warning("Kodi sync failed: %s", e)
        if not quiet:
            console.print(f"[yellow]Kodi sync failed: {e}[/yellow]")


def _collect_place_displays(
    analyzed: list[tuple[Path, MediaFile]], config: Config
) -> dict[str, tuple[str, str]]:
    """Places for logo auditing: display name (edition folded) to (place, edition).

    Includes festival-, venue-, and location-routed sets, matching the
    places the poster pipeline's curated-logo lookup routes through.
    Artist-kind fallbacks are excluded: they use artist artwork, not
    place logos.
    """
    found: dict[str, tuple[str, str]] = {}
    for _fp, mf in analyzed:
        if mf.place_kind in PLACE_KINDS and mf.place:
            display = config.get_place_display(mf.place, mf.edition)
            found[display] = (mf.place, mf.edition)
    return found


def _run_logo_suggestions(
    missing: list[str],
    analyzed: list[tuple[Path, MediaFile]],
    library_root: Path,
    config: Config,
    console: Console,
) -> None:
    """Look online for the missing logos and store the ones the user approves."""
    from festival_organizer.logo_suggest import suggest_logos
    from festival_organizer.tracklists.api import TracklistError, TracklistSession
    from festival_organizer.tracklists.cli_handler import _get_credentials

    places: dict[str, MediaFile] = {}
    # Latest set last, and one with a tracklist after one without: the last one wins.
    for _fp, mf in sorted(
        analyzed, key=lambda x: (bool(x[1].tracklists_url), x[1].year)
    ):
        if mf.place_kind in PLACE_KINDS:
            places[config.get_place_display(mf.place, mf.edition)] = mf

    session = TracklistSession()

    def nothing(_url: str) -> list[tuple[str, str]]:
        return []

    lookup: Callable[[str], list[tuple[str, str]]] = nothing
    try:
        email, password = _get_credentials(config)
        if email and password:
            session.login(email, password)
            lookup = session.fetch_event_logos
        else:
            console.print("No 1001Tracklists login: only websites you enter are used.")
    except (EOFError, KeyboardInterrupt):
        return
    except TracklistError as e:
        console.print(f"[yellow]1001Tracklists is not used:[/yellow] {escape(str(e))}")

    saved = suggest_logos(
        {name: places[name] for name in missing},
        config,
        lookup,
        logo_dir=paths.places_logo_dir(),
        state_file=paths.state_dir() / "logo-suggestions.json",
        say=lambda text: console.print(escape(text), soft_wrap=True),
    )
    console.print(f"\nLogos added: {len(saved)}")
    if saved:
        console.print("Redraw the posters with:")
        command = f'cratedigger enrich "{library_root}" --only posters --regenerate'
        console.print(f"  {escape(command)}", soft_wrap=True)


def _run_audit_logos(
    root: Path,
    config: Config,
    console: Console,
    *,
    suggest: bool = False,
    verbose: bool = False,
    debug: bool = False,
) -> int:
    """Audit curated place logo coverage for a library."""
    from festival_organizer.library import find_library_root
    from festival_organizer.place_art import find_curated_logo

    library_root = find_library_root(root) if root.exists() else None
    if not library_root:
        print_error(f"not a CrateDigger library: {root}", console)
        return 1
    if suggest and not sys.stdin.isatty():
        print_error("--suggest asks questions, so it needs a terminal", console)
        return 1

    # Scan all media files for canonical place names
    if not verbose and not debug:
        with console.status("Scanning for media files..."):
            videos = [
                v
                for v in root.rglob("*")
                if v.suffix.lower() in (".mkv", ".mp4", ".webm") and v.is_file()
            ]
    else:
        if verbose or debug:
            console.print("Scanning library for places...")
        videos = [
            v
            for v in root.rglob("*")
            if v.suffix.lower() in (".mkv", ".mp4", ".webm") and v.is_file()
        ]

    places_found: dict[str, tuple[str, str]] = {}
    analyzed: list[tuple[Path, MediaFile]] = []
    if videos:
        analyzed = _analyse_parallel(videos, root, config)
        places_found = _collect_place_displays(analyzed, config)

    # Check logo availability for each place
    logo_dirs = [
        library_root / ".cratedigger" / "places",
        paths.places_logo_dir(),
    ]

    # Report
    have_logo: list[tuple[str, Path]] = []
    inherited_logo: list[tuple[str, Path]] = []
    pack_logo: list[str] = []
    missing_logo: list[str] = []
    for place in sorted(places_found):
        logo = find_curated_logo(config, library_root, *places_found[place])
        if logo and config.logo_pack and logo.parent == config.logo_pack.folder:
            pack_logo.append(place)
        elif logo and logo.parent.name == place:
            have_logo.append((place, logo))
        elif logo:
            inherited_logo.append((place, logo))
        else:
            missing_logo.append(place)

    console.print(f"[bold]Library:[/bold] {escape(str(library_root))}")
    console.print(f"[bold]Places found:[/bold] {len(places_found)}")
    console.print()

    if have_logo:
        console.print(f"[green]With curated logo ({len(have_logo)}):[/green]")
        for place, path in have_logo:
            console.print(f"  {escape(place)}: [dim]{escape(str(path))}[/dim]")
        console.print()

    if inherited_logo:
        console.print(
            f"[green]Using the parent's logo ({len(inherited_logo)}):[/green]"
        )
        for place, path in inherited_logo:
            console.print(f"  {escape(place)}: [dim]{escape(str(path))}[/dim]")
        console.print()

    if pack_logo:
        console.print(f"[green]From the logo collection ({len(pack_logo)}):[/green]")
        for place in pack_logo:
            console.print(f"  {escape(place)}")
        console.print()

    if missing_logo:
        user_places = paths.places_logo_dir()
        console.print(f"[yellow]Missing curated logo ({len(missing_logo)}):[/yellow]")
        for place in missing_logo:
            lib_path = library_root / ".cratedigger" / "places" / place
            usr_path = user_places / place
            console.print(f"  {escape(place)}")
            console.print(
                f"    [dim]-> place logo at: {escape(str(lib_path))}/logo.png[/dim]"
            )
            console.print(
                f"    [dim]   or user-level: {escape(str(usr_path))}/logo.png[/dim]"
            )
        console.print()

    # Check for unmatched folders
    used_names = set(places_found) | {path.parent.name for _p, path in inherited_logo}
    for base in logo_dirs:
        if base.is_dir():
            for d in sorted(base.iterdir()):
                if d.is_dir() and d.name not in used_names:
                    has_logo = any(
                        (d / f"logo.{ext}").exists()
                        for ext in ("jpg", "jpeg", "png", "webp")
                    )
                    if has_logo:
                        console.print(
                            f"[dim]Unmatched folder (not in library): {escape(d.name)}[/dim]"
                        )

    # Warn about unsupported formats
    for base in logo_dirs:
        if base.is_dir():
            for d in sorted(base.iterdir()):
                if d.is_dir():
                    for f in d.iterdir():
                        if f.suffix.lower() in (".svg", ".gif", ".bmp", ".tiff"):
                            console.print(
                                f"[yellow]Unsupported format: {escape(str(f))}[/yellow]"
                            )

    if suggest and missing_logo:
        _run_logo_suggestions(missing_logo, analyzed, library_root, config, console)

    return 0
