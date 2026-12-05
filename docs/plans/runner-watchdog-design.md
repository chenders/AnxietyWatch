# Bounded macOS Runner Watchdog Design

## Purpose

Prevent a stopped self-hosted runner from silently leaving CI queued without introducing an
unbounded retry loop. The runner wrapper exits successfully even after some terminated listener
errors, so generic KeepAlive is not sufficient. An expired token/invalid session message does
not establish deleted registration: the verified outage recovered with existing registration.

## Safety contract

1. Separate user LaunchAgent, default five-minute interval; original runner plist stays unchanged.
2. Never kill/signal a listener, worker, or runner service. Any live listener/worker blocks action.
3. Loaded/exited service: `launchctl kickstart` without `-k`. Absent service: bootstrap its existing
   label-validated plist. Unexpected service/process-probe failures stop the check.
4. Require exactly one named runner, explicit offline status, and boolean busy false. Missing,
   ambiguous, malformed, or unavailable API data fails closed. Use `gh api --paginate --slurp`.
5. At most three attempts per rolling 24 hours with five-minute cooldown. Persist before command;
   recheck local processes first. Future/corrupt history refuses recovery rather than resetting.
6. Fixed local alert at most once/day after budget exhaustion or missing plist. No notification
   for each failed attempt, and no command/API output in logs or notifications.
7. Dry-run makes zero writes: no directories, locks, histories, alerts, or source bytecode.
8. Apply CLI checks lock state; launchd runs one instance. No credentials/registration edits.
9. Installer is dry-run by default. Copy syntax/hash-verified source to a stable private user
   Application Support directory, use absolute python3/gh, explicit HOME/PATH, plistlib encoding,
   isolated label, private files/state/logs. Reject unrelated existing files/labels.
10. Uninstall only ownership-verified watchdog; retain history/logs and never touch runner.
    Roll back new files if bootstrap fails; preserve files if rollback unload fails.

## Unattended constraints

A user GUI login is required. No system LaunchDaemon, credential rotation, runner re-registration,
software repair, remote alert transport, log rotation, or #62 merge/deployment is included.
Network/authentication issues fail closed. Fixed local alerts are not guaranteed delivered.
The small process-check/action race cannot be eliminated, but kickstart without `-k` never kills
an already-running job. The global process guard may conservatively skip for another runner.

## Validation

`python3 scripts/tests/test_runner_watchdog.py -v` covers loaded/exited recovery, live/busy/race
protection, strict/paginated API input, probe failures, cooldown/budget, future/corrupt history,
write-free dry-run, private permissions, concurrency lock, escaped stable installer plist,
ownership refusal, rollback and uninstall. All process/network/launchd seams are mocked.
Hosted workflow `.github/workflows/runner-watchdog-tests.yml` runs pure tests on Ubuntu only.

## Implementation status

- Implemented in [PR #63](https://github.com/chenders/AnxietyWatch/pull/63): watchdog, stable
  installer, regression tests, hosted test-only workflow, and operations guide.
- Pending: independent final-head review, PR merge, and separately reviewed host installation.
- Scope delta from initial recommendation: recover loaded/exited jobs as well as absent services;
  shell installer delegates to Python for Bash 3.2 compatibility and safe plist encoding.
- No host installation performed. No runner credentials, registration, or original plist changed.

Post-merge shipment details should be appended under `## Implementation notes (post-merge)`;
the above approval/implementation status is not a claim of merge or deployment.
