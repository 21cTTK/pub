"""Coordinate bulk loading, status and one author's review under checkout locks."""
from pubaudit import load, locked
from pubcore import PubError, last_delivery, target_of
from pubmanifest import guard_targets, import_path, mappings
from pubstatus import status


def publication(root, directory, args):
    entries = mappings(root)
    name, edition = (None, None) if args.command == "load" else (args.name, args.edition)
    if edition is not None:
        target = entries.get((name, edition))
        selected = [target] if target else []
    else:
        selected = [m for m in entries.values() if name is None or name == m.name]
    if not selected:
        if name is not None:
            raise PubError(f"Unknown target {name!r} {edition or ''}. Run pub status to list the configured targets.")
        print("No Originals configured. Add [[file]] entries to publist.toml.")
        return
    if args.command == "review":
        return review(selected[0], entries, directory, args.resume)

    guard_targets(root, selected)
    groups = {}
    for m in selected:
        groups.setdefault(m.name, []).append(m)
    if args.command == "load":
        load_audits([group[0] for group in groups.values()], directory)
    else:
        show_status(groups.values(), directory, detailed=edition is not None)


def load_audits(originals, directory):
    """Check all existing repositories and occupied paths before creating any."""
    missing = set()
    for m in originals:
        with locked(m, directory) as intent:
            if load(m, intent) is None:
                missing.add(m.name)

    for m in originals:
        if m.name not in missing:
            print(f"Existing {m.name}: {m.audit}")
            continue
        # External parents may be shared. Recheck safety under the audit lock.
        with locked(m, directory) as intent:
            m.guard(check_destination=False)
            load(m, intent, create=True)
        print(f"Created {m.name}: {m.audit}")


def show_status(groups, directory, *, detailed):
    if not detailed:
        print("ORIGINAL  EDITION  BASELINE  APPROVAL  STATE")
    for group in groups:
        with locked(group[0], directory) as intent:
            state = load(group[0], intent)
            # All editions see one snapshot of the journal. Last receipt wins.
            latest = {target_of(row): row for row in state["history"]} if state else {}
            for m in group:
                status(m, state, latest.get(m.target), detailed=detailed)


def review(m, entries, directory, resume):
    import pubreview

    with locked(m, directory) as intent:
        m.guard(check_destination=False)
        state = load(m, intent)
        pending = state and state["pending"]
        if pending and target_of(pending) != m.target:
            raise PubError(f"This Original already has an active review for {pending['edition']} at "
                           f"{pending['destination']}. Resume that target with its pinned destination.")
        if resume:
            return continue_review(m, state, pending)
        if not pending:
            source = import_path(m, entries)
            guard_targets(m.root, entries.values())
            m.check_destination()
            if state is None:
                state = load(m, intent, create=True)
            pubreview.import_source(m, state, source)
        pubreview.prepare(m, state)
        status(m, state, last_delivery(m, state))


def continue_review(m, state, pending):
    if not pending:
        last = last_delivery(m, state)
        if last:
            print(f"Already delivered {last['approved']} to {m.relative}.")
            return
        raise PubError(f"No active review. Run pub review {m.name!r} {m.edition!r} first.")
    import pubreview
    from pubdelivery import deliver
    from pubgit import ref

    if pending["phase"] in ("PREPARING", "HANDOFF"):
        pubreview.prepare(m, state)
        status(m, state, last_delivery(m, state))
        raise PubError("Review preparation has just finished. Inspect the candidate before approving.")
    if pending["phase"] == "REVIEWING":
        pubreview.select_approval(m, state)
    if pending["phase"] == "APPROVING":
        pubreview.pin_approval(m, state)
    deliver(m, state)
    if ref(m.audit, "refs/heads/" + m.release) != pending["approved"]:
        print(f"The approval is recorded for {m.edition}. The branch {m.release} and its current tip are preserved.")
