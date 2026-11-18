"""Tests for the Antigravity CLI status bar renderer."""

import importlib.util
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

STATUSLINE_SCRIPT = (
    Path(__file__).resolve().parents[1]
    / "antigravity/.gemini/antigravity-cli/statusline-command.py"
)


def load_statusline_module():
    specification = importlib.util.spec_from_file_location(
        "antigravity_statusline",
        STATUSLINE_SCRIPT,
    )
    module = importlib.util.module_from_spec(specification)
    specification.loader.exec_module(module)
    return module


class AntigravityStatuslineTests(unittest.TestCase):
    def setUp(self):
        self.statusline = load_statusline_module()

    def test_renders_directory_branch_context_and_quota_windows(self):
        payload = {
            "workspace": {"current_dir": "/home/user/Documents/fantasy-in"},
            "model": {
                "id": "Gemini 4 Carbon (Medium)",
                "display_name": "Gemini 4 Carbon (Medium)",
            },
            "context_window": {
                "context_window_size": 1048576,
                "current_usage": {
                    "input_tokens": 63382,
                    "output_tokens": 346,
                    "cache_read_input_tokens": 20857,
                },
            },
            "quota": {
                "gemini-5h": {"remaining_fraction": 0.858},
                "gemini-weekly": {"remaining_fraction": 0.9378},
                "gemini-monthly": {"remaining_fraction": 0.72},
            },
            "vcs": {"type": "git"},
        }

        rendered = self.statusline.render_status_line(
            payload,
            "/fallback",
            branch_lookup=lambda _directory: "main",
        )

        self.assertEqual(
            rendered,
            "fantasy-in · main · 84.6k/1.0M · 5h 14% · 7d 6% · 30d 28%",
        )

    def test_estimates_context_from_percentage_when_current_usage_is_absent(self):
        payload = {
            "cwd": "/home/user/project",
            "context_window": {
                "context_window_size": 200000,
                "used_percentage": 25.0,
            },
            "vcs": {"branch": "feature/status-bar"},
        }

        rendered = self.statusline.render_status_line(
            payload,
            "/fallback",
            branch_lookup=lambda _directory: "ignored",
        )

        self.assertEqual(rendered, "project · feature/status-bar · 50.0k/200.0k")

    def test_prefers_quota_buckets_matching_active_model_family(self):
        payload = {
            "workspace": {"current_dir": "/home/user/project"},
            "model": {"display_name": "Gemini 4 Carbon (Medium)"},
            "quota": {
                "gemini-5h": {"remaining_fraction": 0.90},
                "3p-5h": {"remaining_fraction": 0.20},
                "gemini-weekly": {"remaining_fraction": 0.75},
                "3p-weekly": {"remaining_fraction": 0.10},
            },
        }

        rendered = self.statusline.render_status_line(
            payload,
            "/fallback",
            branch_lookup=lambda _directory: "",
        )

        self.assertEqual(rendered, "project · 5h 10% · 7d 25%")

    def test_does_not_round_non_exhausted_quota_to_hundred_percent(self):
        payload = {
            "workspace": {"current_dir": "/home/user/project"},
            "quota": {
                "gemini-5h": {"remaining_fraction": 0.002},
                "gemini-weekly": {"remaining_fraction": 0.0},
            },
        }

        rendered = self.statusline.render_status_line(
            payload,
            "/fallback",
            branch_lookup=lambda _directory: "",
        )

        self.assertEqual(rendered, "project · 5h 99% · 7d 100%")

    def test_cli_reads_stdin_and_detects_git_branch(self):
        with tempfile.TemporaryDirectory() as temporary_directory:
            repository_path = Path(temporary_directory) / "sample-repo"
            repository_path.mkdir()
            subprocess.run(
                ["git", "init", "--quiet", "-b", "trunk", str(repository_path)],
                check=True,
            )

            payload = {
                "workspace": {"current_dir": str(repository_path)},
                "context_window": {"context_window_size": 1048576},
            }
            completed_process = subprocess.run(
                [sys.executable, str(STATUSLINE_SCRIPT)],
                input=json.dumps(payload),
                capture_output=True,
                text=True,
                timeout=10,
                check=True,
            )

            self.assertEqual(completed_process.stdout, "sample-repo · trunk · 0/1.0M")


if __name__ == "__main__":
    unittest.main()
