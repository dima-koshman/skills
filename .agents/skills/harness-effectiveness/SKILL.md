---
name: harness-effectiveness
description: Analyze local coding-agent session logs for Claude Code, Codex, Google Antigravity (agy), and OpenCode, and prepare interactive offline HTML effectiveness reports. Use for token counts, prompt-cache hit or miss rates, input and output breakdowns, unusually expensive sessions, and comparisons of harness efficiency across models, projects, or time windows.
---

# Harness effectiveness

## Default deliverable: offline HTML report

In most cases — multi-harness comparisons, time-window reviews, cache efficiency audits, expensive-session hunts, or before/after checks — prepare a self-contained offline HTML report at `dev/harness-effectiveness-report.html` (under the repo's gitignored `dev/` directory) using the bundled generator and shared UI assets (`scripts/generate_report.py` + `assets/effectiveness.{css,js}` + `assets/report_template.html`; `scripts/harness_overview.py` also reuses these shared assets and `collect_report_data()` for its overview page), then summarize the key findings in chat with a clickable link to the file.

Use a plain-text reply without generating an HTML file only when the user asks a quick single-number lookup or explicitly asks for text-only output.

## Generate the report

1. Use the requested harnesses, date range, timezone, and project. Default to all four harnesses and the last seven calendar days including today, in the user's timezone, while also capturing `Session (5h)`, `Week (7d)`, 30-day, and all-recorded windows in the same pass so short quota windows and sparse 7-day windows have broader context one tab away. Mark today as partial if included.
2. Run the bundled script with `skill_dir` set to this skill's directory. It resolves a working `ccusage` 20.1.3+ runner (preferring `ccusage` if healthy, else `bunx --bun ccusage@20.1.3`, else `npx --yes ccusage@20.1.3`), collects all requested windows offline (using bundled model pricing for `API Cost` without `--no-cost`) in one temporary directory to avoid live-session drift, verifies parity with `scripts/summarize.jq`, checks Antigravity `.pb`-only coverage gaps, strips private paths, and writes the offline HTML report atomically:

```sh
python3 "$skill_dir/scripts/generate_report.py" --output dev/harness-effectiveness-report.html
```

3. For an explicit window or a before/after comparison (use equal-length windows):

```sh
# Single custom range
python3 "$skill_dir/scripts/generate_report.py" \
  --since 2026-11-11 --until 2026-12-10 --timezone Asia/Baku

# Before/after comparison
python3 "$skill_dir/scripts/generate_report.py" \
  --compare-since 2026-11-27 --compare-until 2026-12-03 \
  --since 2026-12-04 --until 2026-12-10 --timezone Asia/Baku
```

## Manual collection and single-source fallback

When you need raw JSON for a single source (`ccusage <source> daily` or `ccusage <source> session`, omitting `--by-agent` and `--sections`) or a quick CLI check without an HTML report, keep JSON in a temporary directory and check stderr for skipped or unreadable inputs.

If `ccusage` is not installed globally, invoke `bunx --bun ccusage@20.1.3` rather than plain `bunx` — plain `bunx` delegates to system `node`, which fails on hosts where Node's dynamic libraries are broken.

```sh
report_dir=$(mktemp -d)
printf '{}\n' > "$report_dir/config.json"

CCUSAGE_TELEMETRY_DISABLED=1 bunx --bun ccusage@20.1.3 daily --by-agent --sections daily,session \
  --config "$report_dir/config.json" --offline --json \
  --since 2026-12-04 --until 2026-12-10 --timezone Asia/Baku \
  > "$report_dir/usage.json" &&
  jq -f "$skill_dir/scripts/summarize.jq" "$report_dir/usage.json"
```

Read [local sources](references/local-sources.md) when data is missing, the project needs filtering, `--debug` flags empty/unreadable records, or a finding needs to be checked against the underlying logs.

## Privacy and redaction

Keep the analysis and HTML payload to usage counters, timestamps, model names, and anonymized cohort metadata. Never embed raw prompts, replies, tool payloads, `$HOME` / usernames, `projectPath`, or `.jsonl` / `rollout-` file paths. Anonymize session IDs (8-char UUID prefix or hashed ID for path-based periods like Codex rollouts), and cite session IDs in prose only when needed to identify a finding.

## Calculate and compare

- Use the normalized `ccusage` buckets. Prompt tokens are fresh input (`inputTokens`) plus cache writes (`cacheCreationTokens`) plus cache reads (`cacheReadTokens`). The token-weighted cache hit rate is `100 × sum(cache reads) / sum(prompt tokens)`. Calculate it across the whole group — never average daily percentages. An empty or zero denominator makes the rate unavailable.
- Use `outputTokens` as reported and label it accordingly. Reasoning may already be included or may be tracked separately. Use the adapter's `totalTokens` for processed tokens; report `totalTokens - (prompt + outputTokens)` when positive so readers see separately tracked reasoning tokens.
- Report `API Cost` from `ccusage --offline` (`totalCost` / `cost`) as an API-equivalent estimate (useful for comparing subscription quotas against pay-as-you-go cost). When `missingPricing` is true on a model, flag the total as a lower bound (`*`) and list the unpriced models.
- Report the date range, timezone, scope, `ccusage` version, and coverage. Show active days and counted sessions beside fresh input, cache writes, cache reads, output, processed tokens, and cache hit rate. Mark a missing harness or window as having no recorded usage. Report unreadable files, `.pb`-only Antigravity history, and `--debug` empty rows as partial coverage.
- Keep out-of-scope adapters discovered by `--by-agent` (such as legacy `gemini` CLI logs in long-horizon queries) separate from the four scoped harnesses so cross-harness totals stay aligned with `scripts/summarize.jq`.
- Call the rate a share of prompt **tokens** served from cache. A per-request hit rate needs deduplicated calls with known cache counters and is the fraction of those calls with a positive cache read. Daily and session totals alone cannot recover it.
- For lowest-cache-hit session outliers, enforce a prompt-token floor (e.g., `>= 50,000` tokens for short windows, `>= 500,000` for 30d/all-time) so minimal 2-token or probe sessions do not crowd out real coding sessions.
- `Session (5h)` and `Week (7d)` count usage from each harness's exact quota start, not whole sessions: a session resumed after a reset contributes only its new usage. `ccusage --since` filters log entries by whole days, so `build_usage_since()` runs it with a POSIX `TZ` offset that puts midnight on the window start (see [local sources](references/local-sources.md)). Never derive a quota window by picking sessions by `lastActivity` from a longer payload. `--from-dir` reports omit these two tabs, because saved day totals cannot be cut mid-day.
- When a quota covers only some models (Antigravity's Gemini and Claude/GPT groups, Claude's per-model weeks), measure it with that quota's own start and models (`measure_usage()`), not the harness total.
- For a change in efficiency, match task or project, model and provider, reasoning settings, and comparable session length or task outcomes where known. Report sample size and median fresh input or processed tokens per session alongside totals, and check per-model and per-session views to see whether one long session or a model shift drives the result.
- For a cache drop, inspect request timing and prompt-size changes around misses where the source supports it. Check for cold starts, long gaps, model or effort changes, and compaction, and treat them as hypotheses until sequence data supports them. Usage logs measure token consumption and reuse; judging coding effectiveness also requires evidence of what the tasks achieved.
