# Local Herdr patches

## Numbered jumps

`numbered-jumps.patch` adds client-side shortcuts to Herdr 0.9.5.
Press `Ctrl+B`, release both keys, then press a lowercase letter.

| Key | Where to look for numbers |
| --- | --- |
| `w` | Workspace rows in the sidebar |
| `a` | Agent rows in the sidebar |
| `t` | Tabs in the active workspace |

In the agent and workspace lists, press `j` to move down or `k` to move up.
The arrow keys also work. The numbers stay visible while you move.
Press `Enter` to focus the highlighted entry. Press `Esc` to cancel.
In all three lists, these shortcuts take priority over the highlight.

| Key | Position |
| --- | --- |
| `1` through `9` | 1 through 9 |
| `0` | 10 |
| `Shift+1` through `Shift+9` | 11 through 19 |
| `Shift+0` | 20 |

For tabs you can also press these keys directly after `Ctrl+B`.
Explicit prefix bindings take precedence. If the terminal sends only
the resulting symbol, the client uses the German number row.

The agent list uses the workspace movement keys from
`herdr/.config/herdr/config.toml`. In workspace navigation,
`Ctrl+J` and `Ctrl+K` move between panes.
Numbers follow Herdr's jump order. Scrolling does not renumber the list.
Only visible entries in the first 20 positions get a number.
Numbers align on the right with two spaces after the label.
The compact sidebar keeps the status icon next to a two-digit number.
Tabs get two or three extra columns while their numbers are visible.

After installation, detach an existing client with `Ctrl+B` then `q`
and reconnect to the same session with the new client. The patches
work with the running server of the same version.

## Pane mute

`pane-mute.patch` is the local patch for Herdr 0.9.5. It changes only the client sound decision. A patched client plays no completion sound and no needs-input sound for a pane that has the metadata token `dotfiles_pane_mute`. Toasts, notification navigation, agent status, wait behavior, and terminal bells do not change. The patch does not change the server, the wire protocol, or the CLI.

Mute and unmute a pane with the existing Herdr command:

```sh
herdr pane report-metadata <pane_id> --source dotfiles:pane-mute --token dotfiles_pane_mute=1
herdr pane report-metadata <pane_id> --source dotfiles:pane-mute --clear-token dotfiles_pane_mute
```

The client reads the token from the last snapshot that it received from the server. A pane without an agent entry in that snapshot counts as unmuted. When a state change comes within one render interval of the mute (normally 16 ms), the notification can arrive before the snapshot with the token, and the sound can still play. This is a known limitation.

## Behavioral tests

Apply both patches to the matching upstream release. Run these tests from the root of the source tree.

```sh
cargo test --locked --bin herdr notification_policy::pane_mute_tests::
cargo test --locked --bin herdr ::numbered_jumps::
```

Herdr 0.9.5 needs Rust 1.96.1 and Zig 0.16.0 on `PATH`. Check for five passing mute tests and ten passing jump tests. Cargo also exits successfully when no test matches.

## Installation through mise

`~/.config/mise/config.toml` gives herdr the postinstall hook `postinstall.sh` from this folder. mise first installs the upstream release binary. The hook then builds the same release with the patch and replaces that binary. Steps of the hook:

1. Download the source of the tag `v<version>` from GitHub as a tar archive. This needs no GitHub CLI and no credentials.
2. Apply `pane-mute.patch` and `numbered-jumps.patch` together.
3. Install the Rust toolchain that the release names in `rust-toolchain.toml`, through rustup.
4. Run the behavioral tests above. Each filter must match at least one test.
5. Build the release, then run `herdr --version` on the new binary.
6. Replace the executable and write the stamp file `herdr-local.stamp` next to it.

The hook builds in a temporary folder and removes that folder at the end. It keeps no build cache. A run takes some minutes.

When a step fails, the hook names the step and the version and exits non-zero. The executable stays as it was. mise then keeps that version incomplete: `latest` still selects the previous working version, and the next `mise install` tries the failed version again.

