#!/usr/bin/env python3
"""Pure policy/installer regressions: no host launchctl, API, or notifications."""
from __future__ import annotations

import contextlib
import fcntl
import importlib
import io
import json
import os
import plistlib
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
installer = importlib.import_module("install_runner_watchdog")
watchdog = importlib.import_module("runner_watchdog")

NOW = 200000


def completed(code=0, output=""):
    return subprocess.CompletedProcess([], code, output, "")


class WatchdogTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.plist = self.root / "runner.plist"
        self.plist.write_bytes(plistlib.dumps({"Label": "test.runner"}))
        self.state = self.root / "state"
        self.state.mkdir()
        self.history = self.state / "attempts.txt"
        self.args = ["--label", "test.runner", "--plist", str(self.plist), "--runner-name", "test",
                     "--repository", "test/repo", "--state-dir", str(self.state), "--gh", "/fake/gh",
                     "--wait-seconds", "1"]

    def exercise(self, *, registered=False, process: bool | list[bool] = False, remote=("offline", False), stamps=(),
                 dry=False, command_error=None):
        self.history.write_text("".join(f"{stamp}\n" for stamp in stamps))
        before = {str(path): path.read_bytes() for path in self.root.rglob("*") if path.is_file()}
        with (patch.object(watchdog, "launchd_registered", return_value=registered),
              patch.object(watchdog, "local_process_running", side_effect=process if isinstance(process, list)
                           else None, return_value=process),
              patch.object(watchdog, "remote_runner_state", return_value=remote),
              patch.object(watchdog.time, "time", return_value=NOW),
              patch.object(watchdog.time, "monotonic", side_effect=[0, 2]),
              patch.object(watchdog, "run", return_value=completed(), side_effect=command_error) as command,
              contextlib.redirect_stdout(io.StringIO())):
            rc = watchdog.main(self.args + (["--dry-run"] if dry else []))
        if dry:
            after = {str(path): path.read_bytes() for path in self.root.rglob("*") if path.is_file()}
            self.assertEqual(before, after)
        return rc, command.call_args_list

    def test_loaded_exited_kickstart_without_k(self):
        rc, calls = self.exercise(registered=True)
        self.assertEqual(rc, 2)
        self.assertEqual(calls[0].args[0], ["/bin/launchctl", "kickstart", f"gui/{os.getuid()}/test.runner"])
        self.assertEqual(self.history.read_text(), f"{NOW}\n")

    def test_missing_service_bootstrap(self):
        _, calls = self.exercise()
        self.assertEqual(calls[0].args[0][1], "bootstrap")

    def test_listener_worker_and_race_skip(self):
        for registered in (True, False):
            for processes in (True, [False, True]):
                with self.subTest(registered=registered, processes=processes):
                    rc, calls = self.exercise(registered=registered, process=processes)
                    self.assertEqual((rc, calls), (0, []))
                    self.assertEqual(self.history.read_text(), "")

    def test_busy_online_unknown_skip(self):
        for remote in (("offline", True), ("online", False), None):
            _, calls = self.exercise(remote=remote)
            self.assertEqual(calls, [])

    def test_cooldown_and_rolling_budget(self):
        for stamps, expected in (([NOW - 1], 0), ([NOW - 1000] * 3, 3)):
            rc, calls = self.exercise(stamps=stamps)
            self.assertEqual(rc, expected)
            self.assertTrue(all(call.args[0][0] == "/usr/bin/osascript" for call in calls))
        rc, calls = self.exercise(stamps=[NOW - watchdog.WINDOW] * 3)
        self.assertEqual(rc, 2)
        self.assertEqual(calls[0].args[0][1], "bootstrap")
        self.assertEqual(self.history.read_text(), f"{NOW}\n")

    def test_future_history_fails_closed(self):
        rc, calls = self.exercise(stamps=[NOW + 1])
        self.assertEqual((rc, calls), (2, []))

    def test_future_alert_fails_closed(self):
        (self.state / "alerted.txt").write_text(str(NOW + 1))
        rc, calls = self.exercise(stamps=[NOW - 1000] * 3)
        self.assertEqual((rc, calls), (2, []))

    def test_alert_once_daily_not_each_check(self):
        self.exercise(stamps=[NOW - 1000] * 3)
        rc, calls = self.exercise(stamps=[NOW - 1000] * 3)
        self.assertEqual((rc, calls), (3, []))

    def test_dry_run_zero_writes_including_exhaustion_and_absence(self):
        for stamps in ((), [NOW - 1000] * 3):
            _, calls = self.exercise(stamps=stamps, dry=True)
            self.assertEqual(calls, [])
        self.plist.unlink()
        _, calls = self.exercise(dry=True)
        self.assertEqual(calls, [])
        self.history.unlink()
        self.state.rmdir()
        with (patch.object(watchdog, "local_process_running", return_value=False),
              contextlib.redirect_stdout(io.StringIO())):
            watchdog.main(self.args + ["--dry-run"])
        self.assertFalse(self.state.exists())

    def test_attempt_persisted_before_timeout(self):
        def fail(command):
            self.assertEqual(self.history.read_text(), f"{NOW}\n")
            raise subprocess.TimeoutExpired(command, 15)
        rc, _ = self.exercise(command_error=fail)
        self.assertEqual(rc, 2)
        self.assertEqual(self.history.stat().st_mode & 0o777, 0o600)
        self.assertEqual(self.state.stat().st_mode & 0o777, 0o700)

    def test_lock_rejects_concurrent_apply(self):
        with (self.state / "check.lock").open("w") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            with patch.object(watchdog, "check") as check:
                self.assertEqual(watchdog.main(self.args), 0)
                check.assert_not_called()

    def test_local_process_probe_return_codes_and_command(self):
        # The probe's real return-code mapping is the entire live-process guard:
        # an inverted or unconditional result would still satisfy mocked policy tests.
        for code, expected in ((0, True), (1, False)):
            with patch.object(watchdog, "run", return_value=completed(code)) as command:
                self.assertIs(watchdog.local_process_running(), expected)
                self.assertEqual(command.call_args.args[0], ["/usr/bin/pgrep", "-f", r"Runner[.](Listener|Worker)"])
        for code in (2, 3, 113):
            with (patch.object(watchdog, "run", return_value=completed(code)),
                  self.assertRaises(RuntimeError)):
                watchdog.local_process_running()

    def test_instance_lock_and_pid_helpers_are_non_destructive(self):
        with patch.object(watchdog, "run", return_value=completed(output="self\npeer\n")):
            self.assertTrue(watchdog.instance_lock_held())
        with patch.object(watchdog, "run", return_value=completed(output="self\n")):
            self.assertFalse(watchdog.instance_lock_held())
        for code, expected in ((0, True), (1, False)):
            with patch.object(watchdog, "run", return_value=completed(code)):
                self.assertIs(watchdog.pid_alive(code + 100), expected)
        for code in (2, 3):
            with (patch.object(watchdog, "run", return_value=completed(code)),
                  self.assertRaises(RuntimeError)):
                watchdog.pid_alive(code + 100)

    def test_remote_strict_types_missing_fields_and_pagination(self):
        good = {"name": "test", "status": "offline", "busy": False}
        invalid = [[], {}, [{"runners": []}], [{"runners": [good, good]}],
                   [{"runners": [{"name": "test", "status": "offline"}]}],
                   [{"runners": [{**good, "busy": "false"}]}],
                   [{"runners": [{**good, "busy": 0}]}],
                   [{"runners": [{**good, "status": "unknown"}]}], [{"runners": [None]}]]
        for payload in invalid:
            with patch.object(watchdog, "run", return_value=completed(output=json.dumps(payload))):
                self.assertIsNone(watchdog.remote_runner_state("test/repo", "test", "/fake/gh"))
        payload = [{"runners": [{"name": "other"}]}, {"runners": [good]}]
        with patch.object(watchdog, "run", return_value=completed(output=json.dumps(payload))):
            self.assertEqual(watchdog.remote_runner_state("test/repo", "test", "/fake/gh"), ("offline", False))
        for result in (completed(1), completed(output="invalid json")):
            with patch.object(watchdog, "run", return_value=result):
                self.assertIsNone(watchdog.remote_runner_state("test/repo", "test", "/fake/gh"))

    def test_local_probe_errors_fail_closed(self):
        with patch.object(watchdog, "run", return_value=completed(2)):
            with self.assertRaises(RuntimeError):
                watchdog.local_process_running()
            with self.assertRaises(RuntimeError):
                watchdog.launchd_registered("test.runner")
        with patch.object(watchdog, "run", return_value=completed(113)):
            self.assertFalse(watchdog.launchd_registered("test.runner"))

    def test_invalid_config_and_malformed_history(self):
        for option, value in (("--repository", "invalid"), ("--label", "../bad"), ("--wait-seconds", "0")):
            args = self.args.copy()
            args[args.index(option) + 1] = value
            self.assertEqual(watchdog.main(args), 1)
        self.history.write_text("bad\n")
        self.assertEqual(watchdog.main(self.args), 2)


class InstallerTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.home = Path(self.temp.name) / "home & <test>"
        self.home.mkdir()
        self.runner = self.home / "runner.plist"
        self.runner.write_bytes(plistlib.dumps({"Label": "test.runner"}))
        self.args = installer.parser().parse_args(
            ["--repo", "test/repo", "--runner-name", 'test & <"runner">',
             "--runner-label", "test.runner", "--runner-plist", str(self.runner)])

    def exercise(self, *, codes=(0,), registered=False):
        with (patch.object(installer.shutil, "which", side_effect=lambda name: f"/fake/{name}"),
              patch.object(installer.sys, "platform", "darwin"),
              patch.object(watchdog, "launchd_registered", return_value=registered),
              patch.object(watchdog, "run", side_effect=[completed(code) for code in codes]) as run,
              contextlib.redirect_stdout(io.StringIO()) as output):
            result = installer.install(self.args, self.home)
            return result, run.call_args_list, output.getvalue()

    def test_plist_escaped_stable_paths_and_dry_run_no_writes(self):
        before = list(self.home.rglob("*"))
        result, calls, output = self.exercise()
        self.assertEqual((result, calls), (0, []))
        self.assertEqual(before, list(self.home.rglob("*")))
        xml = output[output.index("<?xml"):output.index("Runner plist and credentials")]
        payload = plistlib.loads(xml.encode())
        self.assertEqual(payload["EnvironmentVariables"]["HOME"], str(self.home))
        self.assertEqual(payload["ProgramArguments"][7], self.args.runner_name)
        self.assertIn("Application Support", payload["ProgramArguments"][1])
        self.assertEqual(payload["ProgramArguments"][0], "/fake/python3")
        self.assertEqual(payload["ProgramArguments"][-1], "/fake/gh")
        self.assertNotIn("KeepAlive", payload)

    def test_apply_hash_permissions_and_uninstall_preserves_runner_state(self):
        original = self.runner.read_bytes()
        self.args.apply = True
        _, calls, _ = self.exercise()
        self.assertEqual(calls[0].args[0][1], "bootstrap")
        _, plist, stable, logs = installer.configuration(self.args, self.home)
        self.assertEqual((stable / "runner_watchdog.py").read_bytes(),
                         (Path(__file__).resolve().parents[1] / "runner_watchdog.py").read_bytes())
        for path in (plist, stable / "runner_watchdog.py"):
            self.assertEqual(path.stat().st_mode & 0o777, 0o600)
        for path in (stable, stable / "state", logs):
            self.assertEqual(path.stat().st_mode & 0o777, 0o700)
        (stable / "state" / "attempts.txt").write_text("123\n")
        self.args.uninstall = True
        _, calls, _ = self.exercise(registered=True)
        self.assertEqual(calls[0].args[0][1], "bootout")
        self.assertFalse(plist.exists())
        self.assertTrue((stable / "state" / "attempts.txt").exists())
        self.assertEqual(self.runner.read_bytes(), original)

    def test_unrelated_plist_or_loaded_label_refused(self):
        _, plist, _, _ = installer.configuration(self.args, self.home)
        plist.parent.mkdir(parents=True)
        plist.write_bytes(plistlib.dumps({"Label": self.args.label}))
        with self.assertRaises(ValueError):
            self.exercise()
        self.args.uninstall = True
        with self.assertRaises(ValueError):
            self.exercise()
        plist.unlink()
        self.args.uninstall = False
        self.args.apply = True
        with self.assertRaises(ValueError):
            self.exercise(registered=True)

    def test_bootstrap_failure_rolls_back_own_files(self):
        self.args.apply = True
        with self.assertRaises(RuntimeError):
            self.exercise(codes=(1,))
        _, plist, stable, _ = installer.configuration(self.args, self.home)
        self.assertFalse(plist.exists())
        self.assertFalse((stable / "runner_watchdog.py").exists())
        self.assertTrue(self.runner.exists())

    def test_cli_dry_run_does_not_write_bytecode(self):
        source_dir = self.home / "checkout"
        source_dir.mkdir()
        for name in ("runner_watchdog.py", "install_runner_watchdog.py"):
            source = Path(__file__).resolve().parents[1] / name
            (source_dir / name).write_bytes(source.read_bytes())
        environment = dict(os.environ, HOME=str(self.home))
        # Only dependency discovery uses PATH; the dry-run must never execute gh/launchctl.
        executable = source_dir / "gh"
        executable.write_text("#!/bin/sh\nexit 99\n")
        executable.chmod(0o700)
        environment["PATH"] = f"{source_dir}{os.pathsep}{environment.get('PATH', '')}"
        before = list(self.home.rglob("*"))
        result = subprocess.run(
            [sys.executable, str(source_dir / "install_runner_watchdog.py"), "--repo", "test/repo",
             "--runner-name", "test", "--runner-label", "test.runner", "--runner-plist", str(self.runner)],
            env=environment, capture_output=True, text=True, check=False, timeout=10)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(before, list(self.home.rglob("*")))
        self.assertIn("zero writes", result.stdout)

    def test_uninstall_dry_run_retains_all_files(self):
        self.args.apply = True
        self.exercise()
        self.args.uninstall = True
        self.args.apply = False
        before = {str(path): path.read_bytes() for path in self.home.rglob("*") if path.is_file()}
        _, calls, _ = self.exercise()
        after = {str(path): path.read_bytes() for path in self.home.rglob("*") if path.is_file()}
        self.assertEqual(before, after)
        self.assertEqual(calls, [])

    def test_bootstrap_failure_after_registration_unloads_only_watchdog(self):
        self.args.apply = True
        with (patch.object(installer.shutil, "which", side_effect=lambda name: f"/fake/{name}"),
              patch.object(installer.sys, "platform", "darwin"),
              patch.object(watchdog, "launchd_registered", side_effect=[False, True]),
              patch.object(watchdog, "run", side_effect=[completed(1), completed(0)]) as run,
              self.assertRaises(RuntimeError)):
            installer.install(self.args, self.home)
        self.assertEqual(run.call_args_list[1].args[0],
                         ["/bin/launchctl", "bootout", f"gui/{os.getuid()}/{self.args.label}"])
        self.assertTrue(self.runner.exists())

    def test_config_validation(self):
        for field, value in (("repo", "bad"), ("label", "../bad"), ("runner_label", self.args.label),
                             ("interval_seconds", 0), ("runner_name", "")):
            previous = getattr(self.args, field)
            setattr(self.args, field, value)
            with self.assertRaises(ValueError):
                installer.configuration(self.args, self.home)
            setattr(self.args, field, previous)


if __name__ == "__main__":
    unittest.main()
