"""Logging configuration for CrateDigger.

Logging:
    Logger: 'festival_organizer' (root for all modules)
    Key events:
        - setup (DEBUG): Logger configured with level and handler
    See docs/logging.md for full guidelines.
"""

from __future__ import annotations

import logging
import logging.handlers
import os
import re
import sys
import time
from contextvars import ContextVar
from datetime import datetime
from pathlib import Path

from rich.console import Console
from rich.highlighter import NullHighlighter
from rich.logging import RichHandler

from festival_organizer import paths

_file_var: ContextVar[str] = ContextVar("_file_var", default="")


class _FileAttributionFilter(logging.Filter):
    def filter(self, record: logging.LogRecord) -> bool:
        val = _file_var.get()
        record.file = f" [{val}]" if val else ""  # type: ignore[attr-defined]
        return True


_LOG_NAME = re.compile(r"[a-z][a-z-]*-\d{4}-\d\d-\d\dT\d\d-\d\d-\d\d-[0-9a-f]{4}\.log")


def _cleanup_old_logs(log_directory: os.PathLike, max_age_days: int = 7) -> None:
    """Delete CrateDigger logs older than *max_age_days* from *log_directory*.

    Only files named the way setup_logging names them: the folder can be shared.

    Silently ignores missing directories and permission errors so startup
    is never blocked by stale log cleanup.
    """
    try:
        cutoff = time.time() - max_age_days * 86400
        with os.scandir(log_directory) as entries:
            for entry in entries:
                if _LOG_NAME.fullmatch(entry.name) and entry.is_file(
                    follow_symlinks=False
                ):
                    try:
                        if entry.stat().st_mtime < cutoff:
                            os.unlink(entry.path)
                    except OSError:
                        pass
    except OSError:
        pass


def _open_log_file(folder: Path, command: str) -> tuple[Path, logging.FileHandler]:
    """The log file of this run, always at DEBUG so that it is a full trail.

    delay=True opens the file at the first flush, which avoids empty log files for
    silent runs (e.g. `--version`). Raises OSError when the folder cannot be used.
    """
    _cleanup_old_logs(folder)
    prefix = command if command else "cratedigger"
    stamp = datetime.now().strftime("%Y-%m-%dT%H-%M-%S")
    filename = f"{prefix}-{stamp}-{os.urandom(2).hex()}.log"
    log_path = paths.ensure_parent(folder / filename)
    if not os.access(log_path.parent, os.W_OK):
        raise PermissionError(f"cannot write in {log_path.parent}")
    handler = logging.FileHandler(log_path, encoding="utf-8", delay=True)
    handler.setLevel(logging.DEBUG)
    handler.setFormatter(
        logging.Formatter("%(asctime)s %(levelname)s %(name)s%(file)s: %(message)s")
    )
    return log_path, handler


def setup_logging(
    verbose: bool = False,
    debug: bool = False,
    console: Console | None = None,
    command: str = "",
    log_dir: Path | None = None,
) -> os.PathLike[str] | None:
    """Configure the festival_organizer logger.

    Call once at CLI startup. All modules use logging.getLogger(__name__).

    When a Rich Console is provided, logs route through RichHandler on
    stdout so they coordinate with spinners and progress output.
    Without a Console, logs go to stderr via plain StreamHandler.

    Levels:
        --debug:   console at DEBUG (cache hits, retries, internal mechanics)
        --verbose: console at INFO  (key decisions, downloads, parse results)
        default:   console at WARNING (failures that don't stop the pipeline)

    The per-command log file always captures DEBUG regardless of CLI
    verbosity, so the file is a full post-mortem trail for the run.

    The file goes to *log_dir* when given, and to the usual folder when that one
    cannot be used.

    Returns the log file path on success, or ``None`` when file logging
    could not be set up (unwritable directory, permissions, etc.).
    """
    logger = logging.getLogger("festival_organizer")

    # Close existing handlers before clearing so we do not leak file
    # descriptors on repeated calls (tests, subcommand loops). The logging
    # module's logger.handlers.clear() only unlinks the handlers; the
    # underlying streams stay open until we explicitly close them.
    for handler in list(logger.handlers):
        try:
            # MemoryHandler.close() flushes buffered records but does not
            # close its target FileHandler. Close the target explicitly so
            # we do not leak file descriptors on repeated calls.
            if isinstance(handler, logging.handlers.MemoryHandler) and handler.target:
                handler.target.close()
            handler.close()
        except Exception:
            pass
    logger.handlers.clear()

    console_level = (
        logging.DEBUG if debug else logging.INFO if verbose else logging.WARNING
    )
    env_level = os.environ.get("CRATEDIGGER_LOG_LEVEL", "").strip().upper()
    if env_level:
        numeric = getattr(logging, env_level, None)
        if isinstance(numeric, int):
            console_level = numeric
    # The logger itself must accept the most verbose level any handler wants.
    logger.setLevel(logging.DEBUG)

    # Pin noisy third-party loggers so they never flood the file handler.
    logging.getLogger("urllib3").setLevel(logging.INFO)
    logging.getLogger("PIL").setLevel(logging.INFO)

    if console:
        handler = RichHandler(
            console=console,
            show_time=False,
            show_path=False,
            markup=False,
            rich_tracebacks=False,
            highlighter=NullHighlighter(),
        )
        handler.setLevel(console_level)
        fmt = logging.Formatter("[%(module)s] %(message)s")
    else:
        handler = logging.StreamHandler(sys.stderr)
        handler.setLevel(console_level)
        fmt = logging.Formatter("        %(levelname)s [%(module)s] %(message)s")

    handler.setFormatter(fmt)
    logger.addHandler(handler)

    folders = [paths.log_dir()]
    if log_dir is not None:
        folders.insert(0, log_dir)
    for folder in folders:
        try:
            log_path, file_handler = _open_log_file(folder, command)
        except OSError as exc:
            logger.warning(
                'log.file_handler: status=%s dir=%s error="%s"',
                "disabled" if folder is folders[-1] else "using_default_folder",
                folder,
                exc,
            )
            continue
        memory_handler = logging.handlers.MemoryHandler(
            capacity=50,
            flushLevel=logging.WARNING,
            target=file_handler,
            flushOnClose=True,
        )
        # On the buffering handler, not its target: a target's filters only run
        # at flush time, when another file may already be in progress.
        memory_handler.addFilter(_FileAttributionFilter())
        logger.addHandler(memory_handler)
        return log_path
    return None
