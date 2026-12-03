"""Fixed read-only SSH directory listing protocol; never executes repository code."""

import shlex
from pathlib import PurePosixPath

from devloop.integrations.common import ConnectionFailure

PROBE = r"""
cd -P -- "$1" 2>/dev/null || exit 20
root=$(pwd -P)
cd -P -- "$2" 2>/dev/null || exit 20
current=$(pwd -P)
case "$current/" in "${root%/}/"* ) ;; *) exit 23 ;; esac
test -r "$current" && test -w "$current" && test -x "$current" || exit 21
printf 'DEVLOOP_DIRECTORIES\000%s\000%s\000' "$root" "$current"
count=0
prefix=${current%/}
for entry in "$prefix"/* "$prefix"/.[!.]* "$prefix"/..?*; do
    test -d "$entry" && ! test -L "$entry" || continue
    test -r "$entry" && test -w "$entry" && test -x "$entry" || continue
    printf '%s\000' "$entry"
    count=$((count + 1))
    test "$count" -le 200 || break
done
"""


def remote_listing(config, path):
    return (
        "sh -c "
        + shlex.quote(PROBE)
        + " devloop-list "
        + shlex.quote(config["base_path"])
        + " "
        + shlex.quote(path)
    )


def listing_result(config, code, output):
    if code:
        raise ConnectionFailure(
            "Cannot browse this folder. Choose a readable, writable directory inside "
            "the configured SSH workspace."
        )
    try:
        parts = output.decode("utf-8").split("\0")
        marker, root, current, *entries = parts
        if marker != "DEVLOOP_DIRECTORIES" or not entries or entries.pop() != "":
            raise ValueError("Invalid envelope")
        if not root.startswith("/") or not PurePosixPath(current).is_relative_to(root):
            raise ValueError("Invalid root")
        paths = [root, current, *entries]
        if len(entries) > 201 or not all(
            len(p) <= 500
            and ".." not in p.split("/")
            and not any(ord(c) < 32 or ord(c) == 127 for c in p)
            for p in paths
        ):
            raise ValueError("Invalid paths")
        if not all(PurePosixPath(p).parent == PurePosixPath(current) for p in entries):
            raise ValueError("Invalid child")
    except ValueError:
        raise ConnectionFailure("The server returned an invalid folder listing.") from None
    entries = sorted(entries[:200], key=str.casefold)
    return {
        "status": "connected",
        "message": "Folders loaded.",
        "details": {
            "root": root,
            "path": current,
            "parent": str(PurePosixPath(current).parent) if current != root else None,
            "directories": entries,
            "selectable": [current, *entries],
            "truncated": len(parts) > 204,
            "target": {
                k: config[k] for k in ("host", "port", "username", "host_fingerprint", "base_path")
            },
        },
    }
