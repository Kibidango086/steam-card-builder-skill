#!/usr/bin/env python3
"""Locate Steam's userdata folders and the shortcups file, on any OS.

Works on Linux, Windows and macOS, and also respects a non-default Steam
library root via STEAM_ROOT / --steam-root.

Usage:
    python3 locate_steam.py                 # human-readable report
    python3 locate_steam.py --json          # machine-readable
    python3 locate_steam.py --shortcuts appid -1133187484
    python3 locate_steam.py --shortcuts name "喫茶ステラと死神の蝶"

The report lists each account's userdata directory, whether a shortcuts.vdf
exists there, and every non-Steam shortcut it contains.
"""

import argparse
import json
import os
import sys
from pathlib import Path

try:
    import vdf
except ImportError:
    vdf = None


WINDOWS_CANDIDATES = [
    r"C:\Program Files (x86)\Steam",
    r"C:\Program Files\Steam",
]
MAC_CANDIDATES = ["~/Library/Application Support/Steam"]
LINUX_CANDIDATES = [
    "~/.local/share/Steam",
    "~/.steam/steam",
    "~/.steam/root",
    "~/.var/app/com.valvesoftware.Steam/data/Steam",
]


def candidate_roots():
    roots = []
    env = os.environ.get("STEAM_ROOT")
    if env:
        roots.append(Path(env).expanduser())
    if sys.platform.startswith("win"):
        roots += [Path(p) for p in WINDOWS_CANDIDATES]
    elif sys.platform == "darwin":
        roots += [Path(p).expanduser() for p in MAC_CANDIDATES]
    else:
        roots += [Path(p).expanduser() for p in LINUX_CANDIDATES]
    seen, unique = set(), []
    for root in roots:
        key = str(root).lower()
        if key not in seen:
            seen.add(key)
            unique.append(root)
    return unique


def find_userdata():
    """Return [(root, userdata_dir)] for every steamid folder found.

    Steam often has several symlinked roots pointing at the same install
    (~/.local/share/Steam, ~/.steam/steam, ~/.steam/root on Linux), so resolve
    each one and keep only the first occurrence.
    """
    found = []
    seen_roots = set()
    seen_accounts = set()
    for root in candidate_roots():
        userdata = root / "userdata"
        if not userdata.is_dir():
            continue
        real_root = userdata.resolve()
        if real_root in seen_roots:
            continue
        seen_roots.add(real_root)
        for entry in sorted(userdata.iterdir()):
            if not entry.is_dir():
                continue
            # Skip the anonymous (all-zero) folder unless it is all there is.
            key = (real_root, entry.name)
            if key in seen_accounts:
                continue
            seen_accounts.add(key)
            found.append((root, entry))
    return found


def read_shortcuts(userdata_dir):
    path = userdata_dir / "config" / "shortcuts.vdf"
    if not path.is_file():
        return path, None
    if vdf is None:
        return path, "python module 'vdf' not installed"
    try:
        data = vdf.binary_loads(path.read_bytes())
    except Exception as exc:  # noqa: BLE001 - surface any decode failure verbatim
        return path, f"unreadable: {exc}"
    return path, data.get("shortcuts", {})


def describe(userdata_dir):
    path, shortcuts = read_shortcuts(userdata_dir)
    entry = {
        "userdata": str(userdata_dir),
        "grid": str(userdata_dir / "config" / "grid"),
        "steamgrid": str(userdata_dir / "config" / "steamgrid"),
        "shortcuts_vdf": str(path),
        "shortcuts_vdf_exists": path.is_file(),
        "shortcuts": [],
    }
    if isinstance(shortcuts, str):
        entry["error"] = shortcuts
    elif shortcuts:
        for key, value in sorted(shortcuts.items(), key=lambda kv: str(kv[0])):
            try:
                appid = int(value.get("appid", 0))
            except (TypeError, ValueError):
                appid = None
            entry["shortcuts"].append(
                {
                    "index": key,
                    "appid": appid,
                    "appid_unsigned": appid + (1 << 32) if appid is not None and appid < 0 else appid,
                    "app_name": value.get("AppName"),
                    "exe": value.get("Exe"),
                    "icon": value.get("icon"),
                }
            )
    return entry


def matches(shortcut, appid=None, name=None):
    if appid is not None and shortcut.get("appid") == appid:
        return True
    if name is not None:
        haystack = str(shortcut.get("app_name") or "").casefold()
        if name.casefold() in haystack:
            return True
    return False


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--json", action="store_true", help="Emit JSON")
    parser.add_argument("--shortcuts", choices=["appid", "name"], help="Filter shortcuts")
    parser.add_argument("value", nargs="?", help="appid (int) or name substring")
    args = parser.parse_args()

    accounts = [describe(ud) for _root, ud in find_userdata()]

    if args.shortcuts:
        if args.value is None:
            parser.error("--shortcuts needs a value")
        needle_appid = None
        needle_name = None
        if args.shortcuts == "appid":
            try:
                needle_appid = int(args.value)
            except ValueError:
                parser.error("--shortcuts appid expects an integer")
        else:
            needle_name = args.value
        hits = []
        for account in accounts:
            for shortcut in account["shortcuts"]:
                if matches(shortcut, needle_appid, needle_name):
                    hits.append({"userdata": account["userdata"], **shortcut})
        if args.json:
            print(json.dumps(hits, ensure_ascii=False, indent=2))
        elif not hits:
            print("No matching shortcut. Accounts and shortcuts found:")
            for account in accounts:
                for shortcut in account["shortcuts"]:
                    print(f"  {shortcut['appid']:>12}  {shortcut['app_name']}")
        else:
            for hit in hits:
                print(f"appid        {hit['appid']}  (unsigned {hit['appid_unsigned']})")
                print(f"name         {hit['app_name']}")
                print(f"exe          {hit['exe']}")
                print(f"icon         {hit['icon'] or '(none)'}")
                print(f"userdata     {hit['userdata']}")
                print(f"grid         {hit['userdata']}{os.sep}config{os.sep}grid")
                print(f"shortcuts    {hit['userdata']}{os.sep}config{os.sep}shortcuts.vdf")
        return 0 if hits else 1

    if args.json:
        print(json.dumps(accounts, ensure_ascii=False, indent=2))
        return 0 if accounts else 1

    if not accounts:
        print("No Steam userdata folder found.", file=sys.stderr)
        print("Searched:", file=sys.stderr)
        for root in candidate_roots():
            print(f"  {root}", file=sys.stderr)
        print("Set STEAM_ROOT to override.", file=sys.stderr)
        return 1

    for account in accounts:
        print(f"account  {account['userdata']}")
        print(f"  grid      {account['grid']}")
        if not account["shortcuts_vdf_exists"]:
            print("  shortcuts (no shortcuts.vdf here)")
            continue
        if "error" in account:
            print(f"  shortcuts ERROR: {account['error']}")
            continue
        if not account["shortcuts"]:
            print("  shortcuts (none)")
        for shortcut in account["shortcuts"]:
            print(
                f"  {shortcut['appid']:>12}  {shortcut['app_name']}"
                f"  <- {shortcut['exe']}"
            )
    return 0


if __name__ == "__main__":
    sys.exit(main())
