#!/usr/bin/env python3
"""Dry-run by default; install an isolated watchdog without changing the runner."""
from __future__ import annotations

import argparse
import fcntl
import hashlib
import importlib
import os
import plistlib
import re
import shutil
import subprocess
import sys
from pathlib import Path

sys.dont_write_bytecode = True
watchdog = importlib.import_module("runner_watchdog")

DEFAULT_LABEL = "com.anxietywatch.runner-watchdog"
OWNER_KEY = "AnxietyWatchWatchdog"


def parser() -> argparse.ArgumentParser:
    result = argparse.ArgumentParser(description=__doc__)
    result.add_argument("--repo")
    result.add_argument("--runner-name")
    result.add_argument("--runner-label")
    result.add_argument("--runner-plist", type=Path)
    result.add_argument("--label", default=DEFAULT_LABEL)
    result.add_argument("--interval-seconds", type=int, default=300)
    result.add_argument("--apply", action="store_true")
    result.add_argument("--uninstall", action="store_true")
    return result


def owned_plist(path: Path, label: str, script: Path) -> bool:
    if path.is_symlink():
        return False
    with path.open("rb") as stream:
        payload = plistlib.load(stream)
    return (isinstance(payload, dict) and payload.get("Label") == label
            and payload.get(OWNER_KEY) == 1
            and isinstance(payload.get("ProgramArguments"), list)
            and payload["ProgramArguments"][1:2] == [str(script)])


def configuration(args: argparse.Namespace, home: Path) -> tuple[dict, Path, Path, Path]:
    if not re.fullmatch(watchdog.LABEL_PATTERN, args.label):
        raise ValueError("invalid watchdog label")
    stable = home / "Library" / "Application Support" / args.label
    script = stable / "runner_watchdog.py"
    plist = home / "Library" / "LaunchAgents" / f"{args.label}.plist"
    logs = home / "Library" / "Logs" / args.label
    if args.uninstall:
        return {}, plist, stable, logs
    if (not args.repo or not re.fullmatch(watchdog.REPO_PATTERN, args.repo)
            or not args.runner_label or not re.fullmatch(watchdog.LABEL_PATTERN, args.runner_label)
            or args.runner_label == args.label or not args.runner_name or not args.runner_name.strip()
            or any(ord(char) < 32 for char in args.runner_name) or args.interval_seconds <= 0):
        raise ValueError("invalid runner configuration")
    runner_plist = args.runner_plist or home / "Library" / "LaunchAgents" / f"{args.runner_label}.plist"
    if not runner_plist.is_absolute():
        raise ValueError("runner plist must be absolute")
    if runner_plist == plist:
        raise ValueError("watchdog and runner plist must differ")
    watchdog.validate_runner_plist(runner_plist, args.runner_label)
    python = shutil.which("python3")
    gh = shutil.which("gh")
    if not python or not gh:
        raise ValueError("python3 and gh are required")
    python = str(Path(python).absolute())
    gh = str(Path(gh).absolute())
    payload = {
        "Label": args.label,
        OWNER_KEY: 1,
        "ProgramArguments": [python, str(script), "--label", args.runner_label, "--plist", str(runner_plist),
                             "--runner-name", args.runner_name, "--repository", args.repo,
                             "--state-dir", str(stable / "state"), "--gh", gh],
        # gh reads the installing user's existing authentication; never copy credentials.
        "EnvironmentVariables": {"HOME": str(home), "PATH": ":".join(dict.fromkeys(
            [str(Path(gh).parent), str(Path(python).parent), "/usr/bin", "/bin", "/usr/sbin", "/sbin"]))},
        "StartInterval": args.interval_seconds,
        "RunAtLoad": True,
        "StandardOutPath": str(logs / "stdout.log"),
        "StandardErrorPath": str(logs / "stderr.log"),
        "ProcessType": "Background",
    }
    return payload, plist, stable, logs


def private_directory(path: Path) -> None:
    if path.is_symlink():
        raise ValueError("private directory must not be a symlink")
    path.mkdir(mode=0o700, parents=True, exist_ok=True)
    path.chmod(0o700)


