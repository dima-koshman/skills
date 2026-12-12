#!/usr/bin/env python3
"""Collect local coding-agent usage via ccusage and render an offline HTML report."""

from __future__ import annotations

import argparse
import datetime
import enum
import functools
import hashlib
import json
import os
import pathlib
import re
import shlex
import shutil
import subprocess
import sys
import tempfile
import zoneinfo
from collections.abc import Callable, Iterable
from concurrent.futures import ThreadPoolExecutor
from typing import Any


class Harness(enum.StrEnum):
    """Supported local coding-agent harnesses in canonical report order."""

    claude = enum.auto()
    codex = enum.auto()
    antigravity = enum.auto()
    opencode = enum.auto()


HARNESS_LABELS: dict[str, str] = {
    Harness.claude: "Claude Code",
    Harness.codex: "Codex",
    Harness.antigravity: "Antigravity (agy)",
    Harness.opencode: "OpenCode",
}

_HARNESS_ALIASES: dict[str, str] = {
    "claude": Harness.claude,
    "claude-code": Harness.claude,
    "codex": Harness.codex,
    "antigravity": Harness.antigravity,
    "agy": Harness.antigravity,
    "opencode": Harness.opencode,
}

_UUID_RE = re.compile(
    r"^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}$"
)
_SKILL_DIR = pathlib.Path(__file__).resolve().parent.parent
_ASSETS_DIR = _SKILL_DIR / "assets"
_DEFAULT_TEMPLATE = _ASSETS_DIR / "report_template.html"
_DEFAULT_CSS = _ASSETS_DIR / "effectiveness.css"
_DEFAULT_JS = _ASSETS_DIR / "effectiveness.js"
_DEFAULT_SUMMARIZE_JQ = _SKILL_DIR / "scripts" / "summarize.jq"
_PINNED_CCUSAGE = "ccusage@20.1.3"


def resolve_ccusage_command(preferred: str | None = None) -> list[str]:
    """Return the working ccusage command prefix for this host.

    Args:
        preferred: Optional shell-style command override (e.g. ``bunx --bun ccusage@20.1.3``).

    Returns:
        Command list ready to pass to ``subprocess.run``.
    """
    if preferred:
        return shlex.split(preferred)

    if shutil.which("ccusage"):
        probe = subprocess.run(
            ["ccusage", "--version"],
            capture_output=True,
            text=True,
            check=False,
        )
        if probe.returncode == 0:
            return ["ccusage"]

    if shutil.which("bunx"):
        # Always force Bun runtime with --bun: plain bunx invokes system node, which fails
        # when Homebrew node has broken shared library links.
        return ["bunx", "--bun", _PINNED_CCUSAGE]

    if shutil.which("npx"):
        return ["npx", "--yes", _PINNED_CCUSAGE]

    raise RuntimeError(
        "No ccusage runner found: install ccusage, bunx, or npx on PATH."
    )


def detect_local_timezone() -> str:
    """Detect the host IANA timezone name, falling back to UTC."""
    localtime_path = pathlib.Path("/etc/localtime")
    if localtime_path.is_symlink():
        target = str(localtime_path.resolve())
        marker = "zoneinfo/"
        if marker in target:
            zone_name = target.split(marker, 1)[1]
            try:
                zoneinfo.ZoneInfo(zone_name)
                return zone_name
            except zoneinfo.ZoneInfoNotFoundError:
                pass

    tz_env = os.environ.get("TZ")
    if tz_env:
        try:
            zoneinfo.ZoneInfo(tz_env)
            return tz_env
        except zoneinfo.ZoneInfoNotFoundError:
            pass

    return "UTC"


def collect_antigravity_coverage(
    home_dir: pathlib.Path | None = None,
) -> dict[str, dict[str, int]]:
    """Count SQLite .db and legacy .pb-only conversation files for Antigravity roots.

    Args:
        home_dir: Optional home directory override for testing.

    Returns:
        Mapping of root name to counts of ``db``, ``pb``, and ``pb_only`` stems.
    """
    root_home = home_dir or pathlib.Path.home()
    coverage: dict[str, dict[str, int]] = {}
    for variant in ("antigravity", "antigravity-cli", "antigravity-ide"):
        conv_dir = root_home / ".gemini" / variant / "conversations"
        if not conv_dir.exists():
            continue

        db_stems = {item.stem for item in conv_dir.glob("*.db")}
        pb_stems = {item.stem for item in conv_dir.glob("*.pb")}
        coverage[variant] = {
            "db": len(db_stems),
            "pb": len(pb_stems),
            "pb_only": len(pb_stems - db_stems),
        }

    return coverage


def anonymize_session_id(harness: str, period: str) -> str:
    """Return a short anonymized session identifier with zero path leakage.

    Args:
        harness: Scoped harness identifier.
        period: Raw ``session.period`` string from ccusage.

    Returns:
        8-character lowercase prefix for UUIDs, or ``<prefix>-<sha256[:8]>`` otherwise.
    """
    if _UUID_RE.match(period):
        return period[:8].lower()

    digest = hashlib.sha256(f"{harness}:{period}".encode("utf-8")).hexdigest()[:8]
    return f"{harness[:3]}-{digest}"


