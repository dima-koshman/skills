#!/usr/bin/env python3
"""Print the harnesses' current subscription usage limits in the terminal.

Uses the same readers as harness_overview.py: `claude -p /usage`, Codex's app-server rate limits and
`agy -p /quota`. OpenCode does not expose its subscription limits, so its local `opencode stats --days 7`
report is printed instead. The readers run in parallel; results print in the order given.

Usage: harness_limits.py [--harnesses LIST]
"""

import argparse
import sys
from concurrent.futures import ThreadPoolExecutor

sys.dont_write_bytecode = True  # no scripts/__pycache__ for the sibling import below
import harness_overview as overview  # noqa: E402  # sibling import after disabling bytecode writes

BAR_WIDTH = 20


def _bar(used: int) -> str:
    filled = round(max(0, min(used, 100)) * BAR_WIDTH / 100)
    return "█" * filled + "░" * (BAR_WIDTH - filled)


def format_limits(results: list[tuple[str, dict]]) -> str:
    """Render ``(harness title, usage)`` pairs; a usage of ``{"error": message}`` marks a failed reader."""
    blocks = []
    for title, usage in results:
        if "error" in usage:
            blocks.append(f"{title}\n  failed: {usage['error']}")
            continue

        lines = [f"{title}  ({usage['source']})"]
        rows = usage.get("rows") or []
        width = max((len(row["label"]) for row in rows), default=0)
        for row in rows:
            line = f"  {row['label']:<{width}}  {_bar(row['used'])}  {row['used']:>3}%"
            if row.get("resets"):
                line += f"  resets {row['resets']}"
            lines.append(line)
        if not rows and usage.get("raw"):
            lines += [f"  {line}".rstrip() for line in usage["raw"].splitlines()]
        blocks.append("\n".join(lines))
    return "\n\n".join(blocks)


def _read(key: str) -> dict:
    try:
        return overview.USAGE_READERS[key]()
    except Exception as exc:  # noqa: BLE001  # one failing harness must not hide the others
        return {"error": overview.mask(str(exc))}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument(
        "--harnesses",
        default=overview.DEFAULT_HARNESSES,
        help=f"comma-separated harnesses in print order (default: {overview.DEFAULT_HARNESSES})",
    )
    args = parser.parse_args()
    try:
        keys = overview.parse_harnesses(args.harnesses)
    except ValueError as exc:
        raise SystemExit(str(exc)) from exc

    overview.GLOBAL_CWD.mkdir(parents=True, exist_ok=True)
    with ThreadPoolExecutor(max_workers=len(keys)) as pool:
        usages = list(pool.map(_read, keys))
    results = [
        (overview._COLLECTOR_REGISTRY[key][0], usage)  # the overview's harness titles
        for key, usage in zip(keys, usages, strict=True)
    ]
    print(format_limits(results))
    return 1 if any("error" in usage for usage in usages) else 0


if __name__ == "__main__":
    sys.exit(main())
