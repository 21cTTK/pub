"""Read-only display of publication progress and the Bash prompt segment."""
import json
import os
from pathlib import Path
import shlex

from pubcore import DEV, PubError, phase, target_of
from pubfs import regular
from pubgit import active_operation, branch, git, output, ref


def status(m, state, last, *, detailed=True):
    active = state and state["pending"]
    p = active if active and target_of(active) == m.target else None
    label = phase(p, last)
    base = last["source"] if last else "-"
    approval = last["approved"] if last else "-"
    if not detailed:
        print(f"{m.name}  {m.edition}  {base[:12]}  {approval[:12]}  {label}")
        return
    current = (branch(m.audit) or "detached HEAD").removeprefix("refs/heads/") if state else "-"
    source = ref(m.audit, DEV) if state else None
    print(f"Original: {m.name}\nEdition: {m.edition}\nRelease branch: {m.release}\nCurrent branch: {current}")
    print(f"Phase: {label}\nSource HEAD: {source or '-'}\nImport baseline: {base}")
    print(f"Pinned input: {p['source'] if p else '-'}\nLast approval: {approval}\nDestination: {m.relative}")
    print(f"Audit checkout: {m.audit}\nReview file: {m.audit / (state['file'] if state else 'content')}")
    if last and ref(m.audit, "refs/heads/" + m.release) != approval:
        print(f"The tip of {m.release} differs from the last delivery. Its tip is preserved. "
              "The recorded approval supplies the next review's contents.")
    if not p:
        if active:
            print(f"This audit checkout has an active review for {active['edition']} at {active['destination']}.")
        return
    if p["phase"] != label:
        print(f"Transaction step: {p['phase']}")
    if "approved" in p:
        print(f"Pinned approval: {p['approved']}")
    print(f"Destination at review start: {p['before'] or '(absent)'}")
    if p["phase"] == "REVIEWING":
        review_instructions(m)


def review_instructions(m):
    print("Private edits can introduce sensitive text or restore earlier redactions. Inspect the staged diff and full file.")
    print(f"  git -C {shlex.quote(str(m.audit))} diff --cached")
    conflicts = output(m.audit, "diff", "--name-only", "--diff-filter=U", "-z")
    for path in conflicts.split(b"\0"):
        if path:
            print(f"Resolve and stage: {os.fsdecode(path)}")
    operation = active_operation(m.audit)
    if operation:
        print(f"Git operation: {operation}")
    print(f"When ready: pub review {shlex.quote(m.name)} {shlex.quote(m.edition)} --continue")


def prompt(cwd):
    repo = git(cwd, "rev-parse", "--show-toplevel", ok=(0, 128))
    if repo.returncode:
        return
    audit = Path(os.fsdecode(repo.stdout.rstrip(b"\n")))
    marker = audit / ".git/pub/state.json"
    if marker.is_file():
        state = json.loads(regular(marker))
        if not isinstance(state, dict):
            raise PubError(f"Invalid audit state at {marker}")
        p = state.get("pending")
        if p:
            name = (branch(audit) or "HEAD").removeprefix("refs/heads/")
            labels = [name, phase(p, None), active_operation(audit)]
            print("(" + "|".join(x for x in labels if x) + ")", end="")
