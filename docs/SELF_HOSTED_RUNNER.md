# Self-Hosted macOS Runner Operations

The `iOS CI` workflow (`.github/workflows/ios-ci.yml`) runs on the self-hosted runner
`mac-local` (`runs-on: [self-hosted, macOS, xcode]`). When that runner is offline, every iOS
check on every PR sits **queued** and can block a pull request for hours without any failing
test to point at.

This document records how to diagnose and recover that runner and a verified stopped-service
failure mode.

## Symptoms

- `gh pr checks <pr>` shows `test` (workflow `iOS CI`) as `pending` for a long time.
- The job never reports a runner name and starts no steps.
- `gh api repos/chenders/AnxietyWatch/actions/jobs/<job_id>` shows `"status": "queued"` with
  an empty `runner_name`.
- `gh api repos/chenders/AnxietyWatch/actions/runners` shows `mac-local` as `offline`.

A queued job with no runner assigned is a **runner availability** problem. It is not a build
or toolchain failure, and it is not fixed by changing the workflow.

## Diagnosing

```bash
# Runner registration status
gh api repos/chenders/AnxietyWatch/actions/runners \
  --jq '.runners[] | {id,name,status,busy,labels:[.labels[].name]}'

# The queued job (note status/runner_name)
gh api repos/chenders/AnxietyWatch/actions/jobs/<job_id> \
  --jq '{status,runner_name,labels}'

# Local service state (on the runner Mac)
launchctl print gui/$(id -u)/actions.runner.chenders-AnxietyWatch.mac-local
ps -axo pid,command | grep 'Runner.Listener' | grep -v grep
```

Logs:

- Listener log: the newest `Runner_*.log` in
  `<runner-directory>/_diag/`
- Service stdout/stderr:
  `~/Library/Logs/actions.runner.chenders-AnxietyWatch.mac-local/{stdout,stderr}.log`

## Recovery

Restart the existing service. This does **not** change the runner's registration,
credentials, or version, so it is the safe first step:

```bash
launchctl kickstart gui/$(id -u)/actions.runner.chenders-AnxietyWatch.mac-local
```

Then confirm the runner is `online` (see above) and re-check the PR. A job that was already
queued will be picked up automatically; no PR action is needed.

### Verified failure mode

The listener had exited with:

```
Failed to create a session. The runner registration has been deleted from the server,
please re-configure. Runner registrations are automatically deleted for runners that
have not connected to the service recently.
```

The diagnostic log identifies an expired OAuth token and an invalid runner session. The
registration-deleted message above is what the listener reported, not proof of deletion:
a restart successfully created a new session using the existing registration.
The listener exited with code `1` and logged
`Runner listener exit with terminated error, stop the service, no retry needed.` The
supervising LaunchAgent (`~/Library/LaunchAgents/actions.runner.chenders-AnxietyWatch.mac-local.plist`)
has `RunAtLoad` but no `KeepAlive`, so the listener stayed down until it was kickstarted
manually.

Restarting the existing service was sufficient in this case; no re-configuration or reinstall
was required.

## Why "just add KeepAlive" is not sufficient

`bin/RunnerService.js` distinguishes listener exit codes:

| Exit code | Meaning | Service behavior |
|---|---|---|
| `0` | Clean stop | stops, no retry |
| `1` | Terminated error (includes invalid session) | stops, no retry |
| `2` | Retryable error | retries every 5 s, up to 10 consecutive |
| `3`, `4` | Self-update in progress | retries every 5 s, up to 10 consecutive (shared counter with code `2`) |
| `5` | Session conflict | stops, no retry |

When the service stops, the wrapped `runsvc.sh` process exits with status `0`. A naive
`<key>KeepAlive</key><dict><key>SuccessfulExit</key><false/></dict>` would therefore **not**
restart the service for the exit code `1` case above — the outer process exited successfully.

Worse, a `SuccessfulExit=true` style loop would restart for both `0` and `1`, which are
deliberate "do not retry" outcomes, including a genuinely stale registration that a restart
cannot repair.

