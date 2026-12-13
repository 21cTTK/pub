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

Would you like to do Q01 now, make it an issue, defer it or drop it?

## Issue review reply

```md
[261213.01-short-status.md](pending-issues/261213.01-short-status.md) · `enhancement` · `area:cli` · `needs decision`
```

## Follow-up on the same file

1. **“Rework 261213.01 to accept both filters. Defer Q01.”** Update the pending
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

If the user later says “Implement Q01 and commit it,” use the original line 2
from the batch. The other notes belong to the separate issue.

```text
test(completion): check that pub init suggests --help

PROMPT:
- test that TAB offers --help for init
```
