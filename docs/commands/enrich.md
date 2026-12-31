# enrich

Add artwork, posters, metadata files, and tags to your CrateDigger library.

## What this is for

After your files are organized into a library, `enrich` fills in everything that makes
the library usable in a media player. It generates the cover art thumbnails, poster
images, and NFO files that Kodi, Plex, and Jellyfin read to display your recordings
correctly. It also embeds structured metadata tags into the MKV files themselves.

You can run `enrich` as many times as you like. It skips files that already have
up-to-date artifacts, so re-running it is fast and safe.

## Before you start

`enrich` requires a CrateDigger library. Run [`organize`](organize.md) first. The
`.cratedigger/` folder that `organize` creates is what `enrich` uses to confirm it is
working on the right folder. Without it, `enrich` exits with an error.

## Usage

```bash
cratedigger enrich <library> [options]
```

## Options

| Option | Short | Default | Description |
|--------|-------|---------|-------------|
| `--only <ops>` | | (all) | Run only specific operations. Comma-separated. See below. |
| `--regenerate` | | off | Re-create artifacts even if they already exist |
| `--kodi-sync` | | off | Notify Kodi to refresh updated items after enriching |
| `--config <path>` | | (none) | Path to a config.toml file |
| `--quiet` | `-q` | off | Suppress per-file progress output |
| `--verbose` | `-v` | off | Show detailed progress and decisions |
| `--debug` | | off | Show cache hits, retries, and internal mechanics |

## What enrich does

By default, `enrich` runs all operations in sequence. Use `--only` to run a subset:

```bash
cratedigger enrich ~/Music/Library/ --only nfo,posters
```

### art: cover art

Extracts the thumbnail image used by everything else.

CrateDigger looks for artwork embedded inside the MKV file. If found, it saves it as
`{name}-thumb.jpg` alongside the video. It also copies the same image as `{name}-fanart.jpg`,
which is the filename Kodi expects for its fanart slot.

