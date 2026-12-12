#!/usr/bin/env python3
"""Check that a Steam library card actually installed.

Two independent checks:

1. Every expected grid file exists at a sane size, under both appid variants.
2. The library cache log has no `cache miss` for this appid after the most
   recent Steam client start.

Check 2 depends on a log Steam writes in different formats across versions, so
when the log cannot be read the script says so instead of guessing. A missing
log never counts as a pass.

Usage:
    python3 verify_card.py --appid -1133187484
    python3 verify_card.py --appid -1133187484 --userdata /path/to/userdata
    python3 verify_card.py --appid -1133187484 --json

Exit codes: 0 all checks passed, 1 a check failed, 2 could not evaluate.
"""

import argparse
import json
import os
import re
import sys
from pathlib import Path

IS_WINDOWS = sys.platform.startswith("win")

# suffix -> (minimum bytes, description)
EXPECTED = {
    "_library_600x900.jpg": (20_000, "portrait grid"),
    "p.jpg": (20_000, "portrait grid alias"),
    "_library_capsule.jpg": (15_000, "library capsule"),
    "_library_hero.jpg": (30_000, "library hero"),
    "_hero.jpg": (30_000, "legacy hero"),
    "_header.jpg": (8_000, "header"),
    "_logo.png": (8_000, "logo"),
    "_icon.png": (4_000, "icon copy"),
}

REQUIRED = ["_library_600x900.jpg", "_library_hero.jpg"]


def appid_variants(appid):
    if appid < 0:
        return appid, appid + (1 << 32)
    if appid >= (1 << 31):
        return appid - (1 << 32), appid
    return appid, appid


def candidate_roots():
    env = os.environ.get("STEAM_ROOT")
    roots = [Path(env).expanduser()] if env else []
    if IS_WINDOWS:
        roots += [Path(r"C:\Program Files (x86)\Steam"), Path(r"C:\Program Files\Steam")]
    elif sys.platform == "darwin":
        roots += [Path("~/Library/Application Support/Steam").expanduser()]
    else:
        roots += [
            Path("~/.local/share/Steam").expanduser(),
            Path("~/.steam/steam").expanduser(),
            Path("~/.var/app/com.valvesoftware.Steam/data/Steam").expanduser(),
        ]
    seen, unique = set(), []
    for root in roots:
        key = str(root).lower()
        if key not in seen:
            seen.add(key)
            unique.append(root)
    return unique


def find_userdata_with(appid):
    """Return userdata dirs whose grid folder already holds this appid."""
    signed, unsigned = appid_variants(appid)
    matches = []
    seen = set()
    for root in candidate_roots():
        userdata = root / "userdata"
        if not userdata.is_dir():
            continue
        real = userdata.resolve()
        if real in seen:
            continue
        seen.add(real)
        for account in sorted(userdata.iterdir()):
            grid = account / "config" / "grid"
            if not grid.is_dir():
                continue
            if any((grid / f"{a}{'_library_600x900.jpg'}").exists() for a in (signed, unsigned)):
                matches.append(account)
    return matches


def check_files(grid_dir, appid):
    signed, unsigned = appid_variants(appid)
    results = []
    for suffix, (min_bytes, label) in EXPECTED.items():
        for variant in sorted({signed, unsigned}):
            path = grid_dir / f"{variant}{suffix}"
            if not path.exists():
                results.append(
                    {
                        "check": f"file {path.name}",
                        "ok": suffix not in REQUIRED,
                        "detail": f"missing ({label})",
                    }
                )
                continue
            size = path.stat().st_size
            results.append(
                {
                    "check": f"file {path.name}",
                    "ok": size >= min_bytes,
                    "detail": f"{size} bytes ({label})"
                    + ("" if size >= min_bytes else f", suspiciously small, expected >= {min_bytes}"),
                }
            )
    return results


