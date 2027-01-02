# Kodi Integration

CrateDigger writes Kodi-compatible NFO files and sidecar artwork alongside each MKV. Kodi and Jellyfin both read the same musicvideo NFO format and the same artwork sidecar conventions, so most of this page applies to both. Plex can read these files via agents that support musicvideo NFOs.

This page covers the Kodi-specific parts: enabling the JSON-RPC sync that refreshes your Kodi library after a CrateDigger run, path mapping when CrateDigger and Kodi access the library through different paths, and troubleshooting. For the NFO contents, artwork files, and poster layouts, see [library layout](library-layout.md).

## Enabling Kodi sync

### Always on (config)

Set `enabled` to `true` in the `[kodi]` section of your `config.toml` (`~/CrateDigger/config.toml` on Linux and macOS, `Documents\CrateDigger\config.toml` on Windows):

```toml
[kodi]
enabled = true
host = "192.168.1.100"
port = 8080
username = "kodi"
password = "your-password"
```

When enabled, CrateDigger syncs with Kodi at the end of every `organize` or `enrich` run.

### Per run (flag)

Use `--kodi-sync` to sync for a single run without enabling it globally:

```bash
cratedigger enrich ~/Music/Library/ --kodi-sync
cratedigger organize ~/Downloads/sets/ --output ~/Music/Library/ --kodi-sync
```

## Setting up Kodi JSON-RPC

CrateDigger communicates with Kodi via its JSON-RPC HTTP interface. Enable it in Kodi:

1. Open Kodi and go to **Settings** > **Services** > **Control**.
2. Enable **Allow remote control via HTTP**.
3. Set the **Port** (default: 8080).
4. Set a **Username** and **Password**.
5. If CrateDigger runs on a different machine, also enable **Allow remote control from applications on other systems**.

## How the sync works

After the `organize` or `enrich` pipeline completes, CrateDigger checks which files had relevant changes and tells Kodi to refresh only those specific items. Changes that trigger a refresh:

- NFO file created or updated
- Cover art (`{stem}-thumb.jpg`, `{stem}-fanart.jpg`) changed
- Per-video poster (`{stem}-poster.jpg`) generated
- Album poster (`folder.jpg`) changed; when this happens, every video in that folder is refreshed so Kodi picks up the new folder artwork

If nothing changed (for example, a re-enrich run where all artifacts were already up to date), no sync request is sent. To confirm whether the sync pathway fired, check the log file written every run at DEBUG level; its path is shown in the summary panel at the end of the run.

## Path mapping

If CrateDigger and Kodi access the same library through different paths (for example, CrateDigger uses a local path while Kodi uses a network share), CrateDigger needs to translate between them.

**Auto-detection (default):** CrateDigger compares the filenames it just changed against Kodi's video index and infers the path prefix pair automatically. This works for most setups without any configuration.

**Manual mapping:** If auto-detection does not work for your setup, configure explicit path prefixes:

```toml
[kodi]
enabled = true
host = "192.168.1.100"
port = 8080
username = "kodi"
password = "your-password"

[kodi.path_mapping]
local = "/home/user/Music/Library/"
kodi = "smb://server/music/Library/"
```

`local` is the path CrateDigger uses on this machine. `kodi` is the path Kodi uses to reach the same location.

## Environment variables

| Variable | Overrides |
|----------|----------|
| `KODI_HOST` | `kodi.host` |
| `KODI_PORT` | `kodi.port` |
| `KODI_USERNAME` | `kodi.username` |
| `KODI_PASSWORD` | `kodi.password` |

## Embedded MKV cover attachments

CrateDigger embeds the set poster directly into each MKV file as a named cover attachment. This lets video players that read embedded cover art show a proper portrait poster instead of a landscape video frame.

WebM files cannot carry attachments (the WebM specification has no Attachments element), so CrateDigger does not embed cover art into `.webm` files and strips any image attachments a previous version or the source left behind. WebM cover art is served from the `{stem}-poster.jpg` and `{stem}-thumb.jpg` sidecar files instead. Tag writes and chapter markers are unaffected: both are part of the WebM specification and continue to work exactly as they do for MKV.

### What is embedded and where it comes from

After the `posters` operation generates `{stem}-poster.jpg`, the `cover` operation embeds it into the MKV as the primary `cover.jpg` attachment (portrait, 1000x1500 pixels). This is the same image as the `{stem}-poster.jpg` sidecar on disk.

The original landscape thumbnail that yt-dlp embeds (a YouTube video thumbnail) is moved to a second attachment named `cover_land.<ext>`, preserving the original bytes. The extension matches what yt-dlp wrote (for example `cover_land.png`). This follows the Matroska cover-art convention: primary `cover` is portrait, `cover_land` is landscape.

### What is not changed

