# Dry run with mixed TODOs

## User prompt

````md
TODO:
- status too noisy. -s / --short. just original, edition, state
- test that TAB offers --help for init
- tab for short flags too. does this work with filters?
```sh
pub status -s notes short
```
````

Without the standalone first line, the agent can suggest starting the prompt
with `TODO:`. It does not create files or issues.

## Local preparation

Count source lines after the marker. Keep the independent test on line 2 as
quick task Q01. Use lines 1 and 3–6 for the first draft on 13 December 2026,
`pending-issues/261213.01-short-status.md`. Include the filter question and
options in the file's **Open questions** section. This example uses paths
relative to the skill directory and creates no files or issues.

## Quick task in chat

```text
Q01 [L2] Add a --help assertion for pub init to test_commands_and_flags_outside_checkout
     in tests/test_completion.py. Run that test. No CLI behavior changes.
```

In a normal run, implement Q01 directly on `dev/main`, run the test and
report the commit and result. A preview-only run stops at the task list
and local drafts.

## Issue review reply

```md
[261213.01-short-status.md](pending-issues/261213.01-short-status.md) · `enhancement` · `area:cli` · `needs decision`
```

## Follow-up on the same file

1. **“Rework 261213.01 to accept both filters.”** Update the pending
   file in place. Resolve the question, update the criteria and plan, then
   return the file link with `enhancement` and `area:cli`. Wait for approval.
2. **“Approve 261213.01 for publication.”** Create the issue titled
   **Add compact output to pub status** with the exact file contents. Verify
   publication. Move the file to
   `approved-issues/261213.01-short-status.md`. Set **Ready** and **P2** on
   the linked Project item. For a 20-minute AI estimate, enter `20` in
   **Est. Size** before starting work. Leave **Cost Apos** untouched.
3. **“Remove the original notes from the issue.”** Re-read the GitHub issue
   and edit it there. The archived file remains exactly as published.

If the item first moves to **In progress** on 14 December, set **Start date**
to `2026-12-14`. Returning from **In review** to **In progress** on 15 December
keeps that date. If the issue closes as **Done** on 16 December, set
**Target date** to `2026-12-16`.

## Quick-task commit

Suppose the user clarifies Q01 before the commit and then adds a testing
request. Apply both updates in the same round. Include the original line 2
and the two follow-ups in one commit message.

```text
test(completion): check both help flags for pub init

PROMPT:

- test that TAB offers --help for init

clarification: include -h too

update: run the full completion suite
```

Q01 needs no separate approval or merge. A correction received after this
commit stays on `dev/main` and gets its own commit with the new prompt.

## Issue review example

Suppose the user selects issue #42 and `dev/feat-1` has suspended work.
Start `dev/feat-2` at the latest `dev/main`. Commit the completed round and
request review. For a quick fix to #42, commit directly on `dev/feat-2` with
the follow-up prompt under `PROMPT:`. The fix needs no separate approval.
Ask for review of the updated issue before merging.

For a larger change, offer a sub-issue file for review. After publication
approval and a separate request to work on child #43, branch `dev/feat-2.1`
from `dev/feat-2`.

When the user approves the solution for #43, merge it into its parent.

```sh
git switch dev/feat-2
git merge --no-ff dev/feat-2.1 -m "feat(status): support filters in compact output" -m "Closes #43"
```

Verify the merge and immediately use the GitHub access token to close #43
as completed through the API. Confirm closure, mark its Project item **Done**
and set **Target date** to its closing date. Leave #42 open and ask the
user to review the combined work.

Once the user approves #42 and `dev/main` is up to date, merge the parent.

```sh
git switch dev/main
git merge --no-ff dev/feat-2 -m "feat(status): add compact output" -m "Closes #42"
```

Verify the merge and clean up both merged work branches. Keep the suspended
`dev/feat-1` intact. Report #42 as pending while the merge is local. Push
only if the user requests it. Once the merge reaches `dev/main` on GitHub,
verify closure of #42 before marking it **Done** and recording its **Target date**.
