"""MKV tag extract-merge-write module.

Provides safe tag operations that extract existing tags, merge new ones in,
and write the combined result — preventing mkvpropedit's --tags global: from
destroying tags written by other modules.

Logging:
    Logger: 'festival_organizer.mkv_tags'
    Key events:
        - mkv_tags.extract_failed (WARNING): Tag extraction via mkvextract failed
        - mkv_tags.write_failed (WARNING): Tag writing via mkvpropedit failed
    See docs/logging.md for full guidelines.
"""

import contextlib
import logging
import os
import subprocess
import tempfile
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any

from festival_organizer import metadata
from festival_organizer.normalization import fix_mojibake
from festival_organizer.subprocess_utils import tracked_run

logger = logging.getLogger(__name__)

MATROSKA_EXTS = frozenset({".mkv", ".webm"})

# Containers that can legally hold the Matroska Attachments element (cover art).
# WebM is a Matroska subset whose spec excludes Attachments, so .webm is
# intentionally NOT here even though it is in MATROSKA_EXTS (Tags and Chapters
# are WebM-legal; Attachments are not).
ATTACHMENT_EXTS = frozenset({".mkv"})

# Sentinel value: pass as a tag value to explicitly clear an existing tag.
# Regular empty string "" preserves the existing value (backward compatible).
# Typed as Any so it can flow through dict[str, str] tag containers without
# tripping static type checkers; identity (`is CLEAR_TAG`) is what callers check.
CLEAR_TAG: Any = object()


def extract_all_tags(filepath: Path) -> ET.Element | None:
    """Extract all global tags from an MKV file.

    Runs mkvextract to pull out the tags XML, parses it, and returns
    the root <Tags> element. Returns None if extraction fails or there
    are no tags.

    Args:
        filepath: Path to the MKV file

    Returns:
        Root <Tags> Element, or None if no tags or extraction failed
    """
    if not metadata.MKVEXTRACT_PATH:
        return None

    if not filepath.exists():
        return None

    tag_file = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="w", suffix=".xml", delete=False, encoding="utf-8"
        ) as f:
            tag_file = f.name

        result = tracked_run(
            [metadata.MKVEXTRACT_PATH, str(filepath), "tags", tag_file],
            capture_output=True,
            text=True,
            timeout=30,
            encoding="utf-8",
            errors="replace",
        )

        if result.returncode >= 2:
            detail = result.stderr.strip() or f"exit code {result.returncode}"
            logger.warning(
                'mkv_tags.extract: status=failed file=%s error="%s"', filepath, detail
            )
            return None

        if result.returncode == 1:
            logger.debug(
                'mkv_tags.extract: status=warnings file=%s stderr="%s"',
                filepath,
                result.stderr.strip(),
            )

        # mkvextract writes an empty file when there are no tags
        content = Path(tag_file).read_text(encoding="utf-8").strip()
        if not content:
            return None

        return ET.fromstring(content)

    except (OSError, subprocess.SubprocessError) as e:
        logger.warning(
            'mkv_tags.extract: status=failed file=%s error="%s"', filepath, e
        )
        return None
    except ET.ParseError as e:
        logger.warning('mkv_tags.parse: status=failed file=%s error="%s"', filepath, e)
        return None
    finally:
        if tag_file:
            with contextlib.suppress(OSError):
                os.unlink(tag_file)


def _tag_values_from_root(root: ET.Element) -> dict[int, dict[str, str]]:
    """Derive TTV-grouped tag values from an already-parsed <Tags> root.

    Returns dict mapping TTV -> {Name: String} for all global tags.
    """
    result: dict[int, dict[str, str]] = {}
    for tag in root.findall("Tag"):
        targets = tag.find("Targets")
        if targets is None:
            ttv = 50
        else:
            if targets.find("TrackUID") is not None:
                continue
            ttv_el = targets.find("TargetTypeValue")
            ttv = (
                int(ttv_el.text)
                if (ttv_el is not None and ttv_el.text is not None)
                else 50
            )

        tags: dict[str, str] = {}
        for simple in tag.findall("Simple"):
            name_el = simple.find("Name")
            string_el = simple.find("String")
            if name_el is not None and string_el is not None:
                name = fix_mojibake(name_el.text or "")
                value = fix_mojibake(string_el.text or "")
                tags[name] = value
        if tags:
            result[ttv] = tags

    return result