- The `{stem}-poster.jpg` sidecar on disk is unchanged. Kodi reads the poster via the `<thumb aspect="poster">` reference in the NFO and is not affected by the embedded attachment at all.
- The `{stem}-thumb.jpg` and `{stem}-fanart.jpg` sidecars are unchanged. These are extracted from the landscape thumbnail before the cover operation runs.
- No new MKV tags are introduced. Staleness is tracked by a small marker inside the poster sidecar JPEG itself, not by a new tag.

### The landscape thumbnail is never lost

CrateDigger preserves the original landscape thumbnail in two places before touching the cover attachment:

1. As `{stem}-thumb.jpg` and `{stem}-fanart.jpg` on disk (written by the `art` operation before `cover` runs).
2. As the `cover_land.<ext>` attachment inside the MKV (its original bytes are kept intact).

The cover slot is not overwritten until the landscape has been saved to both locations.

### Refresh behavior

The embedded cover and the `{stem}-poster.jpg` sidecar refresh automatically when any of the poster's inputs change (for example, a re-`identify` run that changes the artist, festival, date, stage, or venue, or an internal change to the poster layout). To re-embed unconditionally, run:

```bash
cratedigger enrich ~/Music/Library/ --only cover --regenerate
```

### What each player reads

| Player or tool | What it uses |
|----------------|-------------|
| **Kodi** | `{stem}-poster.jpg` sidecar via the `<thumb aspect="poster">` reference in the NFO. Unaffected by the embedded attachment. |
| **Jellyfin** | NFO sidecar references, same as Kodi. |
| **Plex** and generic players | For MKV files, the embedded `cover.jpg` attachment, so these players get a portrait poster instead of a landscape video frame. WebM files carry no such attachment; a player showing cover art for WebM must be reading the `{stem}-poster.jpg` sidecar instead. |
| **TrackSplit** | For MKV files, the embedded `cover_land.<ext>` attachment, which it reads as the background for the square music covers it builds. WebM files carry no such attachment. |

## Festival edition posters

CrateDigger can make a portrait poster for each festival edition in your library, such as "EDC Las Vegas 2026", and one for the festival itself, without a year. They are meant for the CrateDigger add-on for Kodi, which is still in development. Kodi itself and other players do not use them, so leave this off if you do not plan to use the add-on.

To turn it on, add this to your `config.toml`:

```toml
[kodi]
addon_files = true
```

The next `enrich`, or `organize --enrich`, then writes one 1000x1500 poster per edition and one per festival to `.cratedigger/kodi/festivals/` inside your library. Your videos and existing posters are not changed.

