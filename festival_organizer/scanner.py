"""Recursive media file scanner with skip-pattern filtering.

Logging:
    Logger: 'festival_organizer.scanner'
    Key events:
        - scanner.read (WARNING): Could not scan directory
        - scanner.incomplete (WARNING): A scan missed files or folders
    See docs/logging.md for full guidelines.
"""

import logging
import os
from pathlib import Path

from festival_organizer.config import Config

logger = logging.getLogger(__name__)


def scan_folder(root: Path, config: Config) -> list[Path]:
    """Recursively find all media files under root, respecting skip patterns.

    Returns sorted list of Path objects.
    """
    media_exts = config.media_extensions
    files = []

    try:
        entries = sorted(root.rglob("*"))
    except OSError as e:
        logger.warning('scanner.read: status=failed path=%s error="%s"', root, e)
        return files

    for item in entries:
        try:
            if not item.is_file():
                continue
        except OSError:
            continue

        if item.suffix.lower() not in media_exts:
            continue

        # Check skip patterns against relative path
        try:
            rel = str(item.relative_to(root)).replace("\\", "/")
        except ValueError:
            rel = item.name

        if config.should_skip(rel):
            continue

        files.append(item)

    return files


def scan_is_complete(root: Path, config: Config, files: list[Path]) -> bool:
    """Whether ``files``, from :func:`scan_folder`, holds every media file under root.

    scan_folder leaves out what it cannot read, so on a flaky network share its result
    can look like a smaller library. Check this before treating a file that is not in
    the result as removed.
    """
    errors: list[OSError] = []
    known = set(files)
    missed = 0
    for folder, _subfolders, names in os.walk(root, onerror=errors.append):
        for name in names:
            path = Path(folder, name)
            if (
                path.suffix.lower() in config.media_extensions
                and path not in known
                and not config.should_skip(path.relative_to(root).as_posix())
            ):
                missed += 1
    if errors or missed:
        logger.warning(
            'scanner.incomplete: path=%s missed=%d unreadable=%d error="%s"',
            root,
            missed,
            len(errors),
            errors[0] if errors else "",
        )
        return False
    return True
