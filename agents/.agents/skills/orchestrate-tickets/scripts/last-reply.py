#!/usr/bin/env python3
"""Print the last replies of a delegated Claude Code or Codex session from its transcript.

Usage: last-reply.py --ledger <ledger.json> --name <agent-name> [--count N]
       last-reply.py --session-id <id> [--kind codex] [--count N]
       last-reply.py --agent <herdr agent name> [--count N]

A Claude transcript is ~/.claude/projects/<cwd slug>/<session-id>.jsonl; launch-agent.py
records the session ID under ledger.resources.sessions. A Codex transcript is
~/.codex/sessions/<date>/rollout-*-<session-id>.jsonl; its replies include the full
output of a /review. --agent takes the kind and the session ID from `herdr agent get`.
The output gives the last N assistant texts with their times, and the time and kind of
the last transcript entry. For Codex only the last task counts: its replies, and exit 2
while that task is not complete, so an earlier round's answer never passes for the current one.
A dialog, an API error, or a prompt that waits for input shows only on the screen:
read the pane for those.
"""
import argparse
import itertools
import json
import subprocess
import sys
from pathlib import Path

PROJECTS = Path.home() / '.claude' / 'projects'
CODEX_SESSIONS = Path.home() / '.codex' / 'sessions'


def parse_arguments():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument('--name', help='agent name in ledger.resources.sessions (needs --ledger)')
    source.add_argument('--session-id')
    source.add_argument('--agent', help='live Herdr agent name; kind and session ID from `herdr agent get`')
    parser.add_argument('--kind', choices=['claude', 'codex'], default='claude')
    parser.add_argument('--ledger', type=Path)
    parser.add_argument('--count', type=int, default=1)
    return parser.parse_args()


def session_id_from_ledger(ledger_path, name):
    sessions = json.loads(ledger_path.read_text()).get('resources', {}).get('sessions', [])
    matches = [session for session in sessions if session.get('name') == name and session.get('session_id')]
    if not matches:
        sys.exit(f'no session with a session_id for {name} in {ledger_path}')
    return matches[-1]['session_id']


def assistant_texts(records):
    for record in records:
        message = record.get('message') or {}
        content = message.get('content')
        if record.get('type') != 'assistant' or not isinstance(content, list):
            continue
        text = '\n'.join(part['text'] for part in content if isinstance(part, dict) and part.get('type') == 'text').strip()
        if text:
            yield record.get('timestamp', '?'), text


def last_entry(records):
    for record in reversed(records):
        if record.get('timestamp'):
            message = record.get('message') or {}
            content = message.get('content')
            parts = [part.get('type') for part in content if isinstance(part, dict)] if isinstance(content, list) else []
            return f"{record['timestamp']} {record.get('type')} {'/'.join(parts)}".strip()
    return 'none'


def herdr_session(agent_name):
    result = subprocess.run(['herdr', 'agent', 'get', agent_name], capture_output=True, text=True)
    if result.returncode != 0:
        sys.exit(f'herdr agent get {agent_name}: {result.stderr.strip() or result.stdout.strip()}')
    agent = json.loads(result.stdout)['result']['agent']
    session = agent.get('agent_session') or {}
    if not session.get('value'):
        candidates = codex_candidates(agent.get('cwd')) if agent.get('agent') == 'codex' else []
        listing = ''.join(f'\n  --session-id {session_id}  {started}  {prompt}' for session_id, started, prompt in candidates)
        sys.exit(f'herdr reports no session ID for {agent_name}; pass --session-id with --kind {agent.get("agent")}'
                 + (f'. Newest Codex sessions in {agent.get("cwd")}:{listing}' if listing else ''))
    return agent.get('agent'), session['value']


def codex_records(transcript):
    """The records of [transcript] and whether the file ended in the middle of a line still being written."""
    records = []
    with transcript.open('rb') as lines:
        for line in lines:
            if not line.strip():
                continue
            try:
                records.append(json.loads(line.decode('utf-8')))
            except (UnicodeDecodeError, json.JSONDecodeError):
                return records, True
    return records, False


def codex_candidates(cwd, limit=3):
    """The newest Codex sessions started in [cwd]: (session ID, start time, start of the first prompt)."""
    candidates = []
    for transcript in sorted(CODEX_SESSIONS.glob('*/*/*/rollout-*.jsonl'), key=lambda path: path.stat().st_mtime,
                             reverse=True):
        meta = session_meta(transcript)
        if meta.get('cwd') != cwd:
            continue
        prompt = next((text for record in codex_records(transcript)[0] if (text := user_prompt(record))), '')
        candidates.append((meta.get('id', '?'), meta.get('timestamp', '?'), prompt[:80].replace('\n', ' ')))
        if len(candidates) == limit:
            break
    return candidates


