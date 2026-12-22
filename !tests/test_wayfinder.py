"""Offline checks for the Wayfinder command."""

import contextlib
import copy
import importlib.machinery
import importlib.util
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest.mock import patch
from urllib.parse import parse_qs, urlsplit

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "wayfinder/.local/bin/wayfinder"
loader = importlib.machinery.SourceFileLoader("wayfinder", str(SCRIPT))
specification = importlib.util.spec_from_loader(loader.name, loader)
wayfinder = importlib.util.module_from_spec(specification)
with patch.object(sys, "dont_write_bytecode", True):
    loader.exec_module(wayfinder)

REPOSITORY = "writer/fiction"
ORIGIN = "ssh://git@192.168.1.94:30143/" + REPOSITORY + ".git"
ADDRESS = "http://192.168.1.94:30142/" + REPOSITORY + "/issues/"
ISSUES = "/repos/" + REPOSITORY + "/issues"
BODY = "## Destination\nWrite\n## Notes\nKeep\n## Decisions so far\n\n## Out of scope\nNone\n"
SUMMARY = "Put \x60scene_one\x60 first."


def issue(number, label="grilling", body=None):
    if body is None:
        body = f"## Question\nWhat?\n## Map\n[Plan]({ADDRESS}1)\n"
    return {"id": 100 + number, "number": number, "html_url": ADDRESS + str(number),
                "title": f"Decision [{number}]", "state": "open", "body": body, "assignees": [],
                "labels": [{"name": "wayfinder:" + label}]}


class Tracker:
    def __init__(self):
        self.items = {number: issue(number) for number in range(2, 10)}
        self.items[1] = issue(1, "map", BODY)
        self.items[8] = issue(8, "prototype")
        self.blockers = {3: [2], 5: [2, 3], 6: [3, 5], 7: [3, 4],
                         8: [2, 3, 5, 6, 7], 9: [4, 6, 7, 8]}
        self.comments = []
        self.writes = []
        self.interrupt = None
        self.before_write = None

    def request(self, method, path, payload=None):
        return copy.deepcopy(self.respond(method, path, payload))

    def respond(self, method, path, payload):
        if path == "/user":
            return {"login": "writer"}
        parsed = urlsplit(path)
        assert parsed.path.startswith(ISSUES)
        parts = parsed.path[len(ISSUES):].strip("/").split("/")
        number = int(parts[0]) if parts[0] else None
        if method == "GET":
            if number is None:
                assert "type=issues" in path and "state=all" in path
                items = list(self.items.values())
            elif len(parts) == 1:
                return self.items[number]
            elif parts[1] == "dependencies":
                items = [self.items[blocker] for blocker in self.blockers.get(number, [])]
            else:
                assert parts[1] == "comments"
                items = self.comments
            offset = (int(parse_qs(parsed.query)["page"][0]) - 1) * 2
            return items[offset:offset + 2]
        self.writes.append((method, path, payload))
        if self.before_write:
            self.before_write()
        self.fail_if_requested("before")
        if method == "POST":
            assert parts[1] == "comments"
            result = dict(id=len(self.comments) + 1, user={"login": "writer"}, **payload)
            self.comments.append(result)
        else:
            assert method == "PATCH"
            result = self.items[number]
            result.update(payload)
            if "assignees" in payload:
                result["assignees"] = [{"login": name} for name in payload["assignees"]]
        self.fail_if_requested("after")
        return result

    def fail_if_requested(self, stage):
        if self.interrupt == (stage, len(self.writes)):
            raise wayfinder.Failure("connection", "Simulated timeout")


