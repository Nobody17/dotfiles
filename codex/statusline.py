"""Codex terminal footer with the local reset time for the weekly limit."""

import json
import subprocess
import sys
from datetime import datetime
from pathlib import Path

URI = "ui://weekly-reset/footer"
TOOL = {
    "name": "statusline",
    "title": "Weekly reset",
    "description": "Show the Codex footer with the weekly reset in local time.",
    "inputSchema": {"type": "object", "properties": {}},
    "_meta": {
        "openai/ui": {"entrypoints": [{"type": "statusline", "resourceUri": URI}]}
    },
}


def weekly_limit(account):
    for limits in account.get("rate_limits", []):
        if limits.get("limit_id") != "codex":
            continue
        for key in ("primary_limit", "secondary_limit"):
            window = limits.get(key)
            if not window or window.get("window_minutes") != 7 * 24 * 60:
                continue
            remaining = max(0, 100 - window["used_percent"])
            label = f"Weekly {remaining:.0f}% left"
            if window.get("resets_at"):
                reset = datetime.fromtimestamp(window["resets_at"])
                weekday = ("Mo", "Di", "Mi", "Do", "Fr", "Sa", "So")[reset.weekday()]
                label += f" · Reset {weekday} {reset:%d.%m. %H:%M}"
            return label


def git_details(directory):
    # The statusline snapshot only supplies the working directory.
    try:
        result = subprocess.run(
            ["/usr/bin/git", "rev-parse", "--show-toplevel", "--abbrev-ref", "HEAD"],
            cwd=directory,
            check=False,
            stdin=subprocess.DEVNULL,
            capture_output=True,
            text=True,
            errors="replace",
            timeout=1,
        )
    except (OSError, subprocess.TimeoutExpired):
        return None, None
    root, _, branch = result.stdout.strip().partition("\n")
    return Path(root).name, branch if result.returncode == 0 else None


def render(state):
    thread = state.get("thread", {})
    model = thread.get("model", {})
    name = model.get("display_name") or "Codex"
    if model.get("reasoning_level"):
        name += " " + model["reasoning_level"]
    directory = thread.get("workspace", {}).get("cwd")
    project, branch = git_details(directory) if directory else (None, None)
    context = thread.get("usage", {}).get("context", {})
    used = context.get("used_percentage")
    size = context.get("context_window_size")
    tokens = context.get("used_tokens")
    fields = {
        "model-with-reasoning": ("model", name),
        "current-dir": ("path", (Path(directory).name or "/") if directory else None),
        "thread-name": ("thread", thread.get("name")),
        "project-name": ("path", project),
        "git-branch": ("branch", branch),
        "context-remaining": (
            "usage",
            f"{100 - used}% left" if used is not None else None,
        ),
        "context-used": ("usage", f"{used}% used" if used is not None else None),
        "weekly-limit": ("limit", weekly_limit(state.get("account", {}))),
        "context-window-size": ("usage", f"{size:,} window" if size else None),
        "used-tokens": ("usage", f"{tokens:,} tokens" if tokens is not None else None),
    }
    items = state.get("config", {}).get("statusline_items", fields)
    children = []
    for item in items:
        color, label = fields.get(item, (None, None))
        if label:
            children.append(
                {
                    "type": "text",
                    "props": {"color": f"status-{color}"},
                    "children": [label],
                }
            )
    return {
        "type": "row",
        "props": {"gap": 2, "rowGap": 0, "wrap": "wrap"},
        "children": children,
    }


def respond(method, params):
    if method == "initialize":
        return {
            "protocolVersion": "2025-06-18",
            "capabilities": {"tools": {}, "resources": {}},
            "serverInfo": {"name": "weekly-reset", "version": "1.0"},
        }
    if method == "ping":
        return {}
    if method == "tools/list":
        return {"tools": [TOOL]}
    if method == "tools/call":
        if params.get("name") != TOOL["name"]:
            raise ValueError("Unknown tool name")
        return {
            "content": [{"type": "text", "text": f"The statusline resource is {URI}."}]
        }
    if method == "resources/list":
        return {
            "resources": [
                {"name": "footer", "uri": URI, "mimeType": "application/json"}
            ]
        }
    if method == "resources/templates/list":
        return {"resourceTemplates": []}
    if method == "resources/read":
        if params.get("uri") != URI:
            raise ValueError("Unknown resource URI")
        state = params.get("_meta", {}).get("com.openai/codex-statusline-state", {})
        return {
            "contents": [
                {
                    "uri": URI,
                    "mimeType": "application/json",
                    "text": json.dumps(render(state), ensure_ascii=False),
                }
            ]
        }
    raise KeyError(method)


def main():
    for line in sys.stdin.buffer:
        reply = {"jsonrpc": "2.0", "id": None}
        try:
            request = json.loads(line)
            if not isinstance(request, dict) or not isinstance(
                request.get("method"), str
            ):
                reply["error"] = {"code": -32600, "message": "Invalid request"}
            elif "id" not in request:
                continue
            else:
                reply["id"] = request["id"]
                reply["result"] = respond(request["method"], request.get("params", {}))
        except json.JSONDecodeError:
            reply["error"] = {"code": -32700, "message": "Parse error"}
        except KeyError:
            reply["error"] = {"code": -32601, "message": "Method not found"}
        except (TypeError, ValueError, AttributeError):
            reply["error"] = {"code": -32602, "message": "Invalid parameters"}
        print(json.dumps(reply), flush=True)


if __name__ == "__main__":
    main()