def build_window_data(
    key: str,
    label: str,
    usage: dict[str, Any],
    *,
    since: str | None,
    until: str,
    partial_date: str | None,
    low_cache_floor: int = 500_000,
    harnesses: list[str] | None = None,
    tokens_by_date: dict[str, dict[str, int]] | None = None,
) -> dict[str, Any]:
    """Compute normalized metrics, distributions, and findings for one ccusage payload.

    Args:
        key: Stable window identifier (e.g. ``7d``, ``30d``, ``all``, ``before``).
        label: Human-readable window label for tabs and headers.
        usage: Parsed ``ccusage daily --by-agent --sections daily,session --json`` object.
        since: Inclusive YYYY-MM-DD start date, or ``None`` for full history.
        until: Inclusive YYYY-MM-DD end date.
        partial_date: Date (YYYY-MM-DD) considered partial/in-progress, or ``None``.
        low_cache_floor: Minimum prompt tokens required for lowest-cache outlier listing.
        harnesses: Optional ordered list of harnesses to include (default: all four).
        tokens_by_date: Processed tokens per harness and local date, when the payload's own
            ``daily`` periods are not local calendar days.

    Returns:
        Normalized window dictionary ready for ``REPORT_DATA["windows"][key]``.
    """
    selected_harnesses = _resolve_harnesses(harnesses)
    selected_set = set(selected_harnesses)

    daily_rows = usage.get("daily") or []
    sessions_raw = usage.get("session") or []

    daily_by_date: dict[str, dict[str, dict[str, Any]]] = {}
    other_agents: dict[str, dict[str, Any]] = {}

    for day_entry in daily_rows:
        day_date = day_entry["period"]
        daily_by_date[day_date] = {}
        for agent_entry in day_entry.get("agents") or []:
            agent_name = agent_entry["agent"]
            if agent_name in selected_set:
                daily_by_date[day_date][agent_name] = agent_entry
            elif agent_name not in Harness.__members__:
                other = other_agents.setdefault(
                    agent_name,
                    {
                        "agent": agent_name,
                        "activeDays": 0,
                        "sessions": 0,
                        "processedTokens": 0,
                        "dates": [],
                    },
                )
                other["activeDays"] += 1
                other["processedTokens"] += agent_entry["totalTokens"]
                other["dates"].append(day_date)

    sessions_by_harness: dict[str, list[dict[str, Any]]] = {
        harness_key: [] for harness_key in selected_harnesses
    }
    all_scoped_sessions: list[dict[str, Any]] = []

    for session_entry in sessions_raw:
        agent_name = session_entry["agent"]
        if agent_name not in selected_set:
            if agent_name in other_agents:
                other_agents[agent_name]["sessions"] += 1
            continue

        clean_session = _normalize_session_entry(agent_name, session_entry)
        sessions_by_harness[agent_name].append(clean_session)
        all_scoped_sessions.append(clean_session)

    harness_rows: list[dict[str, Any]] = []
    for harness_key in selected_harnesses:
        rows = [
            daily_by_date[day_date][harness_key]
            for day_date in sorted(daily_by_date)
            if harness_key in daily_by_date[day_date]
        ]
        harness_sessions = sessions_by_harness[harness_key]
        active_days = (
            len(rows)
            if tokens_by_date is None or not rows
            else max(1, len(tokens_by_date[harness_key]))
        )

        if active_days > 0:
            fresh_input = sum(row["inputTokens"] for row in rows)
            cache_write = sum(row["cacheCreationTokens"] for row in rows)
            cache_read = sum(row["cacheReadTokens"] for row in rows)
            reported_output = sum(row["outputTokens"] for row in rows)
            processed_tokens = sum(row["totalTokens"] for row in rows)
            prompt_tokens = fresh_input + cache_write + cache_read
            cache_pct = (
                (100.0 * cache_read / prompt_tokens) if prompt_tokens > 0 else None
            )
            gap = processed_tokens - prompt_tokens - reported_output
            reasoning_gap = gap if gap > 0 else 0
            api_cost = _sum_numeric(row.get("totalCost") for row in rows)
            unpriced = sorted(
                {
                    breakdown["modelName"]
                    for row in rows
                    for breakdown in (row.get("modelBreakdowns") or [])
                    if breakdown.get("missingPricing")
                }
            )
        else:
            fresh_input = None
            cache_write = None
            cache_read = None
            reported_output = None
            processed_tokens = None
            prompt_tokens = None
            cache_pct = None
            reasoning_gap = None
            api_cost = None
            unpriced = []

        processed_values = [item["processedTokens"] for item in harness_sessions]
        fresh_values = [item["freshInput"] for item in harness_sessions]

        harness_rows.append(
            {
                "harness": harness_key,
                "label": HARNESS_LABELS[harness_key],
                "activeDays": active_days,
                "sessionCount": len(harness_sessions),
                "freshInput": fresh_input,
                "cacheWrite": cache_write,
                "cacheRead": cache_read,
                "promptTokens": prompt_tokens,
                "reportedOutput": reported_output,
                "processedTokens": processed_tokens,
                "reasoningGap": reasoning_gap,
                "cacheReadPercent": cache_pct,
                "apiCost": api_cost,
                "unpricedModels": unpriced,
                "hasUnpricedModels": bool(unpriced),
                "medianProcessed": _median(processed_values),
                "p90Processed": _percentile(processed_values, 0.90),
                "maxProcessed": max(processed_values) if processed_values else None,
                "medianFreshInput": _median(fresh_values),
            }
        )

    totals = _compute_totals(harness_rows)

    if since is not None:
        dates = _date_range(since, until)
    else:
        dates = sorted(
            day_date for day_date, day_agents in daily_by_date.items() if day_agents
        )

    daily_series = []
    for day_date in dates:
        day_agents = daily_by_date.get(day_date, {})
        by_harness = {
            harness_key: (
                tokens_by_date[harness_key].get(day_date, 0)
                if tokens_by_date is not None
                else day_agents.get(harness_key, {}).get("totalTokens", 0)
            )
            for harness_key in selected_harnesses
        }
        daily_series.append(
            {
                "date": day_date,
                "partial": bool(partial_date and day_date == partial_date),
                "total": sum(by_harness.values()),
                "byHarness": by_harness,
            }
        )

    models = _aggregate_models_from_daily(daily_by_date)
    top_sessions = sorted(
        all_scoped_sessions, key=lambda item: -item["processedTokens"]
    )[:20]
    low_cache_candidates = [
        item
        for item in all_scoped_sessions
        if item["promptTokens"] >= low_cache_floor
        and item["cacheReadPercent"] is not None
    ]
    low_cache_sessions = sorted(
        low_cache_candidates,
        key=lambda item: (item["cacheReadPercent"], -item["promptTokens"]),
    )[:20]

    other_list = [
        {
            "agent": entry["agent"],
            "activeDays": entry["activeDays"],
            "sessions": entry["sessions"],
            "processedTokens": entry["processedTokens"],
            "firstDate": min(entry["dates"]),
            "lastDate": max(entry["dates"]),
        }
        for entry in other_agents.values()
    ]

    actual_since = since or (dates[0] if dates else until)
    actual_until = until if since is not None else (dates[-1] if dates else until)
    calendar_days = len(dates) if since is not None else None
    active_days_union = sum(1 for day in daily_series if day["total"] > 0)

    findings = _build_findings(
        harnesses=harness_rows,
        models=models,
        total_sessions=len(all_scoped_sessions),
        total_processed=totals["processedTokens"],
        calendar_days=calendar_days,
        active_days_union=active_days_union,
        other_agents=other_list,
    )

    return {
        "key": key,
        "label": label,
        "since": actual_since,
        "until": actual_until,
        "totalCalendarDays": calendar_days,
        "activeDaysUnion": active_days_union,
        "totalSessions": len(all_scoped_sessions),
        "totals": totals,
        "harnesses": harness_rows,
        "daily": daily_series,
        "models": models,
        "topSessions": top_sessions,
        "lowCacheSessions": low_cache_sessions,
        "lowCacheFloor": low_cache_floor,
        "otherAgents": other_list,
        "findings": findings,
    }


def build_quota_window_data(
    key: str,
    label: str,
    local_usage: dict[str, Any],
    *,
    usage_since: Callable[[datetime.datetime], dict[str, Any]],
    quota_windows: dict[str, dict[str, dict[str, str]]] | None,
    window_kind: str,
    fallback_hours: float,
    now_utc: datetime.datetime,
    timezone_name: str,
    partial_date: str | None,
    low_cache_floor: int = 50_000,
    harnesses: list[str] | None = None,
) -> dict[str, Any]:
    """Build one window in which every harness is measured from its own quota window start.

    Args:
        key: Window key (``"session"`` or ``"week"``).
        label: Human-readable tab label (e.g. ``"Session (5h)"`` or ``"Week (7d)"``).
        local_usage: Parsed ``ccusage`` payload grouped by local calendar days and covering the
            whole window. Used only to split window totals into days.
        usage_since: Returns the ``ccusage`` payload for usage recorded from an exact instant on.
        quota_windows: Optional mapping ``{harness: {window_kind: {"start": iso, "end": iso, ...}}}``.
        window_kind: Quota window kind (``"session"`` or ``"week"``).
        fallback_hours: Rolling lookback hours when a harness lacks an explicit reset window.
        now_utc: Current UTC timestamp, used as the rolling window end.
        timezone_name: IANA timezone name that defines the local calendar days.
        partial_date: Date (YYYY-MM-DD) considered partial/in-progress, or ``None``.
        low_cache_floor: Minimum prompt tokens required for lowest-cache outlier listing.
        harnesses: Optional ordered list of harnesses to include (default: all four).

    Returns:
        Normalized window dictionary matching ``build_window_data`` schema plus ``windowRanges``.
    """
    selected_harnesses = _resolve_harnesses(harnesses)
    ranges = quota_window_ranges(
        quota_windows,
        window_kind=window_kind,
        fallback_hours=fallback_hours,
        now_utc=now_utc,
        harnesses=selected_harnesses,
    )
    zone = zoneinfo.ZoneInfo(timezone_name)
    today = now_utc.astimezone(zone).date().isoformat()

    agents_by_period: dict[str, list[dict[str, Any]]] = {}
    sessions: list[dict[str, Any]] = []
    tokens_by_date: dict[str, dict[str, int]] = {}
    model_days: dict[tuple[str, str], int] = {}
    window_ranges: dict[str, dict[str, str]] = {}
    start_dates: list[str] = []

    for harness_key, (start, end, source) in ranges.items():
        window_ranges[harness_key] = {
            "start": start.isoformat(),
            "end": end.isoformat(),
            "display": _format_range(start.astimezone(zone), end.astimezone(zone)),
            "source": source,
        }
        start_date = start.astimezone(zone).date().isoformat()
        start_dates.append(start_date)

        payload = usage_since(start)
        rows = []
        for period, row in _iter_agent_rows(payload, harness_key):
            rows.append(row)
            agents_by_period.setdefault(period, []).append(row)

        sessions.extend(
            entry
            for entry in payload.get("session") or []
            if entry.get("agent") == harness_key
        )

        window_tokens, window_model_tokens = _sum_row_tokens(rows)
        local_tokens: dict[str, int] = {}
        local_model_tokens: dict[str, dict[str, int]] = {}
        for local_date, row in _iter_agent_rows(local_usage, harness_key):
            local_tokens[local_date], by_model = _sum_row_tokens([row])
            for model_name, tokens in by_model.items():
                local_model_tokens.setdefault(model_name, {})[local_date] = tokens

        tokens_by_date[harness_key] = _split_by_local_date(
            window_tokens, local_tokens, start_date=start_date, today=today
        )
        for model_name, tokens in window_model_tokens.items():
            model_dates = _split_by_local_date(
                tokens,
                local_model_tokens.get(model_name, {}),
                start_date=start_date,
                today=today,
            )
            model_days[(harness_key, model_name)] = max(1, len(model_dates))

    window = build_window_data(
        key,
        label,
        {
            "daily": [
                {"period": period, "agents": agents}
                for period, agents in sorted(agents_by_period.items())
            ],
            "session": sessions,
        },
        since=min(start_dates),
        until=today,
        partial_date=partial_date,
        low_cache_floor=low_cache_floor,
        harnesses=selected_harnesses,
        tokens_by_date=tokens_by_date,
    )
    for model in window["models"]:
        model["activeDays"] = model_days[(model["harness"], model["model"])]

    return {
        **window,
        "windowRanges": window_ranges,
        "alignmentNote": (
            "Each harness is measured from its own quota window start. Only usage recorded after "
            "that moment is counted, so a session resumed after a reset contributes only its new usage."
        ),
    }


