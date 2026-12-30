"""Exercise startup in an isolated folder without launching a server or using real tokens."""

import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path


class LauncherTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        shutil.copyfile(Path(__file__).resolve().parents[1] / "run.sh", self.root / "run.sh")
        self.bin = self.root / "bin"
        self.bin.mkdir()
        self.command(self.bin / "curl", 'exit "${TEST_SERVER_RUNNING:-1}"')
        self.command(self.bin / "open", "exit 0")
        self.command(self.bin / "sleep", "exit 0")
        self.command(self.root / ".venv/bin/python", '''
if [[ -n "${UPSTOX_ACCESS_TOKEN:-}" ]]; then
  echo "APP: token available"
else
  echo "APP: no token"
fi''')

    @staticmethod
    def command(path, body):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("#!/bin/bash\n" + body + "\n")
        path.chmod(0o700)

    def run_launcher(self, *args, token=None, running=False, stdin=""):
        env = {**os.environ, "PATH": str(self.bin) + os.pathsep + os.defpath,
               "TEST_SERVER_RUNNING": "0" if running else "1"}
        env.pop("UPSTOX_ACCESS_TOKEN", None)
        if token is not None:
            env["UPSTOX_ACCESS_TOKEN"] = token
        return subprocess.run(["/bin/bash", str(self.root / "run.sh"), *args],
                              env=env, input=stdin, text=True, capture_output=True, timeout=5)

    def test_both_spellings_read_a_token_and_pass_it_to_the_server_without_printing_it(self):
        for option in ("--upstox", "--upstock"):
            with self.subTest(option=option):
                result = self.run_launcher(option, stdin="example-not-a-real-token\n")
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertIn("APP: token available", result.stdout)
                self.assertNotIn("example-not-a-real-token", result.stdout + result.stderr)

    def test_existing_environment_token_does_not_require_another_prompt(self):
        result = self.run_launcher("--upstock", token="example-existing-token")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("Using UPSTOX_ACCESS_TOKEN from this shell.", result.stdout)
        self.assertIn("APP: token available", result.stdout)
        self.assertNotIn("example-existing-token", result.stdout + result.stderr)

    def test_missing_input_does_not_launch_without_the_requested_token(self):
        for stdin in ("", "\n"):
            result = self.run_launcher("--upstox", stdin=stdin)
            self.assertNotEqual(result.returncode, 0)
            self.assertNotIn("APP:", result.stdout)

    def test_running_server_is_left_alone_and_restart_instructions_are_shown(self):
        for option in ("--upstox", "--upstock"):
            result = self.run_launcher(option, running=True)
            self.assertEqual(result.returncode, 1)
            self.assertIn("Ctrl+C", result.stdout)
            self.assertNotIn("APP:", result.stdout)

    def test_unknown_or_extra_arguments_fail_and_help_does_not_launch(self):
        for args in (("--typo",), ("--upstox", "extra")):
            result = self.run_launcher(*args)
            self.assertEqual(result.returncode, 2)
            self.assertIn("Usage:", result.stderr)
            self.assertNotIn("APP:", result.stdout)
        result = self.run_launcher("--help")
        self.assertEqual(result.returncode, 0)
        self.assertIn("Usage:", result.stdout)
        self.assertNotIn("APP:", result.stdout)

    def test_normal_start_and_open_existing_server_still_work(self):
        self.assertIn("APP: no token", self.run_launcher().stdout)
        result = self.run_launcher(running=True)
        self.assertEqual(result.returncode, 0)
        self.assertIn("Already running:", result.stdout)
        self.assertNotIn("APP:", result.stdout)
