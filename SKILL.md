---
name: steam-card-builder-skill
description: Build and install a proper Steam library card for a non-Steam game — display title, portrait cover, hero banner, transparent logo, and an icon taken from the game executable. Downloads official Steam artwork when the game has a store release. Use when a shortcut shows a default tile or a placeholder name like "Game.exe", when it shows English box art instead of the original key visual, when it has no icon, when custom grid art is not appearing, or when asked to restyle, replace or repair an existing Steam card. Covers galgames and other non-Steam titles on Linux, macOS and Windows.
license: MIT
compatibility: Requires Python 3 with Pillow and the vdf module. Needs a local Steam installation. Network access is used to download artwork; no Steam store writes.
metadata:
  author: Kibidango086
  version: "2.0"
---

# Steam Card Builder

Build the artwork, then install it into Steam. Each script here does one job and can be run on its own.

## What this does

A game added through *Add a Non-Steam Game* gets a blank tile, a name taken from the executable, and no icon. This skill makes it look like a real purchase: a chosen display title, portrait cover, hero banner, transparent logo, and the executable's own icon.

Everything happens on the local machine. Artwork is written into Steam's `userdata/<steamid>/config/grid/` folder, the shortcut's `letterbox`/`icon`/`AppName` fields are updated in `shortcuts.vdf`, and Steam is restarted so it picks up the change. No store API, no game files touched.

**Two things make it work reliably:**

1. **Steam usually already has the artwork.** Most commercial Japanese games have a Steam release under a *different* appid than the local shortcut. Those library assets are natively 600x900 and 1920x620 — better than anything cropped from a cover scan. Always check this before looking anywhere else.
2. **Every file needs both appid variants.** Steam versions disagree about signed vs unsigned appid filenames, so write both.

## Before you start

Confirm these with the user, because they are the two choices the skill cannot make for them:

- **Display title.** Default suggestion: the original Japanese title, since that is what the game's own key visual and logo say. Any title works.
- **Icon source.** Default suggestion: the game executable's own icon, since that is the "correct" one Steam would have shown.

If the user has no preference and just wants it done, use both defaults and say so.

Then create a work directory. Never write source images directly into Steam's grid folder:

```
work/steam_card_builder/<game-slug>/
  sources/   downloaded artwork and the extracted icon
  out/       generated Steam-sized files
```

## Workflow

### 1. Find the shortcut

```bash
python3 scripts/locate_steam.py
```

This finds every Steam account on the machine (Linux, macOS, Windows, plus a `STEAM_ROOT` override and Flatpak), and prints each account's `grid` folder and shortcuts. Filter directly when you already know what you are looking for:

```bash
python3 scripts/locate_steam.py --shortcuts name "Game Name"
python3 scripts/locate_steam.py --shortcuts appid -1133187484
python3 scripts/locate_steam.py --json
```

If several accounts exist, pick the one whose `shortcuts.vdf` actually contains the game. Record the signed appid; the unsigned counterpart is `signed + 2**32`. Filename rules and appid math are in [references/steam-grid.md](references/steam-grid.md).

### 2. Try Steam's official artwork first

```bash
python3 scripts/fetch_steam_assets.py --search "ゲームの日本語タイトル" --out-dir work/steam_card_builder/<game-slug>/sources
```

It resolves the store appid and downloads every published library asset as `steam_<filename>`. Pass `--appid <id>` when the search resolves the wrong entry (a sequel, demo, or fan release), and `--lang`/`--cc` for a different storefront region.

Search by the **native title**, not the romanized one — `サノバウィッチ` resolves, `Sanoba Witch` does not. If the game has no Steam release at all, skip to step 3.

Absent files are reported, not fatal. `capsule_616x353.jpg` is the one that goes missing on older titles.

**Take the capsule and header from `steam_capsule_616x353.jpg`, not from the hero.** Key visuals pin characters to both edges with empty background between, so a center crop to the 2.14:1 capsule ratio decapitates them. Steam's store capsule is composed for exactly that shape and only needs scaling.

### 3. Fill gaps from other sources

Only for slots Steam cannot provide. Full per-source instructions in [references/data-sources.md](references/data-sources.md).

Priority: official game site > Kungal > VNDB. The executable is always the icon source.

Verify every download with Pillow before using it, and discard HTML error pages and thumbnails under roughly 300px.

### 4. Extract the icon

```bash
python3 scripts/extract_exe_icon.py --exe "/path/to/Game.exe" --out work/steam_card_builder/<game-slug>/sources/icon.png
```