def install(args: argparse.Namespace, home: Path) -> int:
    payload, plist, stable, logs = configuration(args, home)
    script = stable / "runner_watchdog.py"
    # Reject existing labels/files instead of overwriting or unloading another agent.
    if plist.exists() and (not args.uninstall or not owned_plist(plist, args.label, script)):
        raise ValueError("existing LaunchAgent refused; uninstall owned watchdog before reinstall")
    if args.uninstall and not plist.exists():
        raise ValueError("owned watchdog plist not found")
    source = Path(__file__).with_name("runner_watchdog.py").read_bytes()
    compile(source, "runner_watchdog.py", "exec")  # no pycache writes
    digest = hashlib.sha256(source).hexdigest()
    encoded = plistlib.dumps(payload)
    plistlib.loads(encoded)
    if not args.apply:
        print(f"DRY RUN: {'uninstall' if args.uninstall else 'install'} watchdog only; zero writes")
        print(f"Watchdog plist: {plist}")
        print(f"Stable watchdog source: {script}")
        print(f"Source SHA256: {digest}")
        if not args.uninstall:
            print(encoded.decode(), end="")
        print("Runner plist and credentials remain unchanged. No launchctl action performed.")
        return 0
    if sys.platform != "darwin":
        raise ValueError("apply requires macOS")
    private_directory(stable)
    with (stable / "install.lock").open("a") as lock:
        os.fchmod(lock.fileno(), 0o600)
        fcntl.flock(lock.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        # Revalidate after acquiring the lock to prevent concurrent CLI installs.
        if args.uninstall:
            if not owned_plist(plist, args.label, script):
                raise ValueError("uninstall ownership changed")
            if watchdog.launchd_registered(args.label):
                result = watchdog.run(["/bin/launchctl", "bootout", f"gui/{os.getuid()}/{args.label}"])
                if result.returncode:
                    raise RuntimeError("watchdog bootout failed; files retained")
            plist.unlink()
            script.unlink(missing_ok=True)
            print("Watchdog removed; private state and logs retained. Runner untouched.")
            return 0
        if plist.exists() or script.exists() or watchdog.launchd_registered(args.label):
            raise ValueError("existing watchdog path or loaded label refused")
        private_directory(stable / "state")
        private_directory(logs)
        plist.parent.mkdir(parents=True, exist_ok=True)
        watchdog.write_private(script, source.decode())
        if hashlib.sha256(script.read_bytes()).hexdigest() != digest:
            script.unlink()
            raise RuntimeError("copied source verification failed")
        # Syntax/hash verified before loading. Roll back only this newly created agent/files.
        try:
            watchdog.write_private(plist, encoded.decode())
            result = watchdog.run(["/bin/launchctl", "bootstrap", f"gui/{os.getuid()}", str(plist)])
            if result.returncode:
                raise RuntimeError("watchdog bootstrap failed")
        except (OSError, RuntimeError, subprocess.SubprocessError):
            # A failed/timeout bootstrap may have registered this exact new job.
            try:
                if watchdog.launchd_registered(args.label):
                    result = watchdog.run(["/bin/launchctl", "bootout", f"gui/{os.getuid()}/{args.label}"])
                    if result.returncode:
                        raise RuntimeError("rollback bootout failed")
            except (OSError, RuntimeError, subprocess.SubprocessError):
                print("Rollback incomplete; owned watchdog files retained for --uninstall.", file=sys.stderr)
                raise
            plist.unlink(missing_ok=True)
            script.unlink(missing_ok=True)
            raise
    print("Watchdog installed; checks bounded to 3 attempts per rolling 24h, 5min cooldown. Runner untouched.")
    return 0


def main(argv: list[str] | None = None) -> int:
    args = parser().parse_args(argv)
    try:
        return install(args, Path.home())
    except (OSError, ValueError, RuntimeError, SyntaxError, subprocess.SubprocessError, plistlib.InvalidFileException):
        print("Watchdog installer failed safely; verify configuration and owned LaunchAgent state.", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
