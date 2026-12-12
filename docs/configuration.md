# Configure a public checkout

[Documentation](README.md) · [Command reference](commands.md) · [Storage](storage.md)

A public checkout has one **mapping** (`publist.toml`) and an ordered list of **audit parents**. The mapping says which files to publish. The parents tell `pub` where to find the private Git repositories used for review.

## Initialize the checkout

From the root of a new public Git working tree, run

```sh
pub init
pub audit-parent ls
```

At the prompt, press Enter to keep the current list. The default is the public root. To replace the list, enter one directory per line and finish with a blank line. For unattended setup, you can give the whole list in one command.

```sh
pub init --audit-parent . "$HOME/private reviews"
```

`pub init` creates an editable example and ensures the root `.gitignore` contains effective rules for `/publist.toml` and `*.git`. Running it again preserves your mapping. **Keep both the mapping and the audit repositories private.** Forcing them into the public index or pushing an audit repository can expose the Original.

## Map one Original to two editions

Replace the example in the root `publist.toml` with your own entries. Save the file as UTF-8.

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

- **Original** — Give each `[[file]]` a unique name and source path. `src` accepts an absolute path, a path beginning with `~/`, or a path relative to the public root. If the source lives inside the public checkout, make sure Git ignores it and the index contains no entry for it.
- **Edition** — Define at least one `[[file.edition]]` per Original. Its name must work as a Git branch under `rls/`. Names within one Original must be distinct. Choose either `short` or `short/web` because Git cannot store both branch names together.
- **Destination** — Each `dst` names a file relative to the public root. Use separate paths for every output. Avoid symlinks, nested repositories, `..`, `.git` and components starting with `.pub-delivery-`. Keep sources, outputs, mappings and audits separate, including hard links.

Both editions share `notes.md-pub.git/`. To prepare it and check its location, run

```sh
pub load
pub status notes short
```

`pub load` checks the whole mapping and creates missing audits. It can run while sources are offline. Rerun it after edits without disturbing open reviews or removing unlisted audits. You can also go straight to [review](review.md), which creates an audit on demand. Before creation, detailed status shows the proposed audit path.

## Choose where audits live

Relative parent paths use the directory selected by `-C` or the current working directory. Registration creates missing directories. Use ordinary directories without symlinks or components ending in `.git`. An audit inside another Git checkout must be ignored and untracked there too. Ignore rules must also cover temporary `.pub-delivery-*.git` **files** beside public destinations.

`pub` searches parents recursively, skipping symlinks, Git metadata and unrelated nested repositories. An ancestor covers its descendants, so registering both keeps the ancestor. Removing the last parent restores the public root. Overrides are keyed by the absolute checkout root in `$XDG_CONFIG_HOME/pub/.pubconfig`, normally `~/.config/pub/.pubconfig`.

A match requires the same **public root, Original name and absolute source path**. Two checkouts can share a parent. For new audits, `pub` tries parents in list order. When source filenames collide, `pub` can use another parent or a `pub-<hash>/` subdirectory. Two discovered copies of one audit cause an ambiguity error. Keep backups outside the search directories.

### Move an audit

Changing the parent list leaves files in place. To move the example audit, start at the public root, verify the target name is free and move the entire directory, including its hidden `.git/`.

```sh
pub audit-parent add "$HOME/private-reviews"
mv -n -- notes.md-pub.git "$HOME/private-reviews/"
pub status notes short
```

Check the reported path before removing any old parent. Losing coverage can hide existing work and cause the next load or review to start a fresh audit.

Moving the public checkout, renaming an Original or changing its absolute source path changes the lookup key. Restoring the old identity and parent coverage reconnects the history. Each edition name and destination pair has its own delivery history. A new pair starts from the full Original. Finish any open review before editing those fields.

## Migrate and back up

For a legacy checkout with an ignored, untracked `publish.toml`, run `pub init` before moving audits. If `publist.toml` is absent, `pub` recognizes the old mapping, removes per-file `audit_parent` settings and records ownership of local audits. Include their locations in the new parent list. Existing reviews and approvals survive migration. See [recovery](recovery.md) if setup stops midway.

Back up the Originals, `publist.toml`, parent settings and complete audit directories, including the working files and hidden Git data. A public clone omits this private [state](storage.md).

## Remove configuration

`pub kys` deletes the mapping and this checkout’s parent override. Public outputs, ignore rules and audits remain. To reuse retained audits, restore the mapping and parent coverage under the same checkout root.

**Adding `--clear` permanently deletes selected audits, including open reviews.** An owned audit path or unique basename selects one repository. A registered parent selects this checkout’s audits beneath it. `all` covers every registered parent, including audits left over from removed mappings. Parent directories and other checkouts’ audits remain. See the [command reference](commands.md) for syntax.
