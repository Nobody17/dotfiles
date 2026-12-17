"""Restart a running AeroSpace after a Homebrew update. Install with --install."""

import json
import os
from pathlib import Path
import plistlib
import re
import shutil
import subprocess
import sys
import time


APP = Path("/Applications/AeroSpace.app")
LABEL = "local.aerospace-update"


def install():
    home = Path.home()
    plist = home / "Library/LaunchAgents" / f"{LABEL}.plist"
    log = home / "Library/Logs/aerospace-update.log"
    plist.parent.mkdir(parents=True, exist_ok=True)
    log.parent.mkdir(parents=True, exist_ok=True)
    # Use stable Homebrew links, even when the installer runs under mise.
    brew_bin = Path(shutil.which("brew")).parent
    python = brew_bin / "python3"
    # Homebrew replaces the receipt atomically. Watch its parent so the
    # next update still triggers the job after the old receipt is gone.
    metadata = brew_bin.parent / "Caskroom/aerospace/.metadata"
    config = plistlib.dumps({
        "Label": LABEL,
        "LimitLoadToSessionType": "Aqua",
        "ProcessType": "Background",
        "ProgramArguments": [
            str(python if python.exists() else "/usr/bin/python3"),
            str(home / ".config/aerospace/restart-after-update.py"),
        ],
        "EnvironmentVariables": {"PATH": f"{brew_bin}:/usr/bin:/bin:/usr/sbin:/sbin"},
        "WatchPaths": [str(metadata)],
        "StandardErrorPath": str(log),
        "StandardOutPath": str(log),
    })
    domain = f"gui/{os.getuid()}"
    service = f"{domain}/{LABEL}"
    loaded = subprocess.run(["launchctl", "print", service],
                            capture_output=True).returncode == 0
    if not plist.exists() or plist.read_bytes() != config:
        plist.write_bytes(config)
        if loaded:
            subprocess.run(["launchctl", "bootout", service], check=True)
            loaded = False
    if not loaded:
        subprocess.run(["launchctl", "bootstrap", domain, str(plist)], check=True)


def aerospace(*args):
    return subprocess.check_output(["aerospace", *args], text=True, timeout=5).strip()


def pending_update():
    # During a cask upgrade, the app and CLI can disappear or change separately.
    if not shutil.which("aerospace") or not (APP / "Contents/MacOS/AeroSpace").is_file():
        return None
    version = subprocess.run(["aerospace", "--version"], capture_output=True,
                             text=True, timeout=5)
    output = version.stdout + "\n" + version.stderr
    client = re.search(r"^aerospace CLI client version: (\d[\w.-]*)", output, re.M)
    server = re.search(r"^AeroSpace\.app server version: (\d[\w.-]*)", output, re.M)
    if not client or not server or client[1] == server[1]:
        return None
    with (APP / "Contents/Info.plist").open("rb") as info:
        if plistlib.load(info)["CFBundleShortVersionString"] == client[1]:
            return server[1], client[1]


def windows():
    rows = json.loads(aerospace("list-windows", "--all", "--json", "--format",
                                "%{window-id} %{app-pid} %{workspace}"))
    return {(row["window-id"], row["app-pid"]): row["workspace"] for row in rows}


def workspaces():
    rows = json.loads(aerospace("list-workspaces", "--all", "--json", "--format",
                                "%{workspace} %{monitor-id} %{workspace-is-visible} "
                                "%{workspace-is-focused}"))
    return {row["workspace"]: row for row in rows}


def restore(saved, spaces, focused):
    # The server accepts commands before it finishes finding the windows.
    deadline = time.monotonic() + 15
    while True:
        try:
            current = windows()
            if saved.keys() <= current.keys() or time.monotonic() >= deadline:
                break
        except (subprocess.CalledProcessError, subprocess.TimeoutExpired):
            if time.monotonic() >= deadline:
                raise
        time.sleep(0.5)

    for key, workspace in saved.items():
        if key in current and current[key] != workspace:
            aerospace("move-node-to-workspace", "--window-id", str(key[0]), "--", workspace)

    # Moving a workspace between monitors can make it visible. Restore
    # hidden workspaces first, then visible ones, with focus last.
    monitors = workspaces()
    def priority(name):
        return spaces[name]["workspace-is-visible"], spaces[name]["workspace-is-focused"]

    for name in sorted(spaces, key=priority):
        space = spaces[name]
        if space["workspace-is-visible"] or (
            name in monitors and monitors[name]["monitor-id"] != space["monitor-id"]
        ):
            aerospace("focus-monitor", str(space["monitor-id"]))
            aerospace("summon-workspace", "--", name)
    if focused and any(str(key[0]) == focused for key in saved.keys() & current.keys()):
        aerospace("focus", "--window-id", focused)


def restart():
    saved = windows()
    spaces = workspaces()
    focused = subprocess.run(["aerospace", "list-windows", "--focused",
                              "--format", "%{window-id}"], capture_output=True,
                             text=True, timeout=5).stdout.strip()
    # Ask this app to quit normally. Do not send Apple Events or force quit.
    pid = subprocess.check_output(["osascript", "-l", "JavaScript", "-e", """
        ObjC.import('AppKit')
        const apps = $.NSRunningApplication
            .runningApplicationsWithBundleIdentifier('bobko.aerospace')
        const app = apps.firstObject
        const pid = app.processIdentifier
        if (Number(apps.count) !== 1 ||
            ObjC.unwrap(app.bundleURL.path) !== '/Applications/AeroSpace.app' ||
            !app.terminate) throw Error('Cannot quit AeroSpace')
        pid
    """], text=True, timeout=15)
    # NSRunningApplication can keep returning a cached termination state.
    for _ in range(100):
        try:
            os.kill(int(pid), 0)
        except ProcessLookupError:
            break
        time.sleep(0.1)
    subprocess.run(["open", str(APP)], check=True, timeout=10)
    restore(saved, spaces, focused)


def check_for_update():
    # The first metadata change can precede installation of the CLI.
    time.sleep(3)
    change = pending_update()
    if change:
        time.sleep(5)
        if pending_update() == change:
            print(time.ctime(), "Restarting AeroSpace", *change, flush=True)
            restart()


if __name__ == "__main__":
    if sys.argv[1:] == ["--install"]:
        install()
    else:
        check_for_update()