def quota_window_ranges(
    quota_windows: dict[str, dict[str, dict[str, str]]] | None,
    *,
    window_kind: str,
    fallback_hours: float,
    now_utc: datetime.datetime,
    harnesses: list[str],
) -> dict[str, tuple[datetime.datetime, datetime.datetime, str]]:
    """Return each harness's ``(start, end, source)`` for one quota window kind, in harness order.

    A harness without an explicit reset window gets a rolling window of ``fallback_hours`` ending now.
    """
    normalized_quota = _normalize_quota_windows(quota_windows)
    return {
        harness_key: _resolve_quota_range(
            normalized_quota.get(harness_key, {}).get(window_kind),
            fallback_hours=fallback_hours,
            now_utc=now_utc,
        )
        for harness_key in harnesses
    }


def prefetch_usage(
    usage_since: Callable[[datetime.datetime], dict[str, Any]],
    starts: Iterable[datetime.datetime],
) -> None:
    """Warm a cached ``usage_since`` for every distinct start at once.

    Each start is a full ``ccusage`` run over all local logs, and the runs do not depend on each
    other, so running them in parallel takes about as long as the slowest one.
    """
    unique = list(dict.fromkeys(starts))
    if len(unique) < 2:
        return

    with ThreadPoolExecutor(max_workers=min(len(unique), 8)) as pool:
        list(pool.map(usage_since, unique))


def build_usage_since(
    ccusage_cmd: list[str],
) -> Callable[[datetime.datetime], dict[str, Any]]:
    """Return a cached reader of all local usage recorded from an exact UTC instant on.

    ccusage filters individual log entries, but only by whole days (``--since``). Running it in a
    fixed-offset timezone whose midnight falls on the requested instant moves that day boundary to
    the second, while ccusage keeps handling deduplication and pricing. ``--timezone`` takes only
    IANA names, so the offset is passed as a POSIX ``TZ`` value with ``--timezone local``.

    Args:
        ccusage_cmd: Working ccusage command prefix.

    Returns:
        Function from a UTC start (truncated to seconds) to a ``ccusage daily --by-agent`` payload.
        Its ``daily`` periods are 24-hour spans counted from the start, not calendar days.
    """

    @functools.cache
    def usage_since(start: datetime.datetime) -> dict[str, Any]:
        start = start.astimezone(datetime.timezone.utc).replace(microsecond=0)
        with tempfile.TemporaryDirectory(prefix="harness-window-") as tmp_dir_name:
            tmp_dir = pathlib.Path(tmp_dir_name)
            config_path = tmp_dir / "config.json"
            config_path.write_text("{}\n", encoding="utf-8")
            payload, _ = _run_ccusage_daily(
                ccusage_cmd,
                config_path,
                tmp_dir / "usage.json",
                timezone_name="local",
                since=start.date().isoformat(),
                # POSIX offsets count westward: "03:30:00" means local time = UTC - 03:30.
                # The abbreviation needs at least three characters, or TZ is silently ignored.
                env_timezone=f"<WIN>{start:%H:%M:%S}",
            )

        for entry in payload.get("session") or []:
            last_activity = _parse_iso_utc(
                (entry.get("metadata") or {}).get("lastActivity")
            )
            if last_activity is not None and last_activity < start:
                raise RuntimeError(
                    f"ccusage returned usage from {last_activity.isoformat()}, before the requested "
                    f"start {start.isoformat()}; it probably ignored the TZ offset."
                )

        return payload

    return usage_since


def measure_usage(
    payload: dict[str, Any],
    harness: str,
    model_families: list[str],
) -> dict[str, Any]:
    """Sum one harness's API-equivalent cost over the models that share a quota.

    Args:
        payload: ``ccusage daily --by-agent`` payload limited to the quota window.
        harness: Harness identifier or alias.
        model_families: Lowercase model-name fragments covered by the quota; empty means all models.

    Returns:
        ``apiCost`` (``None`` without usage), ``sessionCount`` and ``unpricedModels``.
    """
    harness_key = _HARNESS_ALIASES.get(harness, harness)

    def _covered(row: dict[str, Any]) -> list[dict[str, Any]]:
        return [
            breakdown
            for breakdown in row.get("modelBreakdowns") or []
            if not model_families
            or any(
                family in breakdown["modelName"].lower() for family in model_families
            )
        ]

    breakdowns = [
        breakdown
        for _, row in _iter_agent_rows(payload, harness_key)
        for breakdown in _covered(row)
    ]
    return {
        "apiCost": _sum_numeric(breakdown.get("cost") for breakdown in breakdowns),
        "sessionCount": sum(
            1
            for entry in payload.get("session") or []
            if entry.get("agent") == harness_key and _covered(entry)
        ),
        "unpricedModels": sorted(
            {
                breakdown["modelName"]
                for breakdown in breakdowns
                if breakdown.get("missingPricing")
            }
        ),
    }


def build_comparison(
    before_window: dict[str, Any],
    after_window: dict[str, Any],
    *,
    harnesses: list[str] | None = None,
) -> dict[str, Any]:
    """Compute per-harness deltas between a before window and an after window."""
    selected_harnesses = _resolve_harnesses(harnesses)
    before_map = {item["harness"]: item for item in before_window["harnesses"]}
    after_map = {item["harness"]: item for item in after_window["harnesses"]}

    rows = []
    for harness_key in selected_harnesses:
        before_item = before_map[harness_key]
        after_item = after_map[harness_key]
        before_proc = before_item["processedTokens"]
        after_proc = after_item["processedTokens"]

        if before_proc is not None and after_proc is not None:
            proc_delta = after_proc - before_proc
            proc_delta_pct = (
                (100.0 * proc_delta / before_proc) if before_proc > 0 else None
            )
        elif before_proc is None and after_proc is not None:
            proc_delta = after_proc
            proc_delta_pct = None
        elif before_proc is not None and after_proc is None:
            proc_delta = -before_proc
            proc_delta_pct = -100.0
        else:
            proc_delta = None
            proc_delta_pct = None

        before_cache = before_item["cacheReadPercent"]
        after_cache = after_item["cacheReadPercent"]
        cache_delta = (
            (after_cache - before_cache)
            if before_cache is not None and after_cache is not None
            else None
        )

        before_cost = before_item.get("apiCost")
        after_cost = after_item.get("apiCost")
        if before_cost is not None and after_cost is not None:
            cost_delta = after_cost - before_cost
        elif before_cost is None and after_cost is not None:
            cost_delta = after_cost
        elif before_cost is not None and after_cost is None:
            cost_delta = -before_cost
        else:
            cost_delta = None

        rows.append(
            {
                "harness": harness_key,
                "beforeCost": before_cost,
                "afterCost": after_cost,
                "costDelta": cost_delta,
                "beforeProcessed": before_proc,
                "afterProcessed": after_proc,
                "processedDelta": proc_delta,
                "processedDeltaPct": proc_delta_pct,
                "beforeCachePct": before_cache,
                "afterCachePct": after_cache,
                "cachePctDelta": cache_delta,
                "beforeMedianSession": before_item["medianProcessed"],
                "afterMedianSession": after_item["medianProcessed"],
                "beforeSessions": before_item["sessionCount"],
                "afterSessions": after_item["sessionCount"],
            }
        )

    return {
        "beforeLabel": before_window["label"],
        "afterLabel": after_window["label"],
        "beforeRange": f"{before_window['since']} to {before_window['until']}",
        "afterRange": f"{after_window['since']} to {after_window['until']}",
        "rows": rows,
    }


def verify_against_jq(
    usage_path: pathlib.Path,
    window_data: dict[str, Any],
    jq_filter: pathlib.Path = _DEFAULT_SUMMARIZE_JQ,
) -> None:
    """Assert exact parity between window harness metrics and ``summarize.jq``."""
    if not shutil.which("jq") or not jq_filter.exists():
        return

    result = subprocess.run(
        ["jq", "-f", str(jq_filter), str(usage_path)],
        capture_output=True,
        text=True,
        check=True,
    )
    jq_by_harness = {row["harness"]: row for row in json.loads(result.stdout)}
    py_rows = window_data["harnesses"]

    for py_row in py_rows:
        harness_key = py_row["harness"]
        if harness_key not in jq_by_harness:
            raise AssertionError(f"Harness missing from summarize.jq: {harness_key}")

        jq_row = jq_by_harness[harness_key]
        for field in (
            "activeDays",
            "freshInput",
            "cacheWrite",
            "cacheRead",
            "reportedOutput",
            "processedTokens",
            "promptTokens",
        ):
            if jq_row[field] != py_row[field]:
                raise AssertionError(
                    f"Metric mismatch for {harness_key}.{field}: "
                    f"jq={jq_row[field]} py={py_row[field]}"
                )

        jq_pct = jq_row["cacheReadPercent"]
        py_pct = py_row["cacheReadPercent"]
        if (jq_pct is None) != (py_pct is None):
            raise AssertionError(
                f"Cache rate presence mismatch for {harness_key}: "
                f"jq={jq_pct} py={py_pct}"
            )

        if jq_pct is not None and abs(jq_pct - py_pct) >= 1e-9:
            raise AssertionError(
                f"Cache rate mismatch for {harness_key}: jq={jq_pct} py={py_pct}"
            )

        if "apiCost" in jq_row:
            jq_cost = jq_row["apiCost"]
            py_cost = py_row.get("apiCost")
            if (jq_cost is None) != (py_cost is None):
                raise AssertionError(
                    f"API cost presence mismatch for {harness_key}: "
                    f"jq={jq_cost} py={py_cost}"
                )

            if jq_cost is not None and abs(jq_cost - py_cost) >= 1e-6:
                raise AssertionError(
                    f"API cost mismatch for {harness_key}: jq={jq_cost} py={py_cost}"
                )