If no embedded artwork exists and the `vision` extra is installed, CrateDigger samples a
frame from the video instead. Without embedded art and without the `vision` extra, a color
gradient image is generated as a fallback so the rest of the pipeline always has a thumbnail
to work with. See [getting started](../getting-started.md#optional-video-frame-sampling) for
how to install the `vision` extra.

**Skipped if:** `{name}-thumb.jpg` already exists (unless `--regenerate`).

### fanart: artist artwork

Downloads high-quality artist images from [fanart.tv](https://fanart.tv) (a community
site with artist logos, backgrounds, and thumbnails). These are saved to a shared cache
folder (`~/.cache/CrateDigger/artists/{artist}/` on Linux, `~/Library/Caches/CrateDigger/artists/{artist}/` on macOS, `$env:LOCALAPPDATA\CrateDigger\Cache\artists\{artist}\` on Windows) and used as backgrounds in poster generation.

To find an artist's images on fanart.tv, CrateDigger first resolves their MusicBrainz ID.
It uses the same lookup chain as the MBID operations (see the lookup order under
`chapter_artist_mbids` below): your override file first, then the artist's Spotify page,
then the auto-cache, then a live MusicBrainz search. This lookup is used only for image retrieval
and is not written to your MKV files. For that, see `chapter_artist_mbids` and
`album_artist_mbids` below. Artists whose name cannot be resolved to a MusicBrainz ID
are skipped.

Requires `fanart.enabled: true` in your config (the default). A built-in API key is
included; you can optionally add your own personal key for faster lookups.

The fanart.tv addresses of the chosen background and logo are kept with the cached images,
in `artwork_urls.json`, and the `tags` operation writes them to every file by that artist.

**Skipped if:** artwork is already cached and not expired. Cache lifetimes use the TTL
you configure (default 90 days) with a ±20% random spread per entry, so individual
artists may refresh slightly earlier or later than the exact configured value. This
prevents all cached items from expiring at the same time on large libraries.

### posters: poster images

Generates two types of poster image for each recording:

- **`{name}-poster.jpg`**: a per-video poster showing artist name, festival, date, and
  stage, overlaid on a background image
- **`folder.jpg`**: a per-folder poster, generated at **every level** of a nested layout
  (place, artist, and year folders), used by media players to represent each folder. Year
  folders show the year in a colorful rounded-square badge (the parent place's brand color,
  or a color derived for an artist) with the parent name as the title.

Folder posters carry an embedded stamp and regenerate when their content changes, including
after a layout change (for example switching `place_nested` to `artist_nested`), not only
when the file is missing. A festival folder without a logo keeps the photo it has when you
add more sets; `--regenerate` picks one again, main stage sets first, then the first by file name.

The background image used for each poster depends on the folder type:

| Folder type | Background sources tried in order |
|-------------|----------------------------------|
| Artist folder | The artist's Deezer photo, then their Spotify photo if you [turned that on](../configuration.md#spotify), then DJ artwork from 1001Tracklists, then fanart.tv, then gradient (order set by [`artist_background_priority`](../configuration.md#poster-settings)) |
| Festival folder | Your own festival logo, then the one from the [logo collection](../configuration.md#logo-collection), then a blurred photo from one of the sets in the folder, then gradient |
| Year folder | Gradient + colorful year badge |

If no background image is available, a color gradient is generated from the available
metadata. Curated festival logos can be added to improve festival folder posters. See
[audit-logos](audit-logos.md) to check which festivals have logos.

Both the per-video poster and the folder poster fall back to a color gradient if no
background image is available, so every recording and every folder gets a poster regardless
of whether a thumbnail exists. Use `--regenerate` to rebuild existing posters.

When `addon_files` is on in the `[kodi]` settings, every `enrich` run ends by making one
poster per festival, one per edition, and an index of the library for the Kodi add-on, also with
`--only`. It reports them on lines such as `Festival posters: 2 drawn, 85 up to date` and
`Kodi add-on index: 202 sets`. See
[festival edition posters](../kodi-integration.md#festival-edition-posters) and
[index for the Kodi add-on](../kodi-integration.md#index-for-the-kodi-add-on).

### cover: embedded MKV cover attachment

Embeds the set poster into each MKV file as the primary `cover.jpg` attachment
(portrait, 1000x1500), so video players that read embedded cover art show a portrait poster
instead of a landscape video frame.

WebM files cannot carry attachments (the WebM specification has no Attachments element), so
`cover` does not embed cover art into `.webm` files. Instead it strips any image attachments a
previous version or the source left behind, keeping the file spec-compliant. WebM cover art is
served from the `{name}-poster.jpg` and `{name}-thumb.jpg` sidecar files instead. Tag and
chapter embedding are unaffected: both are part of the WebM specification and continue to work
exactly as they do for MKV.

Before embedding, `cover` preserves the original landscape thumbnail (the YouTube thumbnail
embedded by yt-dlp) as a second attachment named `cover_land.<ext>`, keeping the original
bytes intact (for example `cover_land.png`). This follows the Matroska cover-art convention:
primary `cover` is portrait, `cover_land` is landscape.

The landscape thumbnail is never lost: it is already saved as `{name}-thumb.jpg` and
`{name}-fanart.jpg` by the `art` operation, and it also lives in the `cover_land` attachment.

The `{name}-poster.jpg` sidecar and its `<thumb aspect="poster">` reference in the NFO are
unchanged. Kodi reads the sidecar poster via the NFO and is not affected.

**Refresh behavior:** the embedded cover refreshes automatically when the poster's inputs
change (for example, a re-`identify` that changes the artist, festival, date, stage, or
venue, or an internal change to the poster layout). Use `--regenerate` to re-embed
unconditionally:

```bash
cratedigger enrich ~/Music/Library/ --only cover --regenerate
```

**Only applies to Matroska files** (`.mkv` and `.webm`) that have a generated poster. Files
without a poster are skipped.

No new MKV tags are introduced by this operation.

### nfo: metadata files

Writes an NFO file alongside each video. An NFO file is a small XML file that media
players like Kodi, Plex, and Jellyfin read to display the recording's title, artist,
genre, year, and artwork references. CrateDigger follows the Kodi musicvideo NFO format.

The NFO includes:

- Title, artist(s), album, year, runtime
- Genre (from 1001Tracklists if identified; otherwise from `nfo_settings` in your config)
- Stage or venue
- Tags for the content type, the place (festival, venue, or location), the edition, and each artist
- References to the thumbnail, poster, and fanart images

The album is the place name plus the year ("Tomorrowland 2026", "Red Rocks 2026"), which is what Kodi and Jellyfin group sets by. Festival sets use the festival name with its edition folded in; sets at a standalone venue or location use that place name instead. When no place is known at all, the album falls back to the stage name plus year, or the bare year as a last resort.

**Skipped if:** an existing NFO already reflects the current metadata. If any of the following have changed since the NFO was last written, it is regenerated automatically: artist, genre, stage, edition, title, or DJ group members. The original `dateadded` timestamp is preserved when regenerating. Use `--regenerate` to force regeneration regardless of whether the metadata has changed.

### tags: MKV metadata tags

Writes structured metadata tags into each MKV file at the file level. These are the
tags that general media players and tag editors read, covering artist, title, date, and
description. CrateDigger sets `SYNOPSIS` to a generated description and explicitly
clears the `DESCRIPTION` tag, which yt-dlp often fills with the full video description
from YouTube.

It also writes the artist's fanart.tv background and logo addresses
(`CRATEDIGGER_FANART_URL`, `CRATEDIGGER_CLEARLOGO_URL`) from the artist's artwork cache,
with `CRATEDIGGER_ENRICHED_AT`. For a set with several artists, each address comes from
the first artist who has one. A file that already carries an address keeps it.

**Only applies to MKV and WEBM files.** Other formats are skipped.

### chapter_artist_mbids: per-track artist IDs

Resolves each performer named in the chapter tags to a MusicBrainz ID (a permanent
unique identifier from [musicbrainz.org](https://musicbrainz.org)), then writes those
IDs back into the chapter tags.

This only runs on files that were processed by [`identify`](identify.md), since that
is what embeds the per-chapter performer names.

**Lookup order for each artist name:**

1. Your override file (`~/CrateDigger/artist_mbids.json` on Linux and macOS, `Documents\CrateDigger\artist_mbids.json` on Windows): manually curated, never
   expires, never auto-written by CrateDigger
2. The artist's Spotify page, for artists whose 1001Tracklists profile `identify` has
   fetched (the set's own DJs). MusicBrainz is asked which artist that page belongs to,
   which tells apart two artists of exactly the same name (the Greek and the Welsh
   `Argy`). Artists that only appear inside a set, and pages MusicBrainz does not know,
   go on to the next steps.
3. Auto cache (in `~/.cache/CrateDigger/` on Linux, `~/Library/Caches/CrateDigger/` on macOS, `$env:LOCALAPPDATA\CrateDigger\Cache\` on Windows): populated automatically by MusicBrainz
   searches, expires after 90 days by default
4. Live MusicBrainz search: result is saved to the auto cache

If an artist cannot be resolved, a WARNING is logged and an empty slot is left in the
tag so the alignment with performer names is preserved.

**If artists are not resolving correctly**, add them to the override file manually:

```json
{
    "Afrojack": "3abb6f9f-5b6a-4f1f-8a2d-1111111111aa",
    "Oliver Heldens": "6e7dde91-4c02-47ea-a2b4-2222222222bb"
}
```

Then rerun to apply:

```bash
cratedigger enrich ~/Music/Library/ --only chapter_artist_mbids
```

No `--regenerate` needed. CrateDigger compares the newly resolved IDs against what is
already stored and writes the update automatically when they differ.

### album_artist_mbids: set-level artist IDs

The same lookup process as `chapter_artist_mbids`, but applied at the file level rather
than per chapter. Resolves the full list of artists for the set and writes their
MusicBrainz IDs as a set-level tag.

The same override file is used for both operations (`~/CrateDigger/artist_mbids.json` on Linux and macOS, `Documents\CrateDigger\artist_mbids.json` on Windows).
An entry in that file fixes the ID everywhere, per-chapter and album-level alike.

## What files change

For each video, `enrich` may create or update:

| File or location | Created by |
|-----------------|-----------|
| `{name}-thumb.jpg` | `art` |
| `{name}-fanart.jpg` | `art` (copy of thumb) |
| `{name}-poster.jpg` | `posters` |
| `{name}.nfo` | `nfo` |
| `folder.jpg` | `posters` (one per folder; generated even without a thumbnail, using gradient fallback) |
| `.cratedigger/kodi/festivals/*.jpg` in the library | every run, only with `[kodi] addon_files` on (one per festival and one per edition) |
| `.cratedigger/kodi/index.json`, `image-hashes.json`, `backgrounds/*.jpg` and `artists/*.jpg` in the library | every run, only with `[kodi] addon_files` on |
| `cover.jpg` attachment inside the MKV | `cover` (portrait set poster) |
| `cover_land.<ext>` attachment inside the MKV | `cover` (original landscape thumbnail, preserved) |

Artist artwork is cached to `~/.cache/CrateDigger/artists/{artist}/` (Linux), `~/Library/Caches/CrateDigger/artists/{artist}/` (macOS), or `$env:LOCALAPPDATA\CrateDigger\Cache\artists\{artist}\` (Windows) and reused across runs. At the end of every `enrich` run, each artist folder there gets a `portrait.jpg`: a copy of the first image found in `artist_background_priority` order (`deezer-artist.jpg`, `dj-artwork.jpg`, `fanart.jpg`). [TrackSplit](https://github.com/Rouzax/TrackSplit) uses it for its artist covers, so they show the same photo as your posters. If `artist_background_priority` lists no image source at all (for example only `"gradient"`), no `portrait.jpg` is written and TrackSplit falls back to its own order, `dj-artwork.jpg` then `fanart.jpg`. The same step fetches the Deezer photo of every DJ `identify` has seen, unless Deezer is disabled or left out of the chain.
MKV tag changes (`tags`, `chapter_artist_mbids`, `album_artist_mbids`) are written
directly into the MKV file's metadata section. The video and audio streams are not touched.

## Common examples

**Enrich an entire library:**

```bash
cratedigger enrich ~/Music/Library/
```

**Regenerate all posters (for example, after adding a festival logo):**

```bash
cratedigger enrich ~/Music/Library/ --only posters --regenerate
```

**Update only NFO files:**

```bash
cratedigger enrich ~/Music/Library/ --only nfo --regenerate
```

**Fix unresolved MusicBrainz IDs after updating the override file:**

```bash
cratedigger enrich ~/Music/Library/ --only chapter_artist_mbids,album_artist_mbids
```

**Re-embed cover attachments only (for example, after changing the poster layout):**

```bash
cratedigger enrich ~/Music/Library/ --only cover --regenerate
```

**Enrich and notify Kodi when done:**

```bash
cratedigger enrich ~/Music/Library/ --kodi-sync
```

## Console output

Each file gets a two-line verdict block showing what happened:

```
  done   [ 3/12] Afrojack - Ultra Miami 2024.mkv  .  4.2s
                 nfo, art, posters
```

The second line lists the operations that ran. Up-to-date files are shown
as a single compact line with no detail line:

```
  up-to-date  [ 7/12] Charlotte de Witte @ Awakenings 2024.mkv
```

Errors are called out on the second line:

```
  error  [ 5/12] Eric Prydz - Creamfields 2023.mkv  .  1.1s
                 nfo; posters error: no thumbnail found
```

Use `--verbose` to see a per-operation breakdown under each verdict,
showing which operations ran, were skipped, or failed and why.

After all files are processed, a summary panel shows total file counts
(done, up to date, errors), a per-operation breakdown, any errors
encountered, and total elapsed time.

## Common problems

**"not a CrateDigger library"**

The folder you pointed `enrich` at has no `.cratedigger/` marker. Run
[`organize`](organize.md) on your library first to create it.

**Posters are not generated for some files**

The poster operation requires `{name}-thumb.jpg` to exist first. Run `enrich` without
`--only` (so `art` runs before `posters`), or run `--only art` first, then `--only posters`.

**Artist artwork from fanart.tv is missing**

The artist may not have a MusicBrainz ID resolved yet. Run `--only chapter_artist_mbids`
first, then rerun the full enrich. See the [FAQ](../faq.md) for more fanart troubleshooting.

## Re-running enrich after identify

If you re-run [`identify`](identify.md) on your library to pick up updated tracklist data
from the 1001Tracklists community, run `enrich` again afterward to apply the new metadata
to your MKV tags and posters:

```bash
cratedigger enrich ~/Music/Library/
```

NFO files are updated automatically whenever the underlying metadata has changed, so you
do not need `--regenerate` for that. Updated artist names, genres, stage information, and
other tracklist fields are picked up from the newly embedded tags.

## Optional: curated festival logos

Festival folder posters use your own logo if there is one, then the logo from CrateDigger's
[public collection](../configuration.md#logo-collection), and otherwise a blurred
photo from one of the sets. Adding a logo for a festival replaces that photo. You can add logos at any time and then re-run to rebuild:

```bash
cratedigger enrich ~/Music/Library/ --only posters --regenerate
```

Use [`audit-logos`](audit-logos.md) to see which festivals in your library have logos
and which are missing them.

## Related

- [Kodi integration](../kodi-integration.md): automatic Kodi refresh after enrich
- [Tag reference](../tag-reference.md): full list of tags written by enrich and identify
