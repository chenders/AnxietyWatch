#!/usr/bin/env python3
"""Bounded macOS runner recovery; never kill processes or change credentials."""
from __future__ import annotations

import argparse
import fcntl
import json
import os
import plistlib
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path

WINDOW = 86400
COOLDOWN = 300
MAX_ATTEMPTS = 3
ALERT = "Runner offline; automatic recovery stopped. Manual attention required."
LABEL_PATTERN = r"[A-Za-z0-9][A-Za-z0-9_.-]*"
REPO_PATTERN = r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+"


def run(command: list[str], timeout: int = 15) -> subprocess.CompletedProcess[str]:
    return subprocess.run(command, check=False, capture_output=True, text=True, timeout=timeout)


def log(message: str) -> None:
    print(f"{time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime())} runner-watchdog: {message}")


def local_process_running() -> bool:
    # Global guard is deliberately conservative, including workers from other runners.
    result = run(["/usr/bin/pgrep", "-f", r"Runner[.](Listener|Worker)"])
    if result.returncode not in (0, 1):
        raise RuntimeError("process check unavailable")
    return result.returncode == 0


def instance_lock_held() -> bool:
    """True when another copy of this watchdog already holds the state lock.

    Not currently called by check(); retained as a documented, non-destructive probe
    for operators and future use. It never signals a process.
    """
    result = run(["/usr/bin/pgrep", "-f", r"runner_watchdog[.]py"])
    if result.returncode not in (0, 1):
        raise RuntimeError("instance check unavailable")
    # The calling process matches its own command line; a peer adds a second match.
    return len(result.stdout.splitlines()) >= 2


def pid_alive(pid: int) -> bool:
    """Probe a PID without delivering any signal.

    Not currently called by check(); retained as a documented, non-destructive probe
    for operators and future use.
    """
    result = run(["/bin/kill", "-0", str(pid)])
    if result.returncode not in (0, 1):
        raise RuntimeError("pid probe unavailable")
    return result.returncode == 0


def launchd_registered(label: str) -> bool:
    result = run(["/bin/launchctl", "print", f"gui/{os.getuid()}/{label}"])
    # launchctl uses ESRCH (113) for an absent GUI service. Other failures are not absence.
    if result.returncode not in (0, 113):
        raise RuntimeError("launchd check unavailable")
    return result.returncode == 0


def remote_runner_state(repository: str, name: str, gh: str) -> tuple[str, bool] | None:
    """Require exactly one named runner with explicit, correctly typed status/busy."""
    result = run([gh, "api", f"repos/{repository}/actions/runners", "--paginate", "--slurp"], timeout=30)
    if result.returncode:
        return None
    try:
        pages = json.loads(result.stdout)
        if not isinstance(pages, list) or not pages:
            return None
        matches = []
        for page in pages:
            if not isinstance(page, dict) or not isinstance(page.get("runners"), list):
                return None
            for item in page["runners"]:
                if not isinstance(item, dict):
                    return None
                if item.get("name") == name:
                    matches.append(item)
        if len(matches) != 1:
            return None
        item = matches[0]
        if item.get("status") not in ("online", "offline") or type(item.get("busy")) is not bool:
            return None
        return item["status"], item["busy"]
    except (ValueError, TypeError):
        return None


def load_attempts(path: Path, now: int) -> list[int]:
    try:
        stamps = [int(line) for line in path.read_text().splitlines() if line.strip()]
    except FileNotFoundError:
        return []
    if any(stamp < 0 or stamp > now for stamp in stamps):
        raise RuntimeError("invalid or future attempt timestamp")
    return sorted(stamp for stamp in stamps if now - stamp < WINDOW)


def write_private(path: Path, content: str) -> None:
    temporary = path.with_suffix(".tmp")
    # The containing directory is private and the apply invocation holds its lock.
    descriptor = os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(descriptor, "w") as stream:
        os.fchmod(stream.fileno(), 0o600)
        stream.write(content)
    temporary.replace(path)


def alert_once(path: Path, now: int, dry_run: bool) -> None:
    if path.exists():
        previous = int(path.read_text().strip())
        if previous < 0 or previous > now:
            raise RuntimeError("invalid or future alert timestamp")
        if now - previous < WINDOW:
            return
    if dry_run:
        log("DRY RUN: would send fixed local alert (no state writes)")
        return
    write_private(path, f"{now}\n")
    run(["/usr/bin/osascript", "-e",
         f'display notification "{ALERT}" with title "GitHub runner watchdog"'], timeout=10)


def validate_runner_plist(path: Path, label: str) -> None:
    with path.open("rb") as stream:
        payload = plistlib.load(stream)
    if not isinstance(payload, dict) or payload.get("Label") != label:
        raise ValueError("runner plist label mismatch")