def assert_privacy_clean(serialized_json: str) -> None:
    """Reject serialized payloads that leak home paths, rollout names, or raw filenames."""
    home_str = str(pathlib.Path.home())
    username = pathlib.Path.home().name
    forbidden = [home_str, ".jsonl", "rollout-", "projectPath"]
    if username and len(username) >= 4:
        forbidden.append(f"/Users/{username}")

    for marker in forbidden:
        if marker in serialized_json:
            raise ValueError(
                f"Privacy check failed: serialized report data contains {marker!r}."
            )


def fetch_ccusage_snapshots(
    *,
    timezone_name: str | None = None,
    since: str | None = None,
    until: str | None = None,
    compare_since: str | None = None,
    compare_until: str | None = None,
    only_default: bool = False,
    from_dir: pathlib.Path | str | None = None,
    ccusage_cmd: str | None = None,
    verify_jq: bool = True,
    harnesses: list[str] | None = None,
) -> dict[str, Any]:
    """Collect raw ccusage JSON payloads once so windows can be built with live quota bounds."""
    if compare_since and not (since and until):
        raise ValueError("--compare-since requires both --since and --until.")

    selected_harnesses = _resolve_harnesses(harnesses)
    resolved_tz = timezone_name or detect_local_timezone()
    zone = zoneinfo.ZoneInfo(resolved_tz)
    now_local = datetime.datetime.now(zone)
    now_utc = now_local.astimezone(datetime.timezone.utc)
    today_str = now_local.date().isoformat()
    captured_at = now_local.strftime("%Y-%m-%d %H:%M:%S %Z")
    resolved_until = until or today_str
    partial_date = today_str

    with tempfile.TemporaryDirectory(prefix="harness-report-") as tmp_dir_name:
        tmp_dir = pathlib.Path(tmp_dir_name)
        if from_dir is not None:
            source_dir = pathlib.Path(from_dir)
            ccusage_version = "offline-from-dir"
            debug_warnings: list[str] = []
            mode, raw_windows = _load_raw_windows_from_dir(
                source_dir=source_dir,
                since=since,
                until=resolved_until,
                compare_since=compare_since,
                compare_until=compare_until,
                only_default=only_default,
            )
            claude_active_block = None
            usage_since = None  # saved day totals cannot be cut at an exact instant
        else:
            resolved_cmd = resolve_ccusage_command(ccusage_cmd)
            ccusage_version = _read_ccusage_version(resolved_cmd)
            usage_since = build_usage_since(resolved_cmd)
            config_path = tmp_dir / "config.json"
            config_path.write_text("{}\n", encoding="utf-8")
            mode, raw_windows, debug_warnings, claude_active_block = (
                _fetch_raw_windows_via_ccusage(
                    ccusage_cmd=resolved_cmd,
                    config_path=config_path,
                    tmp_dir=tmp_dir,
                    timezone_name=resolved_tz,
                    today_str=today_str,
                    since=since,
                    until=resolved_until,
                    compare_since=compare_since,
                    compare_until=compare_until,
                    only_default=only_default,
                    harnesses=selected_harnesses,
                )
            )

        if verify_jq:
            for item in raw_windows.values():
                json_path = tmp_dir / f"verify_{item['key']}.json"
                json_path.write_text(json.dumps(item["payload"]), encoding="utf-8")
                temp_win = build_window_data(
                    item["key"],
                    item["label"],
                    item["payload"],
                    since=item["since"],
                    until=item["until"],
                    partial_date=partial_date,
                    low_cache_floor=item["floor"],
                    harnesses=selected_harnesses,
                )
                verify_against_jq(json_path, temp_win)

    return {
        "mode": mode,
        "rawWindows": raw_windows,
        "ccusageVersion": ccusage_version,
        "debugWarnings": debug_warnings,
        "claudeActiveBlock": claude_active_block,
        "timezoneName": resolved_tz,
        "tzDisplay": _format_tz_display(resolved_tz, now_local),
        "capturedAt": captured_at,
        "partialDate": partial_date,
        "nowUtc": now_utc.isoformat(),
        "harnesses": selected_harnesses,
        "usageSince": usage_since,
    }


def build_report_data_from_snapshots(
    snapshots: dict[str, Any],
    *,
    quota_windows: dict[str, dict[str, dict[str, str]]] | None = None,
    prefetch_starts: Iterable[datetime.datetime] = (),
) -> dict[str, Any]:
    """Assemble final REPORT_DATA from collected snapshots and optional quota windows.

    ``prefetch_starts`` are further window starts the caller will read from ``usageSince`` later;
    they are read in the same parallel batch as the quota windows' own starts.
    """
    selected_harnesses = snapshots["harnesses"]
    raw_windows = snapshots["rawWindows"]
    partial_date = snapshots["partialDate"]
    resolved_tz = snapshots["timezoneName"]
    now_utc = _parse_iso_utc(snapshots["nowUtc"]) or datetime.datetime.now(
        datetime.timezone.utc
    )

    merged_quota = _normalize_quota_windows(quota_windows)
    claude_block = snapshots.get("claudeActiveBlock")
    if (
        claude_block
        and Harness.claude in selected_harnesses
        and "session" not in merged_quota.get(Harness.claude, {})
    ):
        merged_quota.setdefault(Harness.claude, {})["session"] = claude_block

    mode = snapshots["mode"]
    windows: dict[str, Any] = {}
    window_order: list[str] = []
    default_key = "7d"
    comparison: dict[str, Any] | None = None

    if mode == "compare":
        before_spec = raw_windows["before"]
        after_spec = raw_windows["after"]
        before_win = build_window_data(
            "before",
            before_spec["label"],
            before_spec["payload"],
            since=before_spec["since"],
            until=before_spec["until"],
            partial_date=partial_date,
            low_cache_floor=before_spec["floor"],
            harnesses=selected_harnesses,
        )
        after_win = build_window_data(
            "after",
            after_spec["label"],
            after_spec["payload"],
            since=after_spec["since"],
            until=after_spec["until"],
            partial_date=partial_date,
            low_cache_floor=after_spec["floor"],
            harnesses=selected_harnesses,
        )
        windows = {"before": before_win, "after": after_win}
        window_order = ["after", "before"]
        default_key = "after"
        comparison = build_comparison(
            before_win, after_win, harnesses=selected_harnesses
        )
    elif mode == "custom":
        spec = raw_windows["custom"]
        windows["custom"] = build_window_data(
            "custom",
            spec["label"],
            spec["payload"],
            since=spec["since"],
            until=spec["until"],
            partial_date=partial_date,
            low_cache_floor=spec["floor"],
            harnesses=selected_harnesses,
        )
        window_order = ["custom"]
        default_key = "custom"
    else:
        for key, spec in raw_windows.items():
            windows[key] = build_window_data(
                key,
                spec["label"],
                spec["payload"],
                since=spec["since"],
                until=spec["until"],
                partial_date=partial_date,
                low_cache_floor=spec["floor"],
                harnesses=selected_harnesses,
            )

        quota_source = raw_windows.get("30d") or raw_windows.get("7d")
        usage_since = snapshots["usageSince"]
        if quota_source and len(raw_windows) > 1 and usage_since is not None:
            prefetch_usage(
                usage_since,
                [
                    start
                    for kind, hours in (("session", 5.0), ("week", 7.0 * 24.0))
                    for start, _, _ in quota_window_ranges(
                        merged_quota,
                        window_kind=kind,
                        fallback_hours=hours,
                        now_utc=now_utc,
                        harnesses=_resolve_harnesses(selected_harnesses),
                    ).values()
                ]
                + list(prefetch_starts),
            )
            session_win = build_quota_window_data(
                "session",
                "Session (5h)",
                quota_source["payload"],
                usage_since=usage_since,
                quota_windows=merged_quota,
                window_kind="session",
                fallback_hours=5.0,
                now_utc=now_utc,
                timezone_name=resolved_tz,
                partial_date=partial_date,
                low_cache_floor=50_000,
                harnesses=selected_harnesses,
            )
            week_win = build_quota_window_data(
                "week",
                "Week (7d)",
                quota_source["payload"],
                usage_since=usage_since,
                quota_windows=merged_quota,
                window_kind="week",
                fallback_hours=7.0 * 24.0,
                now_utc=now_utc,
                timezone_name=resolved_tz,
                partial_date=partial_date,
                low_cache_floor=50_000,
                harnesses=selected_harnesses,
            )
            windows = {"session": session_win, "week": week_win, **windows}
            window_order = [
                "session",
                "week",
                *[k for k in ("7d", "30d", "all") if k in windows],
            ]
            default_key = "7d" if "7d" in windows else window_order[0]
        else:
            window_order = [k for k in ("7d", "30d", "all") if k in windows]
            default_key = window_order[0]

    ag_coverage = (
        collect_antigravity_coverage()
        if Harness.antigravity in selected_harnesses
        else {}
    )

    report_data = {
        "meta": {
            "ccusageVersion": snapshots["ccusageVersion"],
            "capturedAt": snapshots["capturedAt"],
            "timezone": snapshots["tzDisplay"],
            "flags": "--by-agent --sections daily,session --offline --json",
            "partialDay": partial_date,
            "antigravityPbOnly": ag_coverage,
            "debugWarnings": snapshots["debugWarnings"],
        },
        "harnessOrder": selected_harnesses,
        "harnessLabels": HARNESS_LABELS,
        "windowOrder": window_order,
        "defaultWindowKey": default_key,
        "windows": windows,
        "comparison": comparison,
    }
    assert_privacy_clean(json.dumps(report_data, separators=(",", ":")))
    return report_data


