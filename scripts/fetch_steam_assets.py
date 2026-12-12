#!/usr/bin/env python3
"""Fetch official Steam library artwork for a galgame by its store appid.

Steam publishes a fixed set of library asset filenames per appid. For any game
that also exists on Steam (most commercial galgames do, even when the user
plays a patched local copy) these are the highest-quality source available:
the portrait cover alone is 600x900 at native size, and the hero is the exact
1920x620 Steam slot. Reusing them beats cropping a VNDB cover or screenshot.

Usage:
    python3 fetch_steam_assets.py --appid 1829980 --out-dir sources
    python3 fetch_steam_assets.py --search "喫茶ステラと死神の蝶" --out-dir sources
    python3 fetch_steam_assets.py --search "Cafe Stella" --lang english --out-dir sources

Writes the assets it finds and prints a summary; missing files are reported as
"absent" instead of failing, because Steam does not publish every slot for
every appid (older titles often lack capsule_616x353).
"""

import argparse
import json
import sys
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
)

# host -> path template. The a.akamaihd.net host is the older, still-served
# mirror; shared.akamai.steamstatic.com is what the store API returns today.
CDN_HOSTS = (
    "https://shared.akamai.steamstatic.com/store_item_assets/steam/apps",
    "https://steamcdn-a.akamaihd.net/steam/apps",
)

# filename -> (what it is, role in the Steam card)
ASSETS = {
    "library_600x900_2x.jpg": ("portrait cover", "grid"),
    "library_600x900.jpg": ("portrait cover (300x450)", "grid"),
    "library_hero.jpg": ("library hero", "hero"),
    "logo.png": ("transparent title logo", "logo"),
    "capsule_616x353.jpg": ("store capsule", "capsule"),
    "header.jpg": ("460x215 header", "header"),
    "library_header.jpg": ("library header", "header"),
    "library_capsule.jpg": ("library capsule", "capsule"),
}

LANG_CODES = {"english": "english", "japanese": "japanese", "schinese": "schinese"}


def http_get(url, timeout=30):
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return resp.read()


def http_get_json(url, timeout=30):
    return json.loads(http_get(url, timeout).decode("utf-8"))


def search_appid(term, lang="japanese", cc="jp"):
    """Resolve a title to a store appid via Steam's store search endpoint."""
    query = urllib.parse.urlencode(
        {"term": term, "l": LANG_CODES.get(lang, lang), "cc": cc}
    )
    data = http_get_json(f"https://store.steampowered.com/api/storesearch/?{query}")
    items = data.get("items") or []
    if not items:
        return None, []
    return items[0]["id"], items


def app_details(appid, lang="japanese"):
    query = urllib.parse.urlencode({"appids": appid, "l": LANG_CODES.get(lang, lang)})
    data = http_get_json(f"https://store.steampowered.com/api/appdetails?{query}")
    entry = data.get(str(appid)) or {}
    return entry.get("data") if entry.get("success") else None


def download_asset(appid, filename, out_dir):
    """Try each CDN host; return (path, bytes) or None when absent."""
    for host in CDN_HOSTS:
        url = f"{host}/{appid}/{filename}"
        try:
            blob = http_get(url)
        except urllib.error.HTTPError as exc:
            if exc.code == 404:
                continue
            raise
        except urllib.error.URLError as exc:
            print(f"  network error on {url}: {exc}", file=sys.stderr)
            continue
        if not blob or len(blob) < 512:
            continue
        dest = out_dir / f"steam_{filename}"
        dest.write_bytes(blob)
        return dest, len(blob)
    return None


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--appid", type=int, help="Steam store appid of the game")
    parser.add_argument("--search", help="Title to resolve to an appid")
    parser.add_argument("--lang", default="japanese", help="Language for search/details")
    parser.add_argument("--cc", default="jp", help="Store country for search")
    parser.add_argument("--out-dir", required=True, help="Where to save the images")
    args = parser.parse_args()

    if args.appid is None and not args.search:
        parser.error("provide --appid or --search")

    appid = args.appid
    if appid is None:
        appid, candidates = search_appid(args.search, args.lang, args.cc)
        if appid is None:
            sys.exit(f"No Steam store result for {args.search!r}.")
        if len(candidates) > 1:
            print(f"Search matched {len(candidates)} apps; using the first. Others:")
            for item in candidates[1:]:
                print(f"  {item['id']}  {item['name']}")
        print(f"Resolved {args.search!r} -> appid {appid}")

    details = app_details(appid, args.lang)
    if details:
        print(f"App {appid}: {details.get('name')} ({details.get('type')})")
    else:
        print(f"App {appid}: store details unavailable, trying CDN anyway")

    out_dir = Path(args.out_dir).expanduser()
    out_dir.mkdir(parents=True, exist_ok=True)

    found, absent = [], []
    for filename, (label, role) in ASSETS.items():
        result = download_asset(appid, filename, out_dir)
        if result is None:
            absent.append((filename, label))
        else:
            path, size = result
            found.append((path.name, label, role, size))
            print(f"  ok   {path.name:<28} {label} ({size // 1024} KB)")

    for filename, label in absent:
        print(f"  --   {filename:<28} absent on CDN ({label})")

    if not found:
        sys.exit("No artwork downloaded; this appid may be a demo, DLC, or unlisted app.")

    print(f"\nSaved {len(found)} files to {out_dir}")
    print(
        "Next: use steam_library_600x900_2x.jpg as the cover, "
        "steam_library_hero.jpg as the hero, steam_logo.png as the logo."
    )
    print(
        "Crop the capsule from steam_capsule_616x353.jpg (356x166) rather than "
        "from the hero — the hero pins characters to both edges and loses heads "
        "at capsule aspect ratio."
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
