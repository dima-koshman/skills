---
type: Concept
title: TOCTOU (Time-of-Check to Time-of-Use)
description: Concurrency race conditions where state changes between checking a precondition and acting on it, and how atomic database locks or upserts prevent them.
status: draft
tags:
  - concurrency
  - reliability
  - databases
generated:
  by: antigravity
  at: "2026-12-09T23:00:00+04:00"
---

# Definition

**TOCTOU** (*Time-of-Check to Time-of-Use*) is a race condition between:

1. **Check ($T_1$):** Reading shared state to verify a precondition (e.g., "row does not exist", "user is below monthly spend cap", "user is approved").
2. **Concurrent mutation ($T_2$):** Another request or worker modifies that state.
3. **Use ($T_3$):** Acting on the now-stale check (e.g., inserting a duplicate row, billing past a quota, or overwriting a concurrent role revocation).

# Common Patterns & Fixes

| Anti-pattern | Failure mode | Fix |
| --- | --- | --- |
| `if get(id) is None: insert(id)` | Two concurrent writers both pass `None`, second fails with `UniqueViolation` | `INSERT ... ON CONFLICT DO NOTHING` / `DO UPDATE` or `SAVEPOINT` (`begin_nested()`) |
| Read JSON row → mutate in app → `merge()` in second session | Lost updates; concurrent field changes (e.g. role revocation) are overwritten | Single transaction with `SELECT ... FOR UPDATE` (plus process lock for SQLite/in-memory) |
| `check_quota()` before async API call, `bill()` after | Parallel requests all pass `check_quota()` before any bills | Per-user concurrency lock / partial unique index / reservation row |
