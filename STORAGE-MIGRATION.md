# Relational runtime migration — 0.2.21-alpha4

Version 0.2.21-alpha4 introduces schema version **4**, without changing player HTTP routes, payloads, authentication tokens or command identities.

## Storage

| Table | Contents |
| --- | --- |
| `runtime_state` | Small event playback state, cursor, online flags, current-track reference and optimistic revision |
| `runtime_tracks` | Shared track title, artist, duration and artwork, keyed by event and case-sensitive video ID |
| `runtime_playlists`, `runtime_playlist_tracks` | Playlist names/order and ordered track references |
| `runtime_fallback` | Durable shuffle order and metadata overrides |
| `runtime_catalogue` | Search-result references and cache timestamps |
| `runtime_queue` | Requests, vote totals, owners and suppression/selection times |
| `runtime_votes`, `runtime_requests` | Individual votes and quota records |
| `runtime_history` | Played tracks and cooldown timestamps |
| `runtime_adjustments` | Idempotent administrator vote adjustments |
| `runtime_meta`, `runtime_commands` | Individually stored protocol values and commands/results |

All rows are event scoped and cascade when an event is removed. Quota, ranking, cooldown and pending-command columns have indexes. Small JSON values remain for flexible protocol metadata, optional extensions and per-reference track metadata differences; there is no growing whole-event JSON document on the active path. Layout/event settings and device metadata continue using JSON. Uploaded images remain separate database blobs.

The protocol still uses its existing request-local in-memory bridge. The relational adapter reconstructs the compatible namespace and compares row changes. An unchanged request does not serialize the collections or perform durable runtime writes. Changed requests insert/update/delete only affected rows, in the same transaction. The adapter currently still reads the event's collections into memory; further targeted SQL reads are possible later. This change does not claim all runtime reads are eliminated or benchmark a specific latency gain.

## Automatic upgrade

1. Stop **all old IPS instances/workers** using this database and take a consistent database backup. Only then start the future build containing this migration.
2. Startup creates the new tables and indexes. On MariaDB, schema initialization uses the existing database advisory lock. New foreign-key columns use the actual `events.id` character set/collation, even if the database default changed during a move. Other identifiers use binary UTF-8 comparison so IDs that differ only by letter case remain distinct.
3. Each legacy `event_runtime.payload` is converted under its event lock, in an individual transaction. Playlist/fallback order, request owners/keys, quota entries, history, tokens, reservations and command IDs/results are retained. Duplicate quota/history records and different metadata for the same video in different contexts survive.
4. A committed `runtime_state` row marks that event as migrated. Interrupted events roll back; a later startup skips completed events and retries the remaining ones. Schema version advances to 4 only after all events succeed.
5. Invalid legacy JSON stops startup rather than silently creating an empty event. Correct/restore the affected data before retrying. Temporary connection failures retain the application's automatic database-recovery behavior.

The original `event_runtime` table is retained **unchanged as a historical migration copy**. It is not read during normal event requests, and is not kept current after migration. Do not remove it automatically or treat it as a live rollback database. Old versions do not support schema 4. To roll back, stop the new application and restore the pre-upgrade database backup together with its matching application version. A Docker-image downgrade alone is insufficient.

## Polling and concurrency

Ordinary `/state`, `/monitor/state` and `/api/modern` GET polls read one consistent snapshot without acquiring the event write lock. MariaDB explicitly uses repeatable-read isolation for that snapshot, even if the server default is read committed.

Most polls perform no durable writes. When expiry/cleanup or metadata recovery actually changes a snapshot, the adapter upgrades to the event lock and checks both event-settings and runtime revisions. If a newer writer has committed, the stale GET effects are discarded; the response may show the earlier snapshot until its next poll. Player updates, votes and other mutations retain event locking and atomic commits. Nothing replays failed/uncertain writes.

## Verification

Regression coverage includes legacy migration fidelity, restart and exactly-once playback confirmation, retained source JSON, invalid JSON, failure before commit, partial multi-event recovery, event isolation/deletion, no-write/no-serialization polling, one-request vote deltas, and stale-reader protection. MariaDB integration uses temporary randomly named test databases only, including real multiprocess selection, different database/column collations, case-sensitive identifiers, read-committed defaults and an event write lock held during polling.

No production database, NAS, Pi, release or image is changed by running the local migration tests.