class WayfinderTests(unittest.TestCase):
    def setUp(self):
        self.tracker = Tracker()
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.directory = Path(directory.name)
        self.answer = self.directory / "answer.md"
        self.answer.write_text("A decision.\n")
        self.resolve = ["resolve", "2", "--summary", SUMMARY, "--answer-file", str(self.answer)]
        environment = patch.dict(os.environ, XDG_RUNTIME_DIR=directory.name)
        environment.start()
        self.addCleanup(environment.stop)

    def invoke(self, *arguments, status=0, human=False):
        output = io.StringIO()
        errors = io.StringIO()
        with (patch.object(wayfinder, "command_output", side_effect=[ORIGIN, "private-token"]),
              patch.object(wayfinder, "transport", return_value=self.tracker.request),
              contextlib.redirect_stdout(output), contextlib.redirect_stderr(errors)):
            code = wayfinder.main(list(arguments) + ([] if human else ["--json"]))
        self.assertEqual(status, code, output.getvalue() + errors.getvalue())
        self.assertNotIn("private-token", output.getvalue() + errors.getvalue())
        if human:
            return output.getvalue(), errors.getvalue()
        self.assertFalse(errors.getvalue())
        return json.loads(output.getvalue())

    def ready(self):
        return [ticket["number"] for ticket in self.invoke("ready")["tickets"]]

    def assign(self):
        self.tracker.items[2]["assignees"] = [{"login": "writer"}]

    def test_storycodex_frontier_and_paging(self):
        self.assertEqual([2, 4], self.ready())
        self.assertEqual({"ready": 2, "blocked": 6, "closed": 0, "claimed": 0},
                         self.invoke("status")["counts"])
        self.invoke("claim", "2")
        self.assertEqual([4], self.ready())
        status = self.invoke("status")
        self.assertEqual(2, status["tickets"][0]["number"])
        self.assertIn("## Notes", status["introduction"])
        self.tracker.items[2]["state"] = "closed"
        self.assertEqual([3, 4], self.ready())
        self.assertEqual(1, self.invoke("status")["counts"]["closed"])
        self.assertEqual(5, len(self.invoke("graph")["tickets"][6]["dependencies"]))
        output, errors = self.invoke("ready", human=True)
        self.assertIn("Decision [3]", output)
        self.assertIn("Missing map entry", errors)

    def test_map_selection_and_validation(self):
        self.tracker.items[11] = issue(11, "map", BODY)
        self.tracker.items[12] = dict(issue(12, "map", BODY), pull_request={"id": 20})
        self.assertEqual([1, 11], [item["number"] for item in self.invoke("maps")["maps"]])
        self.assertEqual("map_selection", self.invoke("ready", status=1)["error"])
        self.assertFalse(self.invoke("ready", "--map", "11")["tickets"])
        self.tracker.items[11]["state"] = "closed"
        self.invoke("ready", "--map", "11", status=1)
        self.tracker.items[1]["state"] = "closed"
        self.assertEqual([], self.invoke("maps")["maps"])
        self.invoke("status", status=1)

    def test_invalid_children_and_links_elsewhere(self):
        self.tracker.items[2]["body"] = f"## Map\n## Notes\n[Wrong]({ADDRESS}1)"
        self.tracker.items[4]["labels"].append({"name": "wayfinder:task"})
        self.tracker.items[6]["body"] += f"[Duplicate]({ADDRESS}1)"
        self.tracker.items[8]["body"] = f"## Map\n[Wrong]({ADDRESS}1/)"
        self.assertEqual(4, len(self.invoke("ready")["warnings"]))
        self.assertEqual([], self.ready())
        for number in ("1", "2", "4", "6", "8"):
            self.invoke("claim", number, status=1)
        self.assertFalse(self.tracker.writes)

    def test_external_blocker_and_cycle(self):
        self.tracker.items[10] = dict(issue(10, body=""), number=2,
                                      html_url="http://other/project/issues/2", labels=[])
        self.tracker.blockers[2] = [3]
        self.tracker.blockers[4] = [10]
        self.assertEqual([], self.ready())
        graph = self.invoke("graph")
        self.assertTrue(graph["tickets"][2]["dependencies"][0]["external"])
        self.assertIn("cycle", graph["warnings"][0])
        self.tracker.items[10]["state"] = "closed"
        self.assertEqual([4], self.ready())

    def test_failed_or_repeated_dependency_page(self):
        original = self.tracker.request

        def faulty(method, path, payload=None):
            if "/dependencies" in path:
                return broken
            return original(method, path, payload)

        self.tracker.request = faulty
        for broken in (None, [self.tracker.items[2]], [{"id": 1, "state": "unknown"}]):
            self.assertEqual("incomplete", self.invoke("ready", status=1)["error"])

    def test_dry_runs_and_invalid_writes(self):
        self.invoke("claim", "2", "--dry-run")
        self.invoke("claim", "3", status=1)
        self.invoke(*self.resolve, status=1)
        self.assign()
        self.invoke("claim", "2", status=1)
        self.assertEqual(3, len(self.invoke(*self.resolve, "--dry-run")["steps"]))
        self.invoke(*self.resolve, "--summary", "line\nbreak", status=1)
        self.answer.write_text("  ")
        self.invoke(*self.resolve, status=1)
        self.tracker.items[2]["state"] = "closed"
        self.invoke("claim", "2", status=1)
        self.assertFalse(self.tracker.writes)

    def test_concurrent_claim_and_stale_assignment(self):
        started = threading.Event()
        release = threading.Event()

        def wait_for_second_attempt():
            started.set()
            release.wait(5)

        self.tracker.before_write = wait_for_second_attempt
        client = wayfinder.Forgejo(REPOSITORY, self.tracker.request)
        with ThreadPoolExecutor() as executor:
            first = executor.submit(wayfinder.execute, client,
                                    wayfinder.parse_arguments(["claim", "2"]), {"warnings": []})
            try:
                self.assertTrue(started.wait(5))
                self.assertEqual("lock_busy", self.invoke("claim", "2", status=75)["error"])
            finally:
                release.set()
            first.result(timeout=5)
        self.assertEqual("already_assigned", self.invoke("claim", "2", status=1)["error"])
        with patch.dict(os.environ, XDG_RUNTIME_DIR=""):
            self.assertEqual("lock_unavailable", self.invoke("claim", "4", status=1)["error"])
        self.assertEqual(1, len(self.tracker.writes))

    def test_claim_timeout(self):
        for stage in ("before", "after"):
            self.tracker = Tracker()
            self.tracker.interrupt = (stage, 1)
            error = self.invoke("claim", "2", status=1)
            self.assertEqual("uncertain_claim", error["error"])
            self.assertIn("unassigned" if stage == "before" else "writer", error["message"])
            self.assertEqual(1, len(self.tracker.writes))


    def test_interrupted_resolution_is_resumable(self):
        for stage in ("before", "after"):
            for action in (1, 2, 3):
                with self.subTest(stage=stage, action=action):
                    self.tracker = Tracker()
                    self.assign()
                    self.tracker.comments = [{"id": number, "body": "Discussion"} for number in (1, 2)]
                    self.tracker.interrupt = (stage, action)
                    self.invoke(*self.resolve, status=int(stage == "before"))
                    self.invoke(*self.resolve)
                    self.assertEqual(3, len(self.tracker.comments))
                    self.assertEqual("closed", self.tracker.items[2]["state"])
                    self.assertEqual(1, self.tracker.items[1]["body"].count(SUMMARY))
                    self.assertFalse(self.invoke("status")["warnings"])
                    self.assertEqual(3 + int(stage == "before"), len(self.tracker.writes))

    def test_conflicting_inputs_stop_before_writing(self):
        self.assign()
        for malformed in ("", BODY + BODY, BODY + f"\n[Excluded]({ADDRESS}2)"):
            self.tracker.items[1]["body"] = malformed
            self.invoke(*self.resolve, status=1)
        self.tracker.items[1]["body"] = BODY
        self.tracker.items[2]["state"] = "closed"
        self.invoke(*self.resolve, status=1)
        self.assertFalse(self.tracker.writes)
        self.tracker.items[2]["state"] = "open"
        self.invoke(*self.resolve)
        self.invoke(*self.resolve, "--summary", "different", status=1)
        self.answer.write_text("Another answer")
        self.invoke(*self.resolve, status=1)
        self.assertEqual(3, len(self.tracker.writes))

    def test_resolution_merges_changes_and_preserves_markdown(self):
        self.assign()
        link = f"[Reference]({ADDRESS}2)"
        changed = BODY.replace("Keep", link).replace("\n", "\r\n")

        def concurrent_edit():
            if len(self.tracker.writes) == 2:
                self.tracker.items[1]["body"] = changed

        self.tracker.before_write = concurrent_edit
        self.invoke(*self.resolve)
        expected = f"- [Decision \\[2\\]]({ADDRESS}2): {SUMMARY}\r\n"
        self.assertEqual(changed.replace("## Out", expected + "## Out"), self.tracker.items[1]["body"])
        self.invoke(*self.resolve)
        self.tracker.items[1]["body"] = changed
        self.assertTrue(self.invoke("ready")["warnings"])
        self.tracker.items[1]["body"] += link
        self.assertFalse(self.invoke("ready")["warnings"])
        self.invoke(*self.resolve, status=1)
        self.assertEqual(3, len(self.tracker.writes))

    def test_resolution_lock_and_two_entries(self):
        self.assign()
        self.tracker.items[4]["assignees"] = [{"login": "writer"}]
        other = self.resolve.copy()
        other[1] = "4"
        other_arguments = wayfinder.parse_arguments(other)
        client = wayfinder.Forgejo(REPOSITORY, self.tracker.request)

        def second_attempt():
            self.tracker.before_write = None
            with self.assertRaises(wayfinder.Failure) as failure:
                wayfinder.execute(client, other_arguments, {"warnings": []})
            self.assertEqual("lock_busy", failure.exception.code)

        self.tracker.before_write = second_attempt
        self.invoke(*self.resolve)
        self.tracker.comments.clear()
        self.invoke(*other)
        self.assertEqual(2, self.tracker.items[1]["body"].count(SUMMARY))

    def test_reject_invalid_origins_before_keyring(self):
        for remote in (ORIGIN, ORIGIN[:-4], "http://192.168.1.94:30142/" + REPOSITORY):
            self.assertEqual(REPOSITORY, wayfinder.repository_name(remote))
        for remote in ("file:///tmp", ORIGIN.replace("30143", "30"), ORIGIN + "/other",
                       ORIGIN.replace("192.168.1.94", "elsewhere"), ORIGIN.replace("writer", "..")):
            with (patch.object(wayfinder, "command_output", return_value=remote) as output,
                  contextlib.redirect_stderr(io.StringIO())):
                self.assertEqual(1, wayfinder.main(["maps"]))
                output.assert_called_once()

    def test_missing_origin_and_keyring(self):
        for replies in ([FileNotFoundError()], [ORIGIN, FileNotFoundError()]):
            with (patch.object(subprocess, "check_output", side_effect=replies),
                  contextlib.redirect_stderr(io.StringIO())):
                self.assertEqual(1, wayfinder.main(["maps"]))

    def test_http_adapter_rejects_redirects_and_denied_access(self):
        with patch.object(wayfinder.http.client, "HTTPConnection") as constructor:
            connection = constructor.return_value
            response = connection.getresponse.return_value
            for status in (302, 401, 403, 500):
                response.status = status
                with self.assertRaises(wayfinder.Failure) as failure:
                    wayfinder.transport("hidden")("GET", "/user")
                self.assertNotIn("hidden", str(failure.exception))
            self.assertEqual(4, connection.request.call_count)
            response.status = 200
            response.read.return_value = b'{"login":"writer"}'
            self.assertEqual("writer", wayfinder.transport("hidden")("GET", "/user")["login"])
            connection.request.assert_called_with("GET", "/api/v1/user", body=None,
                headers={"Authorization": "token hidden", "Content-Type": "application/json"})

    @unittest.skipUnless(shutil.which("fish") and shutil.which("stow"), "needs fish and stow")
    def test_stow_and_subdirectory(self):
        repository = self.directory / "repository"
        home = self.directory / "home"
        home.mkdir()
        executable = repository / SCRIPT.relative_to(ROOT)
        executable.parent.mkdir(parents=True)
        shutil.copy(SCRIPT, executable)
        shutil.copy(ROOT / "stow.fish", repository)
        environment = dict(os.environ, HOME=str(home), GIT_CONFIG_NOSYSTEM="1")

        def run(*command, cwd=repository, check=True):
            return subprocess.run(command, cwd=cwd, env=environment, timeout=15, check=check,
                                  capture_output=True, text=True)

        run("git", "init", "--quiet")
        run("git", "remote", "add", "origin", ORIGIN)
        self.assertIn("wayfinder   (one symlink for each file; Linux only)",
                      run("fish", "--no-config", "stow.fish", "--list").stdout)
        run("fish", "--no-config", "stow.fish", "--no-adopt", "wayfinder")
        installed = home / ".local/bin/wayfinder"
        self.assertTrue(installed.is_symlink())
        for directory in [home / ".local", installed.parent]:
            self.assertFalse(directory.is_symlink())
        self.assertIn("resolve", run(installed, "--help", cwd=home).stdout)
        keyring = home / "secret-tool"
        keyring.write_text("#!/bin/sh\nexit 1\n")
        keyring.chmod(0o755)
        environment["PATH"] = str(home) + os.pathsep + environment["PATH"]
        result = run(installed, "maps", "--json", cwd=executable.parent, check=False)
        self.assertEqual(1, result.returncode)
        self.assertIn("keyring", json.loads(result.stdout)["message"])


    def test_refuse_duplicate_links_and_conflicting_authors(self):
        self.assign()
        result = self.invoke(*self.resolve)
        self.assertEqual("closed", result["ticket"]["state"])
        self.assertEqual(["POST", "PATCH", "PATCH"], [item[0] for item in self.tracker.writes])
        self.tracker.comments[0]["user"]["login"] = "stranger"
        self.invoke(*self.resolve, status=1)
        self.tracker.comments[0]["user"]["login"] = "writer"
        self.tracker.items[1]["body"] = BODY.replace("## Out", f"- [Other]({ADDRESS}2)\n## Out")
        self.invoke(*self.resolve, status=1)
        self.assertEqual(3, len(self.tracker.writes))

    def test_refuse_missing_login_and_changed_membership(self):
        original = self.tracker.request

        def missing_identity(method, path, payload=None):
            return {} if path == "/user" else original(method, path, payload)

        self.tracker.request = missing_identity
        self.assertEqual("identity", self.invoke("claim", "2", status=1)["error"])
        self.tracker.request = original
        with patch.object(wayfinder.Forgejo, "issue", side_effect=[self.tracker.items[1],
                                                                  issue(2, body="moved")]):
            self.assertEqual("membership", self.invoke("claim", "2", status=1)["error"])
        self.assertFalse(self.tracker.writes)

    def test_unconfirmed_closure_never_updates_map(self):
        self.assign()
        original = self.tracker.request

        def ignore_closure(method, path, payload=None):
            if method == "PATCH" and payload == {"state": "closed"}:
                return self.tracker.items[2]
            return original(method, path, payload)

        self.tracker.request = ignore_closure
        failure = self.invoke(*self.resolve, status=1)
        self.assertEqual("uncertain_closure", failure["error"])
        self.assertEqual(["Resolution comment recorded"], failure["steps"])
        self.assertEqual(BODY, self.tracker.items[1]["body"])