def extract_tag_values(filepath: Path) -> dict[int, dict[str, str]]:
    """Extract existing tag values grouped by TargetTypeValue.

    Returns dict mapping TTV -> {Name: String} for all global tags.
    Returns empty dict if no tags or extraction fails.
    """
    root = extract_all_tags(filepath)
    if root is None:
        return {}

    return _tag_values_from_root(root)


def supports_chapter_tags(filepath: Path) -> bool:
    """Whether the file format can tie tags to a chapter.

    WebM has no ChapterUID in its tag targets: mkvpropedit writes such tags without
    it, which leaves one loose block per chapter that belongs to nothing.
    """
    return filepath.suffix.lower() != ".webm"


def has_chapter_tags(filepath: Path) -> bool:
    """Return True if the MKV file has the current per-chapter tag contract.

    Used by identify to self-heal legacy files: when this returns False the
    handler re-runs full embed_chapters rather than short-circuiting on
    "chapters are identical". CRATEDIGGER_TRACK_PERFORMER_NAMES is the
    canary because it's the newest tag in the contract (it replaced the
    unprefixed PERFORMER_NAMES so mediainfo would stop flattening per-
    chapter artist names into the file-level General section); presence of
    at least one such Simple inside a TTV=30 block proves the file was
    enriched by the current CrateDigger version (or later). Files enriched
    by earlier versions will auto-heal on the next identify run without
    requiring --regenerate.
    """
    root = extract_all_tags(filepath)
    if root is None:
        return False
    for tag in root.findall("Tag"):
        targets = tag.find("Targets")
        if targets is None:
            continue
        ttv_el = targets.find("TargetTypeValue")
        if ttv_el is None or ttv_el.text != "30":
            continue
        for simple in tag.iter("Simple"):
            name_el = simple.find("Name")
            if (
                name_el is not None
                and name_el.text == "CRATEDIGGER_TRACK_PERFORMER_NAMES"
            ):
                return True
    return False


def has_legacy_chapter_title(filepath: Path) -> bool:
    """Return True if any TTV=30 block carries an unprefixed TITLE tag.

    Files enriched before 0.19.6 used the standard Matroska TITLE name
    at TTV=30. VLC and MediaInfo flatten that into the file-level title
    display. When this returns True, identify self-heals by re-embedding
    all TTV=30 blocks with the prefixed CRATEDIGGER_TRACK_TITLE name.
    """
    root = extract_all_tags(filepath)
    if root is None:
        return False
    for tag in root.findall("Tag"):
        targets = tag.find("Targets")
        if targets is None:
            continue
        ttv_el = targets.find("TargetTypeValue")
        if ttv_el is None or ttv_el.text != "30":
            continue
        for simple in tag.iter("Simple"):
            name_el = simple.find("Name")
            if name_el is not None and name_el.text == "TITLE":
                return True
    return False


