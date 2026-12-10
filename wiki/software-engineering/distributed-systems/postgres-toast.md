---
type: Concept
title: PostgreSQL TOAST
description: How PostgreSQL stores values larger than ~2 KB out-of-line in a companion TOAST table, and why default compression (STORAGE EXTENDED) defeats byte-range slicing.
status: draft
tags:
  - postgres
  - storage
  - performance
generated:
  by: antigravity
  at: "2026-12-09T23:00:00+04:00"
---

# Mechanism

PostgreSQL pages are fixed at 8 KiB, and tuples cannot span pages. When a row's variable-length columns (`TEXT`, `BYTEA`, `JSONB`) push the tuple past ~2 KiB, PostgreSQL's **TOAST** (*The Oversized-Attribute Storage Technique*) moves large attributes into a companion `pg_toast.pg_toast_<oid>` table split into ~2 KiB chunks, leaving a small 18-byte pointer in the main heap tuple.

# Storage Strategies

| Strategy | Compression | Out-of-line | Byte-range `substr()` behavior |
| --- | --- | --- | --- |
| `PLAIN` | No | No | Inline only |
| `EXTENDED` (default) | Yes (`pglz` / `lz4`) | Yes | Must decompress linearly from byte 0 if compressed |
| `EXTERNAL` | No | Yes | Seeks directly to the requested 2 KiB chunks |
| `MAIN` | Yes | Only if needed | Inline first, out-of-line last |

# Practical Implications

- For **already-compressed binary blobs** (MP4, MP3, JPEG) served via HTTP `Range` requests (`substr(content, start + 1, length)`), `STORAGE EXTENDED` wastes CPU attempting compression and forces linear decompression from byte 0 whenever a blob compresses by ≥25% (e.g. WAV audio or simple frames).
- Setting `ALTER TABLE <table> ALTER COLUMN <col> SET STORAGE EXTERNAL` enables direct chunk seeking and avoids futile compression CPU on constrained databases.
- Dead TOAST tuples from deleted rows are reclaimed by `VACUUM` / `autovacuum`; lazy delete-on-insert patterns can leave large blobs pinned until the next write.
