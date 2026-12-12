"""Tests for the harness-effectiveness report generator, shared assets, and overview integration."""

from __future__ import annotations

import datetime
import functools
import importlib.util
import json
import pathlib
import re
import shutil
import subprocess
import threading
from typing import Any

import pytest

_ROOT = pathlib.Path(__file__).resolve().parent.parent
_SKILL_DIR = _ROOT / ".agents" / "skills" / "harness-effectiveness"
_SCRIPT_PATH = _SKILL_DIR / "scripts" / "generate_report.py"
_EFFECTIVENESS_JS = _SKILL_DIR / "assets" / "effectiveness.js"
_SUMMARIZE_JQ = _SKILL_DIR / "scripts" / "summarize.jq"
_OVERVIEW_SCRIPT = _ROOT / "scripts" / "harness_overview.py"
_OVERVIEW_INDEX = _ROOT / "scripts" / "harness_overview_assets" / "index.html"
_TASKS_JSON = _ROOT / ".vscode" / "tasks.json"


def _load_module(path: pathlib.Path, name: str) -> Any:
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _sample_usage_payload() -> dict[str, Any]:
    return {
        "daily": [
            {
                "period": "2026-12-09",
                "agents": [
                    {
                        "agent": "claude",
                        "inputTokens": 100,
                        "cacheCreationTokens": 900,
                        "cacheReadTokens": 9000,
                        "outputTokens": 500,
                        "totalTokens": 10500,
                        "totalCost": 1.25,
                        "modelBreakdowns": [
                            {
                                "modelName": "claude-opus-5-5",
                                "inputTokens": 100,
                                "cacheCreationTokens": 900,
                                "cacheCreation1hTokens": 900,
                                "cacheReadTokens": 9000,
                                "outputTokens": 500,
                                "cost": 1.25,
                            }
                        ],
                    },
                    {
                        "agent": "gemini",
                        "inputTokens": 50,
                        "cacheCreationTokens": 0,
                        "cacheReadTokens": 450,
                        "outputTokens": 20,
                        "totalTokens": 520,
                        "modelBreakdowns": [],
                    },
                ],
            },
            {
                "period": "2026-12-10",
                "agents": [
                    {
                        "agent": "codex",
                        "inputTokens": 2000,
                        "cacheCreationTokens": 0,
                        "cacheReadTokens": 18000,
                        "outputTokens": 400,
                        "totalTokens": 20400,
                        "totalCost": 0.45,
                        "modelBreakdowns": [
                            {
                                "modelName": "gpt-6.2-sol",
                                "inputTokens": 2000,
                                "cacheCreationTokens": 0,
                                "cacheReadTokens": 18000,
                                "outputTokens": 400,
                                "cost": 0.45,
                                "tierBreakdowns": [{"tier": "standard"}],
                            }
                        ],
                    },
                    {
                        "agent": "antigravity",
                        "inputTokens": 1000,
                        "cacheCreationTokens": 0,
                        "cacheReadTokens": 3000,
                        "outputTokens": 200,
                        "totalTokens": 4800,
                        "totalCost": 0.15,
                        "modelBreakdowns": [
                            {
                                "modelName": "gemini-4-neon",
                                "inputTokens": 1000,
                                "cacheCreationTokens": 0,
                                "cacheReadTokens": 3000,
                                "outputTokens": 200,
                                "cost": 0.15,
                            },
                            {
                                "modelName": "gemini-flash-worker-agy",
                                "inputTokens": 0,
                                "cacheCreationTokens": 0,
                                "cacheReadTokens": 0,
                                "outputTokens": 0,
                                "cost": 0.0,
                                "missingPricing": True,
                            },
                        ],
                    },
                ],
            },
        ],
        "session": [
            {
                "agent": "claude",
                "period": "9fdb84bc-72aa-4d91-9b2a-112233445566",
                "inputTokens": 100,
                "cacheCreationTokens": 900,
                "cacheReadTokens": 9000,
                "outputTokens": 500,
                "totalTokens": 10500,
                "totalCost": 1.25,
                "modelsUsed": ["claude-opus-5-5"],
                "metadata": {"lastActivity": "2026-12-09T10:00:00.000Z"},
            },
            {
                "agent": "codex",
                "period": "2026/12/10/rollout-2026-12-10T09-00-00-secret",
                "inputTokens": 1500,
                "cacheCreationTokens": 0,
                "cacheReadTokens": 18000,
                "outputTokens": 350,
                "totalTokens": 19850,
                "totalCost": 0.40,
                "modelsUsed": ["gpt-6.2-sol"],
                "metadata": {"lastActivity": "2026-12-10T09:15:00.000Z"},
            },
            {
                "agent": "codex",
                "period": "2026/12/10/rollout-2026-12-10T08-00-00-small",
                "inputTokens": 500,
                "cacheCreationTokens": 0,
                "cacheReadTokens": 0,
                "outputTokens": 50,
                "totalTokens": 550,
                "totalCost": 0.05,
                "modelsUsed": ["gpt-6.2-sol"],
                "metadata": {"lastActivity": "2026-12-10T08:05:00.000Z"},
            },
            {
                "agent": "antigravity",
                "period": "aa11bb22-cc33-dd44-ee55-ff6677889900",
                "inputTokens": 1000,
                "cacheCreationTokens": 0,
                "cacheReadTokens": 3000,
                "outputTokens": 200,
                "totalTokens": 4800,
                "totalCost": 0.15,
                "modelsUsed": ["gemini-4-neon", "gemini-flash-worker-agy"],
                "modelBreakdowns": [
                    {
                        "modelName": "gemini-4-neon",
                        "inputTokens": 1000,
                        "cacheCreationTokens": 0,
                        "cacheReadTokens": 3000,
                        "outputTokens": 200,
                        "cost": 0.15,
                    },
                    {
                        "modelName": "gemini-flash-worker-agy",
                        "inputTokens": 0,
                        "cacheCreationTokens": 0,
                        "cacheReadTokens": 0,
                        "outputTokens": 0,
                        "cost": 0.0,
                        "missingPricing": True,
                    },
                ],
                "metadata": {"lastActivity": "2026-12-10T09:30:00.000Z"},
            },
            {
                "agent": "gemini",
                "period": "legacy-gemini-1",
                "inputTokens": 50,
                "cacheCreationTokens": 0,
                "cacheReadTokens": 450,
                "outputTokens": 20,
                "totalTokens": 520,
                "modelsUsed": ["gemini-2.5"],
                "metadata": {},
            },
        ],
    }


