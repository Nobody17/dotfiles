#!/usr/bin/env python3
"""Render the Antigravity CLI status bar from the session JSON payload on stdin."""

from collections.abc import Callable
import json
import os
from pathlib import Path
import subprocess
import sys
from typing import Any

USAGE_WINDOWS = (
    (
        "five_hour",
        "5h",
        ("-5h", "_5h", "-five-hour", "_five_hour"),
        ("5h", "five_hour"),
    ),
    (
        "weekly",
        "7d",
        ("-weekly", "_weekly", "-7d", "_7d", "-seven-day", "_seven_day"),
        ("weekly", "7d", "seven_day"),
    ),
    (
        "monthly",
        "30d",
        ("-monthly", "_monthly", "-30d", "_30d", "-thirty-day", "_thirty_day"),
        ("monthly", "30d", "thirty_day"),
    ),
)
CONTEXT_USAGE_KEYS = (
    "input_tokens",
    "output_tokens",
    "cache_creation_input_tokens",
    "cache_read_input_tokens",
)
GIT_TIMEOUT_SECONDS = 1.5
SEGMENT_SEPARATOR = " · "


def is_number(value: Any) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def parse_session_payload(raw_input: str) -> dict[str, Any]:
    stripped_input = raw_input.strip()
    if not stripped_input:
        return {}
    try:
        parsed_value = json.loads(stripped_input)
    except json.JSONDecodeError:
        return {}
    return parsed_value if isinstance(parsed_value, dict) else {}


def resolve_working_directory(
    session_payload: dict[str, Any],
    fallback_directory: str,
) -> str:
    workspace = session_payload.get("workspace")
    if isinstance(workspace, dict):
        workspace_directory = workspace.get("current_dir")
        if isinstance(workspace_directory, str) and workspace_directory.strip():
            return workspace_directory.strip()
    current_directory = session_payload.get("cwd")
    if isinstance(current_directory, str) and current_directory.strip():
        return current_directory.strip()
    return fallback_directory


def format_directory_name(working_directory: str) -> str:
    trimmed_directory = working_directory.rstrip("/")
    if not trimmed_directory:
        return "/"
    return Path(trimmed_directory).name or working_directory


def extract_branch_from_payload(session_payload: dict[str, Any]) -> str:
    version_control = session_payload.get("vcs")
    if isinstance(version_control, dict):
        branch_name = version_control.get("branch")
        if isinstance(branch_name, str) and branch_name.strip():
            return branch_name.strip()
    return ""


def read_git_branch(working_directory: str) -> str:
    if not working_directory:
        return ""
    try:
        completed_process = subprocess.run(
            [
                "git",
                "-C",
                working_directory,
                "--no-optional-locks",
                "branch",
                "--show-current",
            ],
            capture_output=True,
            text=True,
            timeout=GIT_TIMEOUT_SECONDS,
            check=False,
        )
    except (OSError, subprocess.SubprocessError):
        return ""
    if completed_process.returncode != 0:
        return ""
    return completed_process.stdout.strip()


def format_token_count(token_count: int) -> str:
    if token_count >= 999_950:
        return f"{token_count / 1_000_000:.1f}M"
    if token_count >= 1_000:
        return f"{token_count / 1_000:.1f}k"
    return str(token_count)


def extract_context_tokens(context_window: dict[str, Any]) -> tuple[int, int] | None:
    maximum_value = context_window.get("context_window_size")
    if not is_number(maximum_value) or int(maximum_value) <= 0:
        return None
    maximum_tokens = int(maximum_value)

    current_usage = context_window.get("current_usage")
    if isinstance(current_usage, dict):
        numeric_counts = [
            int(current_usage[usage_key])
            for usage_key in CONTEXT_USAGE_KEYS
            if is_number(current_usage.get(usage_key))
        ]
        if numeric_counts:
            return max(0, sum(numeric_counts)), maximum_tokens

    used_percentage = context_window.get("used_percentage")
    if is_number(used_percentage):
        estimated_tokens = round((float(used_percentage) / 100.0) * maximum_tokens)
        return max(0, estimated_tokens), maximum_tokens

    return 0, maximum_tokens


def format_context_segment(session_payload: dict[str, Any]) -> str:
    context_window = session_payload.get("context_window")
    if not isinstance(context_window, dict):
        return ""
    token_pair = extract_context_tokens(context_window)
    if token_pair is None:
        return ""
    current_tokens, maximum_tokens = token_pair
    return f"{format_token_count(current_tokens)}/{format_token_count(maximum_tokens)}"


