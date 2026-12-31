![CrateDigger](docs/assets/hero-banner.jpg)

<p align="center">
  <img src="https://img.shields.io/badge/python-3.11%2B-blue" alt="Python 3.11+">
  <img src="https://img.shields.io/badge/license-GPL--3.0-green" alt="GPL-3.0">
  <img src="https://img.shields.io/badge/version-v0.42.0-orange" alt="v0.42.0">
  <a href="https://ko-fi.com/O0W221GBUG"><img src="https://img.shields.io/badge/Ko--fi-Support-FF5E5B?logo=kofi&logoColor=white" alt="Support on Ko-fi"></a>
</p>

<p align="center"><em>Festival set & concert library manager. Organize, enrich, and curate your collection with professional artwork, metadata, and chapter markers.</em></p>

## What is CrateDigger?

CrateDigger is a Python CLI tool for managing festival set and concert recording libraries. It follows a three-command workflow: **identify** matches recordings against 1001Tracklists and embeds chapter markers, **organize** moves files into your library with smart folder layouts, and **enrich** generates posters, artwork, NFO files, and embeds tags. CrateDigger integrates with Kodi for a polished media center experience, complete with artwork, metadata, and library sync.

> **Pair it with [TrackSplit](https://rouzax.github.io/TrackSplit/):** a sibling CLI that extracts chapter-based audio from your video library into gapless, tagged FLAC albums for Jellyfin, Lyrion, and other music servers. TrackSplit reads CrateDigger's place and artist config, so canonical naming and MusicBrainz IDs stay consistent across your video and music libraries.
> [Landing page](https://rouzax.github.io/TrackSplit/) · [Documentation](https://rouzax.github.io/TrackSplit/docs/) · [GitHub](https://github.com/Rouzax/TrackSplit)

**Documentation:** [rouzax.github.io/CrateDigger/docs/](https://rouzax.github.io/CrateDigger/docs/) · [Landing page](https://rouzax.github.io/CrateDigger/)

## Poster Gallery

**Set posters:** one per recording, with artist, festival, date, and stage.

<table>
  <tr>
    <td><img src="docs/assets/posters/set-2025-martin-garrix-red-rocks.jpg" width="200"></td>
    <td><img src="docs/assets/posters/set-2025-swedish-house-mafia-tomorrowland-mainstage.jpg" width="200"></td>
    <td><img src="docs/assets/posters/set-2025-tiesto-edc-las-vegas-circuitgrounds.jpg" width="200"></td>
    <td><img src="docs/assets/posters/set-2025-armin-van-buuren-tomorrowland-mainstage.jpg" width="200"></td>
  </tr>
</table>

**Folder posters:** `folder.jpg` per folder, in three layouts chosen by folder type.

<table>
  <tr>
    <td align="center"><img src="docs/assets/posters/festfolder-tomorrowland.jpg" width="200"><br><sub>Festival folder</sub></td>
    <td align="center"><img src="docs/assets/posters/artistfolder-armin-van-buuren.jpg" width="200"><br><sub>Artist folder</sub></td>
    <td align="center"><img src="docs/assets/posters/yearfolder-place-edc-las-vegas-2025.jpg" width="200"><br><sub>Year folder</sub></td>
  </tr>
</table>

## Features

### Identify

Match recordings against 1001Tracklists to retrieve full tracklist metadata. Chapter markers are embedded directly into MKV files, giving you track-by-track navigation. DJ artwork and event details are pulled in automatically.

### Organize

Sort your library using four folder layouts: `artist_flat`, `place_flat`, `artist_nested`, and `place_nested`. Sonarr-style collapsing tokens let you group events under a single folder (for example, grouping all Ultra stages together). Files can be copied, moved, or renamed in place. The older layout names `festival_flat` and `festival_nested` are still accepted in the config file and mapped to the new names.

### Enrich

Extract cover art from video files, fetch HD ClearLOGOs and artist fanart from fanart.tv, and generate posters in two distinct styles (set posters and album posters). Kodi-compatible NFO files are written alongside each recording. MKV tags are embedded with full metadata including artist, event, date, and tracklist info.

### Kodi Sync

Trigger library refreshes over JSON-RPC so Kodi picks up new content automatically. Automatic path mapping translates between local and Kodi filesystem paths. NFO files follow Kodi conventions for seamless scraper compatibility.

### Update Check

Interactive runs check GitHub for newer stable releases and print a one-line upgrade hint. See [Update Check](#update-check-1) for the full reference.

## Quick Start

New to CrateDigger? The [Getting Started guide](https://rouzax.github.io/CrateDigger/docs/getting-started/) walks through the identify, organize, and enrich workflow end to end.

### Prerequisites

- [Python 3.11+](https://www.python.org/downloads/)
- [FFmpeg](https://ffmpeg.org/download.html)
- [MKVToolNix](https://mkvtoolnix.download/downloads.html)

### Install

**pipx (recommended for end users):** pipx installs CrateDigger into an isolated environment and puts the `cratedigger` command on your PATH automatically.

```bash
pipx install git+https://github.com/Rouzax/CrateDigger.git
```

Upgrade later with:

```bash
pipx upgrade cratedigger
```

**pip (user site or venv):** If you prefer pip or are working inside a virtual environment:

```bash
pip install git+https://github.com/Rouzax/CrateDigger.git
```

Upgrade later with:

```bash
pip install --upgrade git+https://github.com/Rouzax/CrateDigger.git
```

Optional: install with frame sampling support for higher-quality poster backgrounds (uses OpenCV to score video frames):

**pipx**
```bash
pipx install "cratedigger[vision] @ git+https://github.com/Rouzax/CrateDigger.git"
```

**pip**
```bash
pip install "cratedigger[vision] @ git+https://github.com/Rouzax/CrateDigger.git"
```

### Usage

```bash
# Step 1: Match recordings against 1001Tracklists and embed chapters
cratedigger identify /path/to/downloads

# Step 2: Organize files into your library
cratedigger organize /path/to/downloads --output /path/to/library

# Step 3: Generate artwork, posters, NFO files, and embed tags
cratedigger enrich /path/to/library
```

## Commands

| Command | Description |
|---------|-------------|
| [`cratedigger identify`](https://rouzax.github.io/CrateDigger/docs/commands/identify/) | Match recordings against 1001Tracklists and embed chapter markers |
| [`cratedigger organize`](https://rouzax.github.io/CrateDigger/docs/commands/organize/) | Move or copy files into your library with smart layouts |
| [`cratedigger enrich`](https://rouzax.github.io/CrateDigger/docs/commands/enrich/) | Generate artwork, posters, NFO files, and embed tags |
| [`cratedigger audit-logos`](https://rouzax.github.io/CrateDigger/docs/commands/audit-logos/) | Check festival logo coverage in your library, and look for missing logos |

## Configuration

CrateDigger reads settings from `config.toml` and supports library-level overrides. Copy `config.example.toml` from the repository as a starting point.

| Platform | Config location |
|----------|----------------|
| Linux | `~/CrateDigger/config.toml` |
| macOS | `~/CrateDigger/config.toml` |
| Windows | `Documents\CrateDigger\config.toml` |

Curated data files (`places.json`, `artists.json`, `artist_mbids.json`) live in the same folder as `config.toml`. The older filename `festivals.json` continues to work as a fallback when `places.json` is not present. Caches and logs go to platform-standard locations (`~/.cache/CrateDigger/` on Linux, `$env:LOCALAPPDATA\CrateDigger\` on Windows) and are managed automatically.

A per-library override at `{library}/.cratedigger/config.toml` takes precedence over the user-level file. See the [configuration reference](https://rouzax.github.io/CrateDigger/docs/configuration/) for every available key.

## Update Check

When you run CrateDigger interactively and a newer stable release is available on GitHub, it prints a one-line notice showing the new version and the upgrade command for your install method:

```
! CrateDigger 0.14.1 is available. Run: pipx upgrade cratedigger
```

The check uses a 2-second HTTP timeout, never delays your run, and is silent on any network failure. Results are cached locally for 24 hours on success and 1 hour on failure, so repeat runs do not hit the network.

**Automatic suppression.** The notice is suppressed whenever stdout is not a terminal, including pipes, redirects, cron jobs, and CI environments.

**Disable explicitly.** Set `CRATEDIGGER_NO_UPDATE_CHECK=1` before running. The values `true` and `yes` are also accepted, case-insensitively.

No telemetry: the check is a read-only request to the GitHub Releases API. See the [FAQ](https://rouzax.github.io/CrateDigger/docs/faq/#what-is-the-yellow-message-on-startup) for cache locations by platform and the full list of upgrade-command variants.

## Disclaimer

Artwork displayed in this project is sourced from fanart.tv, 1001Tracklists and the festivals and venues themselves. All artwork, logos, and trademarks belong to their respective owners. CrateDigger is not affiliated with any festival, artist, or platform shown.

## Support

Building tools that solve my own problems and sharing them in the hope they solve yours too. If CrateDigger saved you an evening of tagging, a coffee is always appreciated.

[![ko-fi](https://ko-fi.com/img/githubbutton_sm.svg)](https://ko-fi.com/O0W221GBUG)

## License

This project is licensed under the GPL-3.0 License. See [LICENSE](LICENSE) for details.
