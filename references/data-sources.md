# Data Sources

Check these in order. The first two usually decide the whole card.

## Steam store (try this first)

Commercial Japanese games usually have a Steam release, even when the copy on disk came from somewhere else — and the local shortcut's appid is unrelated to the store appid. Steam publishes a fixed set of library assets per appid at high quality, already composed for Steam's own slots, which beats anything you can crop or upscale.

```bash
python3 scripts/fetch_steam_assets.py --search "<native title>" --out-dir sources
```

### Finding the appid

- `https://store.steampowered.com/api/storesearch/?term=<title>&l=japanese&cc=jp` — returns `items[].id` and `items[].name`.
- Search the **native** title. Romanized titles miss often: a Japanese release searched by its romanized name can return nothing while the original-script title resolves immediately. Try both `l=japanese&cc=jp` and `l=english&cc=us`.
- `https://store.steampowered.com/api/appdetails?appids=<id>&l=japanese` — confirms the title, `type`, developer, release date.
- Check `type` — `game` is what you want. `demo`/`dlc`/`music` appids still serve some assets but the artwork may be a variant, not the main key visual.

### What is available

Assets live at `<host>/<appid>/<filename>` on either host; both serve the same files:

- `https://shared.akamai.steamstatic.com/store_item_assets/steam/apps/<appid>/<file>`
- `https://steamcdn-a.akamaihd.net/steam/apps/<appid>/<file>`

| Filename | Size | Use |
| --- | --- | --- |
| `library_600x900_2x.jpg` | 600x900 | portrait cover — the main card |
| `library_600x900.jpg` | 300x450 | same art, smaller |
| `library_hero.jpg` | 1920x620 | hero banner, exact Steam slot |
| `logo.png` | varies | transparent title logo |
| `capsule_616x353.jpg` | 616x353 | store capsule — **use for capsule/header** |
| `header.jpg` | 460x215 | header fallback |
| `library_header.jpg` | — | published for some apps only |
| `library_capsule.jpg` | — | published for some apps only |

Not every appid publishes every file; `capsule_616x353.jpg` is the one that goes missing on older titles. Treat a 404 as normal and fall through to another source for that slot only.

### Why the capsule needs its own source

Galgame heroes pin one or two characters to each edge with empty background in the middle. A center crop to 920x430 (2.14:1) from a 1920x620 hero therefore cuts heads off, and stretching or mirror-extending the background produces visible seams through the wallpaper pattern. Steam's `capsule_616x353.jpg` is composed for exactly this aspect ratio — cast left, logo right — so scale that instead. Pass it as `--capsule-source`.

## Official game site

Best source when Steam has no release, and the only reliable source of a large transparent logo.

- Find the product page from the developer's **top page**; do not guess URL patterns. Sites routinely reorganise: a plausible-looking `products/<romaji-title>/` path can return 403 while the live path is an unrelated slug. Follow the link from the developer's index instead.
- Note the apex domain may 301 to `www.`; follow redirects.
- Pull `og:image` / `twitter:image` for the key visual, then scan the page for larger page-local art (hero sliders, highlight galleries). OGP images are frequently only 600x315 — useful as a hero fallback, too small for the cover.
- Transparent logos are often small (a few hundred pixels wide). Upscaling 3–4x with Lanczos plus an unsharp mask is acceptable for the 1280x720 logo slot, but check the result visually and do not describe it as native resolution.
- Some sites ship a social-media asset zip containing 1500x500 header art and 400x400 character icons. Worth grepping the download page for `.zip` links.

## Kungal (鲲 Galgame)

- Page pattern `https://www.kungal.com/galgame/<id>`.
- Provides Chinese title/description, developer, release date, cover, screenshots.
- Search is not reachable without login for the API (`/api/galgame` returns 401); scrape the HTML search results or use a search engine with the Japanese title plus `kungal`.
- Preferred fallback for Chinese metadata and extra screenshots.

## VNDB

- Page `https://vndb.org/v<id>`; API `https://api.vndb.org/kana/vn`.
- Filter by title: `{"filters":["search","=","<title>"],"fields":"id,title,alttitle,released,developers{name},image.url,screenshots{url,dims,sexual}"}`.
- Authoritative Japanese title (`alttitle`) and release date; covers are ~500x695 (crop-friendly to 600x900 but softer than Steam's).
- Screenshots are 1920x1080 and make good hero fallbacks.

## Game exe

Always the icon source.

```bash
python3 scripts/extract_exe_icon.py --exe "/games/Game.exe" --out sources/icon.png
```

Pure Python, no `icoutils` needed. It rebuilds an `.ico` from the PE resource directory and writes the largest frame as PNG. If the game folder already has an `.ico` or a `logo.png`, that is fine too — but the exe icon is the one Steam's shortcut would have shown by default, so it reads as "correct".

## Downloading images

- Use a browser User-Agent; several galgame sites 403 bare `curl`/Python requests.
- Save every download under `work/steam_card/<game-slug>/sources/`.
- Verify each file with Pillow (`Image.open`) before using it, and delete HTML error pages or thumbnails under ~300px.

## When nothing works

SteamGridDB has ready-made artwork for most titles, including non-Steam galgames. It is a manual download (needs an API key for the API), so treat it as the last resort after Steam, the official site, Kungal and VNDB.
