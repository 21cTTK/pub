# pub

Keep several public versions of a text file you edit privately. For example, publish your notes as a full article and a short example, then update either version without losing its editorial history.

**You review each change before it goes public.** `pub` copies the approved file into your public Git working tree. You decide when to stage, commit, or push it there.

> [!IMPORTANT]
> This project is purely vibe-coded, including this README. And it's in early development so there's no guarantee of everything actually.

## Install on Ubuntu or WSL

Currently `pub` is only tested on Ubuntu 26.04 LTS, WSL2 with Bash. May works if the environment is similar but who knows.

1. Clone this repository and enter the source directory.

   ```sh
   git clone https://github.com/21cTTK/pub.git
   cd pub
   ```

2. Have Python 3.11 or newer and Git installed. Configure your Git author name and email, then run the installation commands from the `pub/` source directory.

   ```sh
   # install python and git before you run this script:
   # sudo apt update
   # sudo apt install -y python3 python3-pip python3-venv git
   ./install.sh
   ```

3. If you don't know what these lines below mean, just **open a new Bash terminal** to use `pub` or it may not work.

   If `~/.local/bin` is already on `PATH`, you can run `pub` commands immediately. Otherwise, the installer updates `~/.bashrc`. Run the either of these two command to use `pub` in this terminal, or open a new Bash terminal:

    ```sh
    source ~/.bashrc
    # or
    export PATH="$HOME/.local/bin:$PATH"
    ```


The installer also generates Bash TAB completion file at `~/.config/pub/pub.bash` by default. See [installation and shell setup](docs/commands.md) for custom paths and manual activation.

## Publish your first edition

### 1. Choose a private file and a public checkout

This example assumes you have a private file at `~/writing/notes.md`. From the **root of the Git checkout that will receive the public files**, run

```sh
pub init --audit-parent .
# or just `pub init` and choose the public checkout interactively
```

This creates an ignored `publist.toml` and adds ignore rules to `.gitignore`. Replace the sample in `publist.toml` with your mapping.

```toml
[[file]]
name = "notes"
src = "~/writing/notes.md"

    [[file.edition]]
    name = "full"
    dst = "articles/notes.md"

    [[file.edition]]
    name = "short"
    dst = "examples/notes-short.md"
```

The private source is the **Original**. Each **edition** has its own destination and approval history. They share a private Git working tree called the **audit repository**.

### 2. Prepare and inspect the short edition

```sh
pub load
pub review notes short
git -C notes.md-pub.git diff --cached
```

`pub load` is optional. It creates missing audits for the whole mapping. `pub review` can also create one on demand. Use the audit path it prints if it differs from the example.

**The first candidate contains the entire Original.** Open `notes.md-pub.git/content` in your editor, remove anything you want to keep private, and save. Stage your changes in the audit and inspect the complete result.

```sh
git -C notes.md-pub.git add -- content
git -C notes.md-pub.git diff --cached
cat notes.md-pub.git/content
```

### 3. Approve and check the result

Only run `--continue` when the review file is ready to share.

```sh
pub review notes short --continue
pub status notes
git status --short
```

You should see `short` marked `IDLE` and `full` marked `UNPUBLISHED`. Check the delivered file at `examples/notes-short.md`. After editing your Original, start another `pub review notes short` to bring in the changes since that edition’s last delivery. Check previous redactions each time.

Keep `publist.toml` and `*-pub.git/` private. The audit retains full source snapshots. Never force-add it or push it to a public remote. You can also [store audits outside the checkout](docs/configuration.md).

## Where to go next

Browse [all documentation](docs/README.md) or jump to a task.

| I want to… | Guide |
| --- | --- |
| Look up a command, option, or TAB suggestion | [Command reference](docs/commands.md) |
| Configure several files or move an audit | [Configuration](docs/configuration.md) |
| Understand three-way merges and approval commits | [Review and approval](docs/review.md) |
| Resume a paused delivery or recover a competing edit | [Recovery](docs/recovery.md) |
| Find the journal, Git references, and lock files | [Storage](docs/storage.md) |
| Change the implementation or run tests | [Maintainer and code agent guide](docs/implementation.md) |
