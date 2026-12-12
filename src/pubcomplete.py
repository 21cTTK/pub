"""Read-only completion. Only a clear target needs recursive audit discovery."""
from collections import Counter
import os
from pathlib import Path
import re

from pubcore import PubError


def bash_word(word):
    """Undo quoting on one COMP_WORDS element without expanding shell input."""
    if not any(char in word for char in "'\"\\"):
        return word
    import shlex

    value, = shlex.split(word)
    return value


def bash_words(words):
    """Only the cursor word can have an unfinished quote."""
    if not words:
        return [], "", ""
    quote = ""
    try:
        prefix = bash_word(words[-1])
    except ValueError:
        if not words[-1].startswith(("'", '"')):
            raise
        quote = words[-1][0]
        prefix = bash_word(words[-1] + quote)
    return [bash_word(word) for word in words[:-1]], prefix, quote


def bash_quote(match, quote):
    # Escape expansions even in double quotes. Readline supplies the closing
    # quote on directory completion, which continues without a trailing space.
    end = "" if match.endswith("/") else quote
    if quote == "'":
        return match.replace("'", r"'\''") + end
    if quote == '"':
        return re.sub(r'([!"$`\\])', r'"\\\1"', match) + end
    return re.sub(r"([^\w./+-])", r"\\\1", match)


def directories(cwd, prefix):
    directory, partial = os.path.split(prefix)
    parent = cwd / Path(directory).expanduser()
    with os.scandir(parent) as entries:
        return [os.path.join(directory, entry.name) + "/" for entry in entries
                if entry.name.startswith(partial) and (partial or not entry.name.startswith("."))
                and entry.is_dir()]


def targets(cwd, command, args):
    # A literal "--continue" after the end of options can be an Original name.
    stop = args.index("--") if "--" in args else len(args)
    positional = [a for a in args[:stop] if a != "--continue"] + args[stop + 1:]
    if len(positional) >= 2:
        return ["--continue"] if command == "review" and len(args) == 2 else []

    # Never run full publication setup for TAB. Even an unrelated broken audit
    # or an offline Original must not keep other names out of the suggestions.
    from pubmanifest import read_originals, required
    from pubparents import checkout_root

    originals = read_originals(checkout_root(cwd))
    if not positional:
        return [required(item, "name") for item in originals]
    for item in originals:
        if required(item, "name") == positional[0]:
            return [required(edition, "name") for edition in item["edition"]]
    return []


def registered_paths(cwd, prefix, *, clear=False):
    from pubparents import audit_inventory, checkout_root, parents_for

    root = checkout_root(cwd)
    parents = parents_for(root)
    paths = list(parents)
    choices = []
    if clear:
        audits = audit_inventory(root, parents)
        paths.extend(audits)
        if prefix and "/" not in prefix:
            # Never offer "all" on an empty argument. A basename is valid
            # only when unambiguous and not shadowed in the caller's directory.
            choices.append("all")
            counts = Counter(p.name for p in audits if p.name.startswith(prefix))
            choices.extend(name for name, n in counts.items() if n == 1 and not os.path.lexists(cwd / name))

    if not prefix or os.path.isabs(prefix):
        choices.extend(map(str, paths))
    else:
        base = cwd.resolve()
        lead = "./" if prefix.startswith("./") else ""
        choices.extend(lead + os.path.relpath(path, base) for path in paths)
    return choices


def options(parser, args=()):
    """Keep argparse's option registry behind one lookup."""
    return [flag for flag in parser._option_string_actions if flag not in args]


def suggestions(words, prefix, parser, commands, actions):
    """Resolve the command and flags before importing any checkout code."""
    cwd = Path(".")
    while words and words[0] == "-C":
        if len(words) == 1:
            return directories(Path("."), prefix)
        cwd = Path(words[1]).expanduser()
        words = words[2:]

    if not words:
        return options(parser) if prefix.startswith("-") else commands
    command, *args = words
    parser = commands[command]
    action = None
    if command == "audit-parent":
        if not args:
            return options(parser) if prefix.startswith("-") else actions
        action, *args = args
        parser = actions[action]

    if prefix.startswith("-") and "--" not in args:
        return options(parser, args)
    if command in ("review", "status"):
        return targets(cwd, command, args)
    if action in ("add", "set") or (command == "init" and "--audit-parent" in args):
        return directories(cwd, prefix)
    if action == "rm":
        return registered_paths(cwd, prefix)
    if command == "kys" and args in (["--clear"], ["--clear", "="]):
        return registered_paths(cwd, prefix, clear=True)
    if not args:
        return [flag for flag in options(parser) if flag not in ("-h", "--help")]
    return []


def complete(argv, parser, commands, actions):
    """The final argument is the current word. Return one match per line."""
    try:
        if argv and argv[0] == "--bash":
            words, prefix, quote = bash_words(argv[1:])
        else:
            words, prefix, quote = argv[:-1], argv[-1] if argv else "", None
        if prefix.startswith("~/"):
            prefix = os.path.expanduser(prefix)
        matches = suggestions(words, prefix, parser, commands, actions)
        for match in dict.fromkeys(matches):
            if match.startswith(prefix) and not any(ord(c) < 32 for c in match):
                print(bash_quote(match, quote) if quote is not None else match)
    except (PubError, OSError, ValueError, KeyError, TypeError, RuntimeError):
        # Partial input, unavailable repositories and half-edited TOML are routine.
        pass
    return 0
