def sum_tokens($field):
  map(.[$field])
  | if length > 0 and all(.[]; type == "number" and . >= 0)
    then add
    else null
    end;

def summarize($harness):
  {
    harness: $harness,
    activeDays: length,
    freshInput: sum_tokens("inputTokens"),
    cacheWrite: sum_tokens("cacheCreationTokens"),
    cacheRead: sum_tokens("cacheReadTokens"),
    reportedOutput: sum_tokens("outputTokens"),
    processedTokens: sum_tokens("totalTokens"),
    apiCost: sum_tokens("totalCost")
  }
  | .promptTokens = (
      [.freshInput, .cacheWrite, .cacheRead]
      | if all(.[]; type == "number") then add else null end
    )
  | .cacheReadPercent = (
      if .promptTokens > 0 then 100 * .cacheRead / .promptTokens else null end
    );

if (.daily | type) != "array" or any(.daily[]; (.agents | type) != "array")
then error("expected ccusage daily --by-agent --json output")
else
  [.daily[].agents[]] as $rows
  | ["claude", "codex", "antigravity", "opencode"]
  | map(. as $harness | [$rows[] | select(.agent == $harness)] | summarize($harness))
end
