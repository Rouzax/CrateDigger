# audit-logos

Check which places in your library have curated logo files for poster generation.

## What this is for

When `enrich` generates a `folder.jpg` poster for a place folder, it uses a curated logo if one is available. Without a logo of yours, it uses the one from the [logo collection](../configuration.md#logo-collection), and without that a blurred photo from one of the sets. `audit-logos` shows you exactly which places in your library have logos and which do not, and tells you where to place a logo file for any that are missing.

A "place" here is any event location CrateDigger routes a set by: a festival (Tomorrowland), a standalone venue (Red Rocks), or a free-text location from the tracklist page. Artist-routed sets are not listed; their posters use artist artwork, not place logos.

Run this any time you want to improve poster quality for a specific place, or after adding a new logo to verify it was picked up correctly.

## Before you start

`audit-logos` requires a CrateDigger library. Run [`organize`](organize.md) first. Without the `.cratedigger/` marker folder that `organize` creates, `audit-logos` exits with an error.

## Usage

```bash
cratedigger audit-logos <library> [options]
```

## Options

| Option | Short | Description |
|--------|-------|-------------|
| `--suggest` | | Look online for missing logos and ask you about each one |
| `--config <path>` | | Path to a config.toml file |
| `--verbose` | `-v` | Show detailed progress |
| `--debug` | | Show internal mechanics |

## What it reports

`audit-logos` scans your library for all recognized place names (festivals, venues, and locations), then checks whether a logo file exists for each one.

**Places with logos:** the place name and the path to the logo file being used.

**Places using the parent's logo:** festival editions without a logo of their own, such as Dreamstate Australia, that use the logo of the main festival. Posters already show that logo, so you only need to add one if you want a different logo for the edition.

**Places with a logo from the collection:** places without a logo of yours, for which CrateDigger uses the one from its [public collection](../configuration.md#logo-collection). Add your own only if you want a different one.

**Places missing logos:** the place name and two suggested paths where you can place a logo file (library-local or user-level).

**Unmatched logo folders:** folders that exist inside your logo directories but do not match any place currently in your library. Usually these are leftovers from files you removed.

**Unsupported formats:** any logo files using a format CrateDigger cannot read (SVG, GIF, BMP, TIFF). Rename or convert them to a supported format.

## Finding missing logos with `--suggest`

```bash
cratedigger audit-logos ~/Music/Library/ --suggest
```

After the report, CrateDigger goes through the places without a logo one by one. It looks up the event or venue on 1001Tracklists and opens a picture with the logos it found, each above a sample poster made with it. You then choose:

| Answer | What happens |
|--------|--------------|
| A number | That image is saved as the logo |
| `w` | You enter the address of the event's own website, and CrateDigger offers the images it finds there |
| `s` | Nothing is saved; you are asked again next time |
| `n` | Nothing is saved, and `--suggest` never asks about this place again |
| `q` | Stops; logos you already chose stay saved |

If the picture does not open by itself, open the file shown after `Preview:`. The previews are deleted when the command ends.

Look closely before you choose: some pages have a cropped picture, a very dark logo, or the logo of a related event.

**What you need:** a terminal, and your 1001Tracklists login (see [Configuration](../configuration.md)). Without a login you can still enter website addresses. SVG images, images smaller than 150 pixels and very long, narrow images are not offered.

**What it saves:** the chosen image goes into the user-level folder below, so every library can use it. An existing logo is never replaced. Your videos, tags and existing posters do not change; at the end the command prints how to redraw the posters.

Logos usually belong to the event or venue. Check that you may use an image before you save it, especially if you share the posters.

To be asked again about places you answered with `n`, delete `logo-suggestions.json` from CrateDigger's state folder (`~/.local/state/CrateDigger/` on Linux).

## Where to place logo files

Logo files go in a folder named after the place, inside one of two locations:

| Location | Path | Scope |
|----------|------|-------|
| User-level (Linux / macOS) | `~/CrateDigger/places/{Place Name}/logo.{ext}` | All libraries |
| User-level (Windows) | `Documents\CrateDigger\places\{Place Name}\logo.{ext}` | All libraries |
| Library-local | `{library}/.cratedigger/places/{Place Name}/logo.{ext}` | This library only |

The library-local location takes precedence over the user-level location if both exist.

The place folder name must match the canonical display name CrateDigger uses for that place (the same name shown in the audit output).

**Supported formats:** JPG, PNG, WebP.

## Example

```bash
cratedigger audit-logos ~/Music/Library/
```

Sample output:

```
Library: /home/user/Music/Library
Places found: 12

With curated logo (8):
  Tomorrowland: /home/user/CrateDigger/places/Tomorrowland/logo.png
  AMF: /home/user/CrateDigger/places/AMF/logo.png
  ...

Using the parent's logo (1):
  Dreamstate Australia: /home/user/CrateDigger/places/Dreamstate/logo.png

Missing curated logo (3):
  Red Rocks
    -> place logo at: /home/user/Music/Library/.cratedigger/places/Red Rocks/logo.png
       or user-level: /home/user/CrateDigger/places/Red Rocks/logo.png
  ...
```

After adding a logo for a missing place, regenerate its poster:

```bash
cratedigger enrich ~/Music/Library/ --only posters --regenerate
```

## Related

- [enrich: posters](enrich.md#posters-poster-images): how logos feed into poster generation
- [Library layout: festival logos](../library-layout.md#festival-logos): logo file convention and location precedence
