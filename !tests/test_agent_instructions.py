"""The instructions installer links the shared agent files for Antigravity."""

import importlib.util
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest


REPOSITORY_ROOT = Path(__file__).resolve().parents[1]
INSTALLER = REPOSITORY_ROOT / "!install/agent-instructions.py"
STOW_SCRIPT = REPOSITORY_ROOT / "stow.fish"


def load_installer():
    specification = importlib.util.spec_from_file_location("agent_instructions", INSTALLER)
    module = importlib.util.module_from_spec(specification)
    specification.loader.exec_module(module)
    return module


class AntigravityLinkTests(unittest.TestCase):
    def setUp(self):
        self.installer = load_installer()
        self.directory = tempfile.TemporaryDirectory()
        self.home = Path(self.directory.name)
        (self.home / ".agents/skills/example").mkdir(parents=True)

    def tearDown(self):
        self.directory.cleanup()

    def test_install_points_antigravity_at_shared_skills_and_local_rules(self):
        self.installer.install(self.home)

        configuration = self.home / ".gemini/config"
        self.assertEqual((configuration / "skills").resolve(), (self.home / ".agents/skills").resolve())
        self.assertTrue((configuration / "skills/example").is_dir())
        self.assertEqual(
            (configuration / "GEMINI.md").resolve(), (self.home / ".agents/local.md").resolve()
        )

    def test_second_install_keeps_the_links(self):
        self.installer.install(self.home)
        self.installer.install(self.home)

        self.assertTrue((self.home / ".gemini/config/skills").is_symlink())

    def test_install_stops_before_replacing_a_real_skills_folder(self):
        own_skills = self.home / ".gemini/config/skills"
        own_skills.mkdir(parents=True)

        with self.assertRaises(RuntimeError):
            self.installer.install(self.home)
        self.assertFalse(own_skills.is_symlink())
        self.assertFalse((self.home / ".codex/hooks.json").exists())
        self.assertFalse((self.home / ".gemini/antigravity-cli/settings.json").exists())

    def test_install_configures_antigravity_statusline_and_preserves_other_settings(self):
        settings_path = self.home / ".gemini/antigravity-cli/settings.json"
        settings_path.parent.mkdir(parents=True)
        settings_path.write_text(json.dumps({"agentMode": "auto"}, indent=2) + "\n")

        self.installer.install(self.home)

        installed_settings = json.loads(settings_path.read_text())
        self.assertEqual(installed_settings["agentMode"], "auto")
        self.assertEqual(
            installed_settings["statusLine"],
            self.installer.ANTIGRAVITY_STATUS_LINE,
        )
        backup_path = self.home / ".gemini/antigravity-cli/settings.json.before-statusline"
        self.assertTrue(backup_path.exists())
        self.assertEqual(json.loads(backup_path.read_text()), {"agentMode": "auto"})

    def test_install_replaces_existing_antigravity_statusline_and_keeps_backup(self):
        settings_path = self.home / ".gemini/antigravity-cli/settings.json"
        settings_path.parent.mkdir(parents=True)
        previous_settings = {
            "agentMode": "auto",
            "statusLine": {"enabled": False},
        }
        settings_path.write_text(json.dumps(previous_settings, indent=2) + "\n")

        self.installer.install(self.home)

        installed_settings = json.loads(settings_path.read_text())
        self.assertEqual(installed_settings["agentMode"], "auto")
        self.assertEqual(
            installed_settings["statusLine"],
            self.installer.ANTIGRAVITY_STATUS_LINE,
        )
        backup_path = self.home / ".gemini/antigravity-cli/settings.json.before-statusline"
        self.assertEqual(json.loads(backup_path.read_text()), previous_settings)

    @unittest.skipUnless(
        shutil.which("fish") and shutil.which("stow"),
        "fish and stow are required",
    )
    def test_stow_antigravity_automatically_links_script_and_configures_statusline(self):
        environment = dict(os.environ, HOME=str(self.home))
        completed_process = subprocess.run(
            ["fish", "--no-config", str(STOW_SCRIPT), "--no-adopt", "antigravity"],
            env=environment,
            capture_output=True,
            text=True,
            timeout=15,
            check=False,
        )

        self.assertEqual(
            completed_process.returncode,
            0,
            completed_process.stdout + completed_process.stderr,
        )
        linked_script = self.home / ".gemini/antigravity-cli/statusline-command.py"
        self.assertTrue(linked_script.is_symlink())
        settings_path = self.home / ".gemini/antigravity-cli/settings.json"
        installed_settings = json.loads(settings_path.read_text())
        self.assertEqual(
            installed_settings["statusLine"],
            self.installer.ANTIGRAVITY_STATUS_LINE,
        )