def parser() -> argparse.ArgumentParser:
    result = argparse.ArgumentParser(description=__doc__)
    result.add_argument("--label", required=True)
    result.add_argument("--plist", required=True, type=Path)
    result.add_argument("--runner-name", required=True)
    result.add_argument("--repository", required=True)
    result.add_argument("--state-dir", required=True, type=Path)
    result.add_argument("--gh", default=shutil.which("gh"))
    result.add_argument("--wait-seconds", type=int, default=90)
    result.add_argument("--dry-run", action="store_true")
    return result


def check(args: argparse.Namespace) -> int:
    now = int(time.time())
    attempts_path = args.state_dir / "attempts.txt"
    alert_path = args.state_dir / "alerted.txt"
    attempts = load_attempts(attempts_path, now)
    if local_process_running():
        log("live listener or worker exists; leaving it untouched")
        return 0
    if not args.plist.is_file():
        log("runner plist absent; automatic recovery stopped")
        alert_once(alert_path, now, args.dry_run)
        return 2
    validate_runner_plist(args.plist, args.label)
    registered = launchd_registered(args.label)
    state = remote_runner_state(args.repository, args.runner_name, args.gh)
    if state is None:
        log("GitHub status unavailable or ambiguous; refusing recovery")
        return 2
    if state != ("offline", False):
        log("GitHub runner is online or busy; leaving it untouched")
        return 0
    if len(attempts) >= MAX_ATTEMPTS:
        log("rolling recovery budget exhausted; automatic recovery stopped")
        alert_once(alert_path, now, args.dry_run)
        return 3
    if attempts and now - attempts[-1] < COOLDOWN:
        log("recovery cooldown active")
        return 0
    action = "kickstart" if registered else "bootstrap"
    if args.dry_run:
        log(f"DRY RUN: would {action} runner, attempt {len(attempts) + 1}/{MAX_ATTEMPTS}")
        return 0
    # Recheck immediately before recording/acting; never signal a live process.
    if local_process_running():
        log("local process appeared; refusing recovery")
        return 0
    now = int(time.time())
    if attempts and now - attempts[-1] < COOLDOWN:
        log("clock changed or cooldown active; refusing recovery")
        return 0
    attempts.append(now)
    write_private(attempts_path, "".join(f"{stamp}\n" for stamp in attempts))
    command = (["/bin/launchctl", "kickstart", f"gui/{os.getuid()}/{args.label}"] if registered else
               ["/bin/launchctl", "bootstrap", f"gui/{os.getuid()}", str(args.plist)])
    # No -k: a loaded/exited job starts, but a running job is never killed/restarted.
    result = run(command)
    log(f"recovery attempt {len(attempts)}/{MAX_ATTEMPTS}: " + ("requested" if not result.returncode else "failed"))
    deadline = time.monotonic() + args.wait_seconds
    while time.monotonic() < deadline:
        time.sleep(min(5, max(0, deadline - time.monotonic())))
        recovered = remote_runner_state(args.repository, args.runner_name, args.gh)
        if recovered and (recovered[0] == "online" or recovered[1] is True):
            log("runner online or busy after recovery; leaving it untouched")
            return 0
    log("runner not confirmed online; next check remains bounded by cooldown and budget")
    return 2


def main(argv: list[str] | None = None) -> int:
    args = parser().parse_args(argv)
    if (not re.fullmatch(LABEL_PATTERN, args.label) or not re.fullmatch(REPO_PATTERN, args.repository)
            or not args.runner_name.strip() or any(ord(char) < 32 for char in args.runner_name)
            or args.wait_seconds <= 0 or not args.gh or not Path(args.gh).is_absolute()
            or not args.state_dir.is_absolute() or not args.plist.is_absolute()):
        log("invalid configuration")
        return 1
    try:
        if args.state_dir.is_symlink():
            raise RuntimeError("state directory must not be a symlink")
        if args.dry_run:
            return check(args)  # No mkdir, lock, history, or notification writes.
        args.state_dir.mkdir(mode=0o700, parents=True, exist_ok=True)
        args.state_dir.chmod(0o700)
        with (args.state_dir / "check.lock").open("a") as lock:
            os.fchmod(lock.fileno(), 0o600)
            try:
                fcntl.flock(lock.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                log("another watchdog check owns the state lock; skipping")
                return 0
            return check(args)
    except (OSError, ValueError, RuntimeError, subprocess.SubprocessError, plistlib.InvalidFileException):
        # Never emit command output, credentials, configuration values, or tracebacks.
        log("check failed safely; manual attention may be required")
        return 2


if __name__ == "__main__":
    sys.exit(main())