def collect_report_data(
    *,
    timezone_name: str | None = None,
    since: str | None = None,
    until: str | None = None,
    compare_since: str | None = None,
    compare_until: str | None = None,
    only_default: bool = False,
    from_dir: pathlib.Path | str | None = None,
    ccusage_cmd: str | None = None,
    verify_jq: bool = True,
    harnesses: list[str] | None = None,
    quota_windows: dict[str, dict[str, dict[str, str]]] | None = None,
) -> dict[str, Any]:
    """Collect normalized effectiveness report data across all scoped windows.

    Args:
        timezone_name: IANA timezone name (defaults to host local timezone).
        since: Start date YYYY-MM-DD for a custom or primary comparison window.
        until: End date YYYY-MM-DD (defaults to today in target timezone).
        compare_since: Optional baseline start date YYYY-MM-DD for before/after checks.
        compare_until: Optional baseline end date YYYY-MM-DD.
        only_default: Collect only the 7-day default window when ``since`` is omitted.
        from_dir: Optional directory containing pre-collected ``usage*.json`` files.
        ccusage_cmd: Optional ccusage runner command override.
        verify_jq: Cross-check computed totals against ``summarize.jq`` when ``jq`` exists.
        harnesses: Optional ordered list of harnesses to include (default: all four).
        quota_windows: Optional per-harness ``session`` / ``week`` UTC date-range mapping.

    Returns:
        Privacy-checked ``REPORT_DATA`` dictionary ready for rendering or embedding.
    """
    snapshots = fetch_ccusage_snapshots(
        timezone_name=timezone_name,
        since=since,
        until=until,
        compare_since=compare_since,
        compare_until=compare_until,
        only_default=only_default,
        from_dir=from_dir,
        ccusage_cmd=ccusage_cmd,
        verify_jq=verify_jq,
        harnesses=harnesses,
    )
    return build_report_data_from_snapshots(snapshots, quota_windows=quota_windows)


def render_html(
    report_data: dict[str, Any],
    template_path: pathlib.Path | None = None,
    css_path: pathlib.Path | None = None,
    js_path: pathlib.Path | None = None,
) -> str:
    """Render report_data into a self-contained HTML string with privacy checks.

    Args:
        report_data: Complete report payload expected by ``assets/report_template.html``.
        template_path: Optional path to an alternate HTML template.
        css_path: Optional path to ``effectiveness.css``.
        js_path: Optional path to ``effectiveness.js``.

    Returns:
        Rendered HTML text.
    """
    template_file = template_path or _DEFAULT_TEMPLATE
    css_file = css_path or _DEFAULT_CSS
    js_file = js_path or _DEFAULT_JS

    html_text = template_file.read_text(encoding="utf-8")
    css_text = css_file.read_text(encoding="utf-8")
    js_text = js_file.read_text(encoding="utf-8").replace("</script", "<\\/script")

    serialized_json = json.dumps(report_data, separators=(",", ":")).replace(
        "</", "<\\/"
    )
    assert_privacy_clean(serialized_json)

    replacements = {
        "/* __EFFECTIVENESS_CSS__ */": css_text,
        "__EFFECTIVENESS_JS__": js_text,
        "__REPORT_DATA_JSON__": serialized_json,
    }
    for placeholder, replacement in replacements.items():
        if placeholder not in html_text:
            raise ValueError(f"Template {template_file} missing {placeholder}")

        html_text = html_text.replace(placeholder, replacement, 1)

    return html_text


def main(argv: list[str] | None = None) -> int:
    """CLI entry point for collecting local usage and building the HTML report."""
    args = _parse_args(argv)
    harnesses = _parse_harness_arg(args.harnesses) if args.harnesses else None
    try:
        report_data = collect_report_data(
            timezone_name=args.timezone,
            since=args.since,
            until=args.until,
            compare_since=args.compare_since,
            compare_until=args.compare_until,
            only_default=args.only_default,
            from_dir=args.from_dir,
            ccusage_cmd=args.ccusage_cmd,
            verify_jq=not args.no_verify_jq,
            harnesses=harnesses,
        )
    except ValueError as exc:
        raise SystemExit(str(exc)) from exc

    output_path = pathlib.Path(args.output)
    output_path.parent.mkdir(parents=True, exist_ok=True)

    html_text = render_html(report_data, template_path=args.template)
    _atomic_write_text(output_path, html_text)

    meta = report_data["meta"]
    windows = report_data["windows"]
    window_order = report_data["windowOrder"]

    summary_payload = {
        "output": str(output_path),
        "ccusageVersion": meta["ccusageVersion"],
        "timezone": meta["timezone"],
        "capturedAt": meta["capturedAt"],
        "windows": {
            key: {
                "since": win["since"],
                "until": win["until"],
                "activeDays": win["activeDaysUnion"],
                "sessions": win["totalSessions"],
                "processedTokens": win["totals"]["processedTokens"],
                "cacheReadPercent": win["totals"]["cacheReadPercent"],
                "apiCost": win["totals"]["apiCost"],
            }
            for key, win in windows.items()
        },
    }

    if args.summary_json:
        summary_text = json.dumps(summary_payload, indent=2) + "\n"
        if args.summary_json == "-":
            sys.stdout.write(summary_text)
        else:
            _atomic_write_text(pathlib.Path(args.summary_json), summary_text)
    else:
        print(f"Wrote {output_path} ({len(html_text.encode('utf-8')):,} bytes)")
        for key in window_order:
            win = windows[key]
            cache_pct = win["totals"]["cacheReadPercent"]
            pct_str = f"{cache_pct:.1f}%" if cache_pct is not None else "N/A"
            cost_val = win["totals"].get("apiCost")
            cost_str = f"${cost_val:,.2f}" if cost_val is not None else "N/A"
            print(
                f"  [{key}] {win['since']}..{win['until']}: "
                f"{win['totalSessions']} sessions, "
                f"{win['totals']['processedTokens']:,} processed tokens, "
                f"{pct_str} cache read, {cost_str} API cost"
            )

    return 0


def _parse_args(argv: list[str] | None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Generate a self-contained HTML harness effectiveness report."
    )
    parser.add_argument(
        "--output",
        default="dev/harness-effectiveness-report.html",
        help="Output HTML path (default: dev/harness-effectiveness-report.html).",
    )
    parser.add_argument(
        "--timezone",
        default=None,
        help="IANA timezone name (default: host local timezone).",
    )
    parser.add_argument(
        "--since",
        default=None,
        help="Start date YYYY-MM-DD for a custom or before/after primary window.",
    )
    parser.add_argument(
        "--until",
        default=None,
        help="End date YYYY-MM-DD (default: today in target timezone).",
    )
    parser.add_argument(
        "--compare-since",
        default=None,
        help="Optional baseline start date YYYY-MM-DD for before/after comparison.",
    )
    parser.add_argument(
        "--compare-until",
        default=None,
        help="Optional baseline end date YYYY-MM-DD (requires --compare-since).",
    )
    parser.add_argument(
        "--harnesses",
        default=None,
        help="Comma-separated harnesses to include in column order (default: claude,codex,antigravity,opencode).",
    )
    parser.add_argument(
        "--only-default",
        action="store_true",
        help="Collect only the default 7-day window instead of session + week + 7d + 30d + all.",
    )
    parser.add_argument(
        "--from-dir",
        default=None,
        help="Read pre-collected usage JSON files from a directory instead of invoking ccusage.",
    )
    parser.add_argument(
        "--ccusage-cmd",
        default=None,
        help="Override ccusage runner command (e.g. 'bunx --bun ccusage@20.1.3').",
    )
    parser.add_argument(
        "--template",
        type=pathlib.Path,
        default=None,
        help="Optional path to a custom HTML template.",
    )
    parser.add_argument(
        "--no-verify-jq",
        action="store_true",
        help="Skip cross-checking metrics against scripts/summarize.jq.",
    )
    parser.add_argument(
        "--summary-json",
        default=None,
        help="Write compact run summary JSON to a file path or '-' for stdout.",
    )
    return parser.parse_args(argv)


def _parse_harness_arg(spec: str) -> list[str]:
    tokens = [part.strip() for part in re.split(r"[\s,]+", spec) if part.strip()]
    return _resolve_harnesses(tokens)