Pure Python PE resource parsing, so `icoutils` is not needed. Writes the largest available frame (usually 256x256) as PNG; add `--also-ico` if you also need an `.ico`.

On macOS the executable may have no icon resources at all. Fall back to a `logo.png` or `.icns` shipped with the game, or ask the user for an image.

### 5. Build the Steam sizes

```bash
python3 scripts/build_artwork.py \
  --cover  work/steam_card_builder/<game-slug>/sources/steam_library_600x900_2x.jpg \
  --hero   work/steam_card_builder/<game-slug>/sources/steam_library_hero.jpg \
  --logo   work/steam_card_builder/<game-slug>/sources/steam_logo.png \
  --icon   work/steam_card_builder/<game-slug>/sources/icon.png \
  --capsule-source work/steam_card_builder/<game-slug>/sources/steam_capsule_616x353.jpg \
  --prefix <short-prefix> \
  --out-dir work/steam_card_builder/<game-slug>/out
```

Outputs 600x900 portrait (+ `p.jpg` alias), 920x430 capsule, 460x215 header (+ legacy `.png`/`_grid.png`), 1920x620 hero under both `_library_hero.jpg` and `_hero.jpg`, 1280x720 logo, and 512x512 icon. Omit `--hero`, `--logo`, `--icon` or `--capsule-source` when a source is unavailable; those files are skipped.

**Always look at the generated capsule and hero before installing them.** A center crop is the default and it fails on any artwork that puts characters at the edges. If heads are cut off, re-run with `--capsule-source` pointed at an image composed for a wide frame.

### 6. Close Steam

`shortcuts.vdf` is rewritten by Steam on exit, so an edit made while it runs is silently lost.

```bash
python3 scripts/steam_control.py stop          # add --force if it will not exit
```

This handles the platform difference: `steam.sh -shutdown` or a plain `steam -shutdown` on Linux, `osascript quit app "Steam"` on macOS, `taskkill` on Windows. It waits and confirms the processes are gone.

### 7. Install

```bash
python3 scripts/sync_steam_grid.py \
  --source-dir work/steam_card_builder/<game-slug>/out \
  --prefix <short-prefix> \
  --grid-dir "<userdata>/config/grid" \
  --shortcuts-vdf "<userdata>/config/shortcuts.vdf" \
  --name "<display title>" \
  --rename
```

Use the `grid` and `shortcuts` paths that `locate_steam.py` printed. The script:

- copies every generated file under both the signed and unsigned appid
- copies the icon to `config/steamgrid/<unsigned>_icon.png`
- points the shortcut's `icon` field at that file
- with `--rename`, also sets `AppName` to the display title

It backs up `shortcuts.vdf` to `.steam-galge-card.bak` and replaces it atomically. Run with `--dry-run` first if you want to see the plan. Without `--shortcuts-vdf` it only copies artwork and leaves the shortcut alone; without `--rename` it only matches by name.

Quote paths — Windows userdata paths and game folders contain spaces routinely.

### 8. Restart and verify

```bash
python3 scripts/steam_control.py start
```

Then confirm the card actually loaded:

```bash
python3 scripts/verify_card.py --appid <signed-appid>
```

It reads `logs/steamui_librarycache.txt` and checks that no `cache miss` line appeared for that appid since the restart, and that every expected grid file exists at a plausible size. Non-zero exit means something is wrong; the script prints which check failed.

Cache log formats differ slightly between Steam versions. If the log is missing or unparseable, the script says so rather than reporting a false pass — in that case verify visually by screenshotting the library.

## Replacing or updating a card

Re-run steps 5–8 with the same appid and prefix. Files are overwritten by name, so nothing stale is left. If you change the prefix, delete the old `{appid}_*` files from the grid folder first, or the client may keep reading the old tile.

Renaming alone still needs the full restart, because `AppName` lives in `shortcuts.vdf`.

## Requirements

- Python 3 with Pillow and `vdf` (`python3 -m pip install pillow vdf`)
- A local Steam installation on the same machine

Both are checked at the start of each script with a clear error message.

## Troubleshooting

Full matrix in [references/steam-grid.md](references/steam-grid.md). The three that catch most people:

- **Artwork in `config/steamgrid/` instead of `config/grid/`** — library art is only read from `grid/`. The `steamgrid/` folder is only used for the shortcut icon.
- **Icon copied but the tile is still generic** — the library icon comes from the `icon` field in `shortcuts.vdf`, not from the grid folder. Use `--shortcuts-vdf`.
- **Changes vanished after restarting Steam** — the VDF was edited while Steam was running.
