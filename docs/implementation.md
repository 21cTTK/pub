# Implementation guide for maintainers and code agents

[Documentation](README.md) · [Storage formats](storage.md) · [Recovery procedures](recovery.md)

`pub` is a local Python CLI. Each invocation rediscovers its checkout and resumes from Git objects and a v2 JSON journal. A review may span many processes. Nothing in memory needs to survive between invocations.

## Start a change

1. Read [the command contract](commands.md) and identify the affected transaction step below. Locate the existing real-Git test that exercises it.
2. Work in the source tree. The installed `pub` is a separate Python zipapp, so use `python3 -B src …` or install into a disposable prefix when testing changes.
3. Use temporary repositories and redirect `HOME` and `XDG_CONFIG_HOME` for experiments. An install with only `--prefix` still generates a completion script in the user’s configuration directory and may update `~/.bashrc`. Avoid production audits, live exports and real teardown commands during tests.
4. Check both the success path and the retry after an interruption. Keep old journals, receipts, refs, CLI arguments and existing command output usable. A change to persistent fields needs an explicit compatibility plan.
5. Run the full suite, inspect `git diff --check` and update the relevant user guide and this page when behavior changes.

## Code map

All Python modules live directly in [`src/`](../src/). Imports are local to the executable. Keep the startup path small for prompt and TAB requests.

| Area | Entry points and responsibilities |
| --- | --- |
| [CLI](../src/pubcli.py) and [entry point](../src/__main__.py) | `build_parser` defines the public grammar. `main` handles completion and the common prompt invocation before regular dispatch. `dispatch` resolves the checkout, locks it and checks administrative journals. |
| [Core](../src/pubcore.py) | Shared names, journal version, phase sets and pure lookups. `target_of` and `last_delivery` define receipt identity. |
| [Manifest](../src/pubmanifest.py) | `read_originals` reads only the ignored mapping. `mappings` resolves all targets, validates branches and reserves nonoverlapping paths. `guard_targets` checks live paths. `import_path` checks resolved sources and inode aliases. |
| [Parents](../src/pubparents.py) | `config_dir` and `parents_for` resolve per-user settings. `checkout_root` maps an audit back to its public owner. `AuditInventory` indexes discovered audits. `guard_audits` checks enclosing repositories. |
| [Management](../src/pubmanage.py) | `init`, legacy translation, parent changes and `kys`. Migration uses content digests. Removal records a plan before renaming a directory and verifying its inode for deletion. |
| [Workflow](../src/pubworkflow.py) | `publication` selects targets. `load_audits` preflights all Originals before creation. `show_status` groups editions. `review` and `continue_review` decide which transaction steps may run. |
| [Audit](../src/pubaudit.py) | `locked`, `load`, `initialize`, `read_state` and `save` own exclusion, audit initialization, owner validation and journal replacement. |
| [Review](../src/pubreview.py) | Snapshot capture, edition checkout, merge, candidate handoff and approval pinning. |
| [Delivery](../src/pubdelivery.py) | Destination checks, proposed ignore-rule tests, same-directory slots, atomic installs, recovery and completed receipts. |
| [Git](../src/pubgit.py) and [filesystem](../src/pubfs.py) | Environment isolation, Git plumbing and path probes. Regular-file reads, atomic replacement, directory sync and advisory locks. |
| [Text](../src/pubtext.py) | BOM-aware conversion and packing. New audits receive a standalone copy at `.git/pub/textconv.py`. Keep it runnable without other project modules. |
| [Status](../src/pubstatus.py) and [completion](../src/pubcomplete.py) | Summary and detailed reports, shell prompt, read-only completion protocol, word decoding and Bash quoting. |
| [Installer](../install.sh) | Builds the zipapp, generates `pub.bash` alongside `.pubconfig` using the installed code’s path and file helpers, links the Bash autoload entry and sets up `PATH` in `~/.bashrc` when needed unless `--no-modify-path` is set. |

## Invariants worth testing

- **Ownership.** Find an audit by public checkout root, Original name and absolute configured source. The directory basename alone proves nothing. An audit must have its own local `.git`, common directory and working root. Never claim a foreign or unmarked directory.
- **Isolation.** The Original is read as saved bytes. All importing, staging, commits, refs and historical blobs belong to the audit. The public Git index stays untouched. A successful delivery exports one mapped regular blob, even if the chosen commit contains more files.
- **Target identity.** One Original shares an audit, snapshot branch and pending transaction across editions. Receipt identity within it is `(edition, relative destination)`. A branch tip or the current public file cannot select a baseline.
- **Ordering.** Make Git objects reachable before relying on their IDs in the journal. Advance history only when the public bytes match the pinned approval. A retry after approval must not read the source again or choose a new commit.
- **Durability.** Keep same-directory temporary files, flushes, file and directory syncs, atomic replacement and expected-old-value ref updates. A failed sync can occur after a rename succeeded.
- **Privacy.** Ignore rules and index checks are both necessary. Keep symlink, nested repository, gitlink, regular-file and inode checks. When publishing a `.gitignore`, simulate the proposed rules in a separate worktree model and check every protected path, including outstanding slots.

## One transaction, many invocations

Read the [journal example and refs](storage.md) alongside this table. `pending.phase` is the next resumable step. A single command can complete multiple rows.