def _resolve_harnesses(harnesses: list[str] | None) -> list[str]:
    if harnesses is None:
        return [harness.value for harness in Harness]

    resolved: list[str] = []
    for raw_name in harnesses:
        normalized = _HARNESS_ALIASES.get(raw_name.strip().lower())
        if normalized is None:
            valid = ", ".join(sorted(_HARNESS_ALIASES))
            raise ValueError(f"Unknown harness {raw_name!r}; expected one of: {valid}")

        if normalized not in resolved:
            resolved.append(normalized)

    if not resolved:
        raise ValueError("At least one harness must be specified.")

    return resolved


def _normalize_quota_windows(
    quota_windows: dict[str, dict[str, dict[str, str]]] | None,
) -> dict[str, dict[str, dict[str, str]]]:
    if not quota_windows:
        return {}

    normalized: dict[str, dict[str, dict[str, str]]] = {}
    for raw_harness, windows_map in quota_windows.items():
        harness_key = _HARNESS_ALIASES.get(raw_harness.strip().lower(), raw_harness)
        normalized[harness_key] = dict(windows_map)

    return normalized


def _resolve_quota_range(
    window: dict[str, str] | None,
    *,
    fallback_hours: float,
    now_utc: datetime.datetime,
) -> tuple[datetime.datetime, datetime.datetime, str]:
    start = _parse_iso_utc((window or {}).get("start"))
    end = _parse_iso_utc((window or {}).get("end"))
    if window and start and end:
        return start, end, window.get("source") or "quota reset"

    source = (
        f"rolling {int(fallback_hours)}h"
        if fallback_hours < 24
        else f"rolling {int(fallback_hours // 24)}d"
    )
    return now_utc - datetime.timedelta(hours=fallback_hours), now_utc, source


def _format_range(start: datetime.datetime, end: datetime.datetime) -> str:
    end_format = "%H:%M" if start.date() == end.date() else "%b %d %H:%M"
    return f"{start:%b %d %H:%M}–{end.strftime(end_format)}"


def _iter_agent_rows(
    payload: dict[str, Any], harness_key: str
) -> list[tuple[str, dict[str, Any]]]:
    return [
        (day["period"], row)
        for day in payload.get("daily") or []
        for row in day.get("agents") or []
        if row["agent"] == harness_key
    ]


def _sum_row_tokens(rows: list[dict[str, Any]]) -> tuple[int, dict[str, int]]:
    by_model: dict[str, int] = {}
    for row in rows:
        for breakdown in row.get("modelBreakdowns") or []:
            by_model[breakdown["modelName"]] = by_model.get(
                breakdown["modelName"], 0
            ) + sum(
                breakdown[field]
                for field in (
                    "inputTokens",
                    "cacheCreationTokens",
                    "cacheReadTokens",
                    "outputTokens",
                )
            )

    return sum(row["totalTokens"] for row in rows), by_model


def _split_by_local_date(
    window_tokens: int,
    local_tokens: dict[str, int],
    *,
    start_date: str,
    today: str,
) -> dict[str, int]:
    """Split a window total into local days; the start day gets what the later, full days leave."""
    by_date = {
        local_date: tokens
        for local_date, tokens in local_tokens.items()
        if local_date > start_date and tokens > 0
    }
    start_day_tokens = min(
        window_tokens - sum(by_date.values()), local_tokens.get(start_date, 0)
    )
    if start_day_tokens > 0:
        by_date[start_date] = start_day_tokens

    # A live session may have written more since the day totals were captured.
    newer_tokens = window_tokens - sum(by_date.values())
    if newer_tokens > 0:
        by_date[today] = by_date.get(today, 0) + newer_tokens

    return by_date


def _normalize_session_entry(
    agent_name: str, session_entry: dict[str, Any]
) -> dict[str, Any]:
    fresh_input = session_entry["inputTokens"]
    cache_write = session_entry["cacheCreationTokens"]
    cache_read = session_entry["cacheReadTokens"]
    reported_output = session_entry["outputTokens"]
    processed_tokens = session_entry["totalTokens"]
    prompt_tokens = fresh_input + cache_write + cache_read
    cache_pct = (100.0 * cache_read / prompt_tokens) if prompt_tokens > 0 else None
    reasoning_gap = processed_tokens - prompt_tokens - reported_output
    raw_cost = session_entry.get("totalCost")
    api_cost = (
        float(raw_cost)
        if isinstance(raw_cost, (int, float)) and not isinstance(raw_cost, bool)
        else None
    )
    unpriced = sorted(
        {
            breakdown["modelName"]
            for breakdown in (session_entry.get("modelBreakdowns") or [])
            if breakdown.get("missingPricing")
        }
    )

    return {
        "id": anonymize_session_id(agent_name, session_entry["period"]),
        "harness": agent_name,
        "lastActivity": (session_entry.get("metadata") or {}).get("lastActivity"),
        "models": sorted(set(session_entry.get("modelsUsed") or [])),
        "freshInput": fresh_input,
        "cacheWrite": cache_write,
        "cacheRead": cache_read,
        "promptTokens": prompt_tokens,
        "reportedOutput": reported_output,
        "processedTokens": processed_tokens,
        "reasoningGap": reasoning_gap if reasoning_gap > 0 else 0,
        "cacheReadPercent": cache_pct,
        "apiCost": api_cost,
        "unpricedModels": unpriced,
    }


def _compute_totals(harness_rows: list[dict[str, Any]]) -> dict[str, Any]:
    active_harnesses = [item for item in harness_rows if item["activeDays"] > 0]
    total_fresh = sum(item["freshInput"] for item in active_harnesses)
    total_write = sum(item["cacheWrite"] for item in active_harnesses)
    total_read = sum(item["cacheRead"] for item in active_harnesses)
    total_prompt = sum(item["promptTokens"] for item in active_harnesses)
    total_output = sum(item["reportedOutput"] for item in active_harnesses)
    total_processed = sum(item["processedTokens"] for item in active_harnesses)
    total_gap = sum(item["reasoningGap"] or 0 for item in active_harnesses)
    total_cache_pct = (100.0 * total_read / total_prompt) if total_prompt > 0 else None
    cost_values = [
        item["apiCost"] for item in active_harnesses if item.get("apiCost") is not None
    ]
    total_cost = sum(cost_values) if cost_values else None
    unpriced = sorted(
        {
            model_name
            for item in active_harnesses
            for model_name in (item.get("unpricedModels") or [])
        }
    )

    return {
        "freshInput": total_fresh,
        "cacheWrite": total_write,
        "cacheRead": total_read,
        "promptTokens": total_prompt,
        "reportedOutput": total_output,
        "processedTokens": total_processed,
        "reasoningGap": total_gap,
        "cacheReadPercent": total_cache_pct,
        "apiCost": total_cost,
        "unpricedModels": unpriced,
    }


def _read_ccusage_version(ccusage_cmd: list[str]) -> str:
    env = dict(os.environ, CCUSAGE_TELEMETRY_DISABLED="1")
    result = subprocess.run(
        [*ccusage_cmd, "--version"],
        capture_output=True,
        text=True,
        env=env,
        check=True,
    )
    lines = [line.strip() for line in result.stdout.splitlines() if line.strip()]
    return lines[-1] if lines else "ccusage"


def _run_ccusage_daily(
    ccusage_cmd: list[str],
    config_path: pathlib.Path,
    out_json: pathlib.Path,
    *,
    timezone_name: str,
    since: str | None = None,
    until: str | None = None,
    debug: bool = False,
    env_timezone: str | None = None,
) -> tuple[dict[str, Any], list[str]]:
    cmd = [
        *ccusage_cmd,
        "daily",
        "--by-agent",
        "--sections",
        "daily,session",
        "--config",
        str(config_path),
        "--offline",
        "--json",
        "--timezone",
        timezone_name,
    ]
    if since:
        cmd.extend(["--since", since])
    if until:
        cmd.extend(["--until", until])
    if debug:
        cmd.append("--debug")

    env = dict(os.environ, CCUSAGE_TELEMETRY_DISABLED="1")
    if env_timezone:
        env["TZ"] = env_timezone

    result = subprocess.run(cmd, capture_output=True, text=True, env=env, check=True)
    out_json.write_text(result.stdout, encoding="utf-8")
    return json.loads(result.stdout), _sanitize_stderr(result.stderr)


def _probe_claude_active_block(
    ccusage_cmd: list[str],
    config_path: pathlib.Path,
) -> dict[str, str] | None:
    cmd = [
        *ccusage_cmd,
        "blocks",
        "--active",
        "--json",
        "--offline",
        "--config",
        str(config_path),
    ]
    env = dict(os.environ, CCUSAGE_TELEMETRY_DISABLED="1")
    try:
        result = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            env=env,
            timeout=15,
            check=False,
        )
        if result.returncode != 0 or not result.stdout.strip():
            return None

        payload = json.loads(result.stdout)
        blocks = payload.get("blocks") or []
        active = next((b for b in blocks if b.get("isActive")), None) or (
            blocks[0] if blocks else None
        )
        if not active or not active.get("startTime") or not active.get("endTime"):
            return None

        return {
            "start": str(active["startTime"]),
            "end": str(active["endTime"]),
            "source": "ccusage active block",
        }
    except Exception:  # noqa: BLE001  # optional enhancement; fallback is rolling 5h
        return None


