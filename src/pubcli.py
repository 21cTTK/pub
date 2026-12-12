"""Maintain a local, author-reviewed public copy of a private text file."""
from pathlib import Path
import sys

from pubcore import PubError


def build_parser():
    import argparse

    parser = argparse.ArgumentParser(prog="pub", description=__doc__)
    parser.add_argument("-C", dest="cwd", default=".", type=Path, help="public checkout or audit checkout")
    commands = parser.add_subparsers(dest="command", required=True)
    initialize = commands.add_parser("init", help="initialize or update this public checkout")
    initialize.add_argument("--audit-parent", action="extend", nargs="+", metavar="PATH",
                            help="space-separated audit parent paths")
    parents = commands.add_parser("audit-parent", help="manage directories searched for private audit repositories")
    actions = parents.add_subparsers(dest="action", required=True)
    for action in ("add", "set", "rm"):
        actions.add_parser(action).add_argument("paths", metavar="PATH", nargs="+")
    actions.add_parser("ls", help="list effective audit parents")
    remove = commands.add_parser("kys", help="remove publication configuration for this checkout")
    remove.add_argument("--clear", metavar="PARENT|AUDIT|all", help="also delete the selected owned audit repositories")
    commands.add_parser("load", help="create missing audit repositories for all Originals in publist.toml")
    review = commands.add_parser("review", help="prepare or continue a publication review")
    review.add_argument("name", metavar="ORIGINAL")
    review.add_argument("edition", metavar="EDITION")
    review.add_argument("--continue", action="store_true", dest="resume", help="approve a commit or retry delivery")
    show = commands.add_parser("status", help="show the review phase, destination and commit")
    show.add_argument("name", metavar="ORIGINAL", nargs="?")
    show.add_argument("edition", metavar="EDITION", nargs="?")
    commands.add_parser("prompt", help="print a shell prompt segment inside a pending audit checkout")
    return parser, commands.choices, actions.choices


def dispatch(args):
    if args.command == "prompt":
        from pubstatus import prompt
        return prompt(args.cwd)

    from pubfs import file_lock
    from pubgit import git_dir
    from pubparents import checkout_root

    root = checkout_root(args.cwd)
    directory = git_dir(root)
    exclusive = args.command in ("init", "load", "kys") or (args.command == "audit-parent" and args.action != "ls")
    with file_lock(directory / "pub-locks/checkout", exclusive=exclusive):
        if args.command != "init" and (directory / "pub-init-v1").exists():
            raise PubError("Retry pub init to finish migrating the v1 mapping.")
        if args.command != "kys" and (directory / "pub-kys.json").exists():
            raise PubError("A pub kys transaction is pending. Retry it with the same arguments.")
        if args.command in ("load", "review", "status"):
            from pubworkflow import publication
            return publication(root, directory, args)

        import pubmanage
        cwd = args.cwd.resolve()
        if args.command == "init":
            pubmanage.init(root, cwd, args.audit_parent, git_directory=directory)
        elif args.command == "kys":
            pubmanage.kys(root, cwd, args.clear, git_directory=directory)
        else:
            pubmanage.change_parents(root, cwd, args.action, getattr(args, "paths", []))


def main(argv=None):
    argv = sys.argv[1:] if argv is None else list(argv)
    try:
        # This exact invocation runs on every shell prompt. Avoid loading the
        # argument parser, management code and publication machinery there.
        if argv == ["prompt"]:
            from pubstatus import prompt
            prompt(Path.cwd())
            return 0
        parser, commands, actions = build_parser()
        if argv and argv[0] == "__complete":
            from pubcomplete import complete
            return complete(argv[1:], parser, commands, actions)
        dispatch(parser.parse_args(argv))
        return 0
    except (PubError, OSError, KeyError, ValueError, TypeError) as error:
        print(f"pub: {error}", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        print("Interrupted. Inspect pub status and resume the pending operation.", file=sys.stderr)
        return 130
