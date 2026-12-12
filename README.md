# steam-card-builder-skill

An [Agent Skill](https://agentskills.io) that builds and installs a proper Steam library card for a game added as a Steam shortcut: display title, portrait cover, hero banner, transparent logo, and an icon taken from the game executable.

The `-skill` suffix is deliberate — it marks the repo as an installable Agent Skill rather than a standalone tool, so it is obvious where it belongs when scrolling a list of repositories.

Games added through *Add a Non-Steam Game* normally show a blank tile, a name taken from the executable, and no icon. This skill fixes that by writing artwork into Steam's local `config/grid/` folder and updating the shortcut entry — no store access, no game modification.

It follows the Agent Skills specification, so it works in any client that supports skills.

## Install

Clone into your client's skills directory:

```bash
git clone https://github.com/Kibidango086/steam-card-builder-skill.git
```

| Client | Directory |
| --- | --- |
| Alma | `~/.config/alma/skills/steam-card-builder-skill` |
| Claude Code | `~/.claude/skills/steam-card-builder-skill` |
| Others | wherever the client scans for `SKILL.md` |

## Requirements

- Python 3 with Pillow and `vdf`: `python3 -m pip install pillow vdf`
- A local Steam installation (Linux, macOS, or Windows)

Every script checks its own dependencies and prints an actionable message when something is missing.

## What it does

1. `locate_steam.py` finds every Steam account on the machine and lists their non-Steam shortcuts, with the grid folder and VDF path to use.
2. `fetch_steam_assets.py` resolves the game's store appid and **downloads official Steam library artwork** — natively 600x900 and 1920x620. Most commercial Japanese games have a Steam release under a different appid than the local shortcut, and this beats cropping a cover scan.
3. `extract_exe_icon.py` pulls the product icon straight out of the PE resource section (no `icoutils` needed).
4. `build_artwork.py` generates every Steam slot size, with `--capsule-source` for artwork whose characters sit at the edges and would otherwise be decapitated.
5. `steam_control.py` closes and restarts Steam per platform.
6. `sync_steam_grid.py` installs into `config/grid/` under both appid variants, points the shortcut at the icon, and optionally sets the display title.
7. `verify_card.py` checks the installed files and the library cache log, and reports `unknown` rather than a false pass when the log is unreadable.

Each script has `--help`. All of them accept `STEAM_ROOT` to override the Steam install location, and `--json` where a machine-readable result helps.

## References

- [`references/data-sources.md`](references/data-sources.md) — where to get artwork and metadata, and what each source is good for.
- [`references/steam-grid.md`](references/steam-grid.md) — Steam's grid folder layout, filename conventions, appid math, verification, troubleshooting.

## Scope

Built against Japanese visual novels first, since those are the games most often added as non-Steam shortcuts with mismatched artwork, but nothing in the pipeline is genre-specific.