def _fetch_raw_windows_via_ccusage(
    *,
    ccusage_cmd: list[str],
    config_path: pathlib.Path,
    tmp_dir: pathlib.Path,
    timezone_name: str,
    today_str: str,
    since: str | None,
    until: str,
    compare_since: str | None,
    compare_until: str | None,
    only_default: bool,
    harnesses: list[str],
) -> tuple[str, dict[str, dict[str, Any]], list[str], dict[str, str] | None]:
    debug_warnings: list[str] = []

    if since and compare_since:
        resolved_compare_until = compare_until or until
        after_payload, after_warn = _run_ccusage_daily(
            ccusage_cmd,
            config_path,
            tmp_dir / "usage_after.json",
            timezone_name=timezone_name,
            since=since,
            until=until,
            debug=True,
        )
        before_payload, before_warn = _run_ccusage_daily(
            ccusage_cmd,
            config_path,
            tmp_dir / "usage_before.json",
            timezone_name=timezone_name,
            since=compare_since,
            until=resolved_compare_until,
        )
        debug_warnings.extend(after_warn)
        debug_warnings.extend(before_warn)
        return (
            "compare",
            {
                "before": {
                    "key": "before",
                    "label": f"Before ({compare_since}..{resolved_compare_until})",
                    "payload": before_payload,
                    "since": compare_since,
                    "until": resolved_compare_until,
                    "floor": 50_000,
                },
                "after": {
                    "key": "after",
                    "label": f"After ({since}..{until})",
                    "payload": after_payload,
                    "since": since,
                    "until": until,
                    "floor": 50_000,
                },
            },
            _dedupe(debug_warnings),
            None,
        )

    if since:
        custom_payload, custom_warn = _run_ccusage_daily(
            ccusage_cmd,
            config_path,
            tmp_dir / "usage_custom.json",
            timezone_name=timezone_name,
            since=since,
            until=until,
            debug=True,
        )
        debug_warnings.extend(custom_warn)
        return (
            "custom",
            {
                "custom": {
                    "key": "custom",
                    "label": f"{since} to {until}",
                    "payload": custom_payload,
                    "since": since,
                    "until": until,
                    "floor": 50_000,
                }
            },
            _dedupe(debug_warnings),
            None,
        )

    end_date = datetime.date.fromisoformat(until or today_str)
    since_7d = (end_date - datetime.timedelta(days=6)).isoformat()
    since_30d = (end_date - datetime.timedelta(days=29)).isoformat()

    payload_7d, warn_7d = _run_ccusage_daily(
        ccusage_cmd,
        config_path,
        tmp_dir / "usage_7d.json",
        timezone_name=timezone_name,
        since=since_7d,
        until=until,
        debug=True,
    )
    debug_warnings.extend(warn_7d)
    raw_windows: dict[str, dict[str, Any]] = {
        "7d": {
            "key": "7d",
            "label": "Last 7 Days",
            "payload": payload_7d,
            "since": since_7d,
            "until": until,
            "floor": 50_000,
        }
    }
    if only_default:
        return "multi", raw_windows, _dedupe(debug_warnings), None

    payload_30d, _ = _run_ccusage_daily(
        ccusage_cmd,
        config_path,
        tmp_dir / "usage_30d.json",
        timezone_name=timezone_name,
        since=since_30d,
        until=until,
    )
    payload_all, _ = _run_ccusage_daily(
        ccusage_cmd,
        config_path,
        tmp_dir / "usage_all.json",
        timezone_name=timezone_name,
    )
    raw_windows["30d"] = {
        "key": "30d",
        "label": "Last 30 Days",
        "payload": payload_30d,
        "since": since_30d,
        "until": until,
        "floor": 500_000,
    }
    raw_windows["all"] = {
        "key": "all",
        "label": "All Recorded",
        "payload": payload_all,
        "since": None,
        "until": until,
        "floor": 500_000,
    }
    claude_block = (
        _probe_claude_active_block(ccusage_cmd, config_path)
        if Harness.claude in harnesses
        else None
    )
    return "multi", raw_windows, _dedupe(debug_warnings), claude_block


def _load_raw_windows_from_dir(
    *,
    source_dir: pathlib.Path,
    since: str | None,
    until: str,
    compare_since: str | None,
    compare_until: str | None,
    only_default: bool,
) -> tuple[str, dict[str, dict[str, Any]]]:
    if (source_dir / "usage_before.json").exists() and (
        source_dir / "usage_after.json"
    ).exists():
        before_since = compare_since or "before"
        resolved_before_until = compare_until or until
        after_since = since or "after"
        return (
            "compare",
            {
                "before": {
                    "key": "before",
                    "label": (
                        f"Before ({before_since}..{resolved_before_until})"
                        if compare_since
                        else "Before"
                    ),
                    "payload": json.loads(
                        (source_dir / "usage_before.json").read_text(encoding="utf-8")
                    ),
                    "since": compare_since,
                    "until": resolved_before_until,
                    "floor": 50_000,
                },
                "after": {
                    "key": "after",
                    "label": f"After ({after_since}..{until})" if since else "After",
                    "payload": json.loads(
                        (source_dir / "usage_after.json").read_text(encoding="utf-8")
                    ),
                    "since": since,
                    "until": until,
                    "floor": 50_000,
                },
            },
        )

    if (source_dir / "usage.json").exists() and not (
        source_dir / "usage_7d.json"
    ).exists():
        label = f"{since} to {until}" if since else "Custom Window"
        return (
            "custom",
            {
                "custom": {
                    "key": "custom",
                    "label": label,
                    "payload": json.loads(
                        (source_dir / "usage.json").read_text(encoding="utf-8")
                    ),
                    "since": since,
                    "until": until,
                    "floor": 50_000,
                }
            },
        )

    end_date = datetime.date.fromisoformat(until)
    since_7d = since or (end_date - datetime.timedelta(days=6)).isoformat()
    since_30d = (end_date - datetime.timedelta(days=29)).isoformat()

    specs = [
        ("7d", "Last 7 Days", source_dir / "usage_7d.json", since_7d, 50_000),
        ("30d", "Last 30 Days", source_dir / "usage_30d.json", since_30d, 500_000),
        ("all", "All Recorded", source_dir / "usage_all.json", None, 500_000),
    ]
    raw_windows: dict[str, dict[str, Any]] = {}
    for key, label, path, since_val, floor in specs:
        if not path.exists():
            continue
        if only_default and key != "7d":
            continue

        raw_windows[key] = {
            "key": key,
            "label": label,
            "payload": json.loads(path.read_text(encoding="utf-8")),
            "since": since_val,
            "until": until,
            "floor": floor,
        }

    if not raw_windows:
        raise FileNotFoundError(f"No usage*.json files found in {source_dir}.")

    return "multi", raw_windows


def _aggregate_models_from_daily(
    daily_by_date: dict[str, dict[str, dict[str, Any]]],
) -> list[dict[str, Any]]:
    model_agg: dict[tuple[str, str], dict[str, Any]] = {}
    for day_date, day_agents in daily_by_date.items():
        for harness_key, agent_entry in day_agents.items():
            for breakdown in agent_entry.get("modelBreakdowns") or []:
                _accumulate_model_breakdown(model_agg, harness_key, day_date, breakdown)

    return _finalize_models(model_agg)


def _accumulate_model_breakdown(
    model_agg: dict[tuple[str, str], dict[str, Any]],
    harness_key: str,
    day_date: str,
    breakdown: dict[str, Any],
) -> None:
    model_name = breakdown["modelName"]
    mkey = (harness_key, model_name)
    if mkey not in model_agg:
        model_agg[mkey] = {
            "harness": harness_key,
            "model": model_name,
            "activeDays": set(),
            "freshInput": 0,
            "cacheWrite": 0,
            "cacheRead": 0,
            "reportedOutput": 0,
            "cacheCreation1h": 0,
            "tiers": set(),
            "costs": [],
            "missingPricing": False,
        }

    rec = model_agg[mkey]
    rec["activeDays"].add(day_date)
    rec["freshInput"] += breakdown["inputTokens"]
    rec["cacheWrite"] += breakdown["cacheCreationTokens"]
    rec["cacheRead"] += breakdown["cacheReadTokens"]
    rec["reportedOutput"] += breakdown["outputTokens"]
    rec["cacheCreation1h"] += breakdown.get("cacheCreation1hTokens", 0) or 0
    rec["costs"].append(breakdown.get("cost"))
    if breakdown.get("missingPricing"):
        rec["missingPricing"] = True

    for tier_item in breakdown.get("tierBreakdowns") or []:
        if tier_item.get("tier"):
            rec["tiers"].add(tier_item["tier"])


