# Job artifact integrity and supervised recovery

**Role:** technical and operator specification. Exact prior designs and dated evidence are
linked in the [source map](README.md); this is not a checklist, permission to run recovery,
or an assertion of current host state.

## Artifact protocol

The [versioned manifest schema](../../contracts/pdf-output-manifest.v1.schema.json) and
current implementation govern exact fields. A completed job exposes its UUID, schema
version, completed status, authoritative requested_by owner, timezone-aware generated_at,
legacy primary_file_id pointer and ordered artifacts (FileRecord UUID, result/part/bundle
role, safe display name, verified MIME/bytes/SHA-256, owner, expiry and ordinal).
No arbitrary metadata, stored keys, filesystem paths, signed tokens or download URLs,
HTML or unverified user filename paths. Thai Unicode display basenames remain supported.

A single PDF is result; a ZIP primary is bundle with application/zip; separately stored
raster pages are ordered parts. Original design sketches allowed a first part as primary
in a future no-bundle multi-export; this is not permission to relax the implemented
single-primary result/bundle rules. Keep contiguous part ordinals, exactly one primary
and the existing `JobRecord.output_file_id` compatibility pointer. The actual raster
boundary permits 200 pages and 201 links/items including one ZIP; refuse 202 total or
201 page parts. API `MAX_JOB_ARTIFACTS=201` and storage `MAX_ARTIFACTS=200` are distinct.
Validate every child independently, including the foreign-owned last page; never
authorize solely because it appears in an association. GET `/api/v1/jobs/{job_id}/artifacts`
requires completed state and authoritative job owner/scope, verifies each linked FileRecord
and expiry; `/api/v1/files/{file_id}/download` continues independent authorization.

The original 13 operations delivered one PDF except pdf-to-images (one ZIP); split
produces one selected-page PDF. New multi-output slices must preserve legacy contracts.
When `PDFHUB_MULTI_OUTPUT_ARTIFACTS_ENABLED` is explicitly authorized, the raster slice
also individually extracts, verifies, scans and persists PNG/JPEG pages. Enforce safe
generated names, bounded decompression and signatures, aggregate quota counting ZIP + parts
separately, per-queue resources/time/disk and per-file retention. Use one canonical
completion webhook; log bounded metadata and IDs, never contents, paths or URL credentials.
Human Admin has no implicit multi-tenant scope; narrow service exceptions follow approved scope and audit.

## Transactions, storage and fencing

Additive migration `0005_t90_output_artifacts` links `job_output_artifacts`
(job/file FKs, role, ordinal, indexes), only backfills same-owner completed jobs with existing
files, leaves historical jobs and primary pointer unchanged. Compound role/ordinal uniqueness
alone cannot prevent duplicate NULL roots: preserve partial unique index
`uq_job_output_artifacts_one_primary` WHERE role IN ('result', 'bundle').
File deletion, expiry cleanup and terminal job-history cleanup preserve referential integrity.

Generate independent attempt-scoped temporary and processed names. Record plan before
a storage call, even when storage writes bytes but never acknowledges return. Never overwrite
a FileRecord-owned destination; recheck ownership before best-effort compensation.
Final FileRecords, artifact links, primary pointer and completed Job state commit atomically,
and cancellation or stale execution cannot turn a job into completed. Object storage
(local/NAS/S3) is not part of the SQL transaction; never equate exception compensation with
survival after process crash.

The opt-in `PDFHUB_ARTIFACT_WRITE_JOURNAL_ENABLED` makes durable intentions in revision
`0006_t90_write_journal` (`jobs.lease_token`, lease_epoch, lease_expires_at, journal;
epoch zero for legacy). Journal is not job-FK-cascaded. Claim queued → running once by
conditional DB update; token UUID + increasing epoch identify each attempt. Reject duplicate
delivery and stale writes. Commit planned journal rows for primary and parts before uploading.
Successful file/job completion and journal committed state share one final transaction;
failure retains compensated or needs_review; crash leaves planned. Uncommitted storage uses
unique attempt paths; stale process may still write its isolated key but cannot commit outputs.

The earlier one-shot expiry was operation timeout plus 15 minutes; the later heartbeat
extends live leases, **never resurrects expired/terminal/revoked or wrong-token leases**.
`app.write_journal.renew_execution_lease` checks exact job, running status, token, epoch and
unexpired deadline atomically. Separate bounded Session per daemon heartbeat, no shared
SQLAlchemy Session, stop/join on cleanup or revocation. Default 20s interval, 180s TTL;
configurable `PDFHUB_LEASE_HEARTBEAT_INTERVAL_SECONDS` 5–300, strictly below TTL/3;
`PDFHUB_LEASE_HEARTBEAT_TTL_SECONDS` 61–3600; `PDFHUB_LEASE_RECOVERY_GRACE_SECONDS` 60–86400.
Invalid unsafe cadence fails closed. Both opt-in flags were default OFF and are not changed
by this document. Review deployed config separately.

## Operator diagnostics and recovery (separate authorization)

Use only the intended, confirmed environment. Read-only inventory adds last-modified
evidence to storage reconciliation, searches only managed `processed/` generated UUID PDF,
ZIP and page PNG/JPG names, terminal failed/cancelled jobs, no FileRecord references anywhere,
timezone-aware object timestamp and age at least 24h. Unknown, active, completed, recent,
unmanaged or ambiguous entries are excluded. Legacy generated names do not cover all
attempt-scoped journal objects; inspect the journal separately.

```sh
python -m app.artifact_recovery --min-age-hours 24 --detail-limit 50
```

Expect dry_run=true, auto_delete=false, bounded metadata/eligible_count. A candidate or
old journal alone is **never** permission to delete. No scheduled live diagnostic without approval.
No automatic orphan deletion, takeover, requeue, cleanup or retry.

For a stuck running job, confirm correct DB/RQ, known operator, reviewed migration+flag,
matching worker function, argument and RQ ID, empty primary output, no committed journal
for attempt, expiry plus grace and exact expected epoch. Independently verify no live worker.
Only fresh RQ statuses failed/stopped/canceled qualify; unavailable, missing, unknown,
queued, started, deferred, scheduled or finished do not.

```sh
python -m app.lease_recovery --job-id <JOB_UUID> --expected-epoch <INTEGER> --operator <OPERATOR_ID>
# Only after reviewed dry-run, independent RQ evidence and explicit authorization:
python -m app.lease_recovery --job-id <JOB_UUID> --expected-epoch <INTEGER> --operator <OPERATOR_ID> --apply
```

Apply first records job.lease_recovery_requested audit, CAS-checks the same status/token/epoch/
RQ ID/deadline, marks failed, revokes token, retains journal and records job.lease_recovered.
Do not apply if audit or Redis is unavailable. No storage deletion or enqueue. Existing
POST `/api/v1/jobs/{job_id}/retry` is separately requested and creates a new job subject to
valid inputs, owner and quota; never manually reset old state or erase its journal.

## Rollback and validation

Keep backward-compatible primary outputs and default-OFF features if rolling back software.
Downgrading `0006` destroys journal and lease evidence: preserve and review before authorizing.
No live migration or restore from this document. See
[migration and recovery validation](migration-and-recovery-validation.md) for exact rehearsal boundaries,
negative checks and independent operational acceptance. Contract test success is not runtime proof.
