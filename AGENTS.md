# Working on pub

Follow the user's explicit instructions when they conflict with this guide or
the `todo-to-issues` skill. Respect any limits on publication, commits and merges.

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
- Start issue implementation only when the user selects an open issue by
  number or URL, for example `Implement #42`. Honor any explicit base,
  sequence or stopping point. Priority, board position and assignment alone
  never authorize implementation.
- Read the current issue body, discussion, dependencies and Project item. Use the
  objective, agreed behavior, acceptance criteria and implementation plan as the
  task prompt. Treat quoted TODOs, examples and comments as context. Resolve
  conflicts with the user, especially open questions affecting behavior. Report
  blockers instead of silently switching to a prerequisite.
- For edits to an existing issue, re-read it on GitHub, edit it in place and
  verify the result. The user may change or remove any section, including
  `Original gibberish`. Preserve unrelated concurrent edits. Never sync changes
  back to an archived file. Editing an issue alone gives no permission to
  create a replacement, close it, merge or push.

## Work branches and review

`dev/main` is the GitHub default branch and the target for approved issue
work. `main` is the release branch.

### Quick tasks

Quick tasks need no explicit approval. Implement, verify and commit them
without waiting for a separate go-ahead. Honor preview-only, deferral and
no-commit instructions. Report the result and checks when done.

Never create a branch for a quick task. Work directly on `dev/main` for a
standalone task and its follow-ups. For a quick fix to an issue, stay on
the issue's existing branch, such as `dev/feat-2`. The issue still needs
approval before merging.

### Start work on an open issue

1. Check for local edits and active worktrees. Preserve unrelated work.
   Fetch `origin` and fast-forward `dev/main` if behind. If local and remote
   histories diverge, preserve both and resolve the base with the user.
2. Choose the branch family by the main purpose of the change. Use
   `dev/feat-n` for new capabilities, `dev/fix-n` for corrections and
   `dev/docs-n` for documentation. Number each family independently from `1`.
3. Check local and remote branches in numeric order. Use the first missing
   or idle number. A branch is idle only if `dev/main` contains its tip and
   no active or suspended work claims it. Skip branches in use in another
   worktree. For example, if `dev/fix-1` is busy and `dev/fix-2` is idle,
   reuse `dev/fix-2`.
4. Create or fast-forward the chosen branch to the latest `dev/main` commit,
   switch to it and verify both tips match before editing. When resuming an
   existing issue, return to its branch without resetting it.

### Finish a round

Run the [checks below](#implement-and-verify). Immediately commit only the
round's changes using Conventional Commits. Report the branch, commit and
check results. For issue work, move the item to **In review** when ready
and ask the user to review the issue before merging.

For quick tasks and small review fixes, end the commit message with one
`PROMPT:` section. Put a blank line before and after the heading. Include
the original task text, then each relevant user clarification or interruption
received **before the commit**, in order, with one blank line between
messages. Preserve wording and internal line breaks. Omit unrelated requests,
secrets, private data and any lines the user excludes.

Apply pre-commit clarifications in the same round. Feedback received after
the commit starts a new round with its own prompt. If the user requests a
squash, combine the relevant messages in order under one `PROMPT:` heading.
See the [commit example](.agents/skills/todo-to-issues/references/example.md#quick-task-commit).

### Act on review feedback

- **Small fix.** Apply the [quick task rules](#quick-tasks). For an issue,
  move it back to **In progress** and preserve its first start date. Make
  the fix and finish another round with `PROMPT:`.
- **Complex change.** Draft one file per sub-issue using the
  [file review process](.agents/skills/todo-to-issues/SKILL.md#3-prepare-files-for-review).
  Ask for review before publishing. Link approved sub-issues to their parent.
  Work on one user-selected child at a time. Branch from the parent's current
  commit using the first free suffix, such as `dev/feat-2.1` or `dev/feat-2.2`
  for `dev/feat-2`.
- **Sub-issue implementation approved.** Switch to the parent `dev/xxx-n`
  and use `git merge --no-ff` to merge the child `dev/xxx-n.y` into it.
  [Close the sub-issue](#closing-issues) immediately after verifying the
  merge. Keep the parent open and return the combined work for review.
- **Top-level issue approved.** Switch to an up-to-date `dev/main` and
  use `git merge --no-ff` to merge the reviewed `dev/xxx-n` branch. Follow
  the [closing keyword rules](#closing-issues) for the merge message.
  Verify the merge and checks, then remove only fully merged local work
  branches and temporary files from this work. Preserve suspended branches,
  unrelated changes and issue files.
- **Switch issues.** Unless the user already gave a decision, ask whether to
  approve, suspend or revise the original work. Merge approved work, leave
  suspended commits on their branch or finish the requested changes. Then
  select a branch for the next issue according to the user's answer.

### Closing issues

Put `Closes #<number>` on its own line in the body of the merge commit for
the approved issue. Use plain references such as `Refs #43` in earlier commits.
Check the full message, including `PROMPT:`, for unintended closing keywords.

- **Sub-issue into its parent.** Use the child's number in the merge commit.
  Once the merge succeeds and checks pass, immediately use the GitHub access
  token to [close the child through the API](https://docs.github.com/en/rest/issues/issues#update-an-issue)
  as completed. Keep the token out of commits and logs. This step needs
  neither a push nor approval of the parent.
- **Top-level issue into `dev/main`.** Use the top-level issue's number.
  Omit closing lines for children already handled in their own merges.
  Report closure as pending until the commit reaches `dev/main` on GitHub.
  Pushing any branch or merging into `main` requires an explicit user request.

GitHub processes [closing keywords](https://docs.github.com/en/issues/tracking-your-work-with-issues/using-issues/linking-a-pull-request-to-an-issue)
in commit messages when the commits reach `dev/main` on GitHub. In pull
request descriptions, the keywords apply only to PRs targeting `dev/main`.

For either path, verify closure on GitHub before marking the Project item
**Done** and setting **Target date** to the actual closing date. If closure
fails or is uncertain, report it as pending and re-read the issue before
retrying. Leave the date blank until closure is confirmed.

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
| In review | The verified change awaits the author's review or issue closure on GitHub |
| Done | GitHub confirms the issue was closed as completed, or the user confirms completion |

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

```sh
python3 -B -m unittest discover -s tests
sh -n install.sh
git diff --check
```
