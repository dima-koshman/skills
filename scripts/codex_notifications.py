"""Install and run the macOS notification for Codex's Stop hook."""

from __future__ import annotations

import argparse
import json
import os
import pathlib
import shlex
import tempfile

_STATUS_MESSAGE = "Send a Codex completion notification"

# Include the program in the hook definition so Codex reviews changes to the code it runs.
_NOTIFICATION_PROGRAM = """\
import json
import os
import pathlib
import subprocess
import sys

event = json.load(sys.stdin)
if sys.platform == "darwin" and event.get("hook_event_name") == "Stop":
    project = pathlib.Path(event.get("cwd") or os.getcwd()).name
    subprocess.run(
        [
            "/usr/bin/osascript",
            "-e",
            "on run argv",
            "-e",
            (
                'display notification "Turn complete" with title "Codex" '
                'subtitle (item 1 of argv) sound name "Ping"'
            ),
            "-e",
            "end run",
            "--",
            project,
        ],
        check=True,
        timeout=5,
    )
print("{}")
"""


def _read_optional(path: pathlib.Path) -> str | None:
    try:
        return path.read_text(encoding="utf-8")
    except FileNotFoundError:
        return None


def _sync(confirmed: bool) -> None:
    codex_home = pathlib.Path(
        os.environ.get("CODEX_HOME") or pathlib.Path.home() / ".codex"
    )
    path = (codex_home.expanduser() / "hooks.json").resolve()
    original = _read_optional(path)
    config = json.loads(original) if original is not None else {}
    groups = config.setdefault("hooks", {}).setdefault("Stop", [])
    handler = {
        "type": "command",
        "command": shlex.join(["/usr/bin/python3", "-c", _NOTIFICATION_PROGRAM]),
        "timeout": 10,
        "statusMessage": _STATUS_MESSAGE,
    }
    installed = next(
        (
            hook
            for group in groups
            for hook in group["hooks"]
            if hook.get("type") == "command"
            and hook.get("statusMessage") == _STATUS_MESSAGE
        ),
        None,
    )
    if installed is not None and all(
        installed.get(key) == value for key, value in handler.items()
    ):
        print(f"Codex completion hook already installed in {path}")
        return

    if not confirmed:
        print(
            f"Would install the Codex completion hook in {path}. Pass --confirm=yes to apply."
        )
        return

    if installed is None:
        groups.append({"hooks": [handler]})
    else:
        installed.update(handler)
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(
        mode="w", encoding="utf-8", dir=path.parent, delete=False
    ) as file:
        temporary = pathlib.Path(file.name)
        try:
            file.write(json.dumps(config, indent=2) + "\n")
            file.flush()
            if _read_optional(path) != original:
                raise RuntimeError(f"{path} changed during sync. Run the task again.")
            temporary.replace(path)
        finally:
            temporary.unlink(missing_ok=True)
    print(
        f"Installed the Codex completion hook in {path}. Review it in Codex with /hooks."
    )


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="action", required=True)
    sync = commands.add_parser(
        "sync", help="add the completion hook to the user's Codex hooks"
    )
    sync.add_argument("--confirm", default="no")
    args = parser.parse_args()
    _sync(args.confirm.casefold() == "yes")


if __name__ == "__main__":
    main()
