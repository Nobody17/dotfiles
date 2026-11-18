Shared global instructions live in `agents/.agents/AGENTS.md` (installed as `~/.agents/AGENTS.md`), tracked by this
repository. Codex and Antigravity link to it and Claude imports it.

Repo-owned skills use folder links under `codex/.codex/skills/`. These preserve
Codex discovery when Stow installs the shared copy with individual file links.
Codex CLI 0.165.0 follows skill folder links but skips a symlinked `SKILL.md`.

Machine-local instructions live in `~/.agents/local.md`,
outside the repository. Each application adds their contents automatically:

- Claude imports the file from its global `CLAUDE.md`.
- Pi reads its global `APPEND_SYSTEM.md`, a local symlink to the file.
- Antigravity reads `~/.gemini/config/GEMINI.md`, a local symlink to the file.
  A file in `rules/` would need YAML frontmatter, or Antigravity drops it.
- Codex runs a global `SessionStart` hook which outputs the file as developer
  context on startup, resume, clear, and compaction. No matcher restricts it.

Install the shared links with `./stow.fish --no-adopt agents codex antigravity claude pi`;
`stow.fish` (and `!install/install.fish`) runs `python3 '!install/agent-instructions.py'`
automatically. The installer preserves existing
Codex hooks, Antigravity CLI settings, and local instructions. It also links
`~/.gemini/config/skills` to `~/.agents/skills`, so the Antigravity app and
the `agy` CLI (installed by mise) see every shared skill. It adds
`"agentMode": "auto"` and `read_file` permissions for the shared skill folders to
`~/.gemini/antigravity-cli/settings.json`, so agy starts in Auto mode and reads global skills
without prompting. It also sets `statusLine` in that file to run
`~/.gemini/antigravity-cli/statusline-command.py`. The repo does not track that file, because agy
writes machine-local data into it. If the file already has an `agentMode` or permission rules, the
installer keeps them. It stops if
Antigravity already has its own skills folder or `GEMINI.md`. It stops if Pi already has a different
appended system prompt, so those instructions can be merged deliberately.

In Codex, open `/hooks` and trust `Loading machine-local instructions` once.
Codex skips untrusted hooks. Restart sessions after setup or instruction edits.
The Codex hook allows approximately 16,000 tokens before output is shortened;
keep machine-local instructions below that limit.

This setup uses the default application home directories and POSIX shell.

The Fish `codex` function adds `--no-daemon` inside Herdr. A shared Codex
server inherits one pane's environment, so session hooks can report other
chats to that pane. A separate server for each terminal keeps the pane and
chat IDs together. Herdr's automatic `codex resume <id>` commands use this
function too. Explicit remote connections, `agents`, and `remote-control`
commands retain their normal behavior.

Install `fish/.config/fish/functions/codex.fish` as
`~/.config/fish/functions/codex.fish`. Existing Codex processes keep their
current server connection until they exit. In a pane that returned as a
shell, run `codex resume` and select the missing chat. Herdr needs its
Codex integration installed and trusted to save the chat ID for the next
restart. See [Codex CLI options](https://learn.chatgpt.com/docs/cli/reference)
and [Herdr session restore](https://herdr.dev/docs/session-state/).

References: [Codex hooks](https://learn.chatgpt.com/docs/hooks),
[Claude imports](https://code.claude.com/docs/en/memory),
[Pi system prompt](https://github.com/badlogic/pi-mono/tree/main/packages/coding-agent#system-prompt).
