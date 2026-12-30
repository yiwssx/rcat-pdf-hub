# Migration and recovery validation

**Role:** acceptance contract and historical proof boundary, not execution status.
Use the exact checked commit, CI results and current GitHub Issue for live status.
[Source map](README.md) links full historic test specifications.

## Database lifecycle

Test clean SQLite and adopted legacy SQLite without Alembic version in isolated Python
processes: upgrade to 0005 via real run_migrations(), seed completed ZIP/PDF, queued, failed,
foreign-owner, missing and null outputs, verify only eligible same-owner results backfilled,
legacy Job/File history and pointer unchanged; downgrade to 0004 and re-upgrade deterministically.
Check no duplicate root/part, invalid ordinal or nonexistent job FK; clean DB verifies exact
partial unique primary predicate. See `apps/api/tests/test_t90_migration_lifecycle.py` and
`scripts/backend-coverage.py`.

PostgreSQL rehearsal uses pinned postgres:18.6-bookworm in isolated GitHub Actions
(temporary runner, fixed test-only role/password, no live data) and
`tests/test_t90_postgres_migration_ci.py`. Require GITHUB_ACTIONS=true, psycopg loopback
127.0.0.1:5432 on the specific CI account/database; unique pdfhub_t90_ci_* databases
dropped finally. Dedicated job runs three non-skipped cases; normal coverage may skip
when CI environment absent. Exercise legacy 0004 → 0005, pre-Alembic adoption and clean
install; verify pg_indexes partial uniqueness, part 0/201 rejection, FK and correct
same-owner bundle/result, reverse and re-upgrade through actual isolated Alembic processes.
Also exercise 0006 journal lease claim/renew/revoke and terminal recovery in multi-session
PostgreSQL tests. Never interpret test-data rollback as approval to drop the live journal.

Production-equivalent sanitized backup restore, actual migration lock duration/load,
index/backfill, rollback and supervised release must be separately evidenced and approved.

## Artifact and worker failure scenarios

Unit/regression checks cover default ZIP-only vs opt-in child images, hostile ZIP/decompression,
per-file scanning and aggregate quota/atomicity, 1/199/200 pages and 201/202 manifest boundary,
foreign-owner last child, stale/cancelled completion, partial PUT/lost ACK cleanup and storage
cleanup failure; local/S3 orphan candidates and protected active/completed/unknown names,
timestamp/grace and retained entries; duplicate competing sessions and fenced lease renewal;
dry-run no mutation, rejection of live/finished/missing/wrong-RQ/early/stale-epoch/committed
journal/audit failure, reviewed terminal RQ recovery without deleting objects or requeueing.

Historical real-stack harness uses two independent RQ workers, Valkey 8.1.9,
PostgreSQL 18.6 and SeaweedFS 4.44 pinned Compose versions; real S3 HTTP PUT/GET/HEAD/DELETE.
Require GITHUB_ACTIONS=true, PDFHUB_T90_STACK_ENABLED=yes, exact isolated loopback DB/S3
targets, dedicated random pdfhub_t90_stack_* DB, pdfhub-t90-ci-* bucket, random queues
and ephemeral Redis DB 15. Test resources bound solely to runner loopback, shell trap and
controller terminate children/remove test resources only; no user-supplied remote target.
Journal enabled in isolated test process only. Stub PDF compression with deterministic local
PDF bytes **only inside test child** to isolate system boundaries; ordinary PDF regression remains separate.

| Distinct scenario | Required observed result |
| --- | --- |
| Duplicate actual RQ deliveries | One committed primary, journal and fencing epoch; real S3 object |
| Direct worker child SIGKILL after PUT before DB commit | Durable planned journal, running job, S3 object and no FileRecord; queued RQ reference refuses recovery |
| Real SeaweedFS PUT then injected lost ACK | Real compensating deletion; failed job, compensated journal, no FileRecord or leaked object |
| Actual forked RQ work-horse SIGKILL | Verify PID marker atomically renamed, child PID differs from parent and matches supervisor, RQ started, planned/journal and PUT already observed; kill only verified child, real parent handles death, fresh terminal RQ allowlist; pre-expiry refuse; disposable DB emulates past-expiry + five-minute grace, inspect dry-run then audited matching-epoch recovery fails old job/revokes token, planned journal and S3 object retained without output or retry |

No actual network partition was demonstrated by an injected ACK error; killing direct
child is different from genuine work-horse or RQ-parent loss. All four probes remain distinct.
Do not extrapolate synthetic tests to production, multi-node/multi-worker contention,
long outage/reconnect, Redis failover, repeated S3 multipart/network partition, MinIO/Ceph,
storage retention/supervisor loss, audit storage loss, capacity benchmarks or Thai golden corpus.
Independent operational evidence still requires separate target-specific verification.

## Source and release gates

Existing Backend/Host Python, OpenAPI, Gotenberg fonts, planning artifact and registry
validators, PostgreSQL isolated migration and real-stack CI requirements are preserved.
Refer to [validation policy](../../VALIDATION.md), [supply chain policy](../security/supply-chain-policy.md)
and the existing release ownership decisions. A passed historic fixture is evidence for its
exact scope and source, not approval for later deployment, changing flags, running privileged
recovery, migration, data cleanup or Production release. Current work belongs in Issues,
not fresh checkboxes in Markdown.