def has_album_artist_display_tags(filepath: Path) -> bool:
    """Return True if the MKV file carries the album-level display/slug tags.

    Canary for the album-artist contract added in 0.12.4: files enriched
    before that version only have CRATEDIGGER_1001TL_ARTISTS, not the
    companion CRATEDIGGER_ALBUMARTIST_DISPLAY and _ALBUMARTIST_SLUGS. When
    this returns False, identify self-heals via embed_chapters using the
    stored URL; no --regenerate is needed and no re-search runs against
    1001Tracklists. CRATEDIGGER_ALBUMARTIST_DISPLAY is the canary because
    it and _SLUGS are always written together by embed_chapters.
    """
    root = extract_all_tags(filepath)
    if root is None:
        return False
    for tag in root.findall("Tag"):
        targets = tag.find("Targets")
        if targets is None:
            continue
        if targets.find("ChapterUID") is not None:
            continue
        if targets.find("TrackUID") is not None:
            continue
        ttv_el = targets.find("TargetTypeValue")
        if ttv_el is None or ttv_el.text != "70":
            continue
        for simple in tag.iter("Simple"):
            name_el = simple.find("Name")
            if (
                name_el is not None
                and name_el.text == "CRATEDIGGER_ALBUMARTIST_DISPLAY"
            ):
                return True
    return False


def extract_chapter_tags_by_uid(filepath: Path) -> dict[int, dict[str, str]]:
    """Return TTV=30 per-chapter tag blocks keyed by ChapterUID. Empty if none.

    Each value maps tag Name -> String for one chapter's Simple elements. Used
    by the enrich MBID step and by identify's content-aware self-heal to read
    back what is currently embedded and diff it against what the code would now
    produce.
    """
    root = extract_all_tags(filepath)
    return chapter_tags_from_root(root) if root is not None else {}


def chapter_tags_from_root(root: ET.Element) -> dict[int, dict[str, str]]:
    """As extract_chapter_tags_by_uid, for tags that were already extracted."""
    result: dict[int, dict[str, str]] = {}
    for tag in root.iter("Tag"):
        targets = tag.find("Targets")
        if targets is None:
            continue
        ttv = targets.find("TargetTypeValue")
        uid_el = targets.find("ChapterUID")
        if ttv is None or uid_el is None or int(ttv.text or "0") != 30:
            continue
        try:
            uid = int(uid_el.text or "0")
        except ValueError:
            continue
        block: dict[str, str] = {}
        for simple in tag.iter("Simple"):
            name_el = simple.find("Name")
            string_el = simple.find("String")
            if name_el is not None and string_el is not None and name_el.text:
                block[name_el.text] = string_el.text or ""
        if block:
            result[uid] = block
    return result


def has_duplicate_global_blocks(root: ET.Element) -> bool:
    """Return True when the root carries more than one global Tag block at any TTV.

    Global blocks are those without TrackUID or ChapterUID targeting. Used by
    embed_tags as a heal trigger: if mkvpropedit normalised away <Targets> on
    prior writes and the parser-skip bug left duplicates behind, the next
    touch folds them. See docs/plans/2026-04-20-mkv-tags-ttv50-normalization-design.md.
    """
    counts: dict[int, int] = {}
    for tag in root.findall("Tag"):
        targets = tag.find("Targets")
        if targets is None:
            ttv = 50
        else:
            if targets.find("TrackUID") is not None:
                continue
            if targets.find("ChapterUID") is not None:
                continue
            ttv_el = targets.find("TargetTypeValue")
            ttv = (
                int(ttv_el.text)
                if (ttv_el is not None and ttv_el.text is not None)
                else 50
            )
        counts[ttv] = counts.get(ttv, 0) + 1
    return any(c > 1 for c in counts.values())