## Bounded watchdog (review before host installation)

The repository supplies a **separate bounded watchdog**, not a change to runner retry semantics:

- A live `Runner.Listener` **or** `Runner.Worker` anywhere on the host blocks recovery.
- GitHub must return exactly one configured runner with `status="offline"` and boolean
  `busy=false`. Missing fields, ambiguous matches, authentication/network failures, and
  unexpected launchctl/process-probe errors fail closed.
- A loaded but exited runner gets `launchctl kickstart` **without `-k`**. An absent service
  gets `launchctl bootstrap` using its existing, label-checked plist. No runner process is killed.
- Attempts are persisted **before** the recovery command, capped at 3 per rolling 24 hours,
  with a minimum 5-minute cooldown. Future/damaged history fails closed, not budget reset.
- Budget exhaustion or a missing runner plist produces at most one fixed local alert per day.
  Failed individual attempts do not notify endlessly. Dry-run writes nothing, including alerts.

The owner approved preparing this bounded approach. **Host installation is still pending parent
review and is not performed by this PR or CI.** Registration, tokens, credentials, and the
existing runner LaunchAgent are never edited. Existing `gh` authentication must have access to
repository runner status; a user GUI session is required for these LaunchAgents and notifications.

### Preview and install (on the runner Mac, after review)

```bash
scripts/install_runner_watchdog.sh --repo chenders/AnxietyWatch \
  --runner-name mac-local --runner-label actions.runner.chenders-AnxietyWatch.mac-local
# Inspect the dry-run plist first. Add --apply only after host-install approval.
```

The installer reads the existing runner plist, checks its label, and uses Python `plistlib`
for XML escaping (including HOME/log paths). `--runner-plist /absolute/path` can override its
standard LaunchAgents location. `--label` selects a unique watchdog label (default
`com.anxietywatch.runner-watchdog`); it must differ from the runner label.
`--interval-seconds` must be positive (default 300); recovery limits are fixed and not configurable.

Apply copies syntax/hash-verified watchdog source out of the checkout into
`~/Library/Application Support/<watchdog-label>/runner_watchdog.py`. Removing the worktree then
cannot break it. The generated agent uses absolute Python/gh paths, explicit HOME and PATH for
existing gh authentication, private state/log directories (0700), and private source/plist/state
files (0600). No token files are copied. Reinstall after upgrading/removing either executable.
Existing files or loaded labels are refused rather than overwritten. Apply checks use an advisory
state lock; overlapping CLI checks skip. The installer uses its own lock.

### Uninstall / rollback

```bash
# Preview first, then add --apply to remove only the owned watchdog agent/source.
scripts/install_runner_watchdog.sh --uninstall --label com.anxietywatch.runner-watchdog
```

Uninstall verifies the ownership marker and stable source path, unloads **only** that watchdog,
and retains private attempt history/logs. Retaining history prevents reinstall from resetting
recovery limits. Uninstall before reinstalling an updated version. Failed bootstrap rolls back
new watchdog files only; if unloading fails, files are retained for an explicit uninstall.
The runner agent, registration, credentials, and live processes remain untouched.

Logs: `~/Library/Logs/<watchdog-label>/{stdout,stderr}.log`. There is no log rotation in this
bounded implementation; periodically inspect size. Alerts are local only and not proof of delivery.

Pure regression tests (no network/host actions):
`python3 scripts/tests/test_runner_watchdog.py -v`. The hosted
`.github/workflows/runner-watchdog-tests.yml` runs these on Ubuntu, including fork PRs; it neither
uses the self-hosted runner nor deploys/installs anything.

## Runner version and toolchain

The runner is kept current by Actions' built-in self-update (see
`_diag/SelfUpdate-*.log.succeed`). A queued job caused by an offline runner is **not** a
version problem; do not reinstall the runner to clear a queue. Required tools on the Mac are
`swiftlint` (`brew install swiftlint`) and `semgrep`; the workflow verifies both and fails
with an explicit install message if either is missing.
