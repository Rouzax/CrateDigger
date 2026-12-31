# 1001Tracklists Integration

CrateDigger integrates with [1001Tracklists](https://www.1001tracklists.com/) to match your recordings against known tracklists, embed chapter markers, and populate rich per-track and per-set metadata. 1001Tracklists is a community website that logs exactly what tracks DJs played during sets, including timestamps. It is the source of everything in CrateDigger that goes beyond what a filename and embedded video tags can provide.

## Do I need an account?

Short answer: no, but the feature gap is significant.

| Capability | Without account | With account |
|---|---|---|
| Filename and embedded metadata parsing | Yes | Yes |
| Alias resolution (artists.json, places.json entries) | Yes | Yes |
| Organize into library tree | Yes | Yes |
| Cover art (embedded or sampled video frame) | Yes | Yes |
| Posters (per-video and folder) | Yes | Yes |
| Artist artwork from fanart.tv and TheAudioDB | Yes | Yes |
| NFO metadata | Yes (from filename and embedded tags) | Yes (richer, from 1001Tracklists) |
| MKV file-level tags (ARTIST, TITLE, DATE_RELEASED) | Yes (from filename) | Yes (with canonicalized DJ names) |
| Chapter markers per track | No | Yes |
| Per-chapter track metadata (title, label, genre, artist MBIDs) | No | Yes |
| Album-level multi-artist tags | No | Yes |
| Stage, venue, festival, and event taxonomy | Partial (aliases only) | Full |
| DJ artwork from 1001Tracklists | No | Yes |
| Canonical DJ name (casing, learned aliases) | Partial | Full |

**Without an account**, CrateDigger still produces a usable library. Metadata comes from parsing your filenames using your `places.json` entries and `artists.json` rules, reading any embedded MKV tags, looking up artist artwork from fanart.tv via a resolved MusicBrainz ID, and extracting cover art from embedded attachments or sampled video frames. You get organized folders, reasonable posters, and NFO files. What you lose is everything tied to the authoritative tracklist: chapter markers, per-track metadata (title, label, genre, artist MBIDs), canonical DJ naming beyond your manual aliases, and the stage and venue context tags.

**With an account**, every row in the table is filled in. `identify` matches your recording against 1001Tracklists, and embeds per-chapter metadata plus album-level event context directly into the MKV.

**Why the login is required:** 1001Tracklists only renders tracklist content, the actual tracks and timestamps, to signed-in users; a logged-out request for a tracklist page gets back a page shell with no track rows and no timing data at all, even though site search still works without an account. This is why `identify` needs a login: without a session there is no track data to read, not merely a reduced feature set. Current versions read the tracklist page directly instead of calling the 1001Tracklists export API, so CrateDigger never draws on the account's monthly tracklist-export allowance; the "Monthly export limit (30) exceeded" quota does not apply to CrateDigger runs.

## Account setup

You need a free account at [1001Tracklists](https://www.1001tracklists.com/). Configure your credentials in one of two ways.

### Config file

Add your email and password under the `[tracklists]` section in your `config.toml` (`~/CrateDigger/config.toml` on Linux and macOS, `Documents\CrateDigger\config.toml` on Windows):

```toml
[tracklists]
email = "your@email.com"
password = "your-password"
```

### Environment variables

=== "Linux / macOS"

    ```bash
    export TRACKLISTS_EMAIL="your@email.com"
    export TRACKLISTS_PASSWORD="your-password"
    ```

=== "Windows (PowerShell)"

    ```powershell
    $env:TRACKLISTS_EMAIL = "your@email.com"
    $env:TRACKLISTS_PASSWORD = "your-password"
    ```

Environment variables override config file values. If your email is not configured at all, CrateDigger prompts for both credentials interactively before starting. If your email is set but your password is missing, it exits with an error.

## What CrateDigger extracts from a tracklist

For each identified tracklist, CrateDigger captures:

- **Chapter markers:** one per track with timestamp and title, written directly into the MKV as Matroska chapters. See [per-chapter tags](tag-reference.md#per-chapter-tags-ttv30).
- **Per-track metadata:** artist, title, label, and genre per chapter, with pipe-aligned multi-artist support. See [per-chapter tags](tag-reference.md#per-chapter-tags-ttv30).
- **Album-level event context:** tracklist URL, title, ID, date, and source taxonomy (festival, venue, conference, event promoter, country, stage). See [collection-level tags](tag-reference.md#collection-level-tags-ttv70).
- **DJ list and album-artist MBIDs:** canonical DJ names, 1001Tracklists slugs, and aligned MusicBrainz IDs for multi-value album-artist credits. See [album-level artist tags](tag-reference.md#album-level-artist-tags). An act without its own 1001Tracklists artist page is kept as one artist, exactly as the tracklist title writes it, and gets no DJ artwork from 1001Tracklists.
- **DJ artwork URL:** the photo of the first DJ credited in the tracklist title, used as a background source in the [poster pipeline](library-layout.md#poster-layouts).

## How venue and location data affects routing

When 1001Tracklists has a linked festival for a set, CrateDigger uses that as the primary routing target. When no festival is present, it works down a chain:

1. **Festival** (linked on the tracklist page)
2. **Venue** (a linked venue page, if present)
3. **Location** (plain-text location from the page heading, if present)
4. **Artist** (last resort when none of the above is available)

A plain-text location can start with the stage, as in "Mainstage, TRNSMT Festival". CrateDigger then uses "Mainstage" as the stage and "TRNSMT Festival" as the place, so the set is grouped with the festival. This only happens when the part before the first comma is "Mainstage" or ends in the word "Stage"; a venue such as "Backstage, Munich" stays whole. If the complete text is a name or alias in your `places.json`, that entry is used instead.

The venue and location data that 1001Tracklists provides feeds directly into your `places.json` registry. If the venue name matches a canonical name or alias in `places.json`, CrateDigger uses the canonical name for folder and file naming. If it does not match, it uses the raw text from the tracklist page.

Adding a `places.json` entry for a venue is all it takes to bring it into the same alias-resolution pipeline as festivals. A set recorded at a club with no `places.json` entry uses the raw venue name or falls through to the artist folder. A set with no linked venue and no plain-text location always routes by artist. This is the intended behavior when 1001Tracklists has no location data to provide.

See [Places](places.md) for the full registry format and matching rules.

## Layered ("w/") tracks and mashups

### Overlay chapters

Some 1001Tracklists pages include "w/" rows: tracks that a DJ layers on top of the currently-playing track rather than replacing it. CrateDigger processes these when `overlay_chapters` is `true` (the default).

The key question for each overlay is whether it enters early enough after the host main track to feel like part of the same moment, or late enough that it deserves its own chapter for navigation. The `overlay_fold_seconds` setting (default: 20 seconds) controls this threshold.

**Folded overlays** are ones that enter less than `overlay_fold_seconds` after the host main track's start, share the exact same timestamp, or have no timestamp at all. They are merged into the host track's chapter title:

```
Artist A vs. Artist B - Title A vs. Title B
```

Multiple consecutive overlays that all fold into the same host are combined in order, so a three-way mashup reads `Artist A vs. B vs. C - Title A vs. B vs. C`.

An overlay with no timestamp whose host track is not cued either is left out. A host track without a cue gets no chapter (except the first track of a set, which starts at 0:00), so there is nothing to fold the overlay into.

**Standalone overlay chapters** are ones that enter at least `overlay_fold_seconds` after the host main track starts. They become their own chapters titled by their own track (`Artist - Title`), so media player chapter lists show them as distinct navigation points.

You can tune the threshold for your own taste:

- `overlay_fold_seconds = 0`: every timecoded overlay becomes its own chapter, except any that share the host's exact second (maximum granularity).
- `overlay_fold_seconds = 999` (or any very large value): everything folds into the host (fewest chapters, cleanest list).
- `overlay_chapters = false`: no overlay chapters are created; only main-track chapters are written.

**Worked example: tuning `overlay_fold_seconds`**

A tracklist with one main track and one "w/" overlay that enters 12 seconds later:

```
[00:00] Main Artist - Track One
w/ Other Artist - Track Two   (enters at 00:12)
```

With `overlay_fold_seconds = 20` (the default): the overlay enters 12 seconds after the host, which is inside the 20-second window, so it folds in. One chapter is produced:

```
Main Artist vs. Other Artist - Track One vs. Track Two
```

With `overlay_fold_seconds = 10`: 12 seconds is past the 10-second window, so the overlay breaks out into its own chapter, titled by its own track. Two chapters are produced:

```
Main Artist - Track One
Other Artist - Track Two
```

### Labels in chapter titles

By default (`chapter_title_labels = false`) the record label is written only to `CRATEDIGGER_TRACK_LABEL` and is not part of the visible chapter title. A chapter reads `These Are The Times` in your media player's chapter list. Set `chapter_title_labels = true` to include the label in the title: `These Are The Times [STMPD]`. The `CRATEDIGGER_TRACK_LABEL` tag is always written regardless of this setting.

### Effect on existing libraries

Re-running `identify` on a previously identified file rewrites its chapters with the current logic. The chapter count and titles may change. Subsequent runs are stable until the tracklist itself changes on 1001Tracklists.

## Multi-source tracklists

Some 1001Tracklists pages are cued against more than one source video. When a DJ performed two separate sets at the same event, or when a stream was split across multiple uploads, the tracklist page lists each source separately as "Player 1", "Player 2", and so on. Each player has its own timeline, so the chapter timestamps for Player 1 do not apply to Player 2.

When CrateDigger encounters a tracklist with two or more sources, it selects the one that matches your file before embedding chapters. The selection works in this priority order:

1. **YouTube ID in the filename.** Files downloaded with yt-dlp carry an embedded YouTube ID in a `[youtubeid]` bracket suffix (for example, `Tiesto - Live @ Festival 2026 [dQw4w9WgXcQ].mkv`). CrateDigger checks this ID against the source IDs listed on the tracklist page and picks the matching player.
2. **Stored YouTube ID tag.** If you renamed the file and stripped the `[youtubeid]` suffix, CrateDigger reads the `CRATEDIGGER_1001TL_YOUTUBE_ID` tag that was written during a previous `identify` run and uses that to find the right player.
3. **Duration match.** If no ID is available, CrateDigger matches your file's duration against the duration listed for each source. It uses a source only when exactly one is close enough; if two sources are too similar in length to tell apart, CrateDigger treats that as no match rather than guessing.

If none of these methods produces a match, CrateDigger still writes the album-level metadata tags but does not embed any chapters, and logs a WARNING. Any chapters already in the file are left intact.

This source selection is automatic. You do not pick Player 1 versus Player 2 yourself: if the interactive picker appears during `identify`, it is for choosing the tracklist, not the source video within it. The matching source is then resolved by the priority above.

Single-source tracklists are unaffected. The player selection logic only activates when the tracklist lists two or more sources.

## What identification looks like

Interactive selection is the default mode. `identify` prints a ranked list of results and prompts you to pick the correct match or skip. See [identify: step-by-step](commands/identify.md#step-by-step-what-happens-when-you-run-identify) for a sample transcript and auto-mode behavior.

## Rate limiting and caching

CrateDigger paces its 1001Tracklists traffic in two ways:

- **Between files:** after one file finishes, CrateDigger waits so that at least `tracklists.delay_seconds` (default 10s) has passed since that file's processing began. Time already spent on the previous file counts, so if interactive selection or fetching took longer than `delay_seconds` the next file starts immediately. There is no wait after a file that needed nothing from the site. You can override the value per run with `--delay`.
- **Between requests inside one file:** a fixed 2-second pause between consecutive 1001Tracklists requests (the tracklist page fetch, per-source lookups, and per-DJ profile fetches triggered by one selection) so the cascade that follows an interactive pick does not hit the site as a single burst.

If 1001Tracklists refuses a request, CrateDigger waits 30 seconds and retries, for about two minutes. If the site still refuses, CrateDigger asks it for nothing more in that run. Files that need a page from the site are left unchanged and listed as `Not checked` in the summary. To continue, open [1001tracklists.com](https://www.1001tracklists.com) in your browser, solve the captcha, and run `identify` again later. A script that runs `identify` first can go on with its next step.

The page of a tracklist is kept for 6 hours. If you have the same set twice, such as a full and a smaller version in two folders, the second copy uses that page and the site is asked only once. When `identify` looks up the same file again, it always fetches the current page, and so does `--regenerate` for any file.

### Which sets are checked

1001Tracklists blocks a visitor that asks for too many pages, and older tracklists rarely change. So `identify --auto` on a folder does not look at every set in every run:

| Set was held | Checked |
|---|---|
| less than 60 days ago | every week |
| less than a year ago, or the date is unknown | every 4 weeks |
| longer ago | every 12 weeks |

Each tracklist has its own fixed week, so every weekly run asks for a similar number of pages. Two copies of the same set are due in the same week and share one page. Sets that are not due stay as they are, and the summary counts them as `not_due`. A set that could not be checked, for example because the site refused, stays due until a check succeeds.

These are always looked up:

- a file that has no tracklist yet; these go first
- a single file you name, instead of a folder
- everything, when you use `--check-all` or `--regenerate`, or when `identify` asks you to choose

A correction on 1001Tracklists to an older set reaches your file up to 4 or 12 weeks later. So does an improvement to the tags in a new CrateDigger version. `--check-all` brings them in at once, but in a large library it can lead to a block.

If you run `identify` less often than once a week, a set is checked in the first run after its fixed week. To change the pace, set [`recheck_weeks`](configuration.md#tracklists).

### Caches

Two local caches make subsequent runs faster:

- **DJ cache:** canonical DJ names and aliases learned from tracklist pages. Used to standardize name casing in tags and file names.
- **Source cache:** festival, venue, radio, and conference names. Used to classify tracklists by source type.

Each cache entry's actual lifetime jitters by ±20% around the configured base (see [Configuration: cache TTL](configuration.md#cache-ttl)), so a bulk first-run fill does not cause all entries to expire at the same time.

## Troubleshooting

### A "Scraping canary" WARNING appears in the output

You may see a line like this:

```
WARNING  Scraping canary: tracklist page missing selectors ['cue_seconds input', 'cue display div'] at https://www.1001tracklists.com/tracklist/abc123/some-set/
```

This means 1001tracklists.com has changed its page structure in a way that the parser no longer finds the expected data. Enrichment for that page type is likely to be incomplete until CrateDigger is updated to match the new layout. Affected fields may include genres, event date, stage name, or DJ artwork, depending on which selectors are missing.

**What to do:**

1. Report the issue at [github.com/Rouzax/CrateDigger/issues](https://github.com/Rouzax/CrateDigger/issues). Paste the full WARNING line so the selector names and URL are visible.
2. Expect that files processed after this point may be missing some enrichment fields until a patched version is released.

**What you do not need to worry about:** the scraper still tries to extract whatever it can, so chapter markers and core tracklist data may still be present even when the canary fires. One WARNING is emitted per unique breakage per run, regardless of how many files are processed, so a single warning does not mean every file in the batch is broken.

### Chapters are out of sync with the video

Every chapter starts a little early (or late) by the same amount, so a track's name appears minutes before you hear it. `identify` may also have warned:

```
WARNING  identify.chapters.tail_overrun: file=2026-10-24 - David Guetta - AMF.mkv last_chapter_s=959 track_s=308 excess_s=651
```

The warning means the last chapter runs far longer than its track's release length (here 16 minutes for a 5-minute track). There are two possible causes:

- **The video has an intro the tracklist leaves out.** Tracklist cue times start when the music starts. If your video opens with a stage show, countdown or crowd footage, every chapter lands that much too early. Many 1001Tracklists pages are cued against an audio recording rather than a video, so nothing ties their timeline to your file.
- **The tracklist stops before the set does.** The last tracks have not been added to 1001Tracklists yet, so the final chapter stretches over all of them.

To tell them apart, play the file at the first chapter. If the first track starts later than its chapter, it is an intro.

**To remove an intro**, cut it off with `mkvmerge` (part of MKVToolNix, which CrateDigger already needs), then let `identify` write the chapters again. The cue times on 1001Tracklists already start at 0:00, so they fit the trimmed file:

```
mkvmerge -o "Set (trimmed).mkv" --no-chapters --split parts:00:11:56- "Set.mkv"
cratedigger identify "Set (trimmed).mkv"
```

Replace `00:11:56` with the length of the intro. `mkvmerge` copies the streams without re-encoding, cuts at the nearest keyframe, and keeps the cover art, the stored tracklist URL and the other tags. `--no-chapters` drops the old chapters, which would otherwise be shifted along with the video and be wrong again. Check the trimmed file plays correctly, then replace the original with it under the original name so the NFO and artwork still match. Any audio album TrackSplit made from the old chapters needs rebuilding with `tracksplit --force`.

Avoid `ffmpeg -map 0 -c copy` for this: it turns the embedded cover images into extra video tracks.

**If the tracklist is incomplete**, there is nothing to fix in the file. Re-run `identify` once the missing tracks are on 1001Tracklists.

## See also

- [identify command](commands/identify.md): command reference, flags, interactive and auto selection, examples
- [Tag reference](tag-reference.md): every tag written into the MKV
- [Library layout](library-layout.md): sidecar files, NFO contents, poster layouts, artwork sources
- [Configuration](configuration.md): config keys for tracklists, caching, and credentials
