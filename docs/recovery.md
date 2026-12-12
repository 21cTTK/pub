# Resume a review or delivery

[Documentation](README.md) · [Command reference](commands.md) · [Storage](storage.md)

Start from the public checkout or the affected audit. Use the **same Original, edition and destination** that started the operation.

```sh
pub status
pub status notes short
```

Check `Audit checkout` and `Destination` before acting. An unexpected path or `UNPUBLISHED` for a previously delivered file can mean that discovery lost the original audit. Resolve that first. Starting a new review or running `pub load` could create a second history.

## Choose the next action

| Reported phase | What it means | Next action |
| --- | --- | --- |
| `UNPUBLISHED` | No receipt for this edition and destination, and no pending transaction for it | For a new target, run `pub review notes short`. For an existing one, check ownership and discovery below. |
| `REVIEWING` with `PREPARING` or `HANDOFF` | Input is pinned. The candidate and index may still be in transit. | Run `pub review notes short` again, then inspect the result. A `--continue` that finishes preparation stops for review. |
| `REVIEWING` | The candidate is available for editing | Use `git status` and `git diff --cached` inside the audit. Resolve conflicts and inspect the full file before approving. |
| `PENDING_DELIVERY` | A commit has already been selected | Fix the reported problem and retry `pub review notes short --continue`. The same approval is reused. |
| `IDLE` | This target has a completed delivery | Check the public file. Repeating `--continue` reports the last receipt. Start a new review for another change. |

Only one edition per Original can be active. If detailed status points to a different pending edition, resume that one first. Repeating a review does not import newer private edits into a session already in progress.

## The public file changed

`pub` compares the current bytes with the destination captured at review start. If the file already contains the approved bytes, the delivery can complete in place. Otherwise, an unexpected edit, deletion or creation stops export.

1. **Save the intervening version somewhere private.** Check for a second path in the error message. A competing edit may have been preserved in a `.pub-delivery-*.git` file next to the destination.
2. Read `Destination at review start` in detailed status. If it shows a blob ID, extract that exact blob from the **audit**. If it says `(absent)`, preserve the new file elsewhere and restore the destination’s absence.
3. Restore the starting bytes only after comparing versions and checking that no editor is still writing. If a symlink or unexpected directory occupies the path, preserve it and inspect its target first.
4. Retry the same `--continue`. Verify the delivered file and reconcile the independent edit deliberately. To make that edit part of future imports, incorporate it in a later review.

For example, with the default audit path and an existing regular public file, these commands save both versions without overwriting the destination. Set `before` to the full ID from status.

```sh
before='REPLACE_WITH_STARTING_BLOB_ID'
backup=$(mktemp -d)
printf 'Private copies in %s\n' "$backup"
cp -- examples/notes-short.md "$backup/intervening"
git -C notes.md-pub.git cat-file blob "$before" > "$backup/start"
git diff --no-index -- "$backup/start" "$backup/intervening"
```

A difference makes `git diff --no-index` exit with status 1. Confirm that `git cat-file` succeeded before using the extracted copy. The starting version can include uncommitted edits, so restoring from the public repository’s `HEAD` may yield different bytes.

## Other common stops

| Message or symptom | How to proceed |
| --- | --- |
| Unstaged edits, untracked files or unmerged entries | In the audit, inspect `git status --short`. Save unrelated work elsewhere. Resolve conflicts and stage the intended changes. |
| A merge, rebase or other Git operation is in progress | Finish or abort that operation deliberately. Recheck the branch, the index and `content` before approving. |
| Already approved | Check the selected commit and target. To intentionally accept identical contents against a new source snapshot, make a fresh empty commit in the audit. See [choosing an approval](review.md). |
| `dev` moved | Preserve the unexpected tip under a separate branch. Compare it with the expected snapshot in the error. Restore the audit’s `dev` ref to the expected commit only after saving independent work. |
| The release branch differs from the last delivery | This is informational. The next review can use detached HEAD at the recorded approval while preserving your branch. |
| A path is tracked or an ignore rule is ineffective | Check `git ls-files --stage` and `git check-ignore -v --no-index -- PATH` in the enclosing checkout. Preserve your files before correcting the index or rules. A directory-only rule cannot protect a delivery file. |
| Atomic exchange is unavailable | Preserve the audit and both public versions. A replacement needs a filesystem that supports rename exchange. Keep the same mapped destination. If you independently install the exact approved bytes, verify them and retry. |
| Another command holds a lock | Let it finish, inspect status and retry. Deleting lock files can break coordination. |
| A reserved slot, review file or index changed during handoff | Preserve the files and index before doing anything else. Restore the expected starting state only if you can verify it. Avoid deleting transaction files or editing the journal by hand. |

## Missing or ambiguous history

Run `pub audit-parent ls`. Check that every listed directory is accessible and that the intended `*-pub.git` remains beneath one of them. Restore a missing mount before changing the list. Discovery skips symlinks and unrelated nested Git checkouts.

For two matching copies, compare the journals, working files, index and refs. Preserve both, then move the backup outside the search roots. If you renamed an Original, changed `src`, moved the public checkout or edited a pending destination, restore the previous mapping and paths. Check detailed status again. See [configuration](configuration.md) for moving an audit safely.

## Interrupted setup or removal

- **Audit creation.** Retry `pub load` or the original review. The initialization marker allows a matching checkout to resume. An occupied, unrelated directory requires a different audit location.
- **Legacy migration.** Preserve both mappings. Resolve any independent edits reported by the command, then rerun `pub init` with the intended parents. Keep the original file intact until migration finishes.
- **Removal.** Check the original selection carefully. Retry `pub kys` with the **same arguments and working directory** only if you still intend the deletion. A pending removal journal blocks unrelated operations and protects against deleting a replacement directory.

If the journal or Git objects are missing, stop modifying that audit and make a private copy of everything that remains. Restore a consistent backup before retrying. The public file alone cannot reproduce private inputs, redactions or pending work.
