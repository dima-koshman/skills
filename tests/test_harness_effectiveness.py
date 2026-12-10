"""Tests for the harness-effectiveness report generator, shared assets, and overview integration."""

from __future__ import annotations

import importlib.util
import json
import pathlib
import re
import shutil
import subprocess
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
    assert '"windowOrder":["session","week","7d","30d","all"]' in html_multi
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

    import datetime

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
        ]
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
        quota_windows={
            "claude": {
                "session": {
                    "start": "2026-12-10T06:00:00+00:00",
                    "end": "2026-12-10T11:00:00+00:00",
                },
                "week": {
                    "start": "2026-12-04T02:00:00+00:00",
                    "end": "2026-12-11T02:00:00+00:00",
                },
            },
            "codex": {
                "session": {
                    "start": "2026-12-10T08:30:00+00:00",
                    "end": "2026-12-10T13:30:00+00:00",
                },
            },
        },
    )
    assert eff["harnessOrder"] == ["claude", "codex", "antigravity"]
    assert eff["windowOrder"] == ["session", "week", "7d", "30d"]
    sess_by_h = {row["harness"]: row for row in eff["windows"]["session"]["harnesses"]}
    # Claude's session was on Dec 09 so it is excluded from Dec 10 06:00..11:00 session window
    assert sess_by_h["claude"]["sessionCount"] == 0
    assert sess_by_h["claude"]["apiCost"] is None
    # Codex has 09:15 inside 08:30..13:30, while 08:05 is excluded
    assert sess_by_h["codex"]["sessionCount"] == 1
    assert sess_by_h["codex"]["apiCost"] == pytest.approx(0.40)
    week_by_h = {row["harness"]: row for row in eff["windows"]["week"]["harnesses"]}
    assert week_by_h["claude"]["sessionCount"] == 1
    assert week_by_h["claude"]["apiCost"] == pytest.approx(1.25)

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
    assert '--harnesses "${input:overviewHarnesses}"' in overview_task["command"]
    harnesses_input = next(
        item for item in tasks_doc["inputs"] if item["id"] == "overviewHarnesses"
    )
    assert harnesses_input["default"] == "claude,codex,agy,opencode"
