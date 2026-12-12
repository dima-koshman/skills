"""Tests for scripts/harness_limits.py, the terminal view of the harnesses' usage limits."""

from __future__ import annotations

import importlib.util
import pathlib
from typing import Any

import pytest

_SCRIPT = (
    pathlib.Path(__file__).resolve().parent.parent / "scripts" / "harness_limits.py"
)


@pytest.fixture
def limits(monkeypatch: pytest.MonkeyPatch) -> Any:
    monkeypatch.syspath_prepend(str(_SCRIPT.parent))
    spec = importlib.util.spec_from_file_location("harness_limits", _SCRIPT)
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_each_limit_prints_its_use_and_reset_on_one_line(limits: Any) -> None:
    text = limits.format_limits(
        [
            (
                "Claude Code",
                {
                    "source": "claude -p /usage",
                    "rows": [
                        {"label": "Session", "used": 37, "resets": "3pm (Asia/Baku)"},
                        {"label": "Week (all models)", "used": 4, "resets": ""},
                    ],
                },
            )
        ]
    )

    lines = text.splitlines()
    assert lines[0] == "Claude Code  (claude -p /usage)"
    session = next(line for line in lines if "Session" in line)
    assert "37%" in session
    assert session.endswith("resets 3pm (Asia/Baku)")
    week = next(line for line in lines if "Week (all models)" in line)
    assert week.rstrip().endswith("4%")


def test_a_harness_without_limits_prints_its_raw_report(limits: Any) -> None:
    text = limits.format_limits(
        [
            (
                "OpenCode",
                {
                    "source": "opencode stats --days 7",
                    "rows": [],
                    "raw": "Total tokens  1,234\nSessions  5",
                },
            )
        ]
    )

    assert "  Total tokens  1,234\n  Sessions  5" in text


def test_claude_usage_rows_parse_the_elapsed_time_format(limits: Any) -> None:
    raw = """You are currently using your subscription to power your Claude Code usage

Current session: 29% used · 41m of 5h · resets Dec 13 at 3:10am (Asia/Baku)
Current week (all models): 23% used · day 2 of 7 · resets Dec 18 at 6am (Asia/Baku)
Current week (Sonnet only): 0% used
"""

    rows = limits.overview.parse_claude_usage_rows(raw)

    assert [
        (row["label"], row["used"], row["resets"], row["window_kind"]) for row in rows
    ] == [
        ("Session", 29, "Dec 13 at 3:10am (Asia/Baku)", "session"),
        ("Week (all models)", 23, "Dec 18 at 6am (Asia/Baku)", "week"),
        ("Week (sonnet only)", 0, "", "week"),
    ]
    assert rows[0]["resets_at"] is not None


def test_a_failed_harness_prints_its_error(limits: Any) -> None:
    text = limits.format_limits(
        [("Codex", {"error": "no reply from codex app-server"})]
    )

    assert text.splitlines() == ["Codex", "  failed: no reply from codex app-server"]