| Step on disk | Code responsible | Durable evidence and retry behavior |
| --- | --- | --- |
| No pending work | `import_source`, `snapshot` | Read and validate source bytes. Check the expected `dev` tip. Pin the new or reused source and any previous public blob together, then save `PREPARING`. |
| `PREPARING` | `prepare_candidate`, `edition_checkout`, `advance_source` | Preserve divergent branch tips. Check the old or already-advanced `dev` ref. Build `next-file` and `next-index` outside the live index. Journal hashes of the prior file and index entries. |
| `HANDOFF` | `handoff` | Verify each starting hash before replacing its live counterpart. Each rename consumes its temporary payload. Replaying the step cannot blindly reapply an already handed-off candidate. |
| `REVIEWING` | `checked_staging`, `select_approval` | Wait for explicit continuation. Reject unresolved, unstaged or untracked work and unfinished Git operations. Validate the mapped blob in a staged tree or clean HEAD. Pin the selected candidate and save `APPROVING`. |
| `APPROVING` | `pin_approval` | Create the permanent approval ref, consume the candidate ref and conditionally update the appropriate branch or detached HEAD in a single Git ref transaction. An existing pin indicates that transaction succeeded. |
| `DELIVERING` | `deliver`, `allocate_slot` | Read the approved file from the chosen commit and compare the public file with the starting blob. Matching approved bytes can complete immediately. Otherwise reserve an ignored slot and record its name and device/inode pair. |
| `WRITING` | `write_slot` | Check the reserved inode, write and sync approved bytes, apply the intended permissions and save `INSTALLING`. |
| `INSTALLING` | `publish_slot`, `verify_displaced`, `verify_destination` | Use a hard link for first creation and atomic exchange for replacement. A changed slot inode can mean the exchange already happened. Preserve a competing edit and pause if necessary. |
| `CLEANUP` | `cleanup`, `record_delivery` | Remove only the expected slot with matching bytes. Verify the destination again, append one `DELIVERED` receipt and clear `pending` in one save. |

`DELIVERED` is a history field. The user-facing phases are `UNPUBLISHED`, `REVIEWING`, `PENDING_DELIVERY` and `IDLE`. A `--continue` call that has just recovered preparation stops to allow inspection. A completed retry only reports the existing receipt.

### Merge inputs

`merge_candidate` uses the previous approved blob as ours, the associated private input as base, and the new input as theirs. Equal objects can bypass text conversion and `git merge-file`. Otherwise, merge converted contents, choose the incoming BOM if the approved BOM matched the base, and keep the approved BOM if it differed. Conflicts, incompatible BOM choices or a failed conversion must preserve raw index stages 1, 2 and 3 for the author.

### Administrative transactions

`init` verifies both mapping versions before removing a migrated legacy file. `kys` persists a plan with owner, inode, trash path, mapping digest and requested selection. Before deletion, it verifies ownership and renames the selected audit to a sibling. On retry, metadata inside a partially deleted tree may already be gone. Verify the recorded directory inode instead of rediscovering an unrelated replacement.

## Performance boundaries

- Parse the manifest once per selection. Cache validated edition labels only for that pass. `Reservations` tracks both exact paths and ancestors. Discovery builds a lookup by identity once.
- Batch top-level index queries and NUL-delimited ignore probes. Git’s ignore command uses its own path syntax, so preserve the `./` prefixes and directory suffixes. Recheck the actual paths immediately before a write.
- For summary status, acquire the shared audit’s lock, load its journal once, and index receipts by target. Keep the test `test_status_shares_git_checks_across_editions` independent of machine speed.
- For a quick benchmark use a temporary public checkout with 15 Originals, four shared edition names and separate destination directories. Run `pub load` once, then compare the median of repeated `pub status` runs with the same Git, filesystem and environment. Count Git invocations separately to distinguish process overhead from filesystem latency.
- Static TAB suggestions need only the parser. Names use `read_originals` without an audit walk. Only `kys --clear` completion inventories audits. Avoid side effects, executing shell input or using environment variables as crash switches.

## Verify a patch

From the project root, run the full suite or an individual module.

```sh
python3 -B -m unittest discover -s tests
python3 -B -m unittest discover -s tests -p test_pub.py -v
python3 -B -m unittest discover -s tests -p test_management.py -v
python3 -B -m unittest discover -s tests -p test_completion.py -v
sh -n install.sh
git diff --check
```

| Test file | Extend it for |
| --- | --- |
| [test_pub.py](../tests/test_pub.py) | Source and approval history, arbitrary Git operations, unmerged stages, byte equality, public index isolation, interruptions and competing edits |
| [test_management.py](../tests/test_management.py) | Multiple checkouts, validation, discovery, locks, migration, bulk loading, status work and removal |
| [test_completion.py](../tests/test_completion.py) | Installation, path resolution, quoting, ownership and the hidden `__complete` command. The interactive test uses Bash and Linux `script` when available. |

For interruption tests, patch the function **where the caller looks it up** in the in-process CLI. Fail immediately before or after a save, ref update, rename or exchange. Reopen the journal, retry through the installed command, and assert the public bytes, refs, staged edits, receipt count and previous baseline. For schema changes, also start a review with the previous executable and resume it with the new executable in the same temporary checkout.
