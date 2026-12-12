# Review and approve an edition

[Documentation](README.md) · [Configuration](configuration.md) · [Recovery](recovery.md)

Edit and stage the candidate in the private **audit repository**. Approval copies it to the public working tree. Your Original stays unchanged.

Suppose `publist.toml` names `~/writing/notes.md` as the Original `notes`. Both editions share the audit `notes.md-pub.git/`.

| Edition | Public destination | Usual audit branch |
| --- | --- | --- |
| `full` | `articles/notes.md` | `rls/full` |
| `short` | `examples/notes-short.md` | `rls/short` |

## Prepare the short edition

Save your Original and start in the public checkout root. `pub` snapshots the file on disk, including uncommitted edits.

**Back up direct edits to the public destination first.** `pub` checks for changes during review, but it can replace earlier public edits. The public file is never a merge input.

```sh
pub review notes short
pub status notes short
```

The first review of each edition stages the **entire Original**. The examples use the default audit path and filename. Check the `Audit checkout` and `Review file` lines for yours.

```sh
audit=notes.md-pub.git
git -C "$audit" diff --cached
less "$audit/content"
```

Edit `content` to remove private passages, then stage and inspect it.

```sh
git -C "$audit" add -- content
git -C "$audit" status --short
git -C "$audit" diff --cached
less "$audit/content"
```

**Read the whole file before every approval.** Later edits to the Original can bring back redacted information, even when Git reports a clean merge.

Repeat `pub review notes short` to resume the same review. Later source edits wait for the next review. `notes` can have one open review or delivery at a time. Other Originals can proceed independently.

## Approve and check the public copy

When you're ready to deliver, run

```sh
pub review notes short --continue
git status --short -- examples/notes-short.md
less examples/notes-short.md
```

Only the approved bytes of `content` go to the destination. `pub` leaves the public index and commits untouched. Keep the audit and `publist.toml` private. The audit retains unredacted snapshots.

Next, run `pub review notes full` to prepare `articles/notes.md` independently. The `short` edits stay with that edition.

## How later reviews incorporate changes

Suppose you delivered `short` from private snapshot A, then published `full` several times. The next short review combines three versions.

| Merge input | Contents | Git index stage on conflict |
| --- | --- | --- |
| Base | Snapshot A, the import baseline for `short` | 1 |
| Ours | The exact short version last delivered | 2 |
| Theirs | The newly captured or reused private snapshot | 3 |

The candidate carries forward your short edits wherever possible and incorporates the net changes since A. A paragraph added and reverted in between disappears from that comparison. You can also review an unchanged Original for editorial changes.

Each baseline belongs to an edition **and its destination**. A new destination starts from the whole Original. Only successful delivery advances that pair's baseline. See [Storage](storage.md) for the retained history.

## Resolve conflicts

When `pub` reports `Resolve and stage`, Git retains all three versions in the audit index. For ordinary UTF-8 text, inspect them with

```sh
git -C "$audit" ls-files -u -- content
git -C "$audit" show :1:content
git -C "$audit" show :2:content
git -C "$audit" show :3:content
```

Edit `content` to the final public wording, remove any conflict markers, then repeat the staging and inspection steps above. Run `pub review notes short --continue` only after resolving all conflicts.

`pub` accepts NUL-free text and recognizes UTF-8, UTF-16 and UTF-32 with a byte order mark. The audit diff translates marked text for display. Incompatible encodings can leave unmerged entries without visible conflict markers. Choose the encoding and line endings in your editor. Delivery preserves the exact approved bytes.

## Choose a specific approval commit

You can make intermediate commits, amend, rebase or switch branches inside the audit. Finish any Git operation first. Resolve unstaged edits and untracked files, and ensure `content` is a regular file. Then `--continue` uses the current audit state.

| Audit state | Approval |
| --- | --- |
| Fully staged changes | `pub` makes one commit from the whole index. Only `content` is exported. |
| Clean checkout | `pub` selects the exact current commit, including on detached HEAD. |

The pending review determines the edition. A generated approval on `dev` or another edition's release branch leaves that branch tip intact. **`dev` holds raw private snapshots.** Approving a clean `dev` checkout can expose the entire Original.

If the usual release branch moves away from a recorded approval, the next review starts detached at that approval and preserves the branch.

A commit can serve different editions. A new review rejects a repeat approval for the same edition and destination. To keep the old wording against a newer snapshot, verify that `rls/short` is checked out, the audit is clean and the file reads exactly as intended. Then record that decision with an empty commit.

```sh
git -C "$audit" commit --allow-empty -m "Keep short wording after reviewing source changes"
pub review notes short --continue
```

If delivery pauses, `--continue` retries the pinned approval. Once delivered, repeating the command reports the existing receipt. See [Recovery](recovery.md) for intervening public edits and interruptions, or [Commands](commands.md) for the full CLI.
