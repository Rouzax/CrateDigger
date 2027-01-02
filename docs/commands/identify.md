# identify

Match your recordings against 1001Tracklists and embed track listings and chapter markers
directly into your video files.

## What this is for

When you have a recording of a DJ set, you usually know roughly what it is, but the file
has no detailed track-by-track information inside it. The `identify` command fixes that.

It searches [1001Tracklists](https://www.1001tracklists.com) (a community website that
logs exactly which tracks DJs played during sets, with timestamps) and embeds that
information into your MKV file. The result is a file with named chapter markers, one per
track, so media players can jump to any track in the set, and so the rest of the CrateDigger
pipeline has rich metadata to work with.

**A 1001Tracklists account is required.** 1001Tracklists only renders tracklist content,
the tracks and timestamps, to signed-in users, so a logged-out request returns a page
with no track data to parse. The `identify` command always logs in before processing.
Without credentials, it exits with an error. See
[Do I need an account?](../tracklists.md#do-i-need-an-account) for what you still get if
you skip this step.

## Before you start

- A [1001Tracklists](https://www.1001tracklists.com) account (free)
- Credentials set in your config or as environment variables. See
  [Tracklists integration](../tracklists.md#account-setup).
- MKVToolNix installed (`mkvpropedit` must be on your PATH). See
  [Getting started](../getting-started.md#required-tools).
- Your recordings should be in MKV or WEBM format. `identify` only processes those formats. WebM has no place for the details per track (artist, title, label and genre of each chapter), so a `.webm` gets the chapters and the tags of the set itself, and an `.mkv` gets all of it.
  Other file types are skipped silently.

## Usage

```bash
cratedigger identify <folder_or_file> [options]
```

`<folder_or_file>` can be:

- A single MKV or WEBM file
- A folder. CrateDigger scans it for all MKV and WEBM files and processes each one.

## Options

| Option | Short | Default | Description |
|--------|-------|---------|-------------|
| `--tracklist <value>` | `-t` | (none) | Tracklist URL, numeric 1001TL ID, or a free-text search query to use instead of auto-searching |
| `--auto` | | off | Auto-select the best match without prompting. Skips files where confidence is too low. |
| `--preview` | | off | Show the matched chapter list without embedding anything. Read-only. |
| `--regenerate` / `--fresh` | | off | Ignore stored results and re-identify the file, even if chapters are already embedded |
| `--check-all` | | off | With `--auto` on a folder: also check sets that are not due yet |
| `--delay <seconds>` | | 10 | Pause between files to avoid rate-limiting |
| `--email` | | off | Force the updated-sets summary email for this run. Overrides config. |
| `--no-email` | | off | Suppress the updated-sets summary email for this run. Overrides config. |
| `--config <path>` | | (none) | Path to a config.toml file |
| `--quiet` | `-q` | off | Suppress per-file progress output |
| `--verbose` | `-v` | off | Show detailed progress and decisions |
| `--debug` | | off | Show cache hits, retries, and internal mechanics |

## Step-by-step: what happens when you run identify

### 1. Re-run shortcut

If the file already carries a stored 1001Tracklists URL from a previous `identify` run,
CrateDigger reuses that tracklist rather than searching again. In interactive mode it asks
whether to proceed, skip, or research a new match first. This is how `up-to-date` and
self-healing `updated` results happen without repeating a full search.

### 2. Finding the tracklist

**Primary path (yt-dlp files):** For a file whose name ends with a YouTube video ID in
brackets, for example `[p-nL0FjuCPs]`, CrateDigger queries 1001Tracklists with the full
YouTube watch URL (`https://www.youtube.com/watch?v=<id>`). 1001Tracklists resolves that
URL to the tracklist(s) directly linked to that video.

- **Exactly one match** (the common case, roughly 9 in 10 yt-dlp files): CrateDigger uses
  it immediately, with no scoring and no candidate picker, in both automatic and interactive
  modes. It behaves as though you had pasted that tracklist URL directly.
- **More than one match** (the same video linked from several tracklists): only those
  video-linked tracklists become the candidate set, which then goes through scoring and
  selection (see step 3 below).

**Fallback (text search):** When the filename has no `[id]` suffix, or the YouTube-ID
lookup returns no results, CrateDigger builds a text query from the filename. It removes
the `[youtubeid]` suffix and other noise (codec labels, resolution tags) and expands known
festival abbreviations from your [places.json](../places.md) aliases. For example,
"AMF" becomes "Amsterdam Music Festival" and "EDC" becomes "Electric Daisy Carnival". The
file's duration (read via ffprobe) and year (from an embedded date tag, if present) are
passed separately to help rank results; they are not part of the search text.

### 3. Ranking and selection

Selection only applies when scoring is involved: text-search results, or multiple
video-linked matches from step 2.

CrateDigger scores each candidate on: artist-name match, festival or event-name match
(with alias expansion), year match, and how close the tracklist duration is to your file's
duration. Results are ranked by score, highest first. The gap between the top result and
the runner-up matters more than the raw score.

In **automatic mode**, CrateDigger accepts the top result only if its score and its lead
over second place both clear confidence thresholds. If they do not, the file is skipped.

In **interactive mode**, you see a numbered table of candidates and a prompt:

```
Top matches:
  #   Score  Date        Duration  Title
  1   314    2026-03-01  2h 19m    Tiësto @ We Belong Here, Miami 2026
  2   186    2026-03-01  0h 58m    Tiësto @ Main Stage, We Belong Here Miami 2026 (Radio Edit)
  3   142    2025-02-28  1h 45m    Tiësto @ We Belong Here 2025
  4   121    2024-11-15  2h 02m    Tiësto @ EDC Orlando 2024
  5   98     2023-08-12  1h 30m    Tiësto @ Tomorrowland 2023

Select (1-5, or 0 to skip): 1
```

Type a number to select that tracklist, or `0` to skip the file. This prompt does not
appear for a single exact YouTube-ID match.

### 4. Picking the right source for multi-source tracklists

Some tracklists on 1001Tracklists are cued against more than one video ("Player 1",
"Player 2"), whose timelines differ. CrateDigger identifies which source your file came
from, in this priority:

1. The YouTube ID (from the filename, or from the stored `CRATEDIGGER_1001TL_YOUTUBE_ID`
   tag on a re-run of a renamed file).
2. If there is no ID: a unique match on video duration.

CrateDigger builds chapters only from that source's timeline. If no source matches
confidently (an unknown cut, or an ambiguous duration), CrateDigger writes the file-level
metadata but skips the chapter embed and logs a warning. It leaves any existing chapters
untouched and never writes another source's timeline into your file.

Single-source tracklists are unaffected and chapter normally. See
[Multi-source tracklists](../tracklists.md) for a fuller explanation.

### 5. Chapters and metadata are embedded

CrateDigger fetches the chosen tracklist, parses the selected source's track list into
chapters (timestamp and name), and embeds them into the MKV via `mkvpropedit`. It writes:

- **Album-level tags**: tracklist URL, title, ID, date, genres, stage name, venue,
  festival, country, free-text location, artist names, DJ artwork URL, and the source
  video ID (`CRATEDIGGER_1001TL_YOUTUBE_ID`).
- **Per-chapter tags**: for each track, performer name(s), track title, label, and genre.

These tags are later read by the [`enrich`](enrich.md) command to generate artwork, NFO
files, and resolve MusicBrainz artist IDs.

#### What becomes a chapter

Each main track on the tracklist becomes one chapter. "w/" overlay rows (tracks layered
over a currently-playing main track) are handled according to the `overlay_chapters` and
`overlay_fold_seconds` config keys:

- An overlay that enters more than `overlay_fold_seconds` (default: 20) seconds after its
  host main track starts becomes its own chapter.
- An overlay that enters within that window, shares the exact start second, or has no
  timestamp is folded into the host main track. The combined chapter title takes the form
  `Artist A vs. Artist B - Title A vs. Title B`.

"vs." mashup rows harvest per-component artist and genre data from the page's expandable
sub-rows, giving each mashup chapter real multi-artist credits. A "w/" mashup that becomes its
own chapter keeps its components; they are not credited to the track it was layered over.

Chapter titles keep the notes 1001Tracklists shows beside a track, such as `(ID Remix)` for
an unreleased remix or an editor's `(Intro Edit)`.

If the last chapter runs far longer than its track (more than 5 minutes past the release
length), `identify` logs a WARNING: the video probably has an intro the tracklist leaves out,
or the tracklist stops before the set does. See
[Chapters are out of sync with the video](../tracklists.md#chapters-are-out-of-sync-with-the-video).

Set `overlay_chapters = false` to ignore overlays and write only main-track chapters. See
[Layered ("w/") tracks and mashups](../tracklists.md#layered-w-tracks-and-mashups) for
the full model and config options.

If the chosen source has fewer than 2 chapters, CrateDigger skips the chapter embed.
A single chapter provides no navigation value.

## What you see when it runs

For each file, CrateDigger prints one verdict line: a padded badge, the file position, the
filename, a short note, and how long that file took. A transient spinner shows the current
step (sign-in, search, fetch, embed, throttle) while each file is processed; it disappears
as soon as the verdict line is printed. At the end a summary panel shows totals and lists
any files that did not get embedded.

A real batch of five festival recordings looks like this:

```
  done       [ 1/5] Tiesto - Live at We Belong Here Miami 2026.mkv  (12.4s)
                    Tiesto @ We Belong Here, Miami 2026 (2026-03-01) - 38 tracks
  done       [ 2/5] Martin Garrix @ AMF 2026.webm  (9.8s)
                    Martin Garrix @ Amsterdam Music Festival 2026 (2026-10-18) - 24 tracks
  up-to-date [ 3/5] David Guetta @ Tomorrowland 2026.mkv
  skipped    [ 4/5] unknown_set_001.mkv  (6.5s)
                    low confidence (score 84)
  done       [ 5/5] Armin van Buuren @ ASOT 2026.mkv  (11.2s)
                    Armin van Buuren @ A State of Trance 2026 (2026-02-15) - 42 tracks

Summary
  added: 3  updated: 0  up_to_date: 1  skipped: 1  error: 0  previewed: 0

  Metadata tagged: 4 files
  Festivals:       Ultra Music Festival Miami (3), Tomorrowland Winter (1)
  Unmatched:       1 (unknown_set_001.mkv)

  Elapsed: 42.0s
```

### Verdict badges

Every file ends with exactly one badge. The badges are padded to a fixed width so the lines
align in a terminal and stay grep-friendly in log files.

| Badge | Meaning for that file |
|-------|-----------------------|
| `done` | Matched a tracklist and embedded fresh chapters and tags |
| `updated` | Already had chapters; re-fetched and wrote newer or missing tags (for example self-healing, or `--regenerate`) |
| `up-to-date` | File already has a stored tracklist and all tags are current; shown as a single compact line with no detail |
| `skipped` | No confident match (auto mode), user entered `0`, tracklist had fewer than 2 tracks, or file type is not supported |
| `error` | A tool failed (for example `mkvpropedit`) or the tracklist fetch raised. The file is left untouched. |

### Summary panel

The summary at the end of a run shows counts for each verdict plus a total `Elapsed` row.
The `Unmatched` list includes both `skipped` files (with the reason, for example
`low confidence (score 84)`) and `error` files (with the short error), so you can see at a
glance which files still need attention.

### Summary email

When the updated-sets summary email is enabled (see
[Configuration](../configuration.md#email-notifications)), it is built and sent after the
summary panel. The console shows transient progress while it re-analyses each updated set,
resizes poster thumbnails, and sends, then a one-line verdict such as
`Updated-sets email -> sent to 2 recipients`. Runs that updated nothing, have no
recipients, or have the channel disabled print no email line. The progress follows the
same piping/verbosity rules as the per-file spinner; the verdict still prints.

### Verbosity and piping

| Mode | Verdict lines | Summary panel | Transient spinner | Extra output |
|------|---------------|---------------|-------------------|--------------|
| default (interactive) | yes | yes | yes | candidate table, selection prompt |
| `--auto` | yes | yes | yes | none (no prompt) |
| `--quiet` / `-q` | no | yes | no | nothing per file |
| `--verbose` / `-v` | yes | yes | no | INFO lines (key decisions, search results, parse info) |
| `--debug` | yes | yes | no | INFO + DEBUG (cache hits, retries, internals) |
| piped to a file (for example `cratedigger identify ... > run.log`) | yes | yes | no | same as interactive otherwise |

The spinner is a convenience for live terminals. Anything that captures or logs the output
(pipes, `--verbose`, `--debug`, `--quiet`) drops the spinner so the captured log stays
clean; the verdict lines and summary are identical in every mode.

The interactive candidate table is unchanged from previous versions. The selection prompt
itself has been tightened so it no longer collides with the next file's output (previously
the `Select` line and the following file could stitch onto one visual line).

## What changes in your files

`identify` modifies only the files it processes. For each matched file:

- Chapter markers are embedded (one per track, with track name and timestamp)
- Album-level metadata tags are written (tracklist source information, artist list, genres)
- Per-chapter metadata tags are written (track title, performer, label, genre, one set per chapter)

No files are created, moved, or copied. The original video stream and audio are untouched.
Only the metadata section of the MKV file changes.

### Multi-source tracklists

When the matched tracklist is cued against multiple source videos (Player 1, Player 2, ...),
CrateDigger identifies which source matches your file before embedding chapters. If no source
matches, CrateDigger writes the album-level metadata tags but skips chapter embedding and
logs a WARNING. Any chapters already present in the file are left intact.

See [Multi-source tracklists](../tracklists.md#multi-source-tracklists) for the full
selection logic (YouTube ID in filename, stored `CRATEDIGGER_1001TL_YOUTUBE_ID` tag,
duration fallback) and how to resolve a no-match.

### Location and country tags

CrateDigger records the set's venue or city using two separate tags, in this order of
preference:

1. **A linked source on the tracklist page.** When the 1001Tracklists page links to a
   festival, venue, conference, or radio channel, that source is written to the matching
   tag (`CRATEDIGGER_1001TL_FESTIVAL`, `CRATEDIGGER_1001TL_VENUE`,
   `CRATEDIGGER_1001TL_CONFERENCE`, or `CRATEDIGGER_1001TL_RADIO`). These are the
   authoritative location fields.
2. **A free-text location from the page title.** When no linked location source is
   present, CrateDigger falls back to the plain-text venue and city pulled from the page
   heading, for example "Alexandra Palace London" on a Fred again.. set. This value is
   written to `CRATEDIGGER_1001TL_LOCATION` as the page has it. A stage in front of it
   ("Mainstage, TRNSMT Festival") is separated when the tag is read; see
   [how location data affects routing](../tracklists.md#how-venue-and-location-data-affects-routing).

Only one of these paths is used at a time. If the page carries a linked festival, venue,
conference, or radio source, the free-text `CRATEDIGGER_1001TL_LOCATION` is not written.

**Re-identify cleans up stale location data.** If a file was identified earlier, before
1001Tracklists linked a proper source (so it only got the free-text
`CRATEDIGGER_1001TL_LOCATION`), a later re-identify against the updated page clears the
stale `CRATEDIGGER_1001TL_LOCATION` and writes the authoritative tag (for example
`CRATEDIGGER_1001TL_VENUE = "Alexandra Palace"`) instead. You do not need `--regenerate`
for this; the normal re-identify path handles it.

`CRATEDIGGER_1001TL_COUNTRY` is always populated when the page heading carries a
recognised country name, whether a linked source is present or not. Earlier versions only
set the country when no source link existed; now it is extracted unconditionally so
country-derived downstream logic (organize folder layout, NFO country field) has the
same signal regardless of whether the tracklist links a dedicated source.

## Auto mode

With `--auto`, CrateDigger picks the top result automatically without prompting. It only
does this when it is confident:

- The top result must score **150 or higher**
- The gap between the top result and the second result must be **20 or more**

If either threshold is not met, the file is skipped and left for a later interactive pass.
This makes `--auto` safe for batch processing. When CrateDigger is unsure, it skips rather
than guessing.

To make auto mode the default without typing `--auto` every time, set `auto_select: true`
in your [config](../configuration.md#tracklists).

## Providing a tracklist directly

If you already know which tracklist page matches your recording, pass it with `--tracklist`:

```bash
# Full URL
cratedigger identify recording.mkv --tracklist "https://www.1001tracklists.com/tracklist/xyz"

# Numeric tracklist ID
cratedigger identify recording.mkv --tracklist 1234567

# Free-text query (overrides the auto-generated query)
cratedigger identify recording.mkv --tracklist "Tiesto We Belong Here Miami 2026"
```

Note: credentials are still required even when providing a URL directly.

## Re-identifying files

By default, if a file already has a stored tracklist URL from a previous run, CrateDigger
reuses it rather than searching again.

- **Interactive mode:** you are prompted to use the stored URL, skip the file, or search again
- **Auto mode:** the stored URL is used automatically. For a folder, only the sets that are
  due are checked: recent sets every week, older ones every 4 or 12 weeks. See
  [which sets are checked](../tracklists.md#which-sets-are-checked).

Use `--regenerate` (also accepted as `--fresh`) to ignore stored results and start fresh:

```bash
cratedigger identify ~/Music/Library/ --regenerate --auto
```

This is also useful after a CrateDigger update that adds new tag types. `--regenerate`
forces a full re-tag even when the chapter structure has not changed.

**Re-running periodically is worthwhile.** 1001Tracklists is a community database that
improves over time. A tracklist that had unidentified tracks or missing metadata when you
first ran `identify` may be much more complete a few months later, with more tracks matched,
artist IDs resolved, and labels filled in. Running `identify --auto` on your library every
week or month picks up those improvements automatically. Files with a stored tracklist URL
are re-fetched from 1001Tracklists when they are due and updated if anything changed; files
without a stored URL are searched and auto-selected if CrateDigger is confident enough; everything else is left
alone.

### Self-healing

If a file has chapters but is missing some expected per-chapter or album-level tags (for
example, files identified with an older version of CrateDigger), the full tagging pass
runs automatically the next time `identify` checks the file, reusing the stored tracklist URL so your
curated match is preserved. You do not need `--regenerate` for this. CrateDigger detects
the gap and fills it in.

## Preview mode

`--preview` shows you what chapters would be embedded without writing anything to disk.
Useful to check a match before committing:

```bash
cratedigger identify recording.mkv --preview
```

## Common examples

**Identify a folder interactively (the default workflow):**

```bash
cratedigger identify ~/Downloads/sets/
```

CrateDigger processes each file one at a time, shows you matches, and waits for your selection.

**Batch process a folder with auto-selection:**

```bash
cratedigger identify ~/Downloads/sets/ --auto
```

Good for large batches. Well-named files get matched automatically; ambiguous ones are
skipped so you can handle them manually later.

**Pass a tracklist URL to skip searching:**

```bash
cratedigger identify "Martin Garrix @ AMF 2024.mkv" \
  --tracklist "https://www.1001tracklists.com/tracklist/abc123"
```

**Preview chapters for a single file before embedding:**

```bash
cratedigger identify recording.mkv --preview
```

**Re-identify files that were already processed:**

```bash
cratedigger identify ~/Downloads/sets/ --regenerate
```

## Common problems

**"Error: credentials required"**

Your 1001Tracklists email and password are not configured. Set them in your `config.toml`
under `[tracklists]` (`email` and `password`), or via the environment variables
`TRACKLISTS_EMAIL` and `TRACKLISTS_PASSWORD`. See
[Tracklists: account setup](../tracklists.md#account-setup).

**No results found for a file**

CrateDigger could not find a matching tracklist. Try:

- Pass a manual search query with `--tracklist "artist name event year"`
- Pass the tracklist URL directly if you find it on 1001Tracklists
- Check that the filename contains recognizable artist and event names

**File is skipped in auto mode**

The top result scored below 150, or the gap to the second result was less than 20. Run the
same folder interactively (without `--auto`) to see the matches and pick manually.

**Verdict is `skipped` with detail `low confidence (score X)`**

Same cause as above: auto mode was not confident. Re-run without `--auto` to see the
candidate table, or pass `--tracklist` with the right URL.

**Verdict is `skipped (no results)`**

CrateDigger's generated search returned nothing. Try a broader query:

```bash
cratedigger identify recording.mkv --tracklist "Tiesto Miami 2026"
```

If you already know the tracklist, pass the URL or numeric ID directly with `--tracklist`.

**Verdict is `error (mkvpropedit failed)`**

`mkvpropedit` is missing or could not write to the file. Confirm MKVToolNix is installed
and on your PATH (`mkvpropedit --version`), and that the file is writable.

**Verdict is `error (TracklistError: ...)`**

1001Tracklists returned an unexpected response (rate limit, transient 5xx, parse hiccup).
Re-run the command; a single retry usually clears it. If it persists for the same file,
pass `--tracklist` with the URL so the search step is skipped.

**No spinner appears while a file is processing**

The spinner is disabled when output is being captured or when you passed `--quiet`,
`--verbose`, or `--debug`. That is expected. Per-file verdict lines and the summary panel
still print in every mode.

**Chapters not embedded (file is not MKV or WEBM)**

Only MKV and WEBM files support chapter embedding. MP4 and other formats are skipped.
Convert your file to MKV first with FFmpeg or MKVToolNix if needed.

**Tracklist has fewer than 2 tracks**

If the matched tracklist only has one entry, CrateDigger skips the embed. A single chapter
is not useful for navigation.

## Advanced details

### Tag structure

`identify` writes two types of tags into the MKV container:

- **Album-level tags (TargetTypeValue=70):** Set-wide information including the 1001Tracklists
  URL, tracklist title and ID, date, genre list, stage, venue, festival, country, free-text
  location, source type, artist names, and DJ artwork URL. These are stored in the
  `CRATEDIGGER_1001TL_*` namespace.

- **Per-chapter tags (TargetTypeValue=30):** One tag block per chapter containing performer
  name(s), performer slugs, performer display names, track title, label, and genre.

The `enrich` command's `chapter_artist_mbids` and `album_artist_mbids` operations read
these tags later to resolve MusicBrainz IDs. See the
[tag reference](../tag-reference.md) for the full list.

### Rate limiting

CrateDigger waits between files (default: 10 seconds) to avoid hitting 1001Tracklists rate
limits. Change this with `--delay <seconds>` or by setting `delay_seconds` in your config. If the site refuses requests anyway, the
remaining files that need it are left unchanged and listed as `Not checked`. See
[rate limiting and caching](../tracklists.md#rate-limiting-and-caching).

## What to do next

After identifying your files, run [`organize`](organize.md) to move them into your library
structure, then [`enrich`](enrich.md) to add artwork, posters, and NFO files.