def merge_tags(
    existing: ET.Element | None,
    new_tags: dict[int, dict[str, str]],
    *,
    chapter_tags: dict[int, dict[str, str]] | None = None,
) -> str:
    """Merge new tags into existing tag XML, organized by TargetTypeValue scope.

    For each TTV in new_tags:
    - If a Tag block exists at that TTV: update/add Simple elements by Name
      (new value wins if non-empty, empty values preserve existing)
    - If no block exists: create one
    - All other Tag blocks are preserved unchanged

    Args:
        existing: Root <Tags> Element from extract_all_tags, or None
        new_tags: Dict mapping TargetTypeValue -> {Name: String} pairs
            e.g. {50: {"ARTIST": "Tiesto"}, 70: {"URL": "..."}}
        chapter_tags: Per-chapter tags keyed by ChapterUID. When provided
            (including as an empty dict), all existing TTV=30 Tag blocks are
            removed from the output and replaced with one block per entry
            here. When None (default), existing TTV=30 blocks are preserved
            unchanged.

    Returns:
        Merged XML string ready for mkvpropedit
    """
    root = existing if existing is not None else ET.Element("Tags")

    # Remove track-targeted Tag blocks (with TrackUID), these are managed by
    # mkvpropedit separately and must NOT be in the --tags global: XML, or
    # mkvpropedit silently discards all global tags from the file. Note:
    # ChapterUID-targeted blocks (TTV=30) are distinct and handled below.
    for tag in root.findall("Tag"):
        targets = tag.find("Targets")
        if targets is not None and targets.find("TrackUID") is not None:
            root.remove(tag)

    # If the caller is replacing per-chapter tags, strip existing TTV=30
    # blocks so they're wholesale replaced (not merged in-place). Triggered
    # whenever chapter_tags is not None (including an empty dict).
    if chapter_tags is not None:
        for tag in list(root.findall("Tag")):
            targets = tag.find("Targets")
            if targets is None:
                continue
            ttv_el = targets.find("TargetTypeValue")
            if ttv_el is not None and ttv_el.text == "30":
                root.remove(tag)

    # Fold duplicate global Tag blocks at the same TTV into a single block.
    # A pre-a8fb326 merge_tags bug failed to index blocks with empty <Targets/>
    # and appended a new block on every run instead of updating the existing
    # one, so existing enriched files can carry dozens of redundant copies
    # (e.g. 30x ARTIST=Tiësto). This step consolidates them on next write.
    # Per-chapter (ChapterUID) blocks are left alone because each is its own
    # entity; TrackUID blocks were already stripped above.
    by_ttv: dict[int, list[ET.Element]] = {}
    for tag in root.findall("Tag"):
        targets = tag.find("Targets")
        if targets is None:
            by_ttv.setdefault(50, []).append(tag)
            continue
        if targets.find("ChapterUID") is not None:
            continue
        ttv_el = targets.find("TargetTypeValue")
        ttv = (
            int(ttv_el.text) if (ttv_el is not None and ttv_el.text is not None) else 50
        )
        by_ttv.setdefault(ttv, []).append(tag)
    for blocks in by_ttv.values():
        if len(blocks) <= 1:
            continue
        keeper = blocks[0]
        keeper_simples: dict[str, ET.Element] = {}
        for s in keeper.findall("Simple"):
            n = s.find("Name")
            if n is not None and n.text is not None:
                keeper_simples[n.text] = s
        for extra in blocks[1:]:
            for s in list(extra.findall("Simple")):
                n = s.find("Name")
                if n is None or n.text is None:
                    continue
                existing = keeper_simples.get(n.text)
                if existing is not None:
                    existing_str = existing.find("String")
                    new_str = s.find("String")
                    if existing_str is not None and new_str is not None:
                        existing_str.text = new_str.text
                else:
                    keeper.append(s)
                    keeper_simples[n.text] = s
            root.remove(extra)

    # Index remaining (global) Tag blocks by their TTV
    ttv_to_tag: dict[int | None, ET.Element] = {}
    for tag in root.findall("Tag"):
        targets = tag.find("Targets")
        if targets is None:
            ttv_to_tag.setdefault(50, tag)
            continue
        if targets.find("ChapterUID") is not None:
            continue
        ttv_el = targets.find("TargetTypeValue")
        ttv = (
            int(ttv_el.text) if (ttv_el is not None and ttv_el.text is not None) else 50
        )
        ttv_to_tag[ttv] = tag

    # Merge each TTV scope
    for ttv, tag_dict in new_tags.items():
        if ttv in ttv_to_tag:
            tag_block = ttv_to_tag[ttv]
        else:
            # Create new Tag block with Targets
            tag_block = ET.SubElement(root, "Tag")
            targets = ET.SubElement(tag_block, "Targets")
            ttv_el = ET.SubElement(targets, "TargetTypeValue")
            ttv_el.text = str(ttv)
            ttv_to_tag[ttv] = tag_block

        # Index existing Simple elements by Name
        simple_by_name: dict[str, ET.Element] = {}
        for simple in tag_block.findall("Simple"):
            name_el = simple.find("Name")
            if name_el is not None and name_el.text is not None:
                simple_by_name[name_el.text] = simple

        for name, value in tag_dict.items():
            if name in simple_by_name:
                # Update existing; empty value preserves existing unless
                # explicitly clearing (value is CLEAR_TAG sentinel)
                if value or value is CLEAR_TAG:
                    write_val = "" if value is CLEAR_TAG else value
                    string_el = simple_by_name[name].find("String")
                    if string_el is not None:
                        string_el.text = write_val
                    else:
                        string_el = ET.SubElement(simple_by_name[name], "String")
                        string_el.text = write_val
            else:
                # Add new Simple element (skip if value is empty)
                if value and value is not CLEAR_TAG:
                    simple = ET.SubElement(tag_block, "Simple")
                    name_el = ET.SubElement(simple, "Name")
                    name_el.text = name
                    string_el = ET.SubElement(simple, "String")
                    string_el.text = value

    # Append per-chapter tag blocks (one per ChapterUID) after global tags.
    # Empty tag_dict entries still emit a targeting block (no Simple elements).
    if chapter_tags:
        for chapter_uid, tag_dict in chapter_tags.items():
            tag_block = ET.SubElement(root, "Tag")
            targets = ET.SubElement(tag_block, "Targets")
            ttv_el = ET.SubElement(targets, "TargetTypeValue")
            ttv_el.text = "30"
            uid_el = ET.SubElement(targets, "ChapterUID")
            uid_el.text = str(chapter_uid)
            for name, value in tag_dict.items():
                simple = ET.SubElement(tag_block, "Simple")
                name_el = ET.SubElement(simple, "Name")
                name_el.text = name
                string_el = ET.SubElement(simple, "String")
                string_el.text = value

    # Serialize
    ET.indent(root, space="  ")
    xml_str = ET.tostring(root, encoding="unicode", xml_declaration=True)
    return xml_str


