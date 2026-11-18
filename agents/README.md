Shared agent files
==================

`~/.agents/` stays a real directory. Stow links tracked files from this package
with `--no-folding`. Add your own shared skills under `.agents/skills/` here;
add a corresponding link under `claude/.claude/skills/` and allow it in the
root `.gitignore` for Claude discovery. Pi discovers this directory directly,
and Antigravity reads it through the `~/.gemini/config/skills` link.
For Codex, also add a folder link under `codex/.codex/skills/` and allow it in
the root `.gitignore`: Codex CLI 0.165.0 skips an individually symlinked
`SKILL.md`, but discovers a symlink to the whole skill folder.

Third-party skills installed into `~/.agents/skills/` stay outside the repo.
Use `./stow.fish --no-adopt agents claude codex antigravity pi` to avoid adopting installed
files; `stow.fish` also runs `!install/agent-instructions.py` automatically for local
context loading and the Antigravity CLI status bar. `~/.agents/local.md` is machine-local and never stowed.

See [the loading setup](../codex/README.md) for each agent and Codex hook trust.