def calculate_used_percentage(bucket_data: dict[str, Any]) -> float | None:
    if is_number(bucket_data.get("used_percentage")):
        raw_percentage = float(bucket_data["used_percentage"])
    elif is_number(bucket_data.get("remaining_percentage")):
        raw_percentage = 100.0 - float(bucket_data["remaining_percentage"])
    elif is_number(bucket_data.get("remaining_fraction")):
        raw_percentage = (1.0 - float(bucket_data["remaining_fraction"])) * 100.0
    else:
        return None
    return min(100.0, max(0.0, raw_percentage))


def format_percentage(used_percentage: float) -> str:
    rounded_percentage = round(used_percentage)
    if rounded_percentage == 100 and used_percentage < 100.0:
        rounded_percentage = 99
    return f"{rounded_percentage}%"


def matches_window(
    bucket_name: str,
    suffixes: tuple[str, ...],
    exact_names: tuple[str, ...],
) -> bool:
    normalized_name = bucket_name.strip().lower()
    return normalized_name in exact_names or normalized_name.endswith(suffixes)


def preferred_model_family(session_payload: dict[str, Any]) -> str:
    model = session_payload.get("model")
    if not isinstance(model, dict):
        return ""
    identifier_parts = [
        str(model.get(field_name, "")).lower()
        for field_name in ("id", "display_name")
        if isinstance(model.get(field_name), str)
    ]
    combined_identifier = " ".join(identifier_parts)
    if "gemini" in combined_identifier:
        return "gemini"
    if "claude" in combined_identifier:
        return "claude"
    return ""


def collect_matching_buckets(
    session_payload: dict[str, Any],
    suffixes: tuple[str, ...],
    exact_names: tuple[str, ...],
) -> list[tuple[str, float]]:
    matching_buckets: list[tuple[str, float]] = []
    for container_key in ("quota", "rate_limits"):
        container = session_payload.get(container_key)
        if not isinstance(container, dict):
            continue
        for bucket_name, bucket_data in container.items():
            if not isinstance(bucket_name, str) or not isinstance(bucket_data, dict):
                continue
            if not matches_window(bucket_name, suffixes, exact_names):
                continue
            used_percentage = calculate_used_percentage(bucket_data)
            if used_percentage is not None:
                matching_buckets.append((bucket_name.lower(), used_percentage))
    return matching_buckets


def select_window_percentage(
    session_payload: dict[str, Any],
    suffixes: tuple[str, ...],
    exact_names: tuple[str, ...],
) -> float | None:
    matching_buckets = collect_matching_buckets(session_payload, suffixes, exact_names)
    if not matching_buckets:
        return None

    family = preferred_model_family(session_payload)
    if family == "gemini":
        family_buckets = [
            percentage for name, percentage in matching_buckets if "gemini" in name
        ]
        if family_buckets:
            return max(family_buckets)
    elif family == "claude":
        family_buckets = [
            percentage
            for name, percentage in matching_buckets
            if "claude" in name or "3p" in name
        ]
        if family_buckets:
            return max(family_buckets)

    return max(percentage for _name, percentage in matching_buckets)


def format_usage_segments(session_payload: dict[str, Any]) -> list[str]:
    usage_segments: list[str] = []
    for _window_name, window_label, suffixes, exact_names in USAGE_WINDOWS:
        used_percentage = select_window_percentage(
            session_payload,
            suffixes,
            exact_names,
        )
        if used_percentage is not None:
            usage_segments.append(f"{window_label} {format_percentage(used_percentage)}")
    return usage_segments


def render_status_line(
    session_payload: dict[str, Any],
    fallback_directory: str,
    branch_lookup: Callable[[str], str] = read_git_branch,
) -> str:
    working_directory = resolve_working_directory(session_payload, fallback_directory)
    branch_name = extract_branch_from_payload(session_payload) or branch_lookup(
        working_directory
    )
    context_segment = format_context_segment(session_payload)

    status_segments = [format_directory_name(working_directory)]
    if branch_name:
        status_segments.append(branch_name)
    if context_segment:
        status_segments.append(context_segment)
    status_segments.extend(format_usage_segments(session_payload))
    return SEGMENT_SEPARATOR.join(segment for segment in status_segments if segment)


def main() -> None:
    session_payload = parse_session_payload(sys.stdin.read())
    sys.stdout.write(render_status_line(session_payload, os.getcwd()))


if __name__ == "__main__":
    main()
