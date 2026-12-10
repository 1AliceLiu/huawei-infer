# Shared capture deployment: FAILED / ROLLED BACK

As of 2026-12-09T09:24:22.176544+08:00. Production uses its original image and direct inputs. Infer and raw relay are stopped. The requested shared deployment is not complete.

## Authorization and scope

User explicitly accepted brief production cutover if inference and data queries recover, and required rollback preparation. No authorization was assumed for model/counting-rule changes. GPU3 remains production, GPU2 was reserved for infer but infer was never started.

## Actual outcomes

- Original production image: sha256:b330019fa15c4f670b8ee2d7d27913773994388f720ab3a89375f2b8b8425b3b.
- r2 candidate failed to read root-owned mode0600 Python files. First rollback restored original production and authenticated queries. Reproduced without GPU/network in r2-permission-reproduction.txt; r3 uses COPY --chmod=0644 and actual UID10001 read/compile and --help checks passed.
- r3 production initially had 10-11 fresh cameras, unchanged IDs/names, and three authenticated HTTP200 queries. After several minutes many paths stopped producing frames; relay reported upstream EOF, connection refused/reset. Root cause remains unknown; these errors alone do not identify whether upstream gateway, session handling, network, or relay behavior caused it.
- Second rollback stopped production candidate and the relay before restoring original direct inputs, then reloaded gateway DNS. No database backup was restored over live data. New events remain in the original database inode.
- Final recovery: 19 samples over 181.3s; uptime 220.5s, all healthy, same run generation and zero restarts; frames continued increasing. Final fresh cameras: 14256, 14258, 14253, 14251, 14245, 1313, 3151, 3150, 3149, 2756. Three pre-existing zero-frame cameras remain: dahua1003293, 14254, dahua1003243. dahua1003241 remains intermittent. Existing production needs_calibration statuses were preserved.
- Authenticated cameras/counts/events returned HTTP200 at three recovery checkpoints. All14 IDs/names and counting baseline preserved; revision 899781 -> 900878, no per-camera total decrease. Original source/calibration/env/compose hashes and mounts/GPU/ports/networks matched rollback baseline.
- 30 relevant unit tests passed. Independent reviewer checked code, tests, recovery identity/config and query invariants. Offline admission is unit-tested only, not accepted as a successful live deployment.

## Evidence and recovery

- events.jsonl: append-only actual preparation, approval, application, failed verification and rollback events.
- rollback/: restricted original runtime/config snapshots and consistent SQLite backups; rollback.py enforces candidate identity and stops readers/relay before direct restore. Already applied; do not rerun against a changed baseline.
- production-cutover.txt / production-r3-cutover.txt; *-failed-shared-runtime.log: actual trial evidence.
- recovery-monitor.jsonl, final-api-*.json, recovery-invariants.json, final-state.json: second rollback recovery.
- check-before-runtime.md preserves earlier static-only result; check.md corrects the overall status.
- actual-*.patch and candidate image patches: source differences. Production host source edits were preserved; candidate image patch was based on original runtime files.

## Pending and limits

Do not start infer against the current original production sources. Current raw preflight intentionally fails because the relay is stopped. Diagnose upstream RTSP logs/session keepalive around 01:17 UTC (09:17 HKT), then prepare a new controlled cutover. Do not blindly repeat on production. No 20FPS stress test, 30-minute acceptance or24-hour soak was performed. There was actual multi-path interruption during the failed shared trial; zero-impact success is not claimed.