def _count_tag_deltas(
    existing: ET.Element | None,
    new_tags: dict[int, dict],
) -> tuple[int, int, int]:
    """Count the global-scope tag changes merge_tags would produce.

    Returns (added, removed, changed). A CLEAR_TAG value on an existing
    non-empty tag counts as removed; a new (TTV, Name) pair that did not
    exist counts as added; an existing tag whose String text changes to a
    new non-empty value counts as changed. Empty non-CLEAR_TAG values
    preserve existing and are not counted. Must be called BEFORE
    merge_tags, which mutates the existing root.

    Per-chapter (ChapterUID) and track-targeted (TrackUID) blocks are
    excluded: they are not in merge_tags' global-scope iteration.
    """
    existing_index: dict[tuple[int, str], str] = {}
    if existing is not None:
        for tag in existing.findall("Tag"):
            targets = tag.find("Targets")
            if targets is not None:
                if (
                    targets.find("TrackUID") is not None
                    or targets.find("ChapterUID") is not None
                ):
                    continue
                ttv_el = targets.find("TargetTypeValue")
                if ttv_el is not None and ttv_el.text is not None:
                    ttv = int(ttv_el.text)
                else:
                    ttv = 50
            else:
                ttv = 50
            for simple in tag.findall("Simple"):
                name_el = simple.find("Name")
                if name_el is None or name_el.text is None:
                    continue
                string_el = simple.find("String")
                old_text = (
                    string_el.text
                    if (string_el is not None and string_el.text is not None)
                    else ""
                )
                existing_index[(ttv, name_el.text)] = old_text

    added = removed = changed = 0
    for ttv, tag_dict in new_tags.items():
        for name, value in tag_dict.items():
            key = (ttv, name)
            if key in existing_index:
                old_text = existing_index[key]
                if value is CLEAR_TAG:
                    if old_text:
                        removed += 1
                elif value and value != old_text:
                    changed += 1
            else:
                if value and value is not CLEAR_TAG:
                    added += 1
    return (added, removed, changed)