def parse_cache_log(log_path, appid):
    """Return (status, detail) where status is ok/fail/unknown."""
    if not log_path.is_file():
        return "unknown", f"log not found at {log_path}"

    try:
        text = log_path.read_text(encoding="utf-8", errors="replace")
    except OSError as exc:
        return "unknown", f"log unreadable: {exc}"

    signed, unsigned = appid_variants(appid)
    needles = {str(signed), str(unsigned)}

    # Only consider the most recent client session: the log is appended to
    # across runs, so an old miss must not fail a fresh install.
    starts = [m.start() for m in re.finditer(r"Client version:", text)]
    session = text[starts[-1] :] if starts else text

    # `Header` is reported for shortcuts almost universally, including games
    # whose card renders correctly, so it is not diagnostic. Only the asset
    # types that actually drive the modern card can indicate a real failure.
    ignored_types = {"header"}

    misses, ignored = [], []
    for line in session.splitlines():
        if "cache miss" not in line.lower():
            continue
        if not any(re.search(rf"(?<!\d){re.escape(n)}(?!\d)", line) for n in needles):
            continue
        kind = re.search(r"asset type (\w+)", line, re.I)
        if kind and kind.group(1).lower() in ignored_types:
            ignored.append(line.strip())
            continue
        misses.append(line.strip())

    checked = re.findall(r"Checked (\d+), remaining (\d+)", session)

    if misses:
        return "fail", "cache miss reported: " + " | ".join(misses[:3])
    if not checked:
        return (
            "unknown",
            "no cache-miss line and no 'Checked N, remaining 0' line for this session; "
            "Steam may not have loaded the library view yet — open the library, then re-run",
        )
    detail = (
        f"no cache miss for this appid; last line {checked[-1][0]} checked, "
        f"{checked[-1][1]} remaining"
    )
    if ignored:
        detail += f" (ignored {len(ignored)} Header miss, which is reported for every shortcut)"
    return "ok", detail


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--appid", type=int, required=True, help="Signed shortcut appid")
    parser.add_argument("--userdata", help="userdata folder (auto-detected if omitted)")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args()

    if args.userdata:
        account = Path(args.userdata).expanduser()
    else:
        found = find_userdata_with(args.appid)
        if not found:
            print(
                f"No userdata folder containing grid art for appid {args.appid}. "
                "Pass --userdata or run sync_steam_grid.py first.",
                file=sys.stderr,
            )
            return 2
        if len(found) > 1:
            print(
                "Multiple userdata folders have art for this appid; checking the first. "
                f"Use --userdata to pick one of: {', '.join(str(p) for p in found)}",
                file=sys.stderr,
            )
        account = found[0]

    grid_dir = account / "config" / "grid"
    log_path = None
    root = account.parent.parent
    for candidate in (root / "logs" / "steamui_librarycache.txt", root.parent / "logs" / "steamui_librarycache.txt"):
        if candidate.is_file():
            log_path = candidate
            break
    if log_path is None:
        log_path = root / "logs" / "steamui_librarycache.txt"

    file_results = check_files(grid_dir, args.appid)
    cache_status, cache_detail = parse_cache_log(log_path, args.appid)

    file_failures = [r for r in file_results if not r["ok"]]
    overall_ok = not file_failures and cache_status != "fail"
    exit_code = 0 if overall_ok and cache_status == "ok" else (1 if not overall_ok else 2)

    if args.json:
        print(
            json.dumps(
                {
                    "appid": args.appid,
                    "userdata": str(account),
                    "grid": str(grid_dir),
                    "cache_log": str(log_path),
                    "files": file_results,
                    "cache": {"status": cache_status, "detail": cache_detail},
                    "ok": overall_ok,
                },
                ensure_ascii=False,
                indent=2,
            )
        )
        return exit_code

    print(f"userdata {account}")
    print(f"grid     {grid_dir}")
    print(f"appid    {args.appid} (unsigned {appid_variants(args.appid)[1]})")
    print()
    for result in file_results:
        mark = "ok  " if result["ok"] else "FAIL"
        print(f"  {mark} {result['check']}: {result['detail']}")
    print()
    print(f"cache {cache_status.upper()}: {cache_detail}")
    print()
    if exit_code == 0:
        print("Card looks correctly installed.")
    elif cache_status == "unknown" and not file_failures:
        print(
            "Files are in place, but the cache check could not be evaluated. "
            "Open the Steam library and re-run, or confirm visually."
        )
    else:
        print("Problems found — see FAIL lines above.")
    return exit_code


if __name__ == "__main__":
    sys.exit(main())