def _finalize_models(
    model_agg: dict[tuple[str, str], dict[str, Any]],
) -> list[dict[str, Any]]:
    models = []
    for rec in model_agg.values():
        prompt_tokens = rec["freshInput"] + rec["cacheWrite"] + rec["cacheRead"]
        cache_pct = (
            (100.0 * rec["cacheRead"] / prompt_tokens) if prompt_tokens > 0 else None
        )
        notes = []
        if rec["cacheCreation1h"] > 0:
            notes.append("1h cache TTL")
        if rec["tiers"]:
            notes.append("tier: " + ", ".join(sorted(rec["tiers"])))
        if rec["missingPricing"]:
            notes.append("unpriced")

        models.append(
            {
                "harness": rec["harness"],
                "model": rec["model"],
                "activeDays": len(rec["activeDays"]),
                "freshInput": rec["freshInput"],
                "cacheWrite": rec["cacheWrite"],
                "cacheRead": rec["cacheRead"],
                "promptTokens": prompt_tokens,
                "reportedOutput": rec["reportedOutput"],
                "cacheReadPercent": cache_pct,
                "apiCost": _sum_numeric(rec["costs"]),
                "missingPricing": rec["missingPricing"],
                "note": "; ".join(notes),
            }
        )

    models.sort(key=lambda item: -item["promptTokens"])
    return models


def _build_findings(
    *,
    harnesses: list[dict[str, Any]],
    models: list[dict[str, Any]],
    total_sessions: int,
    total_processed: int,
    calendar_days: int | None,
    active_days_union: int,
    other_agents: list[dict[str, Any]],
) -> list[dict[str, str]]:
    findings: list[dict[str, str]] = []
    active_harnesses = [item for item in harnesses if item["activeDays"] > 0]
    inactive_harnesses = [
        item["label"] for item in harnesses if item["activeDays"] == 0
    ]

    if not active_harnesses:
        findings.append(
            {
                "title": "No local harness usage recorded in this window",
                "detail": "All scoped harnesses reported zero active days and zero counted sessions in the selected date range.",
            }
        )
        return findings

    if calendar_days and calendar_days >= 7 and active_days_union < calendar_days:
        zero_days = calendar_days - active_days_union
        inactive_note = (
            f" Missing harnesses: {', '.join(inactive_harnesses)}."
            if inactive_harnesses
            else ""
        )
        findings.append(
            {
                "title": f"{zero_days} of {calendar_days} calendar days had zero recorded usage",
                "detail": (
                    f"Only {active_days_union} day(s) recorded activity across {total_sessions} counted session(s) "
                    f"({_fmt_compact(total_processed)} processed tokens).{inactive_note}"
                ),
            }
        )

    leader = max(active_harnesses, key=lambda item: item["processedTokens"] or 0)
    if total_processed > 0 and len(active_harnesses) > 1:
        share_pct = 100.0 * (leader["processedTokens"] or 0) / total_processed
        skew_detail = ""
        if (
            leader["medianProcessed"]
            and leader["maxProcessed"]
            and leader["medianProcessed"] > 0
        ):
            ratio = leader["maxProcessed"] / leader["medianProcessed"]
            skew_detail = (
                f" Max session ({_fmt_compact(leader['maxProcessed'])}) is {ratio:.1f}x "
                f"its median ({_fmt_compact(leader['medianProcessed'])})."
            )

        cost_note = ""
        if leader.get("apiCost") is not None:
            cost_note = f" (${leader['apiCost']:,.2f} API equiv)"

        findings.append(
            {
                "title": f"{leader['label']} leads volume with {share_pct:.1f}% of processed tokens",
                "detail": (
                    f"{leader['label']} processed {_fmt_compact(leader['processedTokens'])} tokens{cost_note} across "
                    f"{leader['sessionCount']} session(s) and {leader['activeDays']} active day(s).{skew_detail}"
                ),
            }
        )

    cache_ranked = [
        item for item in active_harnesses if item["cacheReadPercent"] is not None
    ]
    if cache_ranked:
        parts = [
            f"{item['label']} {item['cacheReadPercent']:.1f}%"
            for item in sorted(cache_ranked, key=lambda x: -x["cacheReadPercent"])
        ]
        low_models = [
            item
            for item in models
            if item["promptTokens"] >= 1_000_000
            and item["cacheReadPercent"] is not None
            and item["cacheReadPercent"] < 90.0
        ]
        model_note = ""
        if low_models:
            worst = min(low_models, key=lambda x: x["cacheReadPercent"])
            model_note = (
                f" Lowest high-volume model: {worst['model']} ({worst['cacheReadPercent']:.1f}% over "
                f"{_fmt_compact(worst['promptTokens'])} prompt tokens) — hypothesis: shorter turns, "
                "model switches, or cold prefixes (unverified without per-request timing)."
            )

        findings.append(
            {
                "title": "Token-weighted prompt-cache reuse across active harnesses",
                "detail": f"Share of prompt tokens served from cache: {', '.join(parts)}.{model_note}",
            }
        )

    gap_harnesses = [
        item for item in active_harnesses if (item["reasoningGap"] or 0) > 0
    ]
    if gap_harnesses:
        gap_parts = [
            f"{item['label']} (+{_fmt_compact(item['reasoningGap'])})"
            for item in gap_harnesses
        ]
        findings.append(
            {
                "title": "Processed tokens exceed prompt plus reported output",
                "detail": (
                    f"Separately tracked tokens (likely reasoning tokens) appear in {', '.join(gap_parts)}, "
                    "accounting for the difference between totalTokens and prompt + outputTokens."
                ),
            }
        )

    if other_agents:
        other_parts = [
            f"{item['agent']} ({item['sessions']} sessions, {_fmt_compact(item['processedTokens'])} tokens)"
            for item in other_agents
        ]
        findings.append(
            {
                "title": "Out-of-scope agent logs excluded from scoped totals",
                "detail": f"ccusage also discovered {', '.join(other_parts)} outside the scoped harnesses.",
            }
        )

    return findings


def _format_tz_display(timezone_name: str, now_local: datetime.datetime) -> str:
    offset_label = now_local.strftime("%Z")
    return (
        timezone_name
        if offset_label == timezone_name
        else f"{timezone_name} ({offset_label})"
    )


def _parse_iso_utc(value: Any) -> datetime.datetime | None:
    if not value or not isinstance(value, str):
        return None

    try:
        parsed = datetime.datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None

    if parsed.tzinfo is None:
        return parsed.replace(tzinfo=datetime.timezone.utc)

    return parsed.astimezone(datetime.timezone.utc)


def _sum_numeric(values: Any) -> float | None:
    items = list(values)
    if not items:
        return None

    if all(
        isinstance(item, (int, float)) and not isinstance(item, bool) and item >= 0
        for item in items
    ):
        return float(sum(items))

    return None


def _sanitize_stderr(stderr_text: str) -> list[str]:
    home_str = str(pathlib.Path.home())
    lines = []
    for raw_line in stderr_text.splitlines():
        cleaned = raw_line.strip()
        if not cleaned:
            continue

        cleaned = cleaned.replace(home_str, "~")
        lines.append(cleaned)

    return lines


def _atomic_write_text(path: pathlib.Path, content: str) -> None:
    resolved = path.resolve()
    with tempfile.NamedTemporaryFile(
        mode="w",
        encoding="utf-8",
        dir=resolved.parent,
        prefix=f".{resolved.name}.",
        suffix=".tmp",
        delete=False,
    ) as handle:
        tmp_path = pathlib.Path(handle.name)
        handle.write(content)

    os.replace(tmp_path, resolved)


def _date_range(since_str: str, until_str: str) -> list[str]:
    cursor = datetime.date.fromisoformat(since_str)
    end_date = datetime.date.fromisoformat(until_str)
    out = []
    while cursor <= end_date:
        out.append(cursor.isoformat())
        cursor += datetime.timedelta(days=1)

    return out


def _median(values: list[int | float]) -> float | None:
    if not values:
        return None

    ordered = sorted(values)
    mid = len(ordered) // 2
    if len(ordered) % 2 == 1:
        return float(ordered[mid])

    return (ordered[mid - 1] + ordered[mid]) / 2.0


def _percentile(values: list[int | float], fraction: float) -> float | None:
    if not values:
        return None

    ordered = sorted(values)
    if len(ordered) == 1:
        return float(ordered[0])

    index = (len(ordered) - 1) * fraction
    lower = int(index)
    upper = min(lower + 1, len(ordered) - 1)
    weight = index - lower
    return ordered[lower] * (1 - weight) + ordered[upper] * weight


def _fmt_compact(value: int | float | None) -> str:
    if value is None:
        return "0"
    if value >= 1e9:
        return f"{value / 1e9:.2f}B"
    if value >= 1e6:
        return f"{value / 1e6:.2f}M"
    if value >= 1e3:
        return f"{value / 1e3:.1f}K"
    return str(int(round(value)))


def _dedupe(items: list[str]) -> list[str]:
    seen: set[str] = set()
    ordered: list[str] = []
    for item in items:
        if item not in seen:
            seen.add(item)
            ordered.append(item)

    return ordered


if __name__ == "__main__":
    raise SystemExit(main())
