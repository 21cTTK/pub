# pub documentation

Start with the [first publication walkthrough](../README.md). The examples here use the same Original, `notes`, and its `full` and `short` editions.

| Guide | What it covers |
| --- | --- |
| [Commands](commands.md) | Installation, command syntax, status output, shell prompt and TAB completion |
| [Configuration](configuration.md) | Mapping format, audit parents, discovery, relocation, upgrades and removal |
| [Review and approval](review.md) | Import baselines, three-way merges, redaction, conflicts and Git history |
| [Recovery](recovery.md) | How to respond to interruptions, public edits, missing audits and blocked commands |
| [Storage](storage.md) | What goes on disk, what survives, and what to back up |
| [Implementation](implementation.md) | Code paths, transaction boundaries, invariants, performance and tests for maintainers and code agents |

## Which copy am I looking at?

| Copy | Example | What to edit |
| --- | --- | --- |
| Original | `~/writing/notes.md` | Your private writing. Save changes here before starting a review. |
| Review candidate | `notes.md-pub.git/content` | The version you intend to share. Stage it in the private audit. |
| Public destination | `examples/notes-short.md` | The last exported file, possibly with newer public edits. Check it before committing in the public checkout. |

If you are partway through a review, start with `pub status notes short`. It identifies the audit, pending input and destination without approving anything.
