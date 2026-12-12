#!/bin/sh
set -eu
prefix=${PREFIX:-"$HOME/.local"}
modify_path=true
usage() {
    echo "Usage: install.sh [--prefix DIR] [--no-modify-path]" >&2
    exit 2
}
while [ "$#" -gt 0 ]; do
    case "$1" in
        --prefix)
            [ "$#" -ge 2 ] && [ -n "$2" ] || usage
            case "$2" in --*) usage ;; esac
            prefix=$2
            shift ;;
        --no-modify-path) modify_path=false ;;
        *) usage ;;
    esac
    shift
done

src=$(CDPATH='' cd -- "$(dirname -- "$0")/src" && pwd)
python3 -c 'import sys, tomllib; sys.exit(sys.version_info < (3, 11))'
git --version >/dev/null
mkdir -p -- "$prefix/bin"
tmp=$(mktemp "$prefix/bin/.pub.XXXXXXXX")
trap 'rm -f -- "$tmp"' EXIT
python3 - "$src" "$tmp" <<'PY'
import pathlib
import sys
import zipapp

zipapp.create_archive(pathlib.Path(sys.argv[1]), sys.argv[2], interpreter="/usr/bin/env python3",
                      filter=lambda path: path.suffix == ".py")
PY
chmod 755 "$tmp"
if ! cmp -s -- "$tmp" "$prefix/bin/pub"; then
    mv -fT -- "$tmp" "$prefix/bin/pub"
fi

# Use pub's own XDG path resolution and atomic writer. Quoted input keeps
# Bash expansions literal until the user requests a completion.
completion=$(python3 -B -c '
import sys
sys.path.insert(0, sys.argv[1])
from pubfs import atomic_write, regular
from pubparents import config_dir

path = config_dir() / "pub.bash"
path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
script = sys.stdin.buffer.read()
if regular(path, optional=True) != script:
    atomic_write(path, script)
print(path)
' "$prefix/bin/pub" <<'BASH'
# Keep quoted words intact. The backend escapes each reply for the current quote.
_pub_complete()
{
    local cur=${COMP_WORDS[COMP_CWORD]-}
    mapfile -t COMPREPLY < <(
        command -- "${1:-pub}" __complete --bash "${COMP_WORDS[@]:1:COMP_CWORD-1}" "$cur" 2>/dev/null
    )
    if [[ ${COMPREPLY[0]-} == */ ]]; then
        compopt -o nospace 2>/dev/null || :
    fi
}

complete -o noquote -F _pub_complete pub
BASH
)

# Keep one copy of the script and let bash-completion find it on demand.
autoload="$prefix/share/bash-completion/completions/pub"
mkdir -p -- "$(dirname -- "$autoload")"
if [ ! -L "$autoload" ] || [ "$(readlink -- "$autoload")" != "$completion" ]; then
    ln -sfnT -- "$completion" "$autoload"
fi
printf 'Installed %s/bin/pub\n' "$prefix"
printf 'Installed Bash completion at %s\n' "$completion"

# An installer cannot export into its parent shell. Configure future Bash
# sessions and show the equivalent command for the current one.
if [ "$modify_path" = true ]; then
    python3 - "$prefix/bin" <<'PY'
import os
from pathlib import Path
import shlex
import sys

bindir = Path(sys.argv[1]).absolute()
if str(bindir) in os.get_exec_path():
    sys.exit(0)
if os.pathsep in str(bindir):
    print(f"Cannot add {bindir} to PATH because it contains ':'", file=sys.stderr)
    sys.exit(0)

home = Path.home()
directory = '"$HOME/.local/bin"' if bindir == home / ".local/bin" else shlex.quote(str(bindir))
export = f'export PATH={directory}:"$PATH"'
block = os.fsencode(f"""# Add pub to PATH
case ":$PATH:" in
    *:{directory}:*) ;;
    *) {export} ;;
esac
""")
rc = home / ".bashrc"
try:
    if rc.exists() and not rc.is_file():
        raise OSError("expected a regular file")
    with rc.open("a+b") as stream:
        stream.seek(0)
        if block not in stream.read():
            stream.write(b"\n" + block)
            print(f"Added {bindir} to PATH in {rc}")
except OSError as exc:
    print(f"Could not configure Bash PATH in {rc} ({exc})", file=sys.stderr)
print(f"To use pub in this shell, run {export}")
PY
fi