def _check_js_syntax(js_path: pathlib.Path) -> None:
    if not shutil.which("bun"):
        return

    bun_res = subprocess.run(
        [
            "bun",
            "-e",
            (
                f'import {{ readFileSync }} from "node:fs"; '
                f'new Function(readFileSync({json.dumps(str(js_path))}, "utf8"));'
            ),
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    assert bun_res.returncode == 0, bun_res.stderr


def test_build_window_data_metrics_and_jq_parity(tmp_path: pathlib.Path) -> None:
    module = _load_module(_SCRIPT_PATH, "generate_report")
    payload = _sample_usage_payload()
    usage_file = tmp_path / "usage.json"
    usage_file.write_text(json.dumps(payload), encoding="utf-8")

    window = module.build_window_data(
        "7d",
        "Last 7 Days (Default)",
        payload,
        since="2026-12-04",
        until="2026-12-10",
        partial_date="2026-12-10",
        low_cache_floor=5_000,
    )

    module.verify_against_jq(usage_file, window, jq_filter=_SUMMARIZE_JQ)

    by_harness = {item["harness"]: item for item in window["harnesses"]}
    assert by_harness["claude"]["cacheReadPercent"] == pytest.approx(90.0)
    assert by_harness["claude"]["apiCost"] == pytest.approx(1.25)
    assert by_harness["codex"]["cacheReadPercent"] == pytest.approx(90.0)
    assert by_harness["codex"]["apiCost"] == pytest.approx(0.45)
    assert by_harness["codex"]["medianProcessed"] == pytest.approx((19850 + 550) / 2.0)
    assert by_harness["antigravity"]["reasoningGap"] == 600
    assert by_harness["antigravity"]["apiCost"] == pytest.approx(0.15)
    assert by_harness["antigravity"]["unpricedModels"] == ["gemini-flash-worker-agy"]
    assert by_harness["antigravity"]["hasUnpricedModels"] is True
    assert by_harness["opencode"]["activeDays"] == 0
    assert by_harness["opencode"]["cacheReadPercent"] is None
    assert by_harness["opencode"]["apiCost"] is None
    assert window["totals"]["apiCost"] == pytest.approx(1.85)
    assert window["totals"]["unpricedModels"] == ["gemini-flash-worker-agy"]

    # Also confirm summarize.jq compatibility when --no-cost strips totalCost fields.
    no_cost_payload = json.loads(json.dumps(payload))
    for day in no_cost_payload["daily"]:
        for ag in day["agents"]:
            ag.pop("totalCost", None)
    no_cost_file = tmp_path / "usage_nocost.json"
    no_cost_file.write_text(json.dumps(no_cost_payload), encoding="utf-8")
    no_cost_win = module.build_window_data(
        "7d",
        "Last 7 Days",
        no_cost_payload,
        since="2026-12-04",
        until="2026-12-10",
        partial_date="2026-12-10",
    )
    assert no_cost_win["totals"]["apiCost"] is None
    module.verify_against_jq(no_cost_file, no_cost_win, jq_filter=_SUMMARIZE_JQ)

    assert len(window["daily"]) == 7
    assert window["daily"][-1]["partial"] is True
    assert len(window["otherAgents"]) == 1
    assert window["otherAgents"][0]["agent"] == "gemini"
    assert window["otherAgents"][0]["sessions"] == 1

    low_ids = [item["id"] for item in window["lowCacheSessions"]]
    assert "9fdb84bc" in low_ids
    assert all(item["promptTokens"] >= 5_000 for item in window["lowCacheSessions"])


def test_anonymization_and_privacy_guard(tmp_path: pathlib.Path) -> None:
    module = _load_module(_SCRIPT_PATH, "generate_report")
    payload = _sample_usage_payload()
    window = module.build_window_data(
        "custom",
        "Custom",
        payload,
        since="2026-12-09",
        until="2026-12-10",
        partial_date="2026-12-10",
        low_cache_floor=1_000,
    )

    session_ids = [item["id"] for item in window["topSessions"]]
    assert "9fdb84bc" in session_ids
    assert all("rollout-" not in sid for sid in session_ids)

    report_data = {
        "meta": {
            "ccusageVersion": "ccusage 20.1.3",
            "capturedAt": "2026-12-10 10:00:00 +04",
            "timezone": "Asia/Baku (+04)",
            "flags": "--offline --no-cost --json",
            "partialDay": "2026-12-10",
            "antigravityPbOnly": {},
            "debugWarnings": [],
        },
        "harnessOrder": [item.value for item in module.Harness],
        "harnessLabels": module.HARNESS_LABELS,
        "windowOrder": ["custom"],
        "defaultWindowKey": "custom",
        "windows": {"custom": window},
        "comparison": None,
    }

    html = module.render_html(report_data)
    for placeholder in (
        "__REPORT_DATA_JSON__",
        "__EFFECTIVENESS_JS__",
        "__EFFECTIVENESS_CSS__",
    ):
        assert placeholder not in html

    assert "rollout-" not in html
    assert str(pathlib.Path.home()) not in html
    assert not re.findall(r"https?://", html)

    leaked = json.loads(json.dumps(report_data))
    leaked["meta"]["debugWarnings"] = [f"bad path {pathlib.Path.home()}/secret"]
    with pytest.raises(ValueError, match="Privacy check failed"):
        module.render_html(leaked)


def test_collect_antigravity_coverage(tmp_path: pathlib.Path) -> None:
    module = _load_module(_SCRIPT_PATH, "generate_report")
    ag_dir = tmp_path / ".gemini" / "antigravity" / "conversations"
    ag_dir.mkdir(parents=True)
    (ag_dir / "a.db").write_text("", encoding="utf-8")
    (ag_dir / "a.pb").write_text("", encoding="utf-8")
    (ag_dir / "b.pb").write_text("", encoding="utf-8")

    coverage = module.collect_antigravity_coverage(home_dir=tmp_path)
    assert coverage == {"antigravity": {"db": 1, "pb": 2, "pb_only": 1}}


def test_collect_report_data_subset_and_order(tmp_path: pathlib.Path) -> None:
    module = _load_module(_SCRIPT_PATH, "generate_report")
    payload = _sample_usage_payload()
    src_dir = tmp_path / "src"
    src_dir.mkdir()
    (src_dir / "usage_7d.json").write_text(json.dumps(payload), encoding="utf-8")

    report_data = module.collect_report_data(
        from_dir=src_dir,
        until="2026-12-10",
        timezone_name="Asia/Baku",
        harnesses=["agy", "claude"],
    )

    assert report_data["harnessOrder"] == ["antigravity", "claude"]
    win = report_data["windows"]["7d"]
    assert [row["harness"] for row in win["harnesses"]] == ["antigravity", "claude"]
    assert win["totalSessions"] == 2
    assert win["totals"]["processedTokens"] == 10500 + 4800
    assert [agent["agent"] for agent in win["otherAgents"]] == ["gemini"]


def test_cli_from_dir_multiwindow_and_comparison(tmp_path: pathlib.Path) -> None:
    module = _load_module(_SCRIPT_PATH, "generate_report")
    payload = _sample_usage_payload()

    multi_dir = tmp_path / "multi"
    multi_dir.mkdir()
    (multi_dir / "usage_7d.json").write_text(json.dumps(payload), encoding="utf-8")
    (multi_dir / "usage_30d.json").write_text(json.dumps(payload), encoding="utf-8")
    (multi_dir / "usage_all.json").write_text(json.dumps(payload), encoding="utf-8")

    out_multi = tmp_path / "out_multi.html"
    rc = module.main(
        [
            "--from-dir",
            str(multi_dir),
            "--until",
            "2026-12-10",
            "--timezone",
            "Asia/Baku",
            "--output",
            str(out_multi),
        ]
    )
    assert rc == 0
    html_multi = out_multi.read_text(encoding="utf-8")
    assert '"windowOrder":["7d","30d","all"]' in html_multi
    assert '"defaultWindowKey":"7d"' in html_multi

    cmp_dir = tmp_path / "cmp"
    cmp_dir.mkdir()
    (cmp_dir / "usage_before.json").write_text(json.dumps(payload), encoding="utf-8")
    (cmp_dir / "usage_after.json").write_text(json.dumps(payload), encoding="utf-8")

    out_cmp = tmp_path / "out_cmp.html"
    rc_cmp = module.main(
        [
            "--from-dir",
            str(cmp_dir),
            "--compare-since",
            "2026-11-27",
            "--compare-until",
            "2026-12-03",
            "--since",
            "2026-12-04",
            "--until",
            "2026-12-10",
            "--timezone",
            "Asia/Baku",
            "--output",
            str(out_cmp),
        ]
    )
    assert rc_cmp == 0
    html_cmp = out_cmp.read_text(encoding="utf-8")
    assert '"windowOrder":["after","before"]' in html_cmp
    assert '"comparison":{"beforeLabel":' in html_cmp

    script_match = re.search(r"<script>\n(.*?)\n</script>", html_cmp, flags=re.S)
    assert script_match is not None
    js_file = tmp_path / "check.js"
    js_file.write_text(script_match.group(1), encoding="utf-8")
    _check_js_syntax(js_file)


def test_overview_integration_order_agy_limits_and_tasks(
    tmp_path: pathlib.Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _check_js_syntax(_EFFECTIVENESS_JS)
    eff_js = _EFFECTIVENESS_JS.read_text(encoding="utf-8")
    assert 'antigravity: "#2563eb"' in eff_js
    assert 'opencode: "#db2777"' in eff_js
    assert "he-kpi-grid" not in eff_js
    assert "he-meta-bar" not in eff_js
    for col in (
        "API Cost",
        "Input Tokens",
        "Output Tokens",
        "Cache Hit %",
        "Cache Read",
        "Cache Write",
        "Sessions",
        "Median Session",
    ):
        assert f">{col}<" in eff_js
    assert eff_js.index(">API Cost<") < eff_js.index(">Input Tokens<")
    assert "local sessions on this machine only" in eff_js

    index_html = _OVERVIEW_INDEX.read_text(encoding="utf-8")
    assert '<link rel="stylesheet" href="effectiveness.css">' in index_html
    assert '<script src="effectiveness.js"></script>' in index_html
    assert "effCost(" in index_html
    assert "local usage equivalent to" in index_html
    assert (
        index_html.index('href="#summary"')
        < index_html.index('href="#effectiveness"')
        < index_html.index('href="#prompts"')
    )
    assert (
        index_html.index('id="summary"')
        < index_html.index('id="effectiveness"')
        < index_html.index('id="prompts"')
    )
    assert 'id="floatnav"' in index_html
    floatnav_block = index_html[index_html.index('id="floatnav"') :]
    for target in ("#top", "#effectiveness", "#prompts", "#mcp", "#skills", "#plugins"):
        assert f'href="{target}"' in floatnav_block

    monkeypatch.syspath_prepend(str(_OVERVIEW_SCRIPT.parent))
    monkeypatch.setattr("sys.dont_write_bytecode", False)
    overview = _load_module(_OVERVIEW_SCRIPT, "harness_overview")
    assert overview.parse_harnesses("claude,codex,agy,opencode") == [
        "claude",
        "codex",
        "agy",
        "opencode",
    ]
    assert overview.parse_harnesses("opencode, antigravity, claude-code") == [
        "opencode",
        "agy",
        "claude",
    ]
    with pytest.raises(ValueError, match="Unknown harness"):
        overview.parse_harnesses("claude,bogus")

    rows = [
        {"label": "Gemini Models: weekly", "used": 81, "resets": "Dec 14"},
        {"label": "Gemini Models: five hour", "used": 8, "resets": "Dec 10"},
        {"label": "Other Group: weekly", "used": 50, "resets": "Dec 15"},
        {"label": "Other Group: 5-hour", "used": 10, "resets": "Dec 10"},
    ]
    sorted_rows = overview.sort_agy_usage_rows(rows)
    assert [row["label"] for row in sorted_rows] == [
        "Gemini Models: five hour",
        "Gemini Models: weekly",
        "Other Group: 5-hour",
        "Other Group: weekly",
    ]

    ref_dec = datetime.datetime(2026, 12, 10, 7, 30, tzinfo=datetime.timezone.utc)
    dt1 = overview.parse_claude_reset("Dec 10 at 3pm (Asia/Baku)", now=ref_dec)
    assert dt1 == datetime.datetime(2026, 12, 10, 11, 0, tzinfo=datetime.timezone.utc)
    dt2 = overview.parse_claude_reset("Dec 11 at 6:30am (Asia/Baku)", now=ref_dec)
    assert dt2 == datetime.datetime(2026, 12, 11, 2, 30, tzinfo=datetime.timezone.utc)
    dt3 = overview.parse_claude_reset("3pm (Asia/Baku)", now=ref_dec)
    assert dt3 == datetime.datetime(2026, 12, 10, 11, 0, tzinfo=datetime.timezone.utc)
    ref_year_end = datetime.datetime(2026, 12, 31, 10, 0, tzinfo=datetime.timezone.utc)
    dt4 = overview.parse_claude_reset("Jan 2 at 6am (Asia/Baku)", now=ref_year_end)
    assert dt4 == datetime.datetime(2027, 1, 2, 2, 0, tzinfo=datetime.timezone.utc)

    quota_windows = overview.extract_quota_windows(
        [
            {
                "key": "claude",
                "usage": {
                    "rows": [
                        {
                            "label": "Session",
                            "window_kind": "session",
                            "resets_at": "2026-12-10T11:00:00+00:00",
                        },
                        {
                            "label": "Week (Sonnet only)",
                            "window_kind": "week",
                            "resets_at": "2026-12-12T02:00:00+00:00",
                        },
                        {
                            "label": "Week (all models)",
                            "window_kind": "week",
                            "resets_at": "2026-12-11T02:00:00+00:00",
                        },
                    ]
                },
            },
            {
                "key": "agy",
                "usage": {
                    "rows": [
                        {
                            "label": "Gemini Models: five hour",
                            "window_kind": "session",
                            "resets_at": "2026-12-10T11:00:00+00:00",
                        }
                    ]
                },
            },
        ],
        now=ref_dec,
    )
    assert quota_windows["claude"]["session"]["start"] == "2026-12-10T06:00:00+00:00"
    assert quota_windows["claude"]["week"]["end"] == "2026-12-11T02:00:00+00:00"
    assert (
        quota_windows["antigravity"]["session"]["start"] == "2026-12-10T06:00:00+00:00"
    )

    src_dir = tmp_path / "eff"
    src_dir.mkdir()
    (src_dir / "usage_7d.json").write_text(
        json.dumps(_sample_usage_payload()), encoding="utf-8"
    )
    (src_dir / "usage_30d.json").write_text(
        json.dumps(_sample_usage_payload()), encoding="utf-8"
    )
    eff = overview.collect_effectiveness(
        from_dir=src_dir,
        harnesses=["claude", "codex", "agy"],
    )
    assert eff["harnessOrder"] == ["claude", "codex", "antigravity"]
    assert eff["windowOrder"] == ["7d", "30d"]

    err_eff = overview.collect_effectiveness(from_dir=tmp_path / "missing")
    assert "error" in err_eff

    tasks_lines = [
        line
        for line in _TASKS_JSON.read_text(encoding="utf-8").splitlines()
        if not line.lstrip().startswith("//")
    ]
    tasks_doc = json.loads("\n".join(tasks_lines))
    overview_task = next(
        task
        for task in tasks_doc["tasks"]
        if task["label"] == "Harnesses: build overview and open"
    )
    limits_task = next(
        task
        for task in tasks_doc["tasks"]
        if task["label"] == "Harnesses: show usage limits"
    )
    for task in (overview_task, limits_task):
        assert '--harnesses "${input:harnesses}"' in task["command"]
    harnesses_input = next(
        item for item in tasks_doc["inputs"] if item["id"] == "harnesses"
    )
    assert harnesses_input["default"] == "claude,codex,agy,opencode"


_UTC = datetime.timezone.utc


def _agent_row(
    agent: str, models: dict[str, tuple[int, float]], **extra: Any
) -> dict[str, Any]:
    """Build a ccusage-shaped row whose tokens are all cache reads, from ``{model: (tokens, cost)}``."""
    tokens = sum(count for count, _ in models.values())
    return {
        "agent": agent,
        "inputTokens": 0,
        "cacheCreationTokens": 0,
        "cacheReadTokens": tokens,
        "outputTokens": 0,
        "totalTokens": tokens,
        "totalCost": sum(cost for _, cost in models.values()),
        "modelsUsed": list(models),
        "modelBreakdowns": [
            {
                "modelName": name,
                "inputTokens": 0,
                "cacheCreationTokens": 0,
                "cacheReadTokens": count,
                "outputTokens": 0,
                "cost": cost,
            }
            for name, (count, cost) in models.items()
        ],
        **extra,
    }


def _snapshots(
    module: Any,
    *,
    local_daily: list[dict[str, Any]],
    usage_since: Any,
    now: str,
    harnesses: list[str],
) -> dict[str, Any]:
    payload = {"daily": local_daily, "session": []}
    today = now[:10]
    return {
        "mode": "multi",
        "rawWindows": {
            key: {
                "key": key,
                "label": key,
                "payload": payload,
                "since": "2026-12-05",
                "until": today,
                "floor": 50_000,
            }
            for key in ("7d", "30d")
        },
        "ccusageVersion": "test",
        "debugWarnings": [],
        "claudeActiveBlock": None,
        "timezoneName": "Asia/Baku",
        "tzDisplay": "Asia/Baku",
        "capturedAt": now,
        "partialDate": today,
        "nowUtc": now,
        "harnesses": harnesses,
        "usageSince": usage_since,
    }


def _claude_log_line(
    session_id: str, timestamp: str, message_id: str, output_tokens: int
) -> str:
    return json.dumps(
        {
            "type": "assistant",
            "sessionId": session_id,
            "timestamp": timestamp,
            "requestId": f"req_{message_id}",
            "version": "2.1.0",
            "cwd": "/tmp/project",
            "message": {
                "id": message_id,
                "type": "message",
                "role": "assistant",
                "model": "claude-opus-4-6",
                "content": [],
                "usage": {
                    "input_tokens": 0,
                    "output_tokens": output_tokens,
                    "cache_creation_input_tokens": 0,
                    "cache_read_input_tokens": 0,
                },
            },
        }
    )


def test_usage_since_splits_a_resumed_session_at_the_exact_window_start(
    tmp_path: pathlib.Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Runs the real ccusage: a session resumed after a reset must not bring its earlier cost along."""
    module = _load_module(_SCRIPT_PATH, "generate_report")
    for variable in (
        "CLAUDE_CONFIG_DIR",
        "CODEX_HOME",
        "OPENCODE_DATA_DIR",
        "ANTIGRAVITY_DATA_DIR",
        "GEMINI_DATA_DIR",
    ):
        root = tmp_path / variable.lower()
        root.mkdir()
        monkeypatch.setenv(variable, str(root))

    session_id = "9fdb84bc-72aa-4d91-9b2a-112233445566"
    project = tmp_path / "claude_config_dir" / "projects" / "-tmp-project"
    project.mkdir(parents=True)
    (project / f"{session_id}.jsonl").write_text(
        "\n".join(
            [
                _claude_log_line(session_id, "2026-12-10T10:00:00.000Z", "old", 5_000),
                _claude_log_line(session_id, "2026-12-11T05:44:19.999Z", "edge", 300),
                _claude_log_line(session_id, "2026-12-11T05:44:20.000Z", "first", 20),
                _claude_log_line(session_id, "2026-12-11T21:00:00.000Z", "later", 1),
            ]
        )
        + "\n",
        encoding="utf-8",
    )

    usage_since = module.build_usage_since(module.resolve_ccusage_command())
    payload = usage_since(datetime.datetime(2026, 12, 11, 5, 44, 20, tzinfo=_UTC))

    sessions = [row for row in payload["session"] if row["agent"] == "claude"]
    assert [row["outputTokens"] for row in sessions] == [21]
    daily = [row for day in payload["daily"] for row in day["agents"]]
    assert sum(row["outputTokens"] for row in daily) == 21


def test_usage_since_rejects_a_payload_that_ignored_the_start(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    module = _load_module(_SCRIPT_PATH, "generate_report")
    stale = _agent_row(
        "claude",
        {"claude-opus-5-5": (10, 1.0)},
        period="a",
        metadata={"lastActivity": "2026-12-10T23:00:00.000Z"},
    )
    monkeypatch.setattr(
        module,
        "_run_ccusage_daily",
        lambda *args, **kwargs: ({"daily": [], "session": [stale]}, []),
    )

    usage_since = module.build_usage_since(["ccusage"])

    with pytest.raises(RuntimeError, match="before the requested start"):
        usage_since(datetime.datetime(2026, 12, 11, 2, 0, tzinfo=_UTC))


def test_quota_windows_count_only_usage_since_each_harness_start() -> None:
    module = _load_module(_SCRIPT_PATH, "generate_report")
    opus = "claude-opus-5-5"
    sol = "gpt-6.2-sol"
    starts = {
        "claude": "2026-12-11T02:00:00+00:00",
        "codex": "2026-12-09T09:29:59+00:00",
    }
    requested: list[str] = []

    def usage_since(start: datetime.datetime) -> dict[str, Any]:
        requested.append(start.isoformat())
        claude = _agent_row("claude", {opus: (210, 21.0)})
        codex = _agent_row("codex", {sol: (70, 7.0)})
        return {
            "daily": [{"period": start.date().isoformat(), "agents": [claude, codex]}],
            "session": [
                {**claude, "period": "s1", "metadata": {}},
                {**codex, "period": "s2", "metadata": {}},
            ],
        }

    # Local calendar days: Codex used 100 tokens on the 9th, 30 of them after its window start.
    local_daily = [
        {"period": "2026-12-09", "agents": [_agent_row("codex", {sol: (100, 10.0)})]},
        {"period": "2026-12-10", "agents": [_agent_row("claude", {opus: (900, 90.0)})]},
        {
            "period": "2026-12-11",
            "agents": [
                _agent_row("claude", {opus: (205, 20.5)}),
                _agent_row("codex", {sol: (40, 4.0)}),
            ],
        },
    ]
    report = module.build_report_data_from_snapshots(
        _snapshots(
            module,
            local_daily=local_daily,
            usage_since=usage_since,
            now="2026-12-11T08:00:00+00:00",
            harnesses=["claude", "codex"],
        ),
        quota_windows={
            harness: {
                kind: {
                    "start": start,
                    "end": "2026-12-18T02:00:00+00:00",
                    "source": "x",
                }
                for kind in ("session", "week")
            }
            for harness, start in starts.items()
        },
    )

    week = report["windows"]["week"]
    by_harness = {row["harness"]: row for row in week["harnesses"]}
    assert by_harness["claude"]["apiCost"] == pytest.approx(21.0)
    assert by_harness["codex"]["apiCost"] == pytest.approx(7.0)
    assert set(requested) == set(starts.values())

    # Days are local calendar days, and a window ends today, not at its future reset.
    assert (week["since"], week["until"]) == ("2026-12-09", "2026-12-11")
    assert [(day["date"], day["byHarness"]) for day in week["daily"]] == [
        ("2026-12-09", {"claude": 0, "codex": 30}),
        ("2026-12-10", {"claude": 0, "codex": 0}),
        ("2026-12-11", {"claude": 210, "codex": 40}),
    ]
    assert by_harness["claude"]["activeDays"] == 1
    assert by_harness["codex"]["activeDays"] == 2
    model_days = {row["model"]: row["activeDays"] for row in week["models"]}
    assert model_days == {opus: 1, sol: 2}


def _concurrent_usage_since(parties: int) -> Any:
    """A cached usage reader whose first ``parties`` distinct calls only return once all of them are running."""
    barrier = threading.Barrier(parties, timeout=5)

    @functools.cache
    def usage_since(start: datetime.datetime) -> dict[str, Any]:
        barrier.wait()
        return {"daily": [], "session": []}

    return usage_since


def test_quota_windows_read_their_starts_concurrently() -> None:
    """Every distinct window start is a full ccusage run, so the runs must not wait for one another."""
    module = _load_module(_SCRIPT_PATH, "generate_report")
    starts = {  # harness -> (session start, week start)
        "claude": ("2026-12-11T04:00:00+00:00", "2026-12-06T02:00:00+00:00"),
        "codex": ("2026-12-11T05:00:00+00:00", "2026-12-09T09:29:59+00:00"),
    }

    report = module.build_report_data_from_snapshots(
        _snapshots(
            module,
            local_daily=[],
            usage_since=_concurrent_usage_since(4),
            now="2026-12-11T08:00:00+00:00",
            harnesses=["claude", "codex"],
        ),
        quota_windows={
            harness: {
                "session": {"start": session, "end": "2026-12-11T10:00:00+00:00"},
                "week": {"start": week, "end": "2026-12-13T02:00:00+00:00"},
            }
            for harness, (session, week) in starts.items()
        },
    )

    assert {"session", "week"} <= set(report["windows"])


def test_extra_starts_are_read_with_the_quota_windows() -> None:
    """Starts the caller will need later (the overview's per-row windows) join the same parallel batch."""
    module = _load_module(_SCRIPT_PATH, "generate_report")
    window = {"start": "2026-12-11T04:00:00+00:00", "end": "2026-12-11T09:00:00+00:00"}
    week = {"start": "2026-12-06T02:00:00+00:00", "end": "2026-12-13T02:00:00+00:00"}
    extra = datetime.datetime(2026, 12, 7, 17, 20, tzinfo=_UTC)

    module.build_report_data_from_snapshots(
        _snapshots(
            module,
            local_daily=[],
            usage_since=_concurrent_usage_since(3),
            now="2026-12-11T08:00:00+00:00",
            harnesses=["claude"],
        ),
        quota_windows={"claude": {"session": window, "week": week}},
        prefetch_starts=[extra],
    )


def test_quota_rows_read_their_starts_concurrently(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.syspath_prepend(str(_OVERVIEW_SCRIPT.parent))
    overview = _load_module(_OVERVIEW_SCRIPT, "harness_overview")
    module = _load_module(_SCRIPT_PATH, "generate_report")
    rows = [
        {"label": "Session", "window_kind": "session", "resets_at": reset}
        for reset in ("2026-12-11T09:00:00+00:00", "2026-12-11T10:00:00+00:00")
    ]

    overview.attach_local_usage(
        [{"key": "claude", "usage": {"rows": rows}}],
        {"module": module, "snapshots": {"usageSince": _concurrent_usage_since(2)}},
        now=datetime.datetime(2026, 12, 11, 8, 0, tzinfo=_UTC),
    )

    assert all("local_usage" in row for row in rows)


def test_quota_rows_measure_their_own_window_and_models(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.syspath_prepend(str(_OVERVIEW_SCRIPT.parent))
    overview = _load_module(_OVERVIEW_SCRIPT, "harness_overview")
    module = _load_module(_SCRIPT_PATH, "generate_report")
    costs = {  # window start -> (Gemini cost, Claude cost)
        "2026-12-07T17:20:28+00:00": (24.0, 2.0),
        "2026-12-10T12:43:28+00:00": (5.0, 1.0),
    }

    def usage_since(start: datetime.datetime) -> dict[str, Any]:
        gemini, claude = costs[start.isoformat()]
        row = _agent_row(
            "antigravity",
            {"gemini-4-neon": (10, gemini), "claude-opus-5-5-medium": (10, claude)},
        )
        return {
            "daily": [{"period": "2026-12-10", "agents": [row]}],
            "session": [{**row, "period": "s", "metadata": {}}],
        }

    def row(label: str, kind: str, resets_at: str) -> dict[str, Any]:
        return {"label": label, "window_kind": kind, "resets_at": resets_at}

    rows = [
        row("Gemini Models: weekly", "week", "2026-12-14T17:20:28+00:00"),
        row("Claude and GPT models: weekly", "week", "2026-12-17T12:43:28+00:00"),
        row("Mystery models: weekly", "week", "2026-12-17T12:43:28+00:00"),
    ]
    overview.attach_local_usage(
        [{"key": "agy", "usage": {"rows": rows}}],
        {"module": module, "snapshots": {"usageSince": usage_since}},
        now=datetime.datetime(2026, 12, 11, 8, 0, tzinfo=_UTC),
    )

    assert rows[0]["local_usage"]["apiCost"] == pytest.approx(24.0)
    assert rows[1]["local_usage"]["apiCost"] == pytest.approx(1.0)
    # An unrecognized scope gets no cost rather than a misleading whole-harness one.
    assert "local_usage" not in rows[2]


@pytest.mark.parametrize(
    ("label", "families"),
    [
        ("Session", []),
        ("Week (all models)", []),
        ("Week (Sonnet only)", ["sonnet"]),
        ("5-hour window", []),
        ("Claude and GPT models: weekly", ["claude", "gpt"]),
        ("Week (Something new)", None),
    ],
)
def test_quota_model_families(
    label: str, families: list[str] | None, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.syspath_prepend(str(_OVERVIEW_SCRIPT.parent))
    overview = _load_module(_OVERVIEW_SCRIPT, "harness_overview")
    assert overview.quota_model_families(label) == families


def test_expired_quota_window_rolls_forward(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.syspath_prepend(str(_OVERVIEW_SCRIPT.parent))
    overview = _load_module(_OVERVIEW_SCRIPT, "harness_overview")
    windows = overview.extract_quota_windows(
        [
            {
                "key": "codex",
                "usage": {
                    "rows": [
                        {
                            "label": "5-hour window",
                            "window_kind": "session",
                            "resets_at": "2026-12-11T07:00:00+00:00",
                        }
                    ]
                },
            }
        ],
        now=datetime.datetime(2026, 12, 11, 8, 0, tzinfo=_UTC),
    )
    assert windows["codex"]["session"]["start"] == "2026-12-11T07:00:00+00:00"
    assert windows["codex"]["session"]["end"] == "2026-12-11T12:00:00+00:00"