### Prerequisites

The bootstrap order in `!install/install.fish` supplies them:

1. System layer: `curl`, `tar`, `git`, a C compiler, and rustup with a default toolchain (`brew.sh`, `paru.fish`, or `apt/ubuntu.fish` with `apt/cargo.fish`). The hook finds rustup on `PATH`, in `~/.cargo/bin`, or in the Homebrew keg.
2. `stow.fish` links this folder to `~/.config/mise/herdr-local`.
3. mise installs `zig` before herdr (`depends = ["zig"]`). Keep `zig` at the series that the Herdr release asks for. The hook reads the required version from `vendor/libghostty-vt/build.zig.zon` and stops with the value to set when the series differs.

When a prerequisite is missing, the hook stops before the download and tells you how to install it.

The hook downloads the source without the GitHub API. But mise itself asks the GitHub API for the herdr release before the hook runs. Without credentials, GitHub allows 60 API requests an hour, and a first `mise install` of the whole configuration can use them up. herdr then fails with `403 Forbidden` for `api.github.com`. Wait for the reset, or sign in with `gh auth login`, then run `mise install` again.

### Normal updates

Use mise as usual:

```sh
mise up herdr      # or: mise up, mise install
```

Every new Herdr version goes through the hook. A running Herdr server keeps its old binary until you restart it. The hook never stops a server and never closes a pane.

### Check the stamp of the active build

```sh
cat "$(mise where herdr)/herdr-local.stamp"
patches=~/.config/mise/herdr-local
cat "$patches/pane-mute.patch" "$patches/numbered-jumps.patch" |
    shasum -a 256
```

Compare `upstream_version` with `mise current herdr` and `patch_sha256` with the hash of both patches in the order above. A missing stamp means the build is unverified.

### Patch conflict

When the hook stops at `apply client patches`, use the reported file to identify the affected patch. Set `patch_file` to that patch, `old` to the last working version and `new` to the version that failed. Run these commands in `sh`.

```sh
old=0.9.5 new=0.9.6
patch_file=~/.config/mise/herdr-local/pane-mute.patch
mkdir herdr-repair && cd herdr-repair && git init --quiet
curl -fsSL "https://github.com/herdrdev/herdr/archive/refs/tags/v$old.tar.gz" | tar -xz --strip-components=1
git add --all --force && git commit --quiet -m "upstream $old"
git switch --quiet --create patched
git apply "$patch_file" && git add --all --force &&
    git commit --quiet -m "client patch"
git switch --quiet --create upgrade HEAD~1
git rm -r --quiet . && curl -fsSL "https://github.com/herdrdev/herdr/archive/refs/tags/v$new.tar.gz" | tar -xz --strip-components=1
git add --all --force && git commit --quiet -m "upstream $new"
git cherry-pick patched
```

When `git cherry-pick` reports a conflict, fix the files, then run `git add --all` and `git cherry-pick --continue`. Then:

1. Write the updated patch with `git diff HEAD~1 HEAD | sed 's/^ $//' > new.patch`.
2. Apply the other patch in `herdr-repair` and run both test filters.
3. Replace the affected patch with `new.patch`, update the version in this README and run `mise install herdr`.

To stay on the previous version instead, pin it in `config.toml`, for example `version = "0.9.5"`.

### Initial adoption on a computer that already has Herdr

mise runs the hook only when it installs a version. A Herdr version that mise installed before this hook existed stays unpatched. Do not force a reinstall of that version: mise can remove the working copy before the build succeeds. Run the hook by hand on the installed version instead:

```sh
./stow.fish        # in the dotfiles repository: links herdr-local
mise install zig
mise exec zig -- env MISE_TOOL_VERSION="$(mise current herdr)" \
    MISE_TOOL_INSTALL_PATH="$(mise where herdr)" \
    sh ~/.config/mise/herdr-local/postinstall.sh
```

The hook stages the new binary in the install folder and renames it over the old one only after all checks pass. Running servers keep the old binary until you restart them. Then check the stamp as shown above.
