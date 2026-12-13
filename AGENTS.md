# Working on pub

## Start with the user's selection

- Invoke [todo-to-issues](.agents/skills/todo-to-issues/SKILL.md) and convert
  a prompt into issue drafts only when its first line is exactly `TODO:`.
  Otherwise handle the request normally. If triage would help, ask a clarifying
  question or suggest resending the notes with `TODO:` on a line of its own.
  A quoted example, a later marker or a skill mention alone never triggers it.
- Review each proposed issue in one Markdown file under the skill's
  [pending-issues/](.agents/skills/todo-to-issues/pending-issues/) directory.
  Name it `YYMMDD.NN-kebab-case-name.md`, for example
  `261213.01-example-issue-whatever.md`. The GitHub title is independent of
  the filename. Reply with file links and optional issue labels only.
  Follow-up decisions can refer to those files without starting a new batch.
- Publish only approved files. Use the exact file contents as the GitHub issue
  body. Once publication is confirmed, move the file unchanged to
  [approved-issues/](.agents/skills/todo-to-issues/approved-issues/) and leave
  it untouched permanently. Approval to publish does not start implementation.
- For issue-driven work, require a starting issue number or URL. For example,
  `Implement #42 on dev/main`. Honor a specified base branch or commit and any
  explicit sequence or stopping point. Otherwise work on the current branch and
  stop after the selected issue. Never infer permission to start from priority,
  board position or assignment.
- Read the current issue body, discussion, dependencies and Project item. Use the
  objective, agreed behavior, acceptance criteria and implementation plan as the
  task prompt. Treat quoted TODOs, examples and comments as context. Resolve
  conflicts with the user, especially open questions affecting behavior. Report
  blockers instead of silently switching to a prerequisite.
- For edits to an existing issue, re-read it on GitHub, edit it in place and
  verify the result. The user may change or remove any section, including
  `Original gibberish`. Preserve unrelated concurrent edits. Never sync changes
  back to an archived file. Do not create a replacement issue, close one, push,
  or merge unless requested.

## GitHub Project and repository labels

Use [Pub - 1.0.0 RLS](https://github.com/users/21cTTK/projects/9), the Project
linked to [21cTTK/pub](https://github.com/21cTTK/pub/projects). The user and
authorized agents share this Project. Search both the repository and the
Project before adding an item. Link each issue once.

| Property | Convention |
| --- | --- |
| Type | One of `bug`, `enhancement`, `design` (a decision), `maintenance` (internal upkeep), `documentation` |
| Area | One or more of `area:cli` (including completion), `area:config` (mapping, discovery, lifecycle), `area:review`, `area:delivery`, `area:storage`, `area:tooling` (installer, tests, agents) |
| Priority | Set **Priority** only on the Project item. Do not create or apply priority labels. |
| Waiting | `needs decision` for unanswered user questions, `blocked` for unmet dependencies. Remove each when resolved. |
| Dependencies | List actual issue links under Dependencies. Use GitHub's blocked-by relationship where available. |
| Owner | Assign only when requested. Leave unrelated labels, assignments and milestones intact. |

| Project Priority | Meaning |
| --- | --- |
| P0 | Urgent privacy, data loss or release emergency |
| P1 | Major regression or blocker for planned work |
| P2 | Normal planned work, the default proposal |
| P3 | Optional improvement or polish |
| Pn | No priority |

| Project Status | When to use it |
| --- | --- |
| Backlog | Deferred, blocked or awaiting a decision |
| Ready | Approved, actionable and unblocked |
| In progress | The user has selected the issue and implementation has begun |
| In review | Implementation and verification are complete and the change awaits the author's review |
| Done | The change has merged, or the user confirms completion |

| Project field | When and what to record |
| --- | --- |
| Est. Size | Before implementation, estimate how many minutes an AI agent will need to implement the issue. Enter a whole number, for example `20`. |
| Cost Apos | Leave untouched, even when blank. |
| Start date | Record the date the item first moves to **In progress**. Keep that date if the item returns to **In progress** later. |
| Target date | When the issue is closed as **Done**, record its actual closing date. Leave it blank until closure. |

Re-read the linked item before editing it. When changing priority, update only
**Priority** and leave issue labels intact. Update **Status** as work progresses.
A board move does not authorize closing or reopening the issue. Verify each write.
Report partial updates and resume using the existing issue and item IDs.

Check the repository link and field options on Project #9 with `gh project`
or GraphQL. Report any missing access or configuration.

## When to update and trust documentation

Update `README.md` and `docs/` **only when merging into `main`**, unless the user
explicitly requests earlier documentation changes. This also governs the docs
step in [the maintainer guide](docs/implementation.md). On development branches,
report affected guides and pending edits in the handoff. At merge time, reconcile
all changes entering `main` and update the relevant guides.

Treat each guide as verified only at the last commit that changed that file.
Find it with `git log -1 --format=%H -- <path>`. Check the claims against that
revision when relying on a guide. Review later changes with
`git diff <revision> HEAD -- src tests install.sh`
and inspect local edits. Check current behavior at the selected base. If history
is missing, mark the guide unverified. The README's proposed 1.0.0 syntax is a
proposal even at its own revision. Flag disagreements before setting requirements.

## Implement and verify

1. Follow [the code map and invariants](docs/implementation.md). Inspect the
   affected source and existing real-Git tests. Keep changes within the issue.
2. Run the working tree with `python3 -B src …`. Use temporary Git repositories
   and isolated `HOME` and `XDG_CONFIG_HOME`. Keep private Originals, mappings and
   audits out of issues and commits. Leave the public index untouched by pub.
3. Preserve ownership checks, pinned approvals, atomic delivery and resumable
   retries. Test interruptions for transaction changes. Include a compatibility
   plan for persistent formats or changes to established CLI behavior.
4. Add focused tests and run the checks below. Report evidence against each
   criterion, any skipped or failing checks, and pending documentation work.
5. Commit only when the user asks. Use Conventional Commits. For a commit
   that includes quick tasks, append a blank line, then `PROMPT:` on its own
   line followed by the user's original prompts for those tasks, in order.
   Preserve the wording and line breaks. Omit unrelated requests, secrets
   and private data.

```sh
python3 -B -m unittest discover -s tests
sh -n install.sh
git diff --check
```
