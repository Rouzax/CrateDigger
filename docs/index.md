# CrateDigger

Festival set and concert library manager. CrateDigger organizes, enriches, and tags your DJ set and concert recordings into a clean, media-player-ready library.

> Want to see it first? The [interactive library browser](https://rouzax.github.io/CrateDigger/#library-browser) lets you switch folder layouts and click through real sets, posters, NFO metadata, and tracklists.

## What you get

After running CrateDigger on a folder of recordings:

- Consistent folder structure and filenames, organized by artist, festival, year, or any combination
- Cover art and generated poster images for every recording and every folder, with the set poster also embedded as the MKV's primary cover attachment so players like Plex display a portrait poster
- NFO files that Kodi, Jellyfin, and Plex read to display title, artist, genre, and artwork
- Structured MKV metadata tags for any tag-aware tool
- Chapter markers (one per track) for navigation inside DJ sets, sourced from [1001Tracklists](https://www.1001tracklists.com/)
- MusicBrainz artist IDs, aligned with track-level performer tags

## Three-command workflow

```bash
# Match recordings against 1001Tracklists, embed chapter markers
cratedigger identify ~/Downloads/sets/

# Organize into a library with consistent folder and file names
cratedigger organize ~/Downloads/sets/ --output ~/Music/Library/

# Add artwork, posters, NFO files, and metadata tags
cratedigger enrich ~/Music/Library/
```

Or organize and enrich in one pass:

```bash
cratedigger organize ~/Downloads/sets/ --output ~/Music/Library/ --enrich
```

!!! note "1001Tracklists account (optional)"
    `identify` needs a free [1001Tracklists](https://www.1001tracklists.com/) account. Without one, skip straight to `organize` and `enrich`. You still get an organized library, artwork, posters, and NFO files built from filename parsing and embedded metadata. See [what you get with vs. without an account](tracklists.md#do-i-need-an-account).

## Install

**pipx (recommended):** installs CrateDigger into an isolated environment and puts `cratedigger` on your PATH.

```bash
pipx install git+https://github.com/Rouzax/CrateDigger.git
```

**pip** also works, for example inside a virtual environment:

```bash
pip install git+https://github.com/Rouzax/CrateDigger.git
```

See [Getting Started](getting-started.md) for required tools, upgrade commands, config setup, and the recommended yt-dlp download settings.

## Related projects

**[TrackSplit](https://rouzax.github.io/TrackSplit/)** is a sibling CLI that extracts chapter-based audio from your CrateDigger library into gapless, tagged FLAC albums for music servers like Jellyfin and Lyrion. TrackSplit reads CrateDigger's festival and artist config so canonical naming and MusicBrainz IDs stay consistent across your video and music libraries. See the [TrackSplit documentation](https://rouzax.github.io/TrackSplit/docs/) or [source on GitHub](https://github.com/Rouzax/TrackSplit).

**[Chapter Notify](https://github.com/Rouzax/service.chapternotify)** is a Kodi service addon that displays a styled overlay notification at the start of each chapter during playback, showing the artist, track title, and label. It reads the chapter markers and MKV tags that CrateDigger embeds, so no extra setup is needed beyond installing the addon. See the [Chapter Notify repository](https://github.com/Rouzax/service.chapternotify) for installation instructions and trigger mode options.

## Documentation

| | |
|---|---|
| [Getting Started](getting-started.md) | Installation, required tools, first run |
| [identify](commands/identify.md) | Match tracklists, embed chapters |
| [organize](commands/organize.md) | Library layouts, move vs. copy, templates |
| [enrich](commands/enrich.md) | Artwork, posters, NFO, MBIDs |
| [audit-logos](commands/audit-logos.md) | Check place logo coverage, and look for missing logos |
| [Configuration](configuration.md) | All config options |
| [Places](places.md) | Place names, aliases, editions |
| [1001Tracklists](tracklists.md) | Account setup, caching, what you get |
| [Library layout](library-layout.md) | Every file CrateDigger writes and why |
| [Tag reference](tag-reference.md) | Every MKV tag CrateDigger writes |
| [Kodi Integration](kodi-integration.md) | JSON-RPC sync, path mapping |
| [FAQ](faq.md) | Common problems and troubleshooting |