class AntigravityAgentModeTests(unittest.TestCase):
    def setUp(self):
        self.installer = load_installer()
        self.directory = tempfile.TemporaryDirectory()
        self.home = Path(self.directory.name) / "home"
        self.repository_root = Path(self.directory.name) / "dotfiles"
        self.home.mkdir()
        self.repository_root.mkdir()
        self.settings = self.home / ".gemini/antigravity-cli/settings.json"
        self.expected_skill_rules = [
            f"read_file({self.home / '.gemini/config/skills'})",
            f"read_file({self.home / '.agents/skills'})",
            f"read_file({self.repository_root / 'agents/.agents/skills'})",
        ]

    def tearDown(self):
        self.directory.cleanup()

    def read_settings(self):
        return json.loads(self.settings.read_text())

    def test_install_starts_agy_in_auto_mode_and_allows_reading_skills(self):
        self.installer.install(self.home, repository_root=self.repository_root)

        self.assertEqual(
            self.read_settings(),
            {
                "agentMode": "auto",
                "permissions": {"allow": self.expected_skill_rules},
                "statusLine": self.installer.ANTIGRAVITY_STATUS_LINE,
            },
        )

    def test_install_keeps_the_other_agy_settings_and_permission_rules(self):
        self.settings.parent.mkdir(parents=True)
        self.settings.write_text(
            json.dumps(
                {
                    "trustedWorkspaces": ["/work"],
                    "permissions": {
                        "allow": ["command(git)", self.expected_skill_rules[0]],
                        "deny": ["command(rm -rf)"],
                    },
                }
            )
        )

        self.installer.install(self.home, repository_root=self.repository_root)

        self.assertEqual(
            self.read_settings(),
            {
                "trustedWorkspaces": ["/work"],
                "agentMode": "auto",
                "permissions": {
                    "allow": ["command(git)", *self.expected_skill_rules],
                    "deny": ["command(rm -rf)"],
                },
                "statusLine": self.installer.ANTIGRAVITY_STATUS_LINE,
            },
        )

    def test_second_install_does_not_duplicate_skill_read_permissions(self):
        self.installer.install(self.home, repository_root=self.repository_root)
        self.installer.install(self.home, repository_root=self.repository_root)

        self.assertEqual(
            self.read_settings()["permissions"]["allow"],
            self.expected_skill_rules,
        )

    def test_install_keeps_a_mode_chosen_on_this_machine(self):
        self.settings.parent.mkdir(parents=True)
        self.settings.write_text(json.dumps({"agentMode": ""}))

        self.installer.install(self.home, repository_root=self.repository_root)

        self.assertEqual(self.read_settings()["agentMode"], "")
        self.assertEqual(
            self.read_settings()["permissions"],
            {"allow": self.expected_skill_rules},
        )

    def test_install_stops_on_unreadable_agy_settings(self):
        self.settings.parent.mkdir(parents=True)
        self.settings.write_text("{not json")

        with self.assertRaises(ValueError):
            self.installer.install(self.home, repository_root=self.repository_root)
        self.assertFalse((self.home / ".agents/local.md").exists())

    def test_install_stops_on_malformed_agy_permissions_shape(self):
        self.settings.parent.mkdir(parents=True)
        self.settings.write_text(json.dumps({"permissions": ["not-an-object"]}))

        with self.assertRaises(ValueError):
            self.installer.install(self.home, repository_root=self.repository_root)
        self.assertFalse((self.home / ".agents/local.md").exists())


if __name__ == "__main__":
    unittest.main()