def _content(element: ET.Element) -> tuple:
    """The element as a value to compare, without the layout of the XML."""
    children = tuple(_content(child) for child in element)
    return element.tag, "" if children else element.text or "", children


def _global_tags(root: ET.Element) -> list[tuple]:
    return [
        _content(tag)
        for tag in root.findall("Tag")
        if tag.find("Targets/TrackUID") is None
    ]


def write_merged_tags(
    filepath: Path,
    new_tags: dict[int, dict[str, str]],
    existing_root=None,
    *,
    chapter_tags: dict[int, dict[str, str]] | None = None,
) -> bool:
    """Extract existing tags, merge new ones in, and write the combined result.

    This is the safe replacement for direct mkvpropedit --tags global: calls.
    It preserves tags written by other modules.

    Args:
        filepath: Path to the MKV file to modify
        new_tags: Dict mapping TargetTypeValue -> {Name: String} pairs
        existing_root: Pre-extracted XML root from extract_all_tags(); when
            provided the redundant extraction is skipped.
        chapter_tags: Optional per-chapter tags keyed by ChapterUID. When
            provided, existing TTV=30 blocks are replaced wholesale; when
            None (default), existing TTV=30 blocks are preserved. Left out of a
            file that cannot hold them, see supports_chapter_tags.

    Returns:
        True if successful, also when the file already has exactly these tags and is
        not touched; False otherwise
    """
    if not metadata.MKVPROPEDIT_PATH:
        return False

    if not filepath.exists() or filepath.suffix.lower() not in MATROSKA_EXTS:
        return False

    # Extract existing tags (skip if caller already extracted)
    existing = (
        existing_root if existing_root is not None else extract_all_tags(filepath)
    )

    if chapter_tags and not supports_chapter_tags(filepath):
        chapter_tags = {}
    # Both BEFORE merge_tags mutates existing.
    before = _global_tags(existing) if existing is not None else []
    added, removed, changed = _count_tag_deltas(existing, new_tags)
    if added or removed or changed:
        logger.debug(
            "tags.write: file=%s added=%d removed=%d changed=%d",
            filepath.name,
            added,
            removed,
            changed,
        )

    # Merge
    merged_xml = merge_tags(existing, new_tags, chapter_tags=chapter_tags)
    if _global_tags(ET.fromstring(merged_xml)) == before:
        logger.debug("tags.unchanged: file=%s", filepath.name)
        return True

    # Write via mkvpropedit
    tag_file = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="w", suffix=".xml", delete=False, encoding="utf-8"
        ) as f:
            f.write(merged_xml)
            tag_file = f.name

        result = tracked_run(
            [metadata.MKVPROPEDIT_PATH, str(filepath), "--tags", f"global:{tag_file}"],
            capture_output=True,
            text=True,
            timeout=30,
            encoding="utf-8",
            errors="replace",
        )

        if result.returncode != 0:
            detail = result.stderr.strip() or f"exit code {result.returncode}"
            logger.warning(
                'mkv_tags.write: status=failed file=%s error="%s"', filepath, detail
            )
            return False

        return True

    except (OSError, subprocess.SubprocessError) as e:
        logger.warning('mkv_tags.write: status=failed file=%s error="%s"', filepath, e)
        return False
    finally:
        if tag_file:
            with contextlib.suppress(OSError):
                os.unlink(tag_file)
