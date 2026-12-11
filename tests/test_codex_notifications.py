import json
import os
import pathlib
import shlex
import subprocess

_SCRIPT = pathlib.Path(__file__).resolve().parents[1] / "scripts/codex_notifications.py"


def _sync(codex_home: pathlib.Path, confirmation: str = "yes") -> str:
    result = subprocess.run(
        ["python3", str(_SCRIPT), "sync", f"--confirm={confirmation}"],
        env={"PATH": os.environ["PATH"], "CODEX_HOME": str(codex_home)},
        capture_output=True,
        text=True,
        check=True,
    )
    return result.stdout


def test_sync_installs_a_stop_hook_and_preserves_existing_hooks(
    tmp_path: pathlib.Path,
) -> None:
    path = tmp_path / "hooks.json"
    existing_stop = {"hooks": [{"type": "command", "command": "echo '{}'"}]}
    existing_post_tool = [
        {"hooks": [{"type": "command", "command": "existing-post-tool"}]}
    ]
    path.write_text(
        json.dumps(
            {"hooks": {"Stop": [existing_stop], "PostToolUse": existing_post_tool}}
        )
    )

    _sync(tmp_path)

    hooks = json.loads(path.read_text())["hooks"]
    assert hooks["PostToolUse"] == existing_post_tool
    previous, added = hooks["Stop"]
    assert previous == existing_stop
    (handler,) = added["hooks"]
    assert handler["type"] == "command"
    executable, option, program = shlex.split(handler["command"])
    assert [executable, option] == ["/usr/bin/python3", "-c"]
    result = subprocess.run(
        [executable, option, program],
        input=json.dumps({"hook_event_name": "SessionStart"}),
        capture_output=True,
        text=True,
        check=True,
    )
    assert json.loads(result.stdout) == {}


def test_sync_updates_its_existing_handler_in_place(tmp_path: pathlib.Path) -> None:
    path = tmp_path / "hooks.json"
    old_handler = {
        "type": "command",
        "command": "old-notification-command",
        "statusMessage": "Send a Codex completion notification",
    }
    other_handler = {"type": "command", "command": "other-user-command"}
    path.write_text(
        json.dumps({"hooks": {"Stop": [{"hooks": [old_handler, other_handler]}]}})
    )

    _sync(tmp_path)

    (group,) = json.loads(path.read_text())["hooks"]["Stop"]
    updated, other = group["hooks"]
    assert shlex.split(updated["command"])[:2] == ["/usr/bin/python3", "-c"]
    assert other == other_handler


def test_sync_is_idempotent(tmp_path: pathlib.Path) -> None:
    _sync(tmp_path)
    path = tmp_path / "hooks.json"
    installed = path.read_bytes()

    _sync(tmp_path)

    assert path.read_bytes() == installed


def test_sync_previews_without_writing(tmp_path: pathlib.Path) -> None:
    codex_home = tmp_path / "codex"

    assert "Would install" in _sync(codex_home, confirmation="no")

    assert not codex_home.exists()
