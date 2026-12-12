#!/usr/bin/env python3
"""Stop and restart the Steam client on Linux, macOS or Windows.

Editing shortcuts.vdf only sticks while Steam is closed, and the way you close
it differs per platform. This wraps that so an agent does not have to know.

Usage:
    python3 steam_control.py stop            # graceful shutdown + wait
    python3 steam_control.py stop --force    # kill if it will not exit
    python3 steam_control.py start           # detached restart
    python3 steam_control.py status

Exit codes: 0 success, 1 the requested end state was not reached.
"""

import argparse
import os
import subprocess
import sys
import time
from pathlib import Path

IS_WINDOWS = sys.platform.startswith("win")
IS_MAC = sys.platform == "darwin"

WINDOWS_EXE_NAMES = ("steam.exe",)
POSIX_NAMES = ("steam", "steamwebhelper", "steamerrorreporter")


def candidate_roots():
    env = os.environ.get("STEAM_ROOT")
    roots = [Path(env).expanduser()] if env else []
    if IS_WINDOWS:
        roots += [Path(r"C:\Program Files (x86)\Steam"), Path(r"C:\Program Files\Steam")]
    elif IS_MAC:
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


def steam_root():
    for root in candidate_roots():
        if root.is_dir():
            return root
    return None


def running_pids():
    """Return a list of (pid, name) for Steam processes, best effort."""
    found = []
    if IS_WINDOWS:
        try:
            out = subprocess.run(
                ["tasklist", "/FO", "CSV", "/NH"],
                capture_output=True,
                text=True,
                timeout=20,
            ).stdout
        except (OSError, subprocess.TimeoutExpired):
            return found
        for line in out.splitlines():
            parts = [p.strip('"') for p in line.split('","')]
            if len(parts) >= 2 and parts[0].lower() in WINDOWS_EXE_NAMES:
                try:
                    found.append((int(parts[1]), parts[0]))
                except ValueError:
                    continue
        return found

    try:
        out = subprocess.run(
            ["ps", "-eo", "pid=,comm="], capture_output=True, text=True, timeout=20
        ).stdout
    except (OSError, subprocess.TimeoutExpired):
        return found
    for line in out.splitlines():
        bits = line.strip().split(None, 1)
        if len(bits) != 2:
            continue
        pid, comm = bits
        base = os.path.basename(comm).lower()
        if base in POSIX_NAMES or base == "steam.real":
            try:
                found.append((int(pid), base))
            except ValueError:
                continue
    return found


def wait_gone(timeout):
    deadline = time.time() + timeout
    while time.time() < deadline:
        if not running_pids():
            return True
        time.sleep(1.5)
    return not running_pids()


def stop(force, timeout):
    if not running_pids():
        print("Steam is already closed.")
        return 0

    if IS_WINDOWS:
        cmd = ["taskkill", "/IM", "steam.exe"]
        subprocess.run(cmd, capture_output=True, text=True)
    elif IS_MAC:
        subprocess.run(
            ["osascript", "-e", 'quit app "Steam"'], capture_output=True, text=True
        )
    else:
        steam_bin = steam_root()
        if steam_bin is not None and (steam_bin / "steam.sh").exists():
            subprocess.run(
                [str(steam_bin / "steam.sh"), "-shutdown"],
                capture_output=True,
                text=True,
            )
        else:
            subprocess.run(["steam", "-shutdown"], capture_output=True, text=True)

    print(f"Requested shutdown; waiting up to {timeout}s for Steam to exit...")
    if wait_gone(timeout):
        print("Steam is closed.")
        return 0

    if not force:
        print(
            "Steam is still running. Re-run with --force to terminate it, or close "
            "it from the tray.",
            file=sys.stderr,
        )
        return 1

    print("Force-terminating remaining Steam processes...")
    for pid, name in running_pids():
        if IS_WINDOWS:
            subprocess.run(["taskkill", "/F", "/PID", str(pid)], capture_output=True)
        else:
            try:
                os.kill(pid, 9)
            except OSError:
                pass
    if wait_gone(15):
        print("Steam is closed.")
        return 0
    print("Steam is still running after a forced kill.", file=sys.stderr)
    return 1


def start():
    root = steam_root()
    if running_pids():
        print("Steam is already running.")
        return 0

    if IS_WINDOWS:
        exe = (root / "steam.exe") if root else Path("steam.exe")
        subprocess.Popen(
            [str(exe)],
            creationflags=getattr(subprocess, "DETACHED_PROCESS", 0),
            close_fds=True,
        )
    elif IS_MAC:
        subprocess.Popen(["open", "-a", "Steam"], close_fds=True)
    else:
        launcher = (root / "steam.sh") if root and (root / "steam.sh").exists() else None
        cmd = [str(launcher)] if launcher else ["steam"]
        subprocess.Popen(
            cmd,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            stdin=subprocess.DEVNULL,
            start_new_session=True,
            close_fds=True,
        )

    print("Steam launch requested; waiting for it to come up...")
    deadline = time.time() + 90
    while time.time() < deadline:
        if running_pids():
            print("Steam is running.")
            return 0
        time.sleep(2)
    print(
        "Steam did not report a process within 90s. It may still be starting, or the "
        "launcher is not on PATH; start it manually.",
        file=sys.stderr,
    )
    return 1


def status():
    pids = running_pids()
    root = steam_root()
    print(f"platform   {sys.platform}")
    print(f"steam root {root if root else '(not found; set STEAM_ROOT)'}")
    if pids:
        print("processes  " + ", ".join(f"{name}({pid})" for pid, name in pids))
        return 0
    print("processes  (none)")
    return 1


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=["stop", "start", "status", "restart"])
    parser.add_argument("--force", action="store_true", help="Kill Steam if it will not exit")
    parser.add_argument(
        "--timeout", type=int, default=60, help="Seconds to wait for shutdown (default 60)"
    )
    args = parser.parse_args()

    if args.action == "status":
        return status()
    if args.action == "stop":
        return stop(args.force, args.timeout)
    if args.action == "start":
        return start()
    code = stop(args.force, args.timeout)
    if code != 0:
        return code
    return start()


if __name__ == "__main__":
    sys.exit(main())
