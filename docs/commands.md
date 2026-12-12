# Command reference

[Documentation](README.md) · [First publication](../README.md)

```text
pub [-C DIR] COMMAND [ARGUMENTS...]
```

| Task | Commands |
| --- | --- |
| Install the command | [Installation](#installation) · [TAB completion](#bash-completion) |
| Set up a public checkout | [init](#pub-init) · [audit-parent](#pub-audit-parent) · [load](#pub-load) |
| Inspect and publish an edition | [status](#pub-status) · [review](#pub-review) |
| Check shell output | [prompt](#pub-prompt) · [Exit codes](#shell-behavior-and-exit-codes) |
| Remove publication settings | [kys](#pub-kys) |

Use `-h` or `--help` at any level, including `pub audit-parent rm --help`. Brackets mark optional arguments. `PATH...` means one or more paths. Quote each argument containing spaces. If an Original or edition name starts with a dash, put options first and use `--` before the positional names, as in `pub review --continue -- -notes short`.

## Installation

On Ubuntu or WSL, use Python 3.11 or newer and Git. Configure a Git author name and email for approvals. Run `./install.sh` in the `pub` source directory.

If the installation’s `bin` directory is already on `PATH`, `./install.sh && pub --help` works immediately. Otherwise, the installer adds an entry to `~/.bashrc` for future Bash sessions. It runs in a separate process, so it cannot change the current shell’s `PATH`. Run the printed `export` command to use `pub` in this shell, or open a new Bash terminal.

To install and check the default executable in one step, regardless of the current `PATH`, run

```sh
./install.sh && "$HOME/.local/bin/pub" --help
```

Use `./install.sh --no-modify-path` to leave `~/.bashrc` untouched.

For a custom location, run `./install.sh --prefix "$HOME/tools"`. The installer uses `--prefix DIR`, then `$PREFIX`, then `$HOME/.local`. Rerun the installer after updating the source. It leaves your mappings and audit history untouched.

Use a filesystem that supports hard links and atomic rename exchange for public files. On WSL, a checkout in the Linux filesystem is a good starting point. See [recovery](recovery.md) if replacing an existing destination fails.

## Choosing the checkout

Run commands inside the public Git checkout or one of its registered audit checkouts. In an audit, `pub` finds the owning public checkout and reads its `publist.toml`. You still name the Original and edition explicitly for a review.

Put `-C DIR` **before** the command to work from another directory. Relative command-line paths, including audit parents and `--clear` selections, start at that directory. Relative paths in `publist.toml` always start at the public root.

```sh
pub -C "$HOME/public" status notes short
pub -C "$HOME/public/notes.md-pub.git" status notes short
```

These examples assume the [mapping](configuration.md) names `~/writing/notes.md` as `notes`. The `full` edition goes to `articles/notes.md`, and `short` goes to `examples/notes-short.md`. Both use `notes.md-pub.git` in the public root.

## pub init

```text
pub init [--audit-parent PATH...]
```

Creates the ignored `publist.toml` template and adds missing `/publist.toml` and `*.git` rules to the root `.gitignore`. Repeating the command preserves your mapping. It also handles [legacy configuration](configuration.md).

Enter one search directory per line, then a blank line. Press Enter immediately to keep the current list, initially the public root. For unattended setup, supply the whole list with `--audit-parent`. Run this example from the public root.

```sh
pub init --audit-parent . "$HOME/private reviews"
```

## pub audit-parent

| Command | Effect |
| --- | --- |
| `pub audit-parent ls` | Print effective search directories in order. |
| `pub audit-parent add PATH...` | Append directories to the list. |
| `pub audit-parent set PATH...` | Replace the list. Include the public root explicitly to keep it. |
| `pub audit-parent rm PATH...` | Unregister directories. Removing the last restores the public root. |

Registration creates missing directories. Each parent covers its descendants. Changing the list leaves audits in place. Removing the only parent covering an audit hides its history until you add it back.

## pub load

`pub load` checks the whole mapping and initializes missing audits, one per Original. It prints `Created` or `Existing` with each name and path. You can run it with the private files offline, after changing the mapping, or after an interruption.

New audits start empty. Existing reviews, history and unlisted audits remain intact. This step is optional because `pub review` creates its audit on demand.

## pub status

```text
pub status [ORIGINAL [EDITION]]
```

| Command | Output |
| --- | --- |
| `pub status` | Summary of all configured editions. |
| `pub status notes` | Summary for one Original. |
| `pub status notes short` | Full IDs, branch, audit and review file paths, destination and pending work. |

Here `full` has been delivered once and `short` is in its first review.

```text
ORIGINAL  EDITION  BASELINE  APPROVAL  STATE
notes  full  39df987e96ec  b7f18feaf89c  IDLE
notes  short  -  -  REVIEWING
```

`BASELINE` and `APPROVAL` identify the private snapshot and approval commit from the last successful delivery to that edition and destination. A dash means no recorded delivery. Detailed status can show a planned audit path before the directory exists.

| State | Next action |
| --- | --- |
| `UNPUBLISHED` | Start the first review. |
| `IDLE` | Start another review when ready. |
| `REVIEWING` | Inspect the candidate. Repeating the review command completes interrupted preparation. |
| `PENDING_DELIVERY` | Check detailed status and [resume delivery](recovery.md) with `--continue`. |

## pub review

```text
pub review ORIGINAL EDITION [--continue]
```

`pub review notes short` captures or reuses a private snapshot and prepares the candidate in the audit checkout. Running it again shows the existing session. Only one edition per Original can have pending work.

Inspect the entire review file and its staged diff. Resolve conflicts and stage your edits before approving. See the [review guide](review.md) for the full workflow.

**`pub review notes short --continue` authorizes delivery.** It commits staged changes or selects the current clean audit commit. It writes the approved file to the public working tree. You decide when to stage, commit or distribute the public file.

If delivery paused, the same command retries the pinned approval. After success, a repeat reports the previous delivery. If continuation had to finish preparing a candidate, it stops for inspection first.

## pub prompt

Inside an audit with pending work, `pub prompt` prints a segment such as `(rls/short|REVIEWING)` without a newline. It includes a Git operation when one is active. Elsewhere it normally prints nothing. To prepend it to your current Bash prompt, run

```bash
PS1='$(pub prompt) '"$PS1"
```

## Bash completion

Type `pub re` and press TAB. Completion also suggests options, Original names, editions, directory arguments, registered parents, and owned audit paths. Only completion for `kys --clear` searches recursively. Type at least `a` to get the `all` suggestion.

The installer generates `pub.bash` beside `.pubconfig` in `$XDG_CONFIG_HOME/pub` and links it from `DIR/share/bash-completion/completions/pub` under the chosen prefix. An unset, empty, or relative `XDG_CONFIG_HOME` defaults to `~/.config`. If Bash does not load it automatically, source the path the installer prints. With default settings, run

```bash
source ~/.config/pub/pub.bash
```

## pub kys

**Every form removes the checkout’s `publist.toml` and audit-parent settings.** Public output files and ignore rules remain. Adding `--clear` permanently deletes the selected audit history, including any open review, without a confirmation prompt.

| Command | Audits deleted |
| --- | --- |
| `pub kys` | None. |
| `pub kys --clear AUDIT` | One owned audit, by path or unique basename. |
| `pub kys --clear PARENT` | Owned audits under that registered parent. The directory remains. |
| `pub kys --clear all` | Owned audits under all currently registered parents. |

A basename such as `notes.md-pub.git` first resolves as a local path if it exists. Use the full path from detailed status to avoid ambiguity. After an interruption, retry the same selection from the same directory. See [recovery](recovery.md).

## Shell behavior and exit codes

`status` and `audit-parent ls` leave publication state unchanged but can create [lock files](storage.md). Help, TAB completion and `prompt` take no checkout locks. The other commands can write configuration, audit state or public files.

| Code | Meaning |
| --- | --- |
| `0` | Success, including help, an open review or an already completed delivery. |
| `1` | A command failed or paused. Check the diagnostic on standard error and inspect status. |
| `2` | Argument parsing failed. Check the command’s help. |
| `130` | Interrupted with Ctrl+C during command execution. |

A prepared review can still contain conflicts. Check detailed status before approving. For the internal command flow, see the [implementation guide](implementation.md).
