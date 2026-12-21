import json
import os
import subprocess
import sys
import unittest
from pathlib import Path

PROVIDER = Path(__file__).resolve().parents[1] / "codex/statusline.py"


class CodexStatuslineTests(unittest.TestCase):
    def test_weekly_reset_tracks_the_displayed_thread(self):
        requests = [{"method": "tools/list", "id": 0}]
        for name, position, reset in [
            ("First", "primary_limit", 1798028607),
            ("Second", "secondary_limit", 1798633407),
            ("Third", "secondary_limit", None),
            ("Offline", None, None),
        ]:
            limits = {
                "limit_id": "codex",
                "primary_limit": {"window_minutes": 300, "used_percent": 99},
            }
            if position:
                limits[position] = {
                    "window_minutes": 10080,
                    "used_percent": 37,
                    "resets_at": reset,
                }
            state = {
                "thread": {"name": name},
                "config": {"statusline_items": ["thread-name", "weekly-limit"]},
                "account": {"rate_limits": [limits]},
            }
            requests.append(
                {
                    "method": "resources/read",
                    "id": len(requests),
                    "params": {
                        "uri": "ui://weekly-reset/footer",
                        "_meta": {"com.openai/codex-statusline-state": state},
                    },
                }
            )

        result = subprocess.run(
            [sys.executable, str(PROVIDER)],
            input="".join(
                json.dumps({"jsonrpc": "2.0", **request}) + "\n" for request in requests
            ),
            env={**os.environ, "TZ": "Europe/Berlin"},
            capture_output=True,
            text=True,
            check=True,
            timeout=5,
        )
        tools, *responses = [
            json.loads(line)["result"] for line in result.stdout.splitlines()
        ]
        metadata = tools["tools"][0]["_meta"]["openai/ui"]
        self.assertEqual(
            metadata["entrypoints"],
            [{"type": "statusline", "resourceUri": "ui://weekly-reset/footer"}],
        )
        rows = []
        for response in responses:
            tree = json.loads(response["contents"][0]["text"])
            rows.append([item["children"][0] for item in tree["children"]])
        self.assertEqual(
            rows,
            [
                ["First", "Weekly 63% left · Reset Mi 23.12. 13:23"],
                ["Second", "Weekly 63% left · Reset Mi 30.12. 13:23"],
                ["Third", "Weekly 63% left"],
                ["Offline"],
            ],
        )
