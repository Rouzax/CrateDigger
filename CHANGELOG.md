# Changelog

All notable changes to this project will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/),
and this project adheres to [Semantic Versioning](https://semver.org/).

## [0.46.0] - 2027-01-02

### Added

- `dir` under `[logging]` sets the folder for the log files, such as a network share. When that folder cannot be used, the log goes to the usual folder.
- The log says why 1001Tracklists refused a page (`session.refused`).

### Changed

- CrateDigger only deletes its own old log files, so the log folder can be shared with other programs.
- `enrich` on one folder of a library also reads the year and festival from the names of the folders above it, as a run on the whole library does. Only files without that information in their tags or name are affected.

### Fixed

- `identify` no longer rewrites every `.webm` file it checks. WebM cannot hold the details per track that an `.mkv` gets, so they always looked missing. Chapters and the tags of the set itself are written as before. Loose track details left in a `.webm` by earlier versions go away the next time its tags change.
- A video whose tracklist has no usable track times is no longer rewritten on every `identify`.
- The summary of `enrich` counts the `fanart` step as done when it only recorded the links to an artist's images.

## [0.45.0] - 2027-01-02

### Added

- Posters can show names in scripts the poster font does not have, such as Japanese, Chinese, Korean, Arabic, Hebrew and Thai, and many symbols. CrateDigger downloads the matching Noto font once, the first time a name needs it. Posters with other names do not change.

### Changed

- `enrich` also looks up photos for the members of a group, such as the three of Above & Beyond, and keeps them in the artwork cache. The first run makes extra requests to MusicBrainz and the photo sources you have on.
- In the files for the Kodi add-on, an artist without a photo gets a poster with a blurred picture from one of their sets, or from a set of their group, instead of only the name.

### Fixed

- The "≡" in names such as "Third ≡ Party" is no longer drawn as an empty box.
- `places.example.json` has the Mexico edition of UMF.

## [0.44.0] - 2027-01-02

### Added

- The index for the Kodi add-on says which tracks are the same song, and lists the separate songs of a mashup, so the add-on can show in which other sets a song is played. A remix or acappella counts as the same song as the original. `identify` takes the song numbers from the 1001Tracklists pages it already reads, without extra requests and without changing your videos for it. Existing sets follow when they are next checked, within about 12 weeks of weekly runs; `enrich` then adds them to the index.

## [0.43.1] - 2026-12-31

### Fixed

- A set whose tracklist has no linked festival but reads "Mainstage, TRNSMT Festival" now belongs to TRNSMT Festival, with Mainstage as its stage. It used to become a festival called "Mainstage, TRNSMT Festival", with "MAINSTAGE" in large letters on its posters. The next `enrich` updates the `.nfo`, the posters, and the description and cover inside those videos; `organize` gives the file its new name, such as `TRNSMT Festival [Mainstage]`.

## [0.43.0] - 2026-12-31

### Added

- With `addon_files` on, `enrich` also makes one poster per festival without a year, and lists the festivals in the index for the Kodi add-on.

### Changed

- The festival edition posters have the logo in one fixed place, so that logos line up whatever the length of the names. These posters are redrawn once.
- The `folder.jpg` of a festival, venue or location folder has the same design as those posters. Logo and name sit lower, a long name takes two lines instead of getting small, and an edition such as "Las Vegas" is part of the name. Without a logo it shows a blurred photo from one of the sets instead of a plain color. A logo of 600 pixels or wider is shown as a logo too, no longer stretched across the poster. These posters are redrawn once, at the next `enrich`; artist and year folders do not change, and neither do libraries with only artist folders.
- `enrich` reports `Festival posters:` instead of `Edition posters:`, counting both kinds.

## [0.42.0] - 2026-12-31

### Added

- The index for the Kodi add-on tells the picture size, the video and audio format, the number of audio channels and the color transfer (which shows HDR) of every set. The next `enrich` with `addon_files` on adds them for the whole library; no video is changed.

## [0.41.0] - 2026-12-30

### Added

- `identify --check-all` checks every set, also those that are not due yet.

### Changed

- `identify --auto` on a folder no longer asks 1001Tracklists for the page of every set in every run, because the site blocks a client that asks for too many. A set held less than 60 days ago is checked every week, one up to a year old every 4 weeks, and an older one every 12 weeks. Sets without a tracklist, and a single file you name, are always looked up. A correction to an older set, or a tag improvement in a new CrateDigger version, therefore arrives later. Change the pace with `recheck_weeks` in the `[tracklists]` section; `[0, 0, 0]` checks everything in every run, as before.
- The summary of `identify` counts the sets that were left for a later week as `not_due`. When no set is due, `identify` does not sign in.
- `identify --auto` on a folder looks up files without a tracklist first.

### Fixed

- `identify` no longer asks for a 1001Tracklists page that has stopped existing to see whether you are signed in. When your session has ended it signs in again once. If that does not help, it asks the site for nothing more in that run and lists the files as `Not checked`.
- A tracklist page without any tracks no longer changes a file; it is reported as `no tracks on the page`.
- A file whose details could not be written is reported as an error, also when its tracklist has no usable start times.

## [0.40.1] - 2026-12-30

### Security

- CrateDigger now needs Pillow 13.0.0 or later. Earlier versions have known faults in opening and saving images, some of them critical, and CrateDigger opens images it downloads. Upgrading CrateDigger installs the new version.

## [0.40.0] - 2026-12-30

### Added

- Festivals and venues without a logo of yours get one from the new public [CrateDigger-logos](https://github.com/Rouzax/CrateDigger-logos) collection, and a color when your `places.json` has none. Your own files always come first, and nothing is renamed. During `enrich` and `audit-logos`, CrateDigger asks GitHub for the list at most once a week and downloads only the logos of places in your library. Folder posters of places that gain a logo are redrawn once. To turn it off, set `enabled = false` in the `[logo_pack]` section.
- `audit-logos` lists the places that use a logo from the collection.

### Fixed

- A gray brand color gives a gray poster background instead of a brown one.

## [0.39.1] - 2026-12-30

### Changed

- `identify` waits longer between requests to 1001Tracklists: 10 seconds between files instead of 5, and 2 seconds between the pages of one file instead of 0.5. A `delay_seconds` in your config or a `--delay` still wins. After a file that needed nothing from the site there is no wait at all.
- `identify` asks 1001Tracklists only once for a set you have twice, such as a full and a smaller version in two folders. The page is kept for 6 hours. Running `identify` again on the same file still fetches the current page.

### Fixed

- `identify` stops asking 1001Tracklists once the site refuses requests and wants a captcha. Before, it waited about two minutes for every remaining file, which could take hours. Files that could not be checked are left unchanged and listed as `Not checked`.
- A refused request for an artist's or event's page no longer counts as an empty page. Before, that could store an artist without photo and aliases for months, or leave tags out. The site's "Please wait, you will be forwarded" page is now recognized as a refusal too.
- `enrich` asks 1001Tracklists for no more artist photos in a run once the site refuses requests.
- `identify --preview` now waits between files too. It asks the site just as often as a normal run.

## [0.39.0] - 2026-12-30

### Added

- `enrich` can make a portrait poster for each festival edition in the library (`EDC Las Vegas 2026`), for the CrateDigger add-on for Kodi that is in development. It shows the curated logo, or a blurred set photo when there is no logo, with the name and year. Off by default; set `addon_files = true` in the `[kodi]` section to turn it on. The posters go to `.cratedigger/kodi/festivals/` in the library, and no video or existing poster is changed.
- `enrich` and `organize --enrich` can write an index of the whole library, with every set and its tracks, for the same Kodi add-on. It is part of `addon_files` too, and goes to `.cratedigger/kodi/index.json` in the library, with a blurred background for each set and a poster for each artist without a folder.
- `audit-logos --suggest` looks for missing festival and venue logos on 1001Tracklists, or on a website you enter, and shows each one with a sample poster. Only logos you choose are saved.
- Artist posters can use the photo from an artist's public Spotify page, for artists without a Deezer photo. Off by default; read the warning in the [configuration docs](https://rouzax.github.io/CrateDigger/docs/configuration/#spotify) before you turn it on.

### Fixed

- `audit-logos` no longer lists a festival edition as missing a logo when its posters use the logo of the main festival (`Dreamstate Australia` with the `Dreamstate` logo). Such editions have their own list now, and the main festival's logo folder is no longer called unmatched.
- `enrich` no longer deletes a stored artist photo before the new one has arrived. When Deezer or 1001Tracklists does not answer, or answers with something that is not a photo, the old photo stays.
- The 1001Tracklists password is no longer shown while you type it.

## [0.38.1] - 2026-12-17

### Changed

- A set whose only 1001Tracklists event is a virtual event (`Tomorrowland Around The World`) now gets that event as its festival, as concerts and event promoters already did. Before, no festival was written and the file could end up unclassified. A linked festival still wins.

### Fixed

- A set by an act that has no artist page on 1001Tracklists (`Symphony of Unity`) now gets its artist tags. The tracklist title prints such a name as plain text instead of a link, and `identify` read only links, so the artist fell back to the file name and a `missing=['h1 artist anchor']` warning appeared. The name is kept whole, never split. The warning now appears only when the title has artist links in an unknown form, or no artist at all.

- `identify` and `enrich` no longer take the DJ photo from a guest vocalist. When the title gave no DJ, they used the first artist link anywhere on the page, so the Symphony of Unity set got John Martin's photo, and he was added to the DJ cache under the name `john-martin`. Run `identify` on an affected file again to correct its tags.

- `identify` no longer rewrites a file on every run when none of its chapters has an artist linked on 1001Tracklists. Such a file now shows as `up-to-date` when nothing changed.

- The page of a virtual event no longer triggers a `missing=['country flag img']` warning. Virtual events have no country.

- Lines in the log file now name the file they belong to. Lines are written in batches, and each batch was labelled with the file being processed at the time of writing.

## [0.38.0] - 2026-12-12

### Changed

- `organize` no longer places a second recording of the same set beside the first. Before, when two files were tagged with the same 1001Tracklists tracklist and rendered to the same name, the second was saved as `... (1).mkv`. Kodi then listed the set twice, and TrackSplit wrote both files into one album folder at once, which corrupted it. Now the incoming file is left where it is, the run shows it as `skipped` with the reason `same 1001TL set already in library`, and a warning names both files so you can keep the one you want. Files with the same name but a different tracklist, or none, still get the numbered suffix.

### Fixed

- Sets from a touring edition that 1001Tracklists files under the main festival now get the edition's country, and so its edition. Tomorrowland Thailand sets are linked to the "Tomorrowland" source, whose country is Belgium; only the tracklist title says Thailand. `identify` used the source's country whenever a festival source was linked, so `CRATEDIGGER_1001TL_COUNTRY` read Belgium and a `Thailand` edition in `places.json` never matched. A country at the end of the tracklist title now wins over the source's country. `places.example.json` now has a `Thailand` edition under Tomorrowland; a `places.json` copied from an older example needs it added by hand (`"Thailand": {}` under Tomorrowland's `editions`). Then run `identify` to rewrite the country tag, and `organize` renames the files to `Tomorrowland Thailand`. In a library of 196 sets, only the two Tomorrowland Thailand sets changed country.

- Every file now gets the artist's fanart.tv background and logo addresses (`CRATEDIGGER_FANART_URL`, `CRATEDIGGER_CLEARLOGO_URL`) and `CRATEDIGGER_ENRICHED_AT`. Before, only the first file of an artist in a run where the artist's cached images had expired got them. Later files in that run, and new files by an artist whose images were already cached, were left without. In a sample of 24 library files, 12 lacked them. The chosen addresses are now kept in `artwork_urls.json` beside each artist's cached images, and the `tags` step reads them from there.

  The first `enrich` after updating asks fanart.tv once for each artist whose images are cached, to fill in that file; MusicBrainz IDs come from the existing cache. Files then gain the tags on that same run.

## [0.37.0] - 2026-10-27

### Added

- Artist posters now use the artist's Deezer photo when there is one, ahead of the 1001Tracklists DJ photo, which is often small (300 to 550 pixels) and seldom updated. The Deezer artist is found only through the Deezer link on the artist's MusicBrainz entry, never by searching Deezer for the name, so a same-named artist cannot end up on the poster. Deezer pictures that are not a photo (a blank outline, or one of the artist's own album covers) are skipped, and the next source is used. No account or key is needed. The new default order is `artist_background_priority = ["deezer", "dj_artwork", "fanart_tv", "gradient"]`; a config that sets its own order keeps it and never contacts Deezer. Turn Deezer off with `[deezer] enabled = false`, and pin or block one artist's Deezer page in `artist_deezer_ids.json`. Which page belongs to whom is remembered for `cache_ttl.deezer_days` (90).

- Each artist's chosen image is saved as `portrait.jpg` in their artwork cache folder at the end of every `enrich` run, following `artist_background_priority`. TrackSplit reads it for its artist covers from its next release, so covers and posters show the same photo.

On the first `enrich` after updating, every folder poster (`folder.jpg`) is regenerated once, so artist posters pick up their Deezer photo on that run; the layout does not change, only the picture. Each DJ in the DJ cache costs a few requests to MusicBrainz and Deezer once, and later runs reuse the cached answers. If Deezer or MusicBrainz stops answering, the rest of that run uses what is already cached and the next run tries again.

### Fixed

- Cached artist images (the 1001Tracklists DJ photo, fanart.tv's background and logo, and now the Deezer photo) no longer all expire on the same day. Their lifetimes were meant to be spread around `cache_ttl.images_days` so a large library does not re-download everything in one run, but the spread was keyed on the file name, which every artist folder shares. It is now keyed per artist. Existing images keep their files; only the day each one is next refreshed shifts.

## [0.36.1] - 2026-10-27

### Fixed

- A DJ who shares their exact name with another artist now gets their own MusicBrainz ID. MusicBrainz has two artists called `Argy`, the Greek Afterlife DJ and a Welsh DJ, and its search ranks the Welsh one first, so the Greek Argy's sets carried the Welsh Argy's ID in `CRATEDIGGER_ALBUMARTIST_MBIDS` and the per-chapter `MUSICBRAINZ_ARTISTIDS`, and their artist images were looked up for the wrong person. A DJ's 1001Tracklists profile links their Spotify page, and MusicBrainz knows which artist that page belongs to, so a set's own DJs are now identified that way; the name search remains the fallback for everyone else. Checked against a library of 76 DJs: Argy's ID changes and every other ID stays the same.

  The DJ profiles cached by `identify` gain the Spotify link, so each cached profile is fetched once more on the next `identify` run. The corrected IDs are written by the `enrich` run after that.

- The artist images step (`fanart`) now honours your `artist_mbids.json` overrides, as the documentation already said it did. It looked artists up through the cache and MusicBrainz only, so a pinned ID corrected the tags but not the images.

## [0.36.0] - 2026-10-27

### Fixed

- A "w/" mashup that becomes its own chapter no longer credits its component artists to the track it was layered over. On David Guetta's AMF 2026 set, Avicii was listed as a performer of "Where Them Girls At" because the "Levels vs. Where Them Girls At" mashup two minutes later shared its tracklist group. Components now attach to the chapter that holds their own mashup row. On the Swedish House Mafia sets tested, whole mashups' worth of artists move this way, for example Chicane, Axwell and Opus III off "Pryda - The Return" and onto the "Offshore" mashup.

- Mashup chapters list the mashup's own artists again, including whoever made it. The per-chapter artist list was built from the component tracks only, on the assumption that 1001Tracklists links a mashup row to one junk combined slug. That stopped being true with the 2026 page redesign, so credits such as `DJs From Mars` on a `DJs From Mars Bootleg` were dropped, and artists folded in from an overlay were listed before the mashup's own. The mashup's artists now come first; names are spelled as the component tracks credit them, since a mashup row shortens them (`Tiesto`, `HEL:BRG`).

- Artists without a 1001Tracklists page of their own keep their names. 1001Tracklists links such an artist to a slug made from the track's whole artist credit (`lmfao-&-lauren-bennett-&-goonrock-vs.-matisse-...`). CrateDigger paired that slug with the first such name and dropped the rest, so `Goonrock` vanished and `Lauren Bennett` carried a slug naming nobody. Each visible name is now kept with a slug built from it (`lauren-bennett`, `goonrock`). An act whose name is the whole credit, such as `Matisse & Sadko`, keeps its own slug.

- A band whose name 1001Tracklists splits on a joining word is one artist again. 1001Tracklists shows `Ricchi E Poveri` as "Ricchi" and "Poveri", and `Dick Dale & His Del-Tones` as "Dick Dale" and "His Del-Tones", each part linking to the band's own page. When the names linked to one page spell its slug, they are now one artist named as the credit writes it (`ricchi-e-poveri`, "Ricchi E Poveri"). On a mashup chapter, parts a component track credits as a whole act are dropped in favour of that act; an artist with a page of their own stays.

- On a tracklist where only some tracks are cued, the opening chapter no longer collects the "w/" tracks played over later, uncued tracks. An uncued track never becomes a chapter, but its "w/" rows were matched to the opening chapter, so on NERVO's Tomorrowland 2025 set the first chapter's title listed Zerb, Technotronic and LÜRUM, which play much later. Those rows are now left out, along with the track they belong to.

- Artists whose 1001Tracklists name carries a country tag (`VLTRA (IT)`, `Charles D (USA)`) now get a MusicBrainz ID far more often. 1001Tracklists adds the tag to tell same-named artists apart; MusicBrainz usually stores the name without it. The name is still searched as written first, because MusicBrainz names some artists that way (`Foley (UK)`), and only then without the tag, choosing among same-named artists by their MusicBrainz country and leaving the slot empty rather than guessing when that cannot decide. Names that earlier runs failed to resolve are looked up again on the next `enrich`. The name written to the file is unchanged.

- A credit such as `Marlon Hoffstadt aka DJ Daddy Trance`, linked only to DJ Daddy Trance, is now named `DJ Daddy Trance` instead of the whole phrase. The whole phrase matched no MusicBrainz artist, so the chapter got no MusicBrainz ID; `DJ Daddy Trance` resolves through its MusicBrainz alias to Marlon Hoffstadt.

- Chapter titles and `CRATEDIGGER_TRACK_TITLE` keep the notes 1001Tracklists shows beside a track, such as `(ID Remix)` for an unreleased remix or an editor's `(Intro Edit)` and `(Acappella)`. Without them an ID remix read as the original release.

- Very long mashup titles are no longer cut off at the front. 1001Tracklists stores only the last 255 characters of a track's name, so a chapter for a nine-track mashup began mid-word (`K & MC Ambush vs. ...` for `... AFROJACK & MC Ambush vs. ...`) and lost its first artists. The full name is now taken from the visible track text when the stored one hits that limit.

The fixes above change per-chapter tags and titles on files that are already identified. The next `identify` run rewrites the chapters of the affected sets; TrackSplit albums built from them pick up the changes on their next rebuild.

### Added

- `identify` warns when a set's last chapter runs more than five minutes past its track's release length (`identify.chapters.tail_overrun`). That usually means the video has an intro the tracklist leaves out, so every chapter starts early, or that the tracklist is missing its final tracks. The chapters are still written. The tracklist troubleshooting page explains how to tell the two apart and how to trim an intro with `mkvmerge`.

- A Ko-fi link for anyone who wants to support the project. It appears as GitHub's native Sponsor button (via `.github/FUNDING.yml`), a badge in the README badge row alongside a `Support` section above the license, a footer icon on every documentation page, and a `Support` entry in the landing page navigation and footer. Nothing about using CrateDigger changes: there is no prompt, no runtime notice, and no telemetry attached to any of it.

### Changed

- Removed the second, unused way of building per-chapter tags. `embed_chapters` kept a fallback that matched chapters to tracks by start time whenever it was handed tracks but no assembled chapters, and `identify` never called it that way, so the tags it described (and the tests that covered it) did not match what is actually written. Its `tracks` parameter is gone with it; the behaviours its tests protected are now tested on the path identify uses. No behaviour changes.

- Recurring jargon in the documentation now carries a hover definition. `NFO`, `MBID`, `MBIDs`, `TTV`, `B2B` and `TTL` are defined once in `includes/abbreviations.md`, which is appended to every page at build time, so a reader meeting `B2B` or `TTV` for the first time does not have to hunt for the page that explains it. Only prose is affected: occurrences inside code spans and fenced blocks are left alone, which is why `1001TL` was left out, 36 of its 37 occurrences being config keys. `MKV` was left out as well, being both widely understood and by far the most repeated term. Page text is unchanged; the terms are only wrapped for the tooltip.

- The documentation site is now built with [Zensical](https://zensical.org/) instead of MkDocs with Material for MkDocs. Material entered maintenance mode in November 2025 and MkDocs 2.0 is a rewrite that drops the plugin system, switches config to TOML with no migration path, and currently ships without a license; Zensical is the same team's successor, is MIT licensed, and reads the existing `mkdocs.yml` natively, so the configuration stays where it is. Rendered page content is unchanged: every page was diffed against the previous build and the only difference is the newly added heading permalinks. The site also gains anchor links on all headings, an "edit this page" link, breadcrumbs, previous/next footer navigation, code line selection, and issue-number shorthand. The build tool is now pinned in `requirements-docs.txt` rather than installed unpinned in the workflow, so Dependabot tracks it.

- Removed the unused `alias_resolver` parameter from the chapter-tag builders. It was threaded from the CLI through three functions and never once invoked, while its docstring claimed per-chapter performer names were canonicalised through it. No behaviour changes, since nothing called it: this only deletes dead wiring and corrects the documentation. The decision it documented is now explicit, and deliberate: alias resolution is never applied to per-chapter tags. A persona is its own artist on MusicBrainz, with `NLW`, `Kapuchon`, `Cirez D` and `Pryda` all holding IDs distinct from `AFROJACK` and `Eric Prydz`, so folding a track credit into the primary act would merge separate artists and leave the written name disagreeing with the MusicBrainz ID beside it. Alias to canonical substitution stays a library-routing concern applied to the top-level artist, where one DJ maps to one folder.

## [0.35.1] - 2026-08-15

### Fixed

- MusicBrainz artist lookups now match names whose punctuation differs only in style. MusicBrainz spells `A-Trak`, `Ne-Yo` and `D-Block & S-te-Fan` with `U+2010 HYPHEN` where a tracklist uses the ASCII `-`, and no Unicode normal form unifies the two, so those artists were returned by the search as exact score-100 hits and then discarded as non-matches. Dashes and typographic quotes are now folded before comparison, alongside the existing diacritics folding.
- MusicBrainz artist lookups now consider aliases. MusicBrainz renames artists and keeps the old name only as an alias, so a name-only search could never find them: `artist:"Kanye West"` returns a tribute band and a collaboration, while the artist actually wanted is `Ye`. The search now queries names and aliases, and an alias hit is accepted only as a whole-name match and only after every canonical-name tier has been tried, so a composite alias such as `¥$, Kanye West & Ty Dolla $ign` cannot capture a query for `Kanye West`.
- A MusicBrainz lookup that fails with repeated 503s is no longer remembered as "artist not found". It was cached as a miss with a jittered 90-day TTL, so one period of rate limiting could silently strip IDs from every artist looked up during that run, for months. Such a lookup is now logged as a warning and left uncached so the next run retries it. A genuine "no such artist" answer is still cached as before, and a failed lookup no longer aborts the run.
- `ID`, the 1001Tracklists placeholder for an unidentified track, is no longer looked up on MusicBrainz. Nothing had ever stopped it, and MusicBrainz contains a real artist named exactly `ID` (the techno producer Eddy L.) that a search returns as an exact top-scoring hit, so any unidentified credit reaching the resolver would have been stamped with that person's identity across every affected track. The guard matches the placeholder exactly, so the real artists `ID ID` and similar names still resolve normally, and it sits after the `artist_mbids.json` override so an explicit pin still wins. Placeholders also no longer appear in the unresolved-artists summary, where they invited a curated override for a track that has no artist.
- Remembered misses are now discarded when the matching logic changes. The cache stamps the resolver version that produced each entry, and a miss recorded by an older resolver is looked up again instead of waiting out the TTL. Successful lookups are always kept, since better matching cannot improve an ID already held.

## [0.35.0] - 2026-08-01

### Added

- Festival sets now get a combined `Place Year` NFO `<tag>` (for example `Tomorrowland 2026`) alongside the existing place and edition tags, so a single festival edition can be selected in one click. This is aimed at Jellyfin: it stores `<album>` for music videos but exposes no album browse for them, and selecting several tags matches *any* of them rather than all, so a place tag plus a year filter cannot be intersected. Kodi already reached the same set through its Music Videos → Albums node and is unaffected. The tag uses the edition-qualified display name, matching `<album>`, so `Dreamstate SoCal 2026` stays distinct from other editions that year; it is written only for festival sets that resolved a place and know their year, and is skipped when the place name already contains the year. Affected NFOs regenerate on the next enrich run.

## [0.34.2] - 2026-08-01

### Fixed

- The "new version available" notice no longer crashes when output is piped on Windows. The notice used a Unicode arrow; when stdout is a pipe (scheduled tasks, log capture), Python encodes with the legacy codepage (cp1252) and the arrow raised UnicodeEncodeError, killing the command exactly when an update was available. The arrow is now ASCII ("0.34.1 -> 0.34.2"), and the CLI additionally reconfigures stdout/stderr at startup so any unencodable character anywhere in the output (exotic track titles included) degrades to "?" instead of crashing.

## [0.34.1] - 2026-08-01

### Fixed

- Venue- and location-routed sets (a standalone show at Red Rocks, a club night at Alexandra Palace) no longer get a bare year as their NFO album. The album now derives from the same resolved place the display title uses, so Kodi and Jellyfin group them as "Red Rocks 2026" instead of "2026". When nothing routable exists, the album falls back to the stage and then the year, mirroring TrackSplit's FLAC album fallback. Affected NFOs regenerate automatically on the next enrich run.
- Venue- and location-routed sets now get their place as an NFO `<tag>` (previously only festival names were tagged), so Kodi smart playlists and tag filters can find them by venue.
- `audit-logos` now reports venue- and location-routed places, not just festivals. The poster pipeline already used curated logos for these places when present; the audit just never listed them, so coverage was undercounted. The report heading changed from "Festivals found:" to "Places found:".

## [0.34.0] - 2026-07-31

### Added

- New `{month}` and `{day}` filename/folder template tokens, zero-padded and sliced from the event date. They stay empty when only the year is known, so the optional-token form degrades gracefully: `{year}{-month}{-day}` renders `2024-06-15 - ...` for a fully dated set and `2024 - ...` otherwise. Any order works, and any punctuation separator (`{day-}{month-}{year}`, `{year}{.month}{.day}`).

### Changed

- `identify` now derives tracklist lines from the tracklist page itself instead of calling the 1001Tracklists export API. 1001Tracklists introduced a 30-exports-per-month account limit in July 2026 that a single library re-verification run could exhaust; identify now consumes zero exports while producing identical chapters, including the "(ID Remix)"-style annotations and record-label suffixes the export carried. Stored-URL re-verification of every file remains safe to run on a schedule.
- `CRATEDIGGER_TRACK_LABEL` values on rows whose label span carries a parenthesized sub-label now keep the space in front of it (`ARMIND (ARMADA)` instead of the previous `ARMIND(ARMADA)`); already-tagged files re-tag once on their next `identify` or `enrich` pass.
- A tracklist page with no parseable rows now reports the file as skipped (`no chapters parsed`) instead of an error; the structural canary WARNING remains the loud signal for that page shape.
- `identify` now stops with a session error when 1001Tracklists serves a logged-out page shell (a page with no track rows and no logout link), because previously those files were silently skipped with empty chapters.

### Fixed

- The remaining false deprecation claims are gone from the documentation. `unknown_festival` and `festival_background_priority` were described as aliases that copy their value forward and log a one-shot warning; both were removed in 0.15.0, are read by nothing, and are silent no-ops, which the fallback-values, poster-settings, and Places pages now say. `festivals.json` was described as a file that gets read whenever `places.json` is missing; in reality startup copies it to `places.json` once, silently and only when no `places.json` is there yet (shared data folder only, originals left in place), and a library-local copy still needs a manual rename, so the migration guidance was rewritten around that and the invented 1.0.0 removal deadline dropped. The `.cratedigger/festivals/<name>/` logo fallback documented in the configuration, library-layout, and audit-logos pages does not exist either: curated logos are searched under `.cratedigger/places/<name>/` and then the shared `places/` folder, and edition logos live in a sibling folder named after the edition display name (`places/EDC Las Vegas/`), not a nested `<canonical>/<edition>/` path. Three links to the removed `festivals.md` page now point at `places.md`, so the docs build passes `--strict` again.
- Template and layout documentation matches the code again. The docs claimed the `{festival}` token still worked as a deprecated alias; it was removed in 0.15.0 and renders "Unknown". The token table now documents `{place}` (plus the new date tokens), the default-template tables show the shipped `{place}` defaults, the `--layout` flag docs list the accepted `place_flat`/`place_nested` names, and the deprecated-layout-name notes describe the actual silent mapping behavior.

## [0.33.0] - 2026-07-29

### Fixed

- Multi-weekend festival sets (Tomorrowland, Coachella) keep their weekend designator again. Identified sets now derive a `WE1`/`WE2` set title from 1001Tracklists metadata (the structured location field, falling back to the stored tracklist title for files identified before this fix), so two sets by the same artist on the same stage in different weekends no longer target the same filename. The weekend designator also survives into `CRATEDIGGER_1001TL_LOCATION`: it is exempt from the rule that suppresses the freeform header location when a linked festival source is present, because the linked source (plain "Tomorrowland") does not carry the weekend. Existing libraries self-heal on the next organize run with no re-identification needed; affected sets are renamed once (e.g. `2026 - Hardwell - Tomorrowland [Mainstage].mkv` becomes `2026 - Hardwell - Tomorrowland [Mainstage] - WE2.mkv`), which media centers see as new items.

## [0.32.2] - 2026-07-26

### Fixed

- Long free-text locations no longer overflow and clip on set posters. The festival slot now splits at the first comma, keeping the event name big and moving the venue/city remainder into the gray venue block. The poster layout version was bumped, so every existing set poster re-renders once on the next enrich run.

## [0.32.1] - 2026-07-26

### Added

- `enrich` now removes obsolete duplicate DJ-cache entries automatically. The 2026 1001Tracklists redesign renamed artist slugs (`martingarrix` became `martin-garrix`), so a re-identified library caches each multi-word artist twice: once under the old key and once under the new one. The stale old-form keys kept their orphaned artwork folders alive forever and doubled image downloads. On every enrich run, entries whose artist names match and whose keys reduce to the same alphanumeric base are now deduplicated (the freshest entry wins; two genuinely different artists that share a display name are never merged), and the artwork-folder reconciler then prunes the freed directories in the same run. Logged as `enrich.dj_cache_dedupe`. No manual cache deletion is needed when upgrading across the redesign.

## [0.32.0] - 2026-07-25

### Fixed

- Artist parsing works again after the 1001tracklists.com redesign moved every artist link from `/dj/{slug}/` (concatenated slugs like `martingarrix`) to `/artist/{slug}/` (hyphenated slugs like `martin-garrix`). Before this fix, every `identify` since the redesign silently cleared `CRATEDIGGER_1001TL_ARTISTS`, `CRATEDIGGER_ALBUMARTIST_SLUGS`, and `CRATEDIGGER_ALBUMARTIST_DISPLAY` (b2b sets lost their second artist), stopped writing per-track `CRATEDIGGER_TRACK_PERFORMER_*` tags, and stopped fetching DJ artwork, aliases, and group members. DJ names (b2b included), per-track performers, and profile data all parse again; profile pages are fetched from `/artist/{slug}/tracklists.html`, and the renamed profile sections ("Member Of Projects", "Project Members") are recognised alongside their legacy names. A plain `identify` pass over an affected library restores the cleared tags (no `--regenerate` needed) and rewrites embedded `CRATEDIGGER_ALBUMARTIST_SLUGS` in the new hyphenated form.

### Added

- New structural canaries: a Cloudflare Turnstile challenge interstitial is now detected by name (it carries a real `<h1>`, so the old h1-presence probe passed on a page with no data), and tracklist pages missing artist anchors in the h1 or in track rows now log a WARNING instead of silently draining artist tags on re-identify.

## [0.31.2] - 2026-07-22

### Fixed

- CrateDigger no longer embeds cover art into `.webm` files. WebM is a restricted Matroska subset whose specification has no Attachments element, so writing a `cover.jpg`/`cover_land.<ext>` attachment (via `mkvpropedit --add-attachment`) produced an out-of-spec WebM that strict demuxers reject. The `cover` operation now embeds attachments only in `.mkv` files; for `.webm` it strips any image attachments present, self-healing files a previous version already broke on the next `cover` run. WebM cover art is served from the `{stem}-poster.jpg` and `{stem}-thumb.jpg` sidecar files. Tag and chapter writes to `.webm` are unchanged (both are WebM-legal). WebM posters are now stamped at generation time so they no longer regenerate on every run.

## [0.31.1] - 2026-06-27

### Fixed

- Track titles containing `" - "` no longer spill into the performer field. The 1001Tracklists `Artist - Title` parser split on the **last** `" - "`, so a title with its own `" - "` (subtitles, `- Extended Mix`, `- Radio Edit`, `... reimagined`) put the trailing fragment in `CRATEDIGGER_TRACK_TITLE` and left the rest stuck on `CRATEDIGGER_TRACK_PERFORMER` (e.g. `Kölsch ft. Troels Abrahamsen - All that Matters (Symphony of Unity` / `strings reimagined)`). The split now happens on the **first** `" - "`, which is the real artist/title boundary: mashup acts are joined with `" vs. "` (not `" - "`), and 1001Tracklists hyphenated names carry no surrounding spaces, so both stay intact. The three previously divergent split sites (page parse, per-chapter tag map, overlay merge) now share one `split_artist_title` helper. Existing libraries pick this up via the per-chapter self-heal on the next `identify`; affected `.opus` tags refresh on the next TrackSplit run.

## [0.31.0] - 2026-06-25

### Removed

- The `mashup_metadata` config key is removed. Per-component mashup metadata (real artists, genres, and labels) is always harvested from "vs." mashup sub-rows.

## [0.30.2] - 2026-06-25

### Fixed

- Mashup "w/" append now extends the structured single-value chapter tags. When a folded overlay ("w/") track is appended to a chapter, `CRATEDIGGER_TRACK_PERFORMER` and `CRATEDIGGER_TRACK_TITLE` now carry the full mashup (the `vs.`-joined artist and title segments of the chapter title), matching the display title and the `CRATEDIGGER_TRACK_PERFORMER_NAMES`/`_SLUGS` lists. Previously these two tags held only the base track, so the appended component silently disappeared from TrackSplit output. The display title and flat lists are unchanged; only the two single-value tags are corrected.
- Un-ID'd tracks ("ID - ID", "Artist - ID") no longer blank out. The page parser read the track text only from the `itemprop="name"` meta, which 1001Tracklists omits on un-ID'd rows, so those rows parsed to an empty string: an `ID - ID` main shipped with an empty chapter title and a folded un-ID'd overlay produced a dangling `vs.`. The parser now falls back to the visible `span.trackValue` when the meta is absent, so un-ID'd components render faithfully (e.g. `... vs. ID`). Real titles that merely contain the word `ID` (e.g. `Secret ID`, `... ID (Working Title)`) are unaffected.
- `identify` now self-heals stale per-chapter tags without `--regenerate`. The "already done?" check only compared chapter titles and timestamps, so a fix that changes how a `CRATEDIGGER_TRACK_*` value is derived (without changing the visible title) was skipped as up-to-date. A new content-aware check re-derives the per-chapter tags and re-embeds when the embedded values drift, so existing libraries pick up the other fixes here on the next normal `identify` run. (`MUSICBRAINZ_ARTISTIDS`, written by `enrich`, is excluded from the comparison; a standalone `identify` re-embed drops it as before and `enrich` restores it.) The drift check treats disjoint per-chapter UID sets as "cannot compare" so a future sub-second timestamp change cannot make it re-embed on every run.
- Per-artist names in feature credits are no longer duplicated. When two or more artists shared one "ft. A & B" credit on a 1001Tracklists row, every linked artist received the whole combined wrapper text, so `CRATEDIGGER_TRACK_PERFORMER_NAMES` carried entries like `Ne-Yo & Akon|Ne-Yo & Akon` (one per slug, same text). Because `MUSICBRAINZ_ARTISTIDS` is resolved per name and index-aligned to the names list, those featured artists also silently lost their MusicBrainz IDs. The parser now recovers each artist's own name by matching the text immediately before its link against that link's 1001Tracklists slug (e.g. `Play Hard` now yields `David Guetta|Ne-Yo|Akon|MORTEN`), with no language-specific connector list. Primary and remix-credit artists are unchanged, and entries 1001Tracklists registers as a single combined act (e.g. an `A & B pres. C` alias with one slug) are left as-is since they cannot be decomposed. Existing libraries pick this up via the per-chapter self-heal on the next `identify`, then `enrich` realigns the MBIDs.

## [0.30.1] - 2026-06-25

### Fixed

- Tracklists with two video sources but a single shared timeline no longer skip with "no chapters parsed". A 1001Tracklists page can list two YouTube sources (two ytPlayer blocks) while its track list is a single timeline with no "Player N" markers. `identify` treated the two sources as separate timelines, scoped the body to the matched source, found nothing, and skipped. It now scopes by source only when the body is actually partitioned by "Player N" markers, and chapters the full timeline otherwise. Genuine multi-timeline tracklists (with "Player N" markers) are unchanged. Affected sets re-chapter on the next `identify` run.

## [0.30.0] - 2026-06-25

### Added

- Layered ("w/") overlay chapters. When a 1001Tracklists tracklist contains "w/" rows (tracks a DJ layers over a currently-playing track), `identify` now handles them explicitly instead of dropping them. An overlay whose timestamp falls more than `overlay_fold_seconds` (default 20) seconds after its host main track starts becomes its own chapter. Overlays that enter within that window, share the exact same second as the host, or have no timestamp at all are folded into the host main track; the resulting chapter title combines both sides as `Artist A vs. Artist B - Title A vs. Title B`. Consecutive distinct overlays cluster together. The `overlay_chapters` config key (default `true`) is the master switch; setting it to `false` restores the previous behaviour where only main-track chapters are written and overlays are ignored.
- Mashup metadata harvest. "vs." mashup chapters now harvest the real per-component artists, genres, and labels from the page's expandable sub-rows instead of carrying a single concatenated artist string and no genre. The per-component artists resolve to MusicBrainz IDs via the normal `chapter_artist_mbids` operation, and the collected genres populate the per-chapter genre tag. The `mashup_metadata` config key (default `true`) controls this harvest; setting it to `false` keeps the old single-value metadata and skips the extra lookups.
- Four new `[tracklists]` config keys:
  - `overlay_chapters` (bool, default `true`): master switch for "w/" overlay chapter handling. Off restores previous behaviour.
  - `overlay_fold_seconds` (int, default `20`): how many seconds after its host main track an overlay must enter to earn its own chapter. `0` makes every timecoded overlay its own chapter; a large value folds everything into the host.
  - `mashup_metadata` (bool, default `true`): harvest per-component artists, genres, and labels from mashup sub-rows.
  - `chapter_title_labels` (bool, default `false`): when `false` (default), the record label is omitted from the visible chapter title; the label still goes to `CRATEDIGGER_TRACK_LABEL`. When `true`, chapter titles keep the trailing `[Label]` as before.

### Changed

- `CRATEDIGGER_TRACK_LABEL` is now a multi-value, `|`-joined, de-duplicated tag. Mashup chapters may carry labels from multiple component tracks; the tag joins them. Previously the tag held only a single value.
- Record labels are no longer written into chapter titles by default. The label moves solely to the `CRATEDIGGER_TRACK_LABEL` tag; chapter titles read as `These Are The Times` rather than `These Are The Times [STMPD]`. Set `chapter_title_labels = true` to restore the label in chapter titles.
- Mashup chapters now populate `CRATEDIGGER_TRACK_PERFORMER_SLUGS`, `CRATEDIGGER_TRACK_PERFORMER_NAMES`, and `CRATEDIGGER_TRACK_GENRE` with real per-component values harvested from the mashup sub-rows. Previously these tags carried one unusable concatenated string and an empty genre.
- Existing libraries re-chapter once on the next `identify` run (chapter titles and counts change); subsequent runs are stable.

## [0.29.0] - 2026-06-24

### Added

- Player-aware multi-source chaptering. Some 1001Tracklists tracklists are cued against more than one source video (shown on the page as "Player 1", "Player 2", and so on), each with its own timeline. `identify` now selects the source that matches your file and embeds only that source's chapters, instead of blending timelines. Selection prefers the YouTube id embedded in the filename, then the stored `CRATEDIGGER_1001TL_YOUTUBE_ID` tag (so a renamed file still resolves the right source), then a match on the file's duration. When no source matches, CrateDigger writes the metadata tags but skips chapters and logs a warning; any existing chapters are left intact. Single-source tracklists are unaffected and continue to chapter the full timeline.
- New `CRATEDIGGER_1001TL_YOUTUBE_ID` tag. Records the YouTube id of the source video a file was chaptered against, written for both single- and multi-source matches. Re-enriching a renamed file (one whose `[youtubeid]` suffix was stripped) uses this tag to keep selecting the correct source.
- YouTube-id-anchored tracklist search. For yt-dlp files, the embedded `[youtubeid]` now drives an exact lookup: CrateDigger queries 1001Tracklists with the YouTube watch-URL, resolving the tracklist(s) linked to that exact video before falling back to filename text search. Multiple hits go to the candidate picker; zero hits fall back to the normal text search.

## [0.28.2] - 2026-06-22

### Internal

- Adopted a Python toolchain: ruff (format + lint), pyright (basic), vulture, and pytest coverage, enforced via pre-commit and CI. GitHub Actions are pinned to commit SHAs with least-privilege permissions. No runtime behavior change.
- Made the optional OpenCV/NumPy import in the frame sampler robust across pyright versions (split into a TYPE_CHECKING view plus a runtime guard), and fixed a stale, CI-skipped frame-sampler test. No runtime behavior change.
- Raised dependency floors to versions already exercised by the test suite and CI: beautifulsoup4 >=4.15.0, numpy >=2.4.6, platformdirs >=4.10.0, requests >=2.34.2, typer >=0.26.7. No runtime behavior change.

## [0.28.1] - 2026-06-22

### Fixed

- Artist and folder posters built from a monochrome (black-and-white) artist image now render the portrait on a neutral gray gradient instead of collapsing to a bare gradient with just the name. The gradient tone is derived from the image's luminance. Previously, any background image with no saturated pixels (a common style for dramatic B/W promos) was dropped entirely. Fully empty or transparent images still fall back to a plain gradient.

## [0.28.0] - 2026-06-15

### Added

- Colorful year folder posters. A year folder's `folder.jpg` now shows the year in a brand-colored rounded-square badge (in the logo/photo slot used by festival and artist posters), with the parent place or artist name as the hero and, for editioned places (e.g. Tomorrowland Winter), the edition below the accent line. Previously a year folder showed only the year as plain text, or got no poster at all.
- Depth-aware per-level folder posters. `enrich` now generates a `folder.jpg` at every folder level of a nested layout (place, year, artist), each typed by its depth, instead of only the deepest folder. The year poster in particular is now produced by the live pipeline for the standard nested layouts.
- Folder-poster regeneration stamp. Each `folder.jpg` carries an embedded `CDFOLDER` stamp (poster type, name, year, edition, version, and a lightweight fingerprint of the background image), reusing the JPEG-comment mechanism set posters already use. Folder posters now regenerate when their content changes, including after a layout change (e.g. switching `place_nested` to `artist_nested`), a `FOLDER_POSTER_VERSION` bump, or when the underlying artwork changes (refreshed DJ artwork, a swapped curated logo), instead of only when the file is missing.

### Changed

- Folder posters are typed by their depth in the layout rather than by the first layout segment. Some existing folder posters change type or content and regenerate once on the next `enrich`; the Kodi sync clears textures for every regenerated folder level.
- The year badge stays legible on light brand colors via a WCAG contrast safeguard (`_darken_for_white_text`), the inverse of the existing accent-contrast helper.
- Set posters on non-Matroska files (e.g. `.mp4`) now carry the same staleness stamp as `.mkv`/`.webm` files and regenerate on metadata changes, instead of only when the sidecar is missing.

## [0.27.1] - 2026-06-13

### Fixed

- Set posters now build their artist lines from the billed per-act 1001TL list instead of string-splitting the joined name, so an act whose own name contains a separator is no longer mis-split. A single act such as "Above & Beyond" stays on one line, and a duo inside a B2B such as "Dimitri Vegas & Like Mike & Martin Garrix" renders as `Dimitri Vegas & Like Mike` / `& Martin Garrix` rather than three broken lines. Genuine back-to-back sets are unchanged, and the poster keeps showing the billed (alias) name, not the resolved canonical. This matches TrackSplit's cover layout. Existing posters regenerate and their covers re-embed on the next enrich run.

## [0.27.0] - 2026-06-12

### Added

- Interactive library browser on the landing page. Visitors can switch the folder layout (`artist_flat`, `place_flat`, `artist_nested`, `place_nested`) and click through real enriched sets to see the per-folder `folder.jpg`, the set poster, and the set's NFO metadata and tracklist. This is a documentation/site change only; CrateDigger's behaviour is unchanged.
- App icons and favicons for the landing page and docs: a split-monogram mark (off-white `C` + coral `D`) on a dark rounded square, wired into the site `<head>` and as the MkDocs favicon and header logo.

### Changed

- Refreshed the showcase artwork (README gallery, landing-page hero and gallery, hero and social banners) from the current poster pipeline. The galleries now show all three folder-poster layouts (festival, artist, year) instead of festival-only examples, and the README version badge was corrected from the stale `v0.15.0`.

## [0.26.0] - 2026-06-12

### Fixed

- Run-summary emails now show the event edition. The email grouped and labelled sets by the bare canonical place (`Dreamstate`, `UMF`), dropping the edition that the rest of the library (Kodi titles, NFOs, folder layout) renders via `Config.get_place_display`. Emails now build the event name the same way `build_display_title` does, folding in the edition for festival/venue/location places (`Dreamstate SoCal`, `Dreamstate Australia`), so different editions of the same festival are labelled and grouped separately. The place name itself was already resolved through `places.json`; only the edition was missing. Concerts/albums (artist-kind places) are unaffected.

### Changed

- The run-summary email step now reports progress on the console instead of working silently. After `organize` or `identify` finishes, building and sending the email can take a while on large imports because it resizes a poster thumbnail for every set (and `identify` re-analyses each updated file first). A transient spinner now shows those phases (re-analysing updated sets, resizing posters with an `i/N` counter, sending), followed by a one-line verdict: `New-sets email -> sent to N recipients` / `Updated-sets email -> ...` on success, or `Email -> send failed (...)` on failure. Runs that send nothing (no changes, no recipients, or the channel disabled) stay silent in normal mode, matching the previous behaviour. The spinner follows the standard suppression rules (hidden when output is piped or under `--quiet` / `--verbose` / `--debug`); the verdict still prints.

## [0.25.0] - 2026-06-12

### Fixed

- Headline DJs that were identified after their folder's last enrich, or whose set resolves to a different artist via an alias, now reliably get a per-artist image folder. Enrich warms `cache/artists/<slug>/dj-artwork.jpg` directly from the DJ cache for every cached DJ that has profile artwork, instead of only for the headline artist of files physically present at poster time. This is the create counterpart to the existing artist-cache reconcile step (which only pruned orphan folders, never created the canonical ones); downloads are TTL-gated, so repeat runs stay cheap.

## [0.24.0] - 2026-06-12

### Fixed

- Identified files no longer become invisible to enrichment/organize after an MKV rewrite. CrateDigger now reads metadata with ffprobe, which reads embedded tags reliably regardless of where the Matroska Tags element sits in the file. The previous MediaInfo-based reader did a fast, partial scan that could miss a Tags element relocated late in the file (after an `mkvpropedit` attachment or tag write), silently dropping the embedded `CRATEDIGGER_1001TL_*` tags so the file looked unidentified and fell back to filename parsing. The tags were never lost (ffprobe and mkvextract always read them).
- The filename parser no longer swaps artist and place when re-reading organize's own `YYYY - Artist - Place [stage]` output. The `YYYY - A - B` pattern previously assumed `Festival - Artist` order; it now uses known-place detection (and strips a trailing `[stage]`) to keep the artist and place in the right fields for unidentified files. A filename-parsed festival also now defers to an authoritative 1001Tracklists venue/location tag, so venue sets are not mis-routed as festivals.

### Removed

- MediaInfo is no longer used or required. ffprobe (already required for frame sampling, artwork extraction, and cover embedding) is now the single metadata reader. Removing the MediaInfo fallback also removes a silent-failure path: a partial MediaInfo read could return a non-empty but tagless result, which is the bug above. If ffprobe cannot read a file, CrateDigger now logs a warning instead of degrading quietly. If you inspect an MKV with MediaInfo and the `CRATEDIGGER_*` tags appear missing, that is a MediaInfo display limitation, not missing data; verify with `ffprobe` or `mkvextract` (see the FAQ).

## [0.23.0] - 2026-06-12

### Added

- Editions can now be selected by the scraped event **country** when the festival name does not already carry one. 1001Tracklists names every geographic variant of some festivals the same (every Dreamstate event's source is just "Dreamstate"), so a set's edition was previously unrecoverable from the name alone. Now, if the name yields no edition, the country is matched against the resolved place's editions (by edition name or an edition alias, case-insensitive): a Dreamstate set in Australia lands in the `Australia` edition. The name still wins when it carries an edition (`Tomorrowland Winter` stays `Winter`), and a place's main edition stays editionless when its host country is not an edition (the main `Tomorrowland`, in Belgium, stays `Tomorrowland`). Only country-named editions are matched this way; region or season editions like `SoCal` or `Winter` continue to rely on the name or an alias.

## [0.22.0] - 2026-06-12

### Added

- The set poster is now embedded as the MKV's primary `cover.jpg` attachment (portrait, 1000x1500), so video players such as Plex show a real poster thumbnail instead of a landscape video frame. The original landscape thumbnail is preserved as a second `cover_land.<ext>` attachment (and remains as the `{stem}-thumb.jpg`/`-fanart.jpg` sidecars), following the Matroska cover-art convention. A new `cover` enrichment operation (run automatically after posters, or selectable with `enrich --only cover`) performs the embedding. The embedded cover and the poster sidecar refresh automatically when the poster's inputs or layout change; `--regenerate` re-embeds. Kodi is unaffected (it keeps reading the `{stem}-poster.jpg` sidecar via the NFO). No new MKV tags are introduced.

### Changed

- Genre labels from 1001Tracklists now use a uniform compact-slash spacing. 1001Tracklists emits compound genres with inconsistent spacing around the slash (for example `Melodic House/Techno` next to `Dance / Electro Pop`); these are now normalized to the compact form (`Dance/Electro Pop`, `Minimal/Deep Tech`). Each genre stays a single label (nothing is split into separate genres). The normalization is applied both when genres are scraped (so newly identified sets are written compact) and when they are read back from the `CRATEDIGGER_1001TL_GENRES` tag, so existing sets get the tidied genres in their NFO on the next `enrich`. The embedded `CRATEDIGGER_1001TL_GENRES` tag itself keeps its original spacing until the set is re-identified.

## [0.21.0] - 2026-06-11

### Fixed

- Artist names that contain `&` (for example `Above & Beyond`) or that end in dots (for example `Fred again..`) are no longer truncated. Previously the primary `ARTIST` tag, and the artwork cache directory, could collapse `Above & Beyond` to `Above` and `Fred again..` to `Fred again`. The primary artist is now taken from the canonical 1001Tracklists name resolved via the album-artist slug, so it stays intact. Existing files self-heal: the next `enrich` run re-derives and rewrites the corrected `ARTIST` tag.

### Changed

- The per-artist artwork cache (`cache/artists/`) is now keyed by the canonical 1001Tracklists slug instead of a sanitized display name. This collapses the case, Unicode/mojibake, and truncation duplicate directories that the old sanitizer produced (for example `Afrojack` plus `AFROJACK`, or `Tiesto` plus a mojibake variant) into one deterministic, OS-independent directory per artist. Slugs are read from the `CRATEDIGGER_ALBUMARTIST_SLUGS` tag already written to every identified file. Compatibility note: companion tools that read this cache by directory name (TrackSplit) must resolve artwork by the same slug to keep finding it.
- The artwork cache is reconciled on every `enrich` run: directories that do not match a known artist slug (orphans left by the old display-name keying) are removed, and the canonical slug directories are re-populated in the same run. This keeps `cache/artists/` structurally clean rather than accumulating stale directories.

### Added

- NFO files now list the complete lineup of a group act as `<tag>` entries. The members of a group (for example Jono Grant and Tony McGuinness for Above & Beyond, or all three members of Swedish House Mafia) are captured from the 1001Tracklists "Group Members" section and stored in the DJ cache, so the lineup is complete even when the individual members do not have their own sets in the library. Previously only members who happened to have their own cached profile were listed.

## [0.20.4] - 2026-06-11

### Changed

- Unified the email's tertiary text color (footer tally, event count) with the landing page and docs at `#80809a`, so the house-style "muted" grey is a single value across email, site, and docs. The previous email value and this one both pass WCAG AA; this only removes a tiny inconsistency. The canonical palette is now documented in `site/style.css`, mirrored by `festival_organizer/notify/render.py` and `docs/stylesheets/extra.css`.

## [0.20.3] - 2026-06-11

### Changed

- Each set card in the email now repeats its event/place name (for example, "UMF Miami &middot; 2026 &middot; Mainstage"), so a row is self-describing instead of relying on the event group header above it.

### Fixed

- Email tertiary text (the footer tally and the per-event set count) used a grey, `#555570`, that only reached 2.81:1 contrast against the dark background, below the WCAG AA minimum of 4.5:1. It is now `#7a7a93` (4.84:1), which passes WCAG AA. All other email text was already AA or better.

## [0.20.2] - 2026-06-11

### Changed

- Updated-sets emails (sent after `identify`) now show the set duration next to the chapter count (for example, "41 chapters &middot; 1h 30m"), matching the new-sets emails.
- The email footer is now channel-aware. After `identify` it reads "N updated &middot; M unchanged &middot; K skipped" instead of the organize-only "added / up to date / errors" tally, which always showed zeros on identify runs.
- The entire email background is now dark (a full-width wrapper), not just the content card, so mail clients no longer show light gutters around the message.
- Poster thumbnails in email rows now use a proportional column width instead of a fixed 140px, so they scale with the client width (smaller on phones, full size on desktop) and no longer push the text into a cramped column on mobile (notably Gmail on Android, which ignores media queries).
- The CrateDigger wordmark in the email header now uses the landing-page two-tone logo style (Crate in white, Digger in the accent color).

### Removed

- Emails no longer include the machine hostname (it added little for most readers), and the now-unused host plumbing was removed.

## [0.20.1] - 2026-06-11

### Changed

- The email self-test is now a standalone top-level command, `cratedigger --email-test`, alongside `--check`. It takes no path, does not touch your library, and prints whether the sample was sent (and to whom) or why it failed. Previously this was an `organize --email-test` flag, which forced you to pass a library path and trigger a run just to send a test message.

### Removed

- The `--email-test` flag on the `organize` command (replaced by the top-level `cratedigger --email-test`).

## [0.20.0] - 2026-06-11

### Added

- Run-summary emails. CrateDigger can send a styled HTML email at the end of a run, with inline poster thumbnails, so you can see what changed in your library at a glance. There are three independent channels, each with its own on/off switch and recipient list:
  - New sets: sent after an `organize` run when one or more sets were newly added to the library.
  - Updated sets: sent after an `identify` run when chapters were added or changed on one or more sets.
  - Update reminder: sent when a newer CrateDigger release is available, throttled to once per version so you are not nagged on every run. It is suppressed when a content email already went out that run, since that email carries the same update banner.

  Emails are sent only when there is something to report; a run that changes nothing sends nothing. Each email is multipart HTML with a plain-text fallback, and poster thumbnails are embedded inline (no external hosting). Very large runs are capped so a bulk first import cannot produce an oversized message.
- Email configuration. A new `[email]` section in `config.toml` holds the shared SMTP settings (`smtp_host`, `smtp_port`, `smtp_security`, `smtp_user`, `smtp_password`, `from_address`, `thumbnail_width`) plus per-channel `[email.new_sets]`, `[email.updated_sets]`, and `[email.update_reminder]` tables with `enabled` and `to`. The SMTP password can be supplied via the `CRATEDIGGER_SMTP_PASSWORD` environment variable instead of the file. Sending uses the Python standard library, so no new dependencies are required. See the Email notifications section in the configuration docs for setup.
- New CLI options. `organize` gains `--email` / `--no-email` (force or suppress the new-sets email for this run, overriding config) and `--email-test` (send a sample email to verify SMTP and rendering, then continue). `identify` gains `--email` / `--no-email` (force or suppress the updated-sets email).

## [0.19.9] - 2026-06-02

### Changed

- Example places file: added Laroc Club (Sao Paulo) with brand color. Updated file comment to reflect that the file covers festivals, clubs, and venues.

## [0.19.8] - 2026-05-31

### Fixed

- Search scoring: removed DJ cache (+25) and source cache (+20) bonuses that distorted rankings. These bonuses were applied to content score before the duration multiplier, amplifying them up to 1.5x. When a cached DJ name appeared in a wrong result but not in the correct one (e.g. searching for Cosmic Gate, Peggy Gou ranked first because she was cached), the amplified bonus flipped the ordering. Keyword matching and duration matching are the real relevance signals; the cache bonuses added noise at festival events where every result mentions known DJs.

## [0.19.7] - 2026-05-26

### Changed

- Poster hero text: removed accent-colored stroke outline. Plain white text is cleaner at thumbnail sizes.
- Set poster: long single-artist names (e.g. "Swedish House Mafia") now word-wrap at a balanced boundary instead of shrinking to fit on one line. Album posters keep single-line auto-fit to avoid colliding with the centered artist image.

### Fixed

- Per-chapter TITLE tag renamed to CRATEDIGGER_TRACK_TITLE. VLC and MediaInfo flatten the last chapter's TTV=30 TITLE into the file-level display, overriding the set title (e.g. showing "Sunrise (Here I Am) (Tiesto Remix)" instead of "Tiesto @ circuitGROUNDS, EDC Las Vegas"). Same class of bug previously fixed for PERFORMER/LABEL/GENRE. Existing files self-heal on next `identify` run.

## [0.19.5] - 2026-05-19

### Fixed

- Search scoring: alias-expanded festival names (e.g. "EDC" expanded to "Electric Daisy Carnival") no longer create phantom keywords that dilute match ratios. The scoring engine now detects multi-word alias values in queries and matches them bidirectionally against result titles (both the abbreviation and full name). This fixes cases where the wrong artist ranked first because 3 unmatchable keywords skewed the keyword ratio.
- Search filtering: queries containing alias-expanded festival names now correctly trigger the stricter event-context filter, removing low-relevance results that only match a single generic keyword.

## [0.19.4] - 2026-05-17

### Fixed

- Kodi sync: clear folder.jpg texture cache when album posters change. Previously only per-video artwork was cleared; folder-level posters stayed stale.
- Kodi sync: suppress debug logging for high-volume texture operations (GetTextures, RemoveTexture). Reduces debug log from ~2200 to ~200 lines for a typical run.

## [0.19.3] - 2026-05-17

### Fixed

- Kodi sync: texture cache clearing now only runs for items where artwork actually changed (art, posters, fanart, folder.jpg). Items with only NFO updates skip the texture lookup/delete calls.

## [0.19.2] - 2026-05-17

### Fixed

- Kodi sync: throttle refresh calls (100ms between each) and add phase delays to prevent Kodi crashes during large batch updates.
- Kodi sync: hard-delete texture cache entries for changed artwork before refreshing, so Kodi displays updated posters immediately instead of showing stale cached images.

## [0.19.1] - 2026-05-17

### Fixed

- Set poster: venue line no longer duplicates the festival name when both are identical (e.g. club venues like [UNVRS] Ibiza).

## [0.19.0] - 2026-05-17

### Changed

- Poster layout harmonized across set posters, album festival posters, and album artist posters for visual consistency.
- Hero text on all poster types now uses accent color stroke outline instead of drop shadow.
- Hero auto-fit range unified to 130-50px across all poster types (was 110-50 for set, 130-60 for album).
- Letter spacing cap unified to 14px across all poster types (was 8 for set, 14 for album).
- Accent line glow radius unified to 16 across all poster types (was 14 for set).
- Padding from accent line unified to 30px in both directions (was 28px above).
- Below-line text uses a two-tier hierarchy: tier 1 (festival name or edition) is bold 68-36px in accent color; tier 2 (year, stage, venue) is semilight 62-28px auto-fit.
- Festival album poster edition text moved from above the accent line to below it, rendered in bold at accent color.

## [0.18.4] - 2026-05-14

### Added

- Add [UNVRS] Ibiza venue to `places.example.json`.

### Fixed

- Search scoring: all-caps artist names in mixed-case queries (like "MARTIN GARRIX Americas Tour") are now matched as keywords instead of being misclassified as abbreviations. Also fixes post-expansion queries where alias substitution introduced mixed case.
- Search scoring: raised the all-keyword-match bonus and keyword score cap so that a correct result with good duration and year match reliably reaches the "+" confidence band.

## [0.18.3] - 2026-05-12

### Added

- `cratedigger --check` now shows the log directory path and file count.

### Changed

- Bug report issue template asks for the automatic log file instead of `--debug` output.
- Kodi integration docs point at the per-run log file instead of suggesting `--debug`.

## [0.18.2] - 2026-05-12

### Fixed

- `identify` search: strip "LIVE FROM" from search queries. This YouTube title pattern polluted 1001TL search results, causing files like "FISHER LIVE FROM EDC LAS VEGAS 2025" to miss the correct tracklist match.

### Dependencies

- Bump minimum `opencv-python-headless` to >=4.13.0.92
- Bump minimum `typer` to >=0.25.1
- Bump minimum `platformdirs` to >=4.9.6

## [0.18.1] - 2026-05-08

### Added

- Per-file attribution in log files: each log record now includes `[filename.mkv]` when a file is being processed, making batch-run logs easier to read.
- `CRATEDIGGER_LOG_LEVEL` environment variable overrides the console log level without affecting the log file. Accepts standard Python level names (`DEBUG`, `INFO`, `WARNING`, `ERROR`). Invalid values fall back to the flag-derived default.

### Fixed

- Third-party loggers (`urllib3`, `PIL`) pinned to INFO so their DEBUG output no longer floods the log file.
- FAQ sync troubleshooting now points at the log file instead of suggesting `--debug`.

## [0.18.0] - 2026-05-08

### Added

- NFO staleness detection: `enrich` now regenerates `.nfo` files when the underlying metadata has changed, not only when the file is missing. Covers changes to artists, genres, stage, edition, title, DJ cache group members, and config display names. The original `dateadded` timestamp is preserved on regeneration so Kodi's "date added" sorting stays correct. Use `--enrich-force` to regenerate unconditionally as before.

### Changed

- `generate_nfo` refactored: XML building extracted into `generate_nfo_xml()` which returns the XML string without writing to disk, enabling in-memory content comparison.

## [0.17.9] - 2026-05-08

### Fixed

- User-facing guidance warnings (legacy paths, source checkout, legacy library config) reverted to readable prose. Structured key=value format is for diagnostic events; actionable warnings that tell the user what to do need to be human-readable.

## [0.17.8] - 2026-05-08

### Changed

- All remaining freeform log messages across the entire codebase now use structured `subsystem.event: key=value` format. Covers 82 messages across 19 modules (artwork, config, embed_tags, executor, frame_sampler, kodi, library, log, metadata, mkv_tags, nfo, operations, paths, poster, scanner, tracklists/api, tracklists/cli_handler, tracklists/dj_cache, update_check).

## [0.17.7] - 2026-05-08

### Changed

- All debug logging in `fanart.py` now uses structured `fanart.*: key=value` format, completing the structured logging migration started in 0.15.1.
- Removed per-artist MBID cache hit log lines. Positive cache hits produced thousands of lines per run with no diagnostic value. Negative hits and override hits are preserved.
- MBIDCache and ArtistMbidOverrides are now shared across FanartOperation, ChapterArtistMbidsOperation, and AlbumArtistMbidsOperation, eliminating hundreds of redundant cache loads per run.
- Pipeline runner now emits a per-file operation summary (`enrich.file: file=... nfo=skipped art=done ...`) so the debug log can answer "what happened to each file?"
- Migrated remaining freeform debug messages in `operations.py` and `cli.py` (Kodi sync, enrich artwork/poster events) to structured format.

## [0.17.6] - 2026-05-08

### Changed

- Identify verdict is now always "updated" when writing to a file. Previously it showed "done" for first-time embeds and "updated" for tag-only changes, which was inconsistent when chapter counts changed.

### Fixed

- Tracklist page canary no longer warns on pages without `@` in the h1 (aftermovies, compilations, radio shows). Now only flags when the h1 element is entirely missing.

## [0.17.5] - 2026-05-08

### Added

- Chapters are now supplemented from HTML-parsed mashup main rows when the export API omits them. Mashup transitions that previously created gaps in the chapter timeline (e.g. "Offshore vs. Greyhound vs. Fine Day vs. Touch Me" on the SHM @ Ultra set) now appear as chapters with full per-chapter metadata.

## [0.17.4] - 2026-05-08

### Fixed

- Mashup rows with valid cue timestamps are no longer silently dropped during tracklist parsing. Previously, rows with the `con` CSS class were rejected regardless of their cue position, causing gaps in the chapter timeline for mashup-heavy sets.

## [0.17.3] - 2026-05-07

### Fixed

- DJ cache is now loaded once per run for organize/enrich (same fix as 0.17.1 for identify). Previously the organize flow constructed a separate `DjCache` instance.

### Changed

- Organize template strings are now logged once at startup (`organize.templates`) instead of repeating on every file. Per-file `organize.template` events are slimmer and include `place_kind`.
- New `organize.target` event in dry-run mode shows source vs target path comparison with match status.
- New `organize.action` event after file operations shows what actually happened (rename/copy/move).
- `organize.is_needed` now logs in all code paths (previously only when output_root was set).
- Sidecar log event migrated to structured `organize.sidecar` format.

## [0.17.2] - 2026-05-07

### Fixed

- Skip Title tag parsing for identified files. Removes noisy `parsers.filename_fallback` debug lines that fired on every identified file (the Title tag contains a chapter title, not a parseable filename).
- `analyzer.result` and `classifier.result` log events now include `file=` so you can tell which file they refer to.

### Changed

- New `identify.genres` log event shows the final genre list written to the file, including how many survived frequency capping vs. how many were scraped (`written=5 scraped=13 source=frequency`).

## [0.17.1] - 2026-05-07

### Fixed

- DJ cache is now loaded once per run instead of three times. `Config` owns a single lazy `DjCache` instance shared by `artist_aliases`, `artist_groups`, and the identify session.

### Changed

- All remaining freeform debug/info log events migrated to structured `command.event: key=value` format across `config.*`, `dj_cache.*`, `source_cache.*`, `analyzer.*`, `classifier.*`, `parsers.*`, `embed_tags.*`, `subprocess.*`, and `tags.write`. Every DEBUG/INFO event in the identify flow is now greppable by prefix.

## [0.17.0] - 2026-05-07

### Changed

- The `Tagged:` metadata line in identify output is now aligned with the filename column instead of flush-left.
- Log files are now per-command (`identify-2026-05-07T13-44-01-a3f2.log`) instead of a single rotating `cratedigger.log`. Each CLI invocation writes its own file, so concurrent runs never conflict. Files older than 7 days are deleted automatically at startup. Writes are buffered for efficiency.
- The identify command now emits structured debug/info events at every decision point: stored URL reuse, search queries, auto-select scoring, chapter comparison, tag updates, self-heal triggers, and skip reasons. All events use the `identify.*` prefix and `key=value` format for grepability.
- All freeform log events in `api.py` and `chapters.py` migrated to structured `identify.*`, `session.*`, and `chapters.*` format.

## [0.16.1] - 2026-05-07

### Fixed

- Standalone venue events (no linked festival) no longer produce a duplicated venue name in the filename. For example, `2026 - FISHER - Bay Oval Park [Bay Oval Park].mkv` is now `2026 - FISHER - Bay Oval Park.mkv`. The same duplication was present in the embedded MKV `TITLE` and `SYNOPSIS` tags; both are fixed.
- Re-identifying a file with a different tracklist now clears tags from the prior identification that no longer apply. Previously, tags such as `FESTIVAL`, `VENUE`, `STAGE`, `COUNTRY`, and `GENRES` from the old tracklist would persist alongside the new data. Every managed 1001TL tag is now explicitly set or cleared on each identification.

### Changed

- The inline tag-building block in `embed_chapters()` is extracted into a standalone `build_1001tl_tags()` function. The identify command's verify path uses the same function, so dry-run output accurately reflects both tag additions and tag clearings.

## [0.16.0] - 2026-05-07

Verdict output redesign across all three commands. The organize output now shows a from/to layout with color-highlighted changes, and up-to-date files use a compact single-line format across identify, organize, and enrich.

### Changed

- Organize preview and done verdicts now show a two-line from/to block: line 1 shows the source path, line 2 shows the target path. The target folder is bold orange when it differs from the source, and only the changed segments of the target filename are highlighted. Previously the output showed a single detail line with just the target path or "would copy/rename/move to" prefix.
- Up-to-date verdicts across all commands are now a single compact line with no detail. Previously identify showed "N chapters", enrich showed "all up to date" or verbose skip reasons, and organize showed "already at target" on a second line.
- Counter index is right-aligned within the total width: `[ 1/86]` instead of `[1/86]`. Filenames now start at the same column regardless of the current file number.
- Source paths in organize output include folder context. Files at the library root show `./` as the folder prefix; files outside the library show the bare filename.

### Removed

- The `_organize_detail()` helper in `progress.py` and its test file `tests/test_organize_detail.py`. Replaced by `organize_verdict()` in `console.py`.

## [0.15.1] - 2026-05-05

### Fixed

- Organize dry-run and live-run now correctly show "up-to-date" on Windows when the typed path prefix differs in case from the resolved library path (e.g., `e:\Data\Festivals\Video` vs `E:\Data\Festivals\Video`). Directory-case renames within the library (e.g., `Alok` to `ALOK`) are still detected.

### Changed

- Subprocess debug logging no longer emits a line for every successful invocation. Only failures (non-zero exit, timeout, spawn error) are logged. This removes roughly 60% of `--debug` output noise.
- New structured debug events for the organize flow: `organize.resolve` (startup), `organize.template` (per-file template rendering), `organize.target` (per-file path comparison), `organize.is_needed` (per-file operation decision). All use `command.event: key=value` format for grepability.

## [0.15.0] - 2026-04-26

Place routing replaces festival-only routing with a full `festival → venue → location → artist` chain. Sets that previously had no linked festival were silently routed by artist; they now file under their venue or location name. All festival-specific API surface, config keys, template tokens, and layout names are removed in this release; the place-named equivalents replace them directly.

### Migration

On first run after upgrade, CrateDigger automatically copies your existing `festivals.json` to `places.json` and copies user-global `.cratedigger/festivals/<name>/` curated logo directories to `.cratedigger/places/<name>/`. The legacy files and directories stay in place so you can roll back to 0.14.x without losing data; delete them once you have verified the new locations work.

The `default_layout` value in your `config.toml` is also rewritten automatically: `festival_flat` becomes `place_flat` and `festival_nested` becomes `place_nested` at load time.

Everything else listed in the Removed section below requires a manual update. There are no runtime aliases or deprecation warnings for those items; they are gone.

### Added

- `places.json` curated registry replaces `festivals.json` as the primary file. It uses the same schema (aliases, color, editions, and so on) and extends the domain to cover festivals, clubs, permanent venues, residencies, and any other named branded entity that hosts DJ sets. `festivals.json` is still loaded as a fallback while the deprecation window is open.
- `{place}` template token for routing. The token resolves to the canonical name derived from `mf.place` and works identically to `{festival}` for festival-routed sets. For venue- or location-routed sets it carries the canonical venue or location name.
- `place_flat` and `place_nested` layouts replace `festival_flat` and `festival_nested`. They behave identically and accept the same sub-options; only the key name changes.
- `place_background_priority` config setting replaces `festival_background_priority`. Controls the order of artwork sources used for poster backgrounds when routing by place.
- `unknown_place` fallback config value replaces `unknown_festival`. Used as the folder name when a set cannot be matched to any known place.
- `mf.place` MediaFile field carrying the canonical place name as resolved by the full routing chain.
- `mf.place_kind` MediaFile field carrying one of `festival`, `venue`, `location`, or `artist`, indicating which tier of the routing chain was authoritative for this set.
- `mf.venue_full` MediaFile field carrying the raw 1001TL venue text as scraped, mirroring the existing `mf.festival_full` field for festivals.
- `.cratedigger/places/<name>/<edition>/` curated assets directory replaces `.cratedigger/festivals/<name>/<edition>/`. The old path is checked as a fallback while the deprecation window is open.
- Real artist poster when no festival, venue, or location information is available. Previously these sets received a gradient image with the artist name rendered on it. They now receive a proper artist portrait sourced through the same `dj_artwork` then `fanart_tv` chain used by `artist_flat` and `artist_nested` layouts, falling back to the gradient only when no artwork can be fetched.

### Changed

- Sets without a 1001Tracklists festival now route by venue or location instead of by artist. The full chain is `festival → venue → location → artist`. A set recorded at "Alexandra Palace" with no linked festival now files under `Alexandra Palace/` (or the equivalent under the configured layout) rather than inside the performing artist's folder.
- Poster hero text always matches the folder name. Previously a venue-routed set could produce a folder named after the venue while the poster title showed the artist name. Both now show the same canonical place name.
- `mf.venue` now carries the alias-resolved canonical venue name. The raw 1001TL venue text moves to `mf.venue_full`. This mirrors the existing `mf.festival` / `mf.festival_full` split and means alias-resolved names appear consistently in folder paths, poster text, and metadata fields.
- The `LOCATION` embedded MKV tag now carries the best available raw venue text (`festival_full`, `venue_full`, or location string) rather than a mix of canonical and raw values. The tag is an archival record of where the set was performed; canonical names appear in folder paths and poster text.
- `build_display_title` (used for the Kodi browse-view title and the embedded MKV `TITLE` tag) now reads `mf.place` instead of `mf.festival`. Venue and location-routed sets that previously rendered as just the artist name now render as `Artist @ Place` (or `Artist @ Stage, Place` when a stage is set), matching what the folder routing already does.

### Removed (breaking, but auto-migrated where possible)

The festival-named API surface and config keys are removed. Auto-migration covers the on-disk data files transparently:

- `festivals.json` is copied to `places.json` on first run; legacy file retained for rollback.
- `.cratedigger/festivals/<name>/` curated logo subdirectories are copied to `.cratedigger/places/<name>/` on first run; legacy directories retained.
- `default_layout = "festival_flat"` (or `festival_nested`) in your `config.toml` is rewritten to the place-named equivalent at load time.

Manual updates required if your `config.toml` or external code uses any of:

- `[layouts.festival_flat]` / `[layouts.festival_nested]` table headers for custom layout definitions. Rename to `[layouts.place_flat]` or a user-chosen name.
- `{festival}` template token in custom layouts. Replace with `{place}`.
- TOML keys: `[festival_aliases]`, `[festival_config]`, `festival_background_priority`, `unknown_festival`. Use `[place_aliases]`, `[place_config]`, `place_background_priority`, `unknown_place`.
- `Config.festival_aliases` / `festival_config` / `resolve_festival_alias` / `resolve_festival_with_edition` / `get_festival_display` / `known_festivals` in external Python code. Use the `place_*` equivalents.
- Library-local `<library>/.cratedigger/festivals/` directories (NOT auto-migrated). Rename to `<library>/.cratedigger/places/`.

## [0.14.6] - 2026-05-05

### Fixed

- `organize` now shows the full relative target path in both dry-run previews and live verdicts. Previously, when only the folder changed (the common case for in-place organize with well-named files), the detail line showed just the folder with a trailing slash (e.g., `would rename to AMF/`), which made it look like the filename was being lost. The detail now always includes the filename (e.g., `would rename to AMF/2024 - Marlon Hoffstadt - AMF.mkv`).

### Added

- Coachella festival aliases and brand color.

## [0.14.5] - 2026-04-25

### Changed

- `cratedigger --version` now performs a live check against GitHub Releases on every invocation, ignoring the cached freshness window. Output is one of three states: a single `cratedigger X.Y.Z` line followed by `(latest)` when current; the existing two-line stale notice when a newer release is available; or just the version line when the network call fails or the check is suppressed via `CRATEDIGGER_NO_UPDATE_CHECK=1`. Suppression by non-TTY output no longer applies on `--version`, since explicit invocation overrides the implicit-suppression rule.
- `cratedigger --check` adds a new `Update status` row reporting the same freshness state, sitting between the `Credentials` and `Python packages` sections. A newer release counts as a warning in the summary; failed or suppressed checks show as informational and do not affect the count.
- `cratedigger --version` and `--check` now contribute to the rotating log file. The seven tool-version subprocess probes from `--check` and the GitHub Releases HTTP call from both paths now leave DEBUG records that can be attached to bug reports. Previously these flags were Typer eager callbacks and exited before `setup_logging` ran, so their activity was never captured.
- `cratedigger --check` no longer reports spurious warnings for genuinely optional items. `cv2/numpy`, `artists.json`, and `artist_mbids.json` now display with the dim `~` (informational) marker instead of the yellow `!` (warning) marker, and do not increment the warnings counter. A clean install with required tools and configured 1001TL credentials reports `All checks passed.` instead of `3 warnings.`. The `!` marker is now reserved for missing items that meaningfully degrade a core workflow (`config.toml`, `festivals.json`, missing 1001TL credentials).

### Performance

- `Config.artist_aliases` and `Config.artist_groups` now cache their result for the lifetime of each `Config` instance. Previously the underlying `DjCache` was re-instantiated on every property access, reading `dj_cache.json` from disk and emitting a duplicate `Loaded DJ cache` DEBUG line each time. During analyse, this fired up to eight times per file, flooding the rotating log with duplicates and degrading per-file throughput. One DJ cache load per process now.

## [0.14.4] - 2026-04-24

### Fixed

- `identify` rate limiting now delivers what the 0.13.1 "smart throttle" patch promised. The pacing was previously re-armed after every 1001Tracklists request, so time you spent in the interactive selection menu never shortened the wait before the next file, and each internal source and DJ fetch inside a single file blocked for the full `delay_seconds` (5s each by default). Identifying one fresh-cache file with two uncached sources and a handful of DJs could stack up around 30 seconds of silent pauses on top of the network time. The between-files wait now anchors on when the previous file's processing began, so interactive-menu time and per-file API work count against it and a file that already ran longer than `delay_seconds` adds no extra wait at all. Internal pacing inside one file drops to a short fixed 0.5 seconds between consecutive requests, just enough to avoid bursting the server right after a pick. The spinner now shows the real remaining cooldown (for example `Cooling down 2.3s`) instead of always advertising the nominal delay. No config changes; `tracklists.delay_seconds` and `--delay` keep their between-files meaning.

## [0.14.3] - 2026-04-24

### Added

- Startup WARNING when the resolved data directory looks like a CrateDigger source checkout. If you clone the repository into `~/CrateDigger/` on Linux (or the equivalent platform default), that folder doubles as the default data directory, which means any test files you drop at the repo root can be silently read as curated user data. CrateDigger now detects this condition by checking for a `pyproject.toml` whose `[project].name` is `cratedigger` and emits a single WARNING naming the path and recommending you set `CRATEDIGGER_DATA_DIR` to a dedicated folder. The check is skipped when `CRATEDIGGER_DATA_DIR` is already set.

### Changed

- The legacy-path WARNING (present since 0.14.0, fired when `~/.cratedigger/` or `~/.1001tl-cookies.json` still exist) now fires at most once per day. A stamp file at `~/.local/state/CrateDigger/legacy-warning.stamp` (or the platform equivalent) records the date of the last warning; subsequent runs on the same day are silent. Previously, a bulk session running several subcommands in sequence would emit the same warning block once per subcommand. The warning itself is unchanged; only the repeat suppression is new.

### Fixed

- Interactive selection during `identify` now shows the filename and search query above the results table, and the "Use stored?" prompt shows the filename above the stored URL. The 0.13.0 StepProgress refactor replaced the per-file `[i/N] filename` header with a transient spinner that is stopped before any interactive prompt opens, so you were left picking between candidates with no indication of which file the prompt was for or what query produced the results. Both prompts now print a `[i/N] filename` line (and, for search, a `Query:` line with the expanded search string) before the existing content. No other behavior changes.

## [0.14.2] - 2026-04-24

### Fixed

- Metadata extraction no longer reads a chapter-scoped `TITLE` when the underlying MKV carries both chapter and global `TITLE` tags. MediaInfo flattens multi-scope `TITLE` into `General.Title` by picking the last per-chapter value, which for identified files (festival sets with per-track chapter tags) meant the analyzer received a track title where it expected the set title. The `TITLE` field is now read scope-aware via `mkvextract`, preferring the global (`TargetTypeValue=50`) value. Files with no Matroska tags at all keep their `SegmentInfo.Title` (for example, yt-dlp downloads), and non-MKV formats are unaffected. The bug was masked on identified files by the 1001Tracklists layer overriding the artist field, but would have produced a junk artist on any MKV with chapter `TITLE` tags and no 1001TL tags.

### Changed

- The rotating log file introduced in 0.14.0 now captures a complete post-mortem trail. Every subprocess invocation (mediainfo, ffprobe, mkvextract, mkvpropedit) logs its command line and, on non-zero exit, a tail of stderr. Silent retry loops in the 1001Tracklists client (429 rate limit, 502/503/504 transient, network errors) and the fanart.tv client now log each retry with reason and wait duration. The `enrich` tag-write step logs a one-line diff (`+added -removed ~changed`) per file. Previously-silent failure branches in `nfo`, `executor`, `parsers`, `frame_sampler`, and `embed_tags` now leave a WARNING or DEBUG trace. The update-check network and cache paths log their skip or failure reasons. No behavior changes; console output is unchanged.

## [0.14.0] - 2026-04-21

Companion release to [TrackSplit 0.7.0](https://github.com/Rouzax/TrackSplit/releases/tag/v0.7.0), which implements the matching storage layout on the TrackSplit side.

### Added

- `CRATEDIGGER_DATA_DIR` env var now overrides the default data directory (must point at an existing directory). Matches TrackSplit's discovery so both tools agree when set.
- Rotating log file written on every startup: `~/.local/state/CrateDigger/log/cratedigger.log` on Linux, `~/Library/Logs/CrateDigger/cratedigger.log` on macOS, `$env:LOCALAPPDATA\CrateDigger\Logs\cratedigger.log` on Windows. Five rotating files, 5 MB each. Console output is unchanged.
- Startup WARNING on every run while legacy paths remain from before 0.14.0 (`~/.cratedigger/` or `~/.1001tl-cookies.json`). CrateDigger does not migrate files automatically; the warning tells you to move or delete them.
- Startup WARNING on every run while a library still contains a pre-0.14.0 `{library}/.cratedigger/config.json`. The file is no longer read; copy its `default_layout` value into `config.toml` (same directory) or delete it.

### Changed

- Config file is now TOML (`config.toml`) instead of JSON (`config.json`).
- Library-local override at `{library}/.cratedigger/config.toml` is now TOML too. `organize` writes `config.toml` into the library marker folder (previously `config.json`).
- Config and curated data files (`festivals.json`, `artists.json`, `artist_mbids.json`) now live in a visible user folder: `~/CrateDigger/` on Linux and macOS, `Documents\CrateDigger\` on Windows. Previously everything was mixed into `~/.cratedigger/`.
- User-global festival logos moved from `~/.cratedigger/festivals/` to `~/CrateDigger/festivals/` (Linux) or `Documents\CrateDigger\festivals\` (Windows). Library-local `{library}/.cratedigger/festivals/` is unchanged.
- Caches (`mbid_cache.json`, `dj_cache.json`, `source_cache.json`, `update-check.json`, artist artwork) moved to the platform cache directory: `~/.cache/CrateDigger/` on Linux, `~/Library/Caches/CrateDigger/` on macOS, `$env:LOCALAPPDATA\CrateDigger\Cache\` on Windows.
- 1001TL session cookies moved from the rogue `~/.1001tl-cookies.json` in `$HOME` to `~/.local/state/CrateDigger/1001tl-cookies.json` on Linux, `~/Library/Application Support/CrateDigger/1001tl-cookies.json` on macOS, `$env:LOCALAPPDATA\CrateDigger\State\1001tl-cookies.json` on Windows.
- `--check` output updated to show new file locations.
- Warn when a curated data file (`festivals.json`, `artists.json`, or `artist_mbids.json`) exists but fails to parse, instead of silently falling back to defaults. The next candidate path is still tried; if all candidates fail, defaults are used and a WARNING per failed file is emitted.

### Removed

- `~/.cratedigger/` user-global grab-bag folder. The library-local `{library}/.cratedigger/` marker directory created by `organize` is unchanged.
- JSON config loading path. Only TOML is supported from 0.14.0 onward.

## [0.13.4] - 2026-04-21

### Added

- Scraping canary: a structural health check that runs after every 1001Tracklists page fetch and logs a `WARNING` naming the missing selectors when the page is shaped in a way our parsers would silently fail on. Covers the four page types the scraper reads (tracklist detail, search results, DJ profile, source info). Previously, a site HTML change would cause parsers to return empty lists or dicts with no user-visible signal, leading to missing genres, missing event dates, wrong or absent DJ artwork, and empty NFOs; the canary surfaces this the first time it happens so the problem is visible while it is still fresh. One WARNING per unique (page type, missing selector set) pair is emitted per run, so a bulk operation that hits the same breakage across many files does not spam the log; subsequent identical failures log at `DEBUG` instead.

### Changed

- The 1001Tracklists scraping code has been migrated from regex parsing to BeautifulSoup across the board (`_extract_genres`, `_extract_dj_slugs`, `_parse_h1_structure` anchor extraction, `_parse_dj_profile`, `_parse_search_results`, and the inline parser in `fetch_source_info`). This makes parsing robust to cosmetic HTML changes on 1001tracklists.com that the old regex approach was silently fragile to: attribute reordering (`<meta content="X" itemprop="genre">` vs the other order), quote-style variations (single vs double-quoted hrefs), intervening attributes on tags, and false-positive matches against strings embedded in script blocks. No user-visible behavior change in the happy path; existing tags, chapters, artwork, and NFOs still populate from the same fields.
- The tracklist detail page is now parsed into BeautifulSoup once per fetch and the soup is shared across all four downstream parsers (`_parse_tracks`, `_parse_h1_structure`, `_extract_genres`, `_extract_dj_slugs`), replacing three redundant full-page parses per export.

### Removed

- The DEBUG-only `site format may have changed` heuristic in `search()` has been removed. The canary replaces it with a `WARNING` that names the exact missing selector and is visible without `--verbose`.

## [0.13.3] - 2026-04-20

### Added

- `--check` flag on the CLI. Verifies that required external tools (mediainfo, ffprobe, mkvextract, mkvpropedit, mkvmerge), config files, API credentials, and Python packages are present and reachable. Prints a grouped report with per-item status markers and a summary line. Exits non-zero if any required check fails; warnings for optional items do not affect the exit code. Use after a fresh install, after updating configuration, or in CI to validate the environment before a scheduled run.

### Changed

- The release workflow is now triggered manually via `gh workflow run release.yml -f version=X.Y.Z` (or the GitHub UI), replacing the prior commit-message-matched trigger. The workflow still validates `pyproject.toml` and `CHANGELOG.md`, builds, tags, and publishes. The local `scripts/release.sh`, `scripts/git-hooks/pre-push`, and `scripts/setup-hooks.sh` have been removed; they existed to construct and gate a very specific commit-message format that the workflow no longer relies on.

### Fixed

- `identify` now writes `CRATEDIGGER_1001TL_DATE` in more cases. The event date embedded in the h1 of a 1001Tracklists page (for example, the trailing `2025-10-24` in `Martin Garrix & Alesso @ Red Rocks Amphitheatre, United States 2025-10-24`) was being stripped out during parsing but never captured, so files whose search result lacked a "tracklist date" field ended up with no event-date tag. The h1 date now surfaces as a fallback, so downstream commands stop treating the YouTube publish date as the event date. Affected files self-heal on the next `identify` run.
- `identify` summary "Metadata tagged" count now reflects all successfully tagged files, not only those linked to a festival. Previously, standalone club sets, concerts, and other non-festival events were processed and tagged but excluded from the count, so the top-line number was smaller than the total processed even when every file had tracklist metadata embedded. The festival breakdown still only lists festival-linked files.

## [0.13.2] - 2026-04-20

### Fixed

- `enrich` no longer rewrites global tags on every run when no values have changed. `mkvpropedit` strips the `<Targets>` element when writing a `TargetTypeValue=50` block, and a parser bug then treated the resulting Targets-less block as empty, causing `embed_tags` to rewrite the same values on every run.
- `enrich` now folds accumulated duplicate global Tag blocks into one on the next touch. Files affected by the prior re-write loop could carry many copies of `ARTIST`, `TITLE`, `DATE_RELEASED`, and `SYNOPSIS`; these self-heal on the next `enrich` run.

## [0.13.1] - 2026-04-20

### Added

- `--version` flag on the CLI.
- scripts/git-hooks/pre-push hook that gates 'chore: release' commits behind an interactive prompt.
- Startup update notification: prints a notice when a newer GitHub Release is available. Silent in non-interactive contexts; suppressible with CRATEDIGGER_NO_UPDATE_CHECK=1.

## [0.13.0] - 2026-04-19

### Added

- `organize` and `enrich` now emit a two-line verdict block per file: a badge line (`moved`, `copied`, `renamed`, `preview`, `done`, `updated`, `skipped`, `error`) followed by a context detail line showing what changed (destination path, operations applied, elapsed time). The single summary panel at the end breaks down counts by outcome and lists any errored files. This brings `organize` and `enrich` in line with the verdict shape introduced for `identify` in 0.12.7.
- Running `organize --enrich` now emits two verdict blocks per file: one for the file-move or rename, and a second for the enrichment operations. Both summaries are printed side by side at the end so you can see organize and enrich outcomes separately in one run.
- Dry-run mode (`--dry-run`) for `organize` now uses a distinct `preview` badge, making it unambiguous that no files were modified.
- A transient spinner is now shown during `organize` and `enrich` operations in a live terminal. It disables automatically when stdout is piped, or when `--quiet`, `--verbose`, or `--debug` is active.
- New MKV tag `CRATEDIGGER_1001TL_LOCATION` is written by `identify` when the 1001Tracklists page heading carries a plain-text location (for example, "Alexandra Palace London") and no linked festival, venue, or conference source is present. The tag is cleared automatically on re-identify when a more authoritative linked source later appears. `MediaFile.location` exposes the value to downstream commands.
- The `CRATEDIGGER_1001TL_LOCATION` value is now used as a lowest-priority fallback in the embedded MKV `DESCRIPTION` synopsis line, after festival name and venue. Files with no structured venue still receive a readable location line.
- 1001Tracklists "Club" source type is now recognized as a venue. Previously, club entries did not write `CRATEDIGGER_1001TL_VENUE`, did not contribute to country derivation, and left `SOURCE_TYPE` unset. They are now treated consistently with Event Location entries.
- Set posters for concert files (no linked festival) now use the venue or freeform location as the large accent headline instead of the full file title. This avoids redundant or over-long headlines such as "FRED AGAIN.. @ USB002" when the artist name is already shown above. File title remains as a last-resort fallback when no location data is available.

### Changed

- `enrich` summary panel now breaks down the operations applied across all files (poster rebuild, NFO write, tag embed, and so on) in addition to the per-file outcome counts. Operation labels use their display names throughout.
- Kodi sync output now uses `StepProgress` for individual steps and a `library_sync_summary_line` for the final result, matching the consistent progress style used by other commands.
- `CRATEDIGGER_1001TL_COUNTRY` is now populated whenever the page heading carries a recognised country name, including pages with no linked source. Previously the country was only written when no linked source was present.

### Fixed

- Set poster accent headline no longer shows a duplicate venue name in the subline when the venue filled the festival slot via the fallback chain. The subline is suppressed in that case so the venue name appears only once.
- Venue and location values that fill the festival slot are now passed through the festival alias resolver, so user-configured aliases (for example, "Red Rocks Amphitheatre" mapped to "Red Rocks") apply consistently regardless of which tag the value originated from.
- `fanart.tv` MBID lookup warnings are no longer emitted per-file. They are demoted to info level and aggregated into a single count in the summary panel, reducing noise when many files share the same unresolved MBID.

## [0.12.7] - 2026-04-15

### Changed

- `identify` now emits one padded-badge verdict line per file (`done`, `updated`, `up-to-date`, `skipped`, `error`) with a per-file elapsed time, plus a total `Elapsed` row in the summary panel. Previous runs mixed several ad-hoc status phrases into the scrollback; the new shape is consistent and grep-friendly.
- A transient spinner now shows the current step (sign-in, search, fetch, embed, throttle) during blocking operations in a live terminal. The spinner auto-disables when stdout is piped, or when running with `--quiet`, `--verbose`, or `--debug`, so captured logs and CI output stay clean.
- If you had shell scripts grepping old phrases like `Embedded N chapters` or `Up to date`, update them to key off the new verdict badges (`done`, `updated`, `up-to-date`, `skipped`, `error`). The new shape is documented at `docs/commands/identify.md` (section: "What you see when it runs").

### Added

- Summary panel now lists errored files in the `Unmatched` section alongside skipped files, so failures are not lost between runs.

### Fixed

- Interactive selection prompt no longer collides with the next file's output. The `Select (1-N, or 0):` line and the following file's verdict used to be stitched onto one visual line.

## [0.12.0] - 2026-04-14

### Changed

- `organize` now picks the action automatically from the source/output relationship: atomic rename when you organize an existing library (source == output, or source inside output), copy when importing into a separate library, `--move` still opts into moving on import. The old copy-default when `source == output` silently duplicated files; the new behaviour re-organizes in place without duplication.
- Confirmation prompt for re-organizing inside an existing library now clarifies that files will be renamed to match the layout.
- In-place re-organize now follows `folder.jpg` / `fanart.jpg` across a layout or alias change, and cleans up emptied source folders — previously these were orphaned and only the `--move` path ran cleanup.

### Removed

- `--rename-only` flag: the new smart default already picks rename for in-place organize, and `--rename-only` added nothing beyond that intent. Scripts using `--rename-only` will get a Typer error; drop the flag.

### Fixed

- `organize` is now idempotent for identified files: the filename-only `set_title` / `title` fields are no longer parsed from the filename when any `CRATEDIGGER_1001TL_*` tag is present, so the rendered name converges after one pass and subsequent runs skip cleanly.

## [0.9.1] - 2026-04-05

### Added

- NFO files now emit multiple `<artist>` elements for B2B/collaborative sets
- Individual artist `<tag>` elements in NFOs for Kodi smart playlist filtering
- DJ group member expansion in NFO tags via DJ cache reverse-lookup (e.g. a Gaia set tags Armin van Buuren)
- Curated MKV DESCRIPTION tag replacing raw yt-dlp YouTube descriptions with structured metadata (artist, stage, festival, country, source type, edition)
- New MKV tags `CRATEDIGGER_1001TL_COUNTRY` and `CRATEDIGGER_1001TL_SOURCE_TYPE` embedded during chapter writing
- `MediaFile.artists` field carrying the full resolved artist list from pipe-separated 1001TL tag
- `DjCache.derive_group_members()` for group-to-member reverse lookups

## [0.9.0] - 2026-04-03

First public release.

### Added

- Intelligent content classification: automatic detection of festival sets vs concert films
- File organization with four built-in folder layouts (artist_flat, festival_flat, artist_nested, festival_nested)
- Smart filename templates with Sonarr-style collapsing tokens for optional fields
- 1001Tracklists integration: search, match, and embed tracklist metadata and chapter markers
- DJ artwork extraction from 1001Tracklists profiles
- MediaInfo and ffprobe-based metadata extraction and analysis
- Cover art extraction from video files with frame sampling fallback
- fanart.tv integration for HD ClearLOGOs and artist fanart via MusicBrainz lookup
- Professional poster generation: set posters (artist photo + metadata) and album posters (festival logo + gradient)
- Kodi NFO file generation (musicvideo XML standard) with genre, festival, and content-type tags
- Kodi JSON-RPC sync with selective library refresh and automatic path mapping
- MKV tag embedding with safe extract-merge-write workflow
- Festival database with 30+ pre-configured festivals, edition support, and color branding
- Artist database with alias resolution and group definitions
- Configurable at user level (config.toml) and library level
- TTL-based caching for API lookups (MusicBrainz, fanart.tv, 1001Tracklists)
- Rich terminal UI with progress reporting, colored status indicators, and spinners
- Audit command for checking festival logo coverage
