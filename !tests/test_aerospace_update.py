import importlib.util
from pathlib import Path
import plistlib
import subprocess
import tempfile
import unittest
from unittest.mock import call, patch


ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "aerospace/.config/aerospace/restart-after-update.py"
spec = importlib.util.spec_from_file_location("aerospace_update", SCRIPT)
update = importlib.util.module_from_spec(spec)
spec.loader.exec_module(update)


def version(server):
    return subprocess.CompletedProcess(
        ["aerospace", "--version"], 0,
        "aerospace CLI client version: 0.22.2-Beta abc\n"
        f"AeroSpace.app server version: {server} def\n", ""
    )


class AeroSpaceUpdateTests(unittest.TestCase):
    def test_replace_timer_with_a_watch_on_aerospace_metadata(self):
        with tempfile.TemporaryDirectory() as directory:
            home = Path(directory)
            plist = home / "Library/LaunchAgents/local.aerospace-update.plist"
            plist.parent.mkdir(parents=True)
            plist.write_bytes(plistlib.dumps({"StartInterval": 120, "RunAtLoad": True}))
            with (
                patch.object(Path, "home", return_value=home),
                patch.object(update.shutil, "which", return_value="/opt/homebrew/bin/brew"),
                patch.object(update.subprocess, "run") as launchctl,
            ):
                launchctl.return_value.returncode = 0
                update.install()
                update.install()
            config = plistlib.loads(plist.read_bytes())
            self.assertNotIn("StartInterval", config)
            self.assertNotIn("RunAtLoad", config)
            self.assertEqual(config["WatchPaths"], ["/opt/homebrew/Caskroom/aerospace/.metadata"])
            self.assertEqual([entry.args[0][1] for entry in launchctl.call_args_list],
                             ["print", "bootout", "bootstrap", "print"])

    def test_only_restart_after_the_app_and_cli_finish_updating(self):
        old = version("0.22.1-Beta")
        new = version("0.22.2-Beta")
        stopped = version("Unknown. The server is not responding")
        with tempfile.TemporaryDirectory() as directory:
            app = Path(directory) / "AeroSpace.app"
            executable = app / "Contents/MacOS/AeroSpace"
            executable.parent.mkdir(parents=True)
            executable.touch()
            for installed, reports, expected in [
                ("0.22.2-Beta", [new], 0),
                ("0.22.2-Beta", [stopped], 0),
                ("0.22.1-Beta", [old], 0),
                ("0.22.2-Beta", [old, stopped], 0),
                ("0.22.2-Beta", [old, new], 0),
                ("0.22.2-Beta", [old, old, new], 1),
            ]:
                info = {"CFBundleShortVersionString": installed}
                (app / "Contents/Info.plist").write_bytes(plistlib.dumps(info))
                with (
                    self.subTest(installed=installed, reports=reports),
                    patch.object(update, "APP", app),
                    patch.object(update.shutil, "which", return_value="/bin/aerospace"),
                    patch.object(update.subprocess, "run", side_effect=reports),
                    patch.object(update.time, "sleep"),
                    patch("builtins.print"),
                    patch.object(update, "restart") as restart,
                ):
                    update.check_for_update()
                    if expected:
                        update.check_for_update()
                    self.assertEqual(restart.call_count, expected)

    def test_wait_for_docker_and_restore_hidden_workspace_before_visible_ones(self):
        saved = {(1, 101): "1", (2, 102): "4", (3, 103): "11"}
        spaces = {
            name: {"monitor-id": monitor, "workspace-is-visible": visible,
                   "workspace-is-focused": name == "1"}
            for name, monitor, visible in [
                ("1", 1, True), ("4", 1, False), ("11", 1, False), ("12", 2, True)
            ]
        }
        startup = [{(1, 101): "1"}, {key: "1" for key in saved}]
        with (
            patch.object(update, "windows", side_effect=startup),
            patch.object(update, "workspaces", return_value={"11": {"monitor-id": 2}}),
            patch.object(update.time, "sleep"),
            patch.object(update, "aerospace") as command,
        ):
            update.restore(saved, spaces, "1")
        self.assertEqual(command.call_args_list, [
            call("move-node-to-workspace", "--window-id", "2", "--", "4"),
            call("move-node-to-workspace", "--window-id", "3", "--", "11"),
            call("focus-monitor", "1"), call("summon-workspace", "--", "11"),
            call("focus-monitor", "2"), call("summon-workspace", "--", "12"),
            call("focus-monitor", "1"), call("summon-workspace", "--", "1"),
            call("focus", "--window-id", "1"),
        ])
