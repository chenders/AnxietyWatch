# Self-Hosted macOS Runner Operations

The `iOS CI` workflow (`.github/workflows/ios-ci.yml`) runs on the self-hosted runner
`mac-local` (`runs-on: [self-hosted, macOS, xcode]`). When that runner is offline, every iOS
check on every PR sits **queued** and can block a pull request for hours without any failing
test to point at.

This document records how to diagnose and recover that runner, and what was observed on
2026-12-04 when a pull request stalled in the queued state.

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
  `~/Source/actions-runner-anxietywatch/_diag/`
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

### Observed failure mode (2026-12-04)

The listener had exited on 2026-12-02 with:

```
Failed to create a session. The runner registration has been deleted from the server,
please re-configure. Runner registrations are automatically deleted for runners that
have not connected to the service recently.
```

That is an **expired/invalid registration**, reported as listener exit code `1` and logged as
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
| `3`, `4` | Self-update in progress | retries every 5 s |
| `5` | Session conflict | stops, no retry |

When the service stops, the wrapped `runsvc.sh` process exits with status `0`. A naive
`<key>KeepAlive</key><false/><key>SuccessfulExit</key><false/>` would therefore **not**
restart the service for the exit code `1` case above — the outer process exited successfully.

Worse, a `SuccessfulExit=true` style loop would restart for both `0` and `1`, which are
deliberate "do not retry" outcomes, including a genuinely stale registration that a restart
cannot repair.

## Recommended durable fix (host-side, requires owner approval)

Run a **separate bounded watchdog** as its own LaunchAgent rather than modifying the runner
service's retry semantics:

1. If no `Runner.Listener` process exists **and** the runner is not mid-job, start the service.
2. Limit attempts (for example 3 within 24 h) with a cooldown between attempts.
3. If the runner is still offline after the attempts, stop retrying and surface an alert
   instead of looping.

Guardrails — the watchdog must never:

- kill or restart a **running/busy** runner (that would abort an in-flight job),
- change runner registration, tokens, or `.credentials` files, or
- loop indefinitely on an invalid registration.

Detection-only alternative: leave the service untouched and add a scheduled check that alerts
when `mac-local` is `offline`, so the condition is visible instead of silently queuing PRs.

Applying either option edits the Mac's LaunchAgents and is intentionally **not** done by this
repository's automation; it needs explicit owner approval.

## Runner version and toolchain

The runner is kept current by Actions' built-in self-update (see
`_diag/SelfUpdate-*.log.succeed`). A queued job caused by an offline runner is **not** a
version problem; do not reinstall the runner to clear a queue. Required tools on the Mac are
`swiftlint` (`brew install swiftlint`) and `semgrep`; the workflow verifies both and fails
with an explicit install message if either is missing.