def session_meta(transcript):
    """The session_meta payload, from the first lines only (the whole transcript of another project is not read)."""
    with transcript.open('rb') as lines:
        for line in itertools.islice(lines, 5):
            try:
                record = json.loads(line.decode('utf-8')) if line.strip() else {}
            except (UnicodeDecodeError, json.JSONDecodeError):
                return {}  # a transcript still being created: not a candidate yet
            if record.get('type') == 'session_meta':
                return record.get('payload') or {}
    return {}


def message_text(payload):
    return '\n'.join(part.get('text', '') for part in payload.get('content') or [] if isinstance(part, dict)).strip()


def user_prompt(record):
    payload = record.get('payload') or {}
    if record.get('type') == 'response_item' and payload.get('type') == 'message' and payload.get('role') == 'user':
        text = message_text(payload)
        return None if text.startswith(('<', '# AGENTS.md')) else text or None
    return None


def codex_text(record):
    """A reply of the reviewer: an assistant message, or the full output of a /review."""
    payload = record.get('payload') or {}
    if record.get('type') != 'response_item' or payload.get('type') != 'message':
        return None
    text = message_text(payload)
    if payload.get('role') == 'assistant':
        return text or None
    if payload.get('role') == 'user' and '<action>review</action>' in text and '<results>' in text:
        return review_results(text)
    return None


def review_results(text):
    """The /review output between the outer <results> tags; None while the closing tag is missing."""
    body = text.split('<results>', 1)[1].rstrip()
    if body.endswith('</user_action>'):
        body = body[:-len('</user_action>')].rstrip()
    return body[:-len('</results>')].strip() if body.endswith('</results>') else None


def task_event(record):
    payload = record.get('payload') or {}
    if record.get('type') == 'event_msg' and payload.get('type') in ('task_started', 'task_complete'):
        return payload['type']
    return None


def last_task(records):
    """The records of the last task (from its task_started on) and whether it is complete."""
    starts = [index for index, record in enumerate(records) if task_event(record) == 'task_started']
    if not starts:
        return [], False
    task = records[starts[-1]:]
    return task, any(task_event(record) == 'task_complete' for record in task)


def distinct_replies(records):
    replies = []
    for record in records:
        text = codex_text(record)
        if text and all(text != seen for _, seen in replies):
            replies.append((record.get('timestamp', '?'), text))
    return replies


def final_answer(task):
    """The final answer of a complete task: the last message of its task_complete, else its /review output."""
    for record in reversed(task):
        if task_event(record) == 'task_complete':
            message = ((record.get('payload') or {}).get('last_agent_message') or '').strip()
            if message:
                return record.get('timestamp', '?'), message
    reviews = [(record.get('timestamp', '?'), text) for record in task
               if (record.get('payload') or {}).get('role') == 'user' and (text := codex_text(record))]
    return reviews[-1] if reviews else None


def print_codex(session_id, count):
    transcripts = sorted(CODEX_SESSIONS.glob(f'*/*/*/rollout-*-{session_id}.jsonl'))
    if not transcripts:
        sys.exit(f'no Codex transcript for session {session_id} under {CODEX_SESSIONS}')
    records, cut = codex_records(transcripts[-1])
    task, complete = last_task(records)
    answer = final_answer(task) if complete and not cut else None
    if answer is None:
        for timestamp, text in distinct_replies(task)[-count:]:
            print(f'--- {timestamp} (progress)\n{text}\n')
        state = 'still being written' if cut else 'complete without a final answer' if complete else 'not complete'
        print(f'last task: {state}; read the pane')
        return 2
    earlier = [reply for reply in distinct_replies(task) if reply[1] != answer[1]][-(count - 1):] if count > 1 else []
    for timestamp, text in [*earlier, answer]:
        print(f'--- {timestamp}\n{text}\n')
    print('last task: complete')
    return 0


def main():
    arguments = parse_arguments()
    if arguments.name and not arguments.ledger:
        sys.exit('--name needs --ledger')
    kind = arguments.kind
    if arguments.agent:
        kind, session_id = herdr_session(arguments.agent)
    else:
        session_id = arguments.session_id or session_id_from_ledger(arguments.ledger, arguments.name)
    if kind == 'codex':
        return print_codex(session_id, arguments.count)
    if kind != 'claude':
        sys.exit(f'no transcript reader for agent kind {kind}')
    transcripts = sorted(PROJECTS.glob(f'*/{session_id}.jsonl'))
    if not transcripts:
        sys.exit(f'no transcript for session {session_id} under {PROJECTS}')
    records = [json.loads(line) for line in transcripts[-1].read_text().splitlines() if line.strip()]
    for timestamp, text in list(assistant_texts(records))[-arguments.count:]:
        print(f'--- {timestamp}\n{text}\n')
    print(f'last entry: {last_entry(records)}')
    return 0


if __name__ == '__main__':
    sys.exit(main())