- **With a curated logo:** the poster shows the festival's logo and name, and the year of the edition. See [places: curated assets](places.md#curated-assets-logos-and-artwork) for adding one.
- **Without a logo:** a blurred photo from one of the edition's sets fills the top, so the poster has the colors of the event but does not look like the poster of a single set. A main stage set is preferred, then the earliest one.
- **The poster without a year** uses the logo or photo of the newest edition. It has the same design as the `folder.jpg` of a [festival folder](library-layout.md#album-poster-folderjpg).

The posters always cover the whole library, also when you run `enrich` on one folder. A poster is drawn again only when its name, logo, photo or color changed, or when you use `--regenerate`. A changed poster gets a new file name, and the old file is deleted on the next run. Nothing is deleted when CrateDigger could not read the whole library or could not make every poster. Concerts, and sets where neither a place nor a stage is known, get none of these posters.

With `--only`, the posters are still checked at the end of the run, so that they match the [add-on index](#index-for-the-kodi-add-on). `--regenerate` redraws them only when `posters` is in the list, or when you leave out `--only`.

## Index for the Kodi add-on

With `addon_files` on, every `enrich` and `organize --enrich` ends by writing `.cratedigger/kodi/index.json` inside your library. The CrateDigger add-on for Kodi reads this file instead of searching through your videos. It lists every festival with its poster, and every set with its artists, edition, stage, date, artwork and tracks, and with its picture size, video and audio format, number of audio channels and whether the video is HDR. A dry run writes nothing.

The index always describes the whole library, also when you run `enrich` on one folder. The run ends with a line such as `Kodi add-on index: 202 sets`.

- **`identify` does not write the index.** New tags, and videos you moved or deleted by hand, show up after the next `enrich`.
- **A video that cannot be read** keeps the entry it had. A new video that cannot be read is left out until a later run. The line at the end tells you how many there were, and the log names them.
- **When the library cannot be read completely,** for example because a network share dropped out, the old index stays and the run says `not written`.
- **`mkvextract` is needed** for the tracks. Without it no index is written.

The index also says which tracks are the same song, and lists the separate songs of a mashup, so the add-on can show in which other sets a song is played. A remix or acappella counts as the same song as the original. This uses the number 1001Tracklists gives each track:

- **`identify` collects the numbers** from the tracklist pages it reads anyway. It makes no extra requests and does not change your videos for this.
- **Your existing sets follow gradually,** because [older sets are checked less often](tracklists.md#which-sets-are-checked). With the default settings, weekly runs reach all of them in about 12 weeks. Each `enrich` then uses what is there.
- **The numbers stay on the computer that ran `identify`,** in the folder `song_numbers` inside CrateDigger's state folder (`~/.local/state/CrateDigger/` on Linux, `$env:LOCALAPPDATA\CrateDigger\` on Windows). Run `enrich` on that computer too. If you delete the folder, the numbers come back the next time each set is checked.
- **Some tracks have no number,** such as an unknown track ("ID"). The index then does not say which song it is.

The same run makes the pictures that only the add-on uses:

- **`backgrounds/`** has a blurred version of each set's landscape image, for behind the text.
- **`artists/`** has a poster for each artist who has no folder for all their sets, such as the second name of a back-to-back set or a member of a group. It shows the artist's photo when CrateDigger has one stored, otherwise a blurred picture from one of their sets or a set of their group, and only the name when there is no picture either.

A picture is made again only when the image it comes from changed. The old one is deleted one run later, and only when every video could be read. The first run takes longest, because every picture is new.

Next to the index, `image-hashes.json` remembers which pictures were already checked. You can delete it; the next run then takes a little longer.

## Jellyfin and Plex

**Jellyfin** reads the same musicvideo NFO spec and artwork sidecars CrateDigger writes. No Jellyfin-specific setup is needed. Point Jellyfin at the library folder and it picks up titles, artists, genres, tags, posters, thumbs, and fanart from the sidecar files automatically. Set the library's content type to **Music videos**; it is the only type that indexes artists, which is what makes an artist-based library browsable.

Two Jellyfin limits are worth knowing, because neither applies to Kodi:

- **No album browse for music videos.** Jellyfin stores `<album>` but never surfaces it for this library type, so festival editions do not appear as albums the way they do in Kodi. Use the combined `Place Year` tag instead: **Filter → Tags → `Tomorrowland 2026`**. This needs Jellyfin 12.0 or newer, which is when tag filtering arrived for music-video libraries. See [selecting one festival edition](library-layout.md#selecting-one-festival-edition).
- **`<studio>` is not browsable.** The stage name is stored but Jellyfin offers no studio filter or tab for music videos, so stage data only pays off in Kodi.

On Jellyfin releases older than 12.0, or if you want festival editions pinned as browsable entries with their own artwork, create a **collection** per edition. Collections accept music videos and appear in a separate Collections library. They are static, so new sets need adding as they arrive.

**Plex** can read the same files via musicvideo-compatible agents. Plex does not have an equivalent of the JSON-RPC sync, so run a manual library refresh in Plex after a CrateDigger run. For MKV files, the embedded `cover.jpg` attachment gives Plex the portrait set poster as the thumbnail; WebM files carry no such attachment, so Plex falls back to whatever cover art its agent picks up from the sidecar files.

## Chapter Notify

[Chapter Notify](https://github.com/Rouzax/service.chapternotify) is a Kodi service addon that complements CrateDigger's chapter markers. When you play a CrateDigger video in Kodi, Chapter Notify watches for chapter changes and displays a brief on-screen notification showing the artist name, track title, and label for the set you are watching.

It reads the chapter markers and MKV tags that CrateDigger already writes, so it works without any extra metadata preparation. You can configure it to trigger automatically on chapter changes, on a manual keypress, or both.

Install it as a Kodi addon from the [Chapter Notify GitHub repository](https://github.com/Rouzax/service.chapternotify). The repository README covers installation steps and all available settings.

## Common problems

**"Kodi sync failed: connection refused"**

Kodi is not running, or its web server is not enabled. Verify the JSON-RPC settings in Kodi and check that the host and port in your config match.

**"Kodi sync failed: 401 Unauthorized"**

The username or password is incorrect. Check your Kodi web server credentials against your config.

**Items not updating in Kodi**

The library path in Kodi may not match the path CrateDigger is using. If they differ (for example, one is a network share and one is a local mount), configure `path_mapping` as shown above.

**Sync runs but nothing changes in Kodi**

CrateDigger only refreshes items that had actual changes in that run. If all artifacts were already up to date, no sync request is sent. Use `--regenerate` to force regeneration of artifacts, which will trigger a sync.

## See also

- [Library layout](library-layout.md): NFO contents, sidecar files, poster layouts, and artwork sources
- [Tag reference](tag-reference.md): MKV tags that Kodi and Jellyfin surface alongside NFO data
- [enrich command](commands/enrich.md): the `--kodi-sync` flag and operations that trigger a refresh
- [Configuration](configuration.md): full Kodi config reference
