# Storage and retention

[Documentation](README.md) · [Configuration](configuration.md) · [Recovery](recovery.md)

`pub` reads the Original from disk. If the Original belongs to a separate Git repository, publication leaves that repository’s index, objects and refs alone. Private content and publication history live in an independent Git checkout. JSON records which Git objects belong to each review and delivery.

## Files on disk

Here is one layout after delivering `notes short` with the default audit parent. Some entries only exist during a transaction. In a linked public worktree, substitute the path printed by `git rev-parse --absolute-git-dir` for the public `.git/` directory.

```text
~/.config/pub/
├── .pubconfig
├── .pubconfig.lock
├── locks/<audit-path-hash>
└── pub.bash

public/
├── .gitignore
├── publist.toml
├── .git/
│   ├── pub-locks/
│   │   ├── checkout
│   │   ├── <audit-path-hash>
│   │   └── <destination-path-hash>
│   ├── pub-init-v1                      during migration
│   └── pub-kys.json                     during removal
├── examples/
│   ├── notes-short.md
│   └── .pub-delivery-<random>.git       during export or recovery
└── notes.md-pub.git/
    ├── content
    └── .git/
        ├── config
        ├── info/attributes
        ├── HEAD, index, objects/, logs/, refs/
        └── pub/
            ├── state.json
            ├── textconv.py
            ├── public-root              migrated ownership marker
            ├── next-file                during review preparation
            └── next-index               during review preparation
```

An audit ending in `-pub.git` is a **working checkout**. Its own hidden `.git` contains the private object store. A fresh `pub load` has no candidate, commits or populated index yet. The first review prepares `content`. The review may create the destination’s parent directories even before delivery.

The config directory follows an absolute `XDG_CONFIG_HOME`, falling back to `~/.config`. The installer generates `pub.bash` and links it into the install prefix’s `share/bash-completion/completions/pub`. The runtime stores only non-default search lists in `.pubconfig`. For example, a public checkout using external storage might have this entry.

```toml
[[checkout]]
root = "/home/alex/public"
parents = ["/home/alex/reviews", "/home/alex/public"]
```

The ignored `publist.toml` supplies Original names, sources and editions. Neither TOML file contains the approval history.

## Git branches and private refs

Run these read-only commands from the public root, substituting the audit path from detailed status.

```sh
pub status notes short
git -C notes.md-pub.git branch -avv
git -C notes.md-pub.git for-each-ref --format='%(refname) %(objectname)' refs/pub/
git -C notes.md-pub.git log --oneline dev
```

The last command requires an initial snapshot. Git can pack refs, so listing files under `.git/refs` may miss entries.

| Ref | Points to | Lifetime and purpose |
| --- | --- | --- |
| `refs/heads/dev` | Commit | Latest captured private snapshot shared by all editions. An unchanged file reuses the current snapshot. |
| `refs/heads/rls/<edition>` | Commit | Conventional working branch for an edition. It can diverge from the delivered commit. |
| `refs/pub/inputs/<commit>` | Commit | Keeps a captured input reachable, including during an interrupted import. |
| `refs/pub/before/<blob>` | Blob | Preserves the exact starting bytes of an existing public file. An absent destination needs no blob. |
| `refs/pub/candidates/<commit>` | Commit | Protects the selected approval until the permanent ref transaction consumes it. |
| `refs/pub/approvals/<scope>/<commit>` | Commit | Pins the approved tree before export and prevents duplicate approvals for the same target. |

The scope is the SHA-256 digest of the filesystem-encoded edition name, a NUL separator and the destination relative to the public root. Git object IDs use the audit repository’s object format. An edition named `dev` has a release branch `rls/dev` distinct from the private snapshot branch `dev`.

Git refs keep objects reachable through ordinary history rewrites and garbage collection. **There is no automatic expiry for inputs, starting blobs or permanent approvals.** A redaction changes the delivered content while the original bytes remain in the audit. Abnormal termination can also leave temporary refs or files. Preserve them while investigating.

## The v2 journal

Each audit has one `.git/pub/state.json`. This is an illustrative completed journal with shortened object IDs.

```json
{
  "version": 2,
  "public_root": "/home/alex/public",
  "original": "notes",
  "src": "/home/alex/writing/notes.md",
  "file": "content",
  "source_head": "ab417fe",
  "history": [
    {
      "original": "notes",
      "edition": "short",
      "destination": "examples/notes-short.md",
      "source": "ab417fe",
      "approved": "37c045e",
      "file": "content",
      "phase": "DELIVERED"
    }
  ],
  "pending": null
}
```

- **Identity.** Discovery matches the public root, Original name and absolute source path. A legacy audit may establish ownership through `.git/pub/public-root` or its enclosing checkout.
- **Snapshot.** `source_head` records the expected tip of `dev`. The tip may already have advanced during an interrupted capture.
- **Receipts.** The last `history` entry matching both edition and relative destination supplies the next import baseline (`source`) and starting contents (`approved`). A branch move cannot rewrite a receipt. Changing the destination selects a different history.
- **Pending work.** A single object holds the active target, phase and pinned input. `base` and `release_base` come from the previous receipt. `before` records the starting public blob or `null`. Preparation adds file and index hashes. Approval adds the commit and intended ref movement. Delivery adds the temporary name, mode and inode identities as needed.

The journal is atomically replaced at transaction boundaries. Only after verified delivery does one save both append the receipt and clear `pending`. See the [implementation guide](implementation.md) for each phase.

## Locks and recovery markers

A lock file can remain after the command exits. Its existence does not indicate a running process. The operating system releases the advisory lock when the file descriptor closes. Removing a lock file during a command can let two writers lock different inodes.

| Location | Scope |
| --- | --- |
| Public Git directory, `pub-locks/checkout` | Shared for publication and status, exclusive for init, bulk load, parent changes and removal. Listing parents uses a shared lock. |
| Public Git directory, `pub-locks/<hash>` | Separate SHA-256 keys for the audit path and the public destination protect active operations. |
| Config directory, `locks/<hash>` | Coordinates access to the same audit path across checkouts sharing a parent. |
| Config directory, `.pubconfig.lock` | Serializes updates to the per-user TOML file. |

Target locks are held only while a command runs. During manual editing, `pending` remembers which edition owns the review. Editors and other Git processes can still modify files outside these locks.

Three markers have a different purpose. `pub-locks/<hash>.initializing` records who started creating an audit. `pub-init-v1` holds a digest of the legacy mapping during migration. `pub-kys.json` identifies the removal selection, mapping digest and planned directories. Let the corresponding command resume them.

## Backups

Wait for running commands to finish. Save the Originals, `publist.toml`, any custom `.pubconfig` and the **entire audit directories**, including hidden Git data, the live index and uncommitted edits. Keep these backups private. A public clone omits the ignored mapping and audits. An ordinary clone of an audit also omits its local journal and working edits.

If a transaction is interrupted, preserve the public destination, any delivery slots and the relevant public Git markers together before recovery. A copy to another filesystem changes inode identities and can require manual reconciliation. Restore paths and ownership carefully, then use detailed status before starting another review.
