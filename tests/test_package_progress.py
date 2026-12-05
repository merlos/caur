"""Package-add display tests using fake tools and pseudo-terminals, never Docker/GitHub."""
import fcntl
import json
import os
from pathlib import Path
import pty
import select
import signal
import struct
import subprocess
import tempfile
import termios
import time
import unittest

ROOT = Path(__file__).resolve().parents[1]
BINARY = Path(os.environ.get("CAUR_TEST_BINARY", ROOT / "target/debug/caur")).resolve()

FAKE = r'''
import json, os, pathlib, signal, sys, time
tool = pathlib.Path(sys.argv[0]).name
args = sys.argv[1:]
if tool == "git":
    if args == ["rev-parse", "--git-common-dir"]:
        print(str(pathlib.Path(os.environ["FIXTURE_ROOT"]) / ".git"))
    elif args == ["branch", "--show-current"]:
        print("main")
    elif args in (["rev-parse", "FETCH_HEAD"], ["rev-parse", "HEAD"]):
        print("a" * 40)
    elif args == ["remote", "get-url", "origin"]:
        print("https://github.com/owner/repo")
    elif args == ["rev-parse", "--show-toplevel"]:
        print(os.getcwd())
    elif args[0] == "clone":
        if os.environ.get("FIXTURE_REVIEW"):
            checkout = pathlib.Path(args[-1])
            checkout.mkdir()
            (checkout / "PKGBUILD").write_text(
                'pkgname=fixture\npkgver=1\npkgrel=1\n'
                'source=("https://example.org/$pkgver.tar.gz")\n')
        elif os.environ.get("FIXTURE_WAIT"):
            def cancel(signum, frame):
                pathlib.Path(os.environ["FIXTURE_CLEANUP"]).write_text("cleaned")
                sys.exit(1)
            signal.signal(signal.SIGINT, cancel)
            print("waiting-for-cancellation", file=sys.stderr, flush=True)
            time.sleep(30)
        else:
            for index in range(20):
                print(f"clone-detail-{index}", file=sys.stderr, flush=True)
            print(os.environ["FIXTURE_TOKEN"], file=sys.stderr, flush=True)
            print("\x1b[2J", file=sys.stderr, flush=True)
            sys.exit(1)
elif tool == "gh":
    if args[:2] == ["auth", "status"]:
        print("credential-operation-hidden", file=sys.stderr)
        if os.environ.get("FIXTURE_AUTH_FAIL"):
            sys.exit(1)
    elif "/commits/" in args[1]:
        print(json.dumps({"sha": "a" * 40}))
    elif args == ["api", "repos/owner/repo/pages"]:
        print(json.dumps({"html_url": "https://owner.github.io/repo"}))
    else:
        print(json.dumps({"private": False, "default_branch": "main", "full_name": "owner/repo"}))
elif tool == "python3":
    print("Inspecting fixture metadata...", file=sys.stderr, flush=True)
    print(json.dumps({"srcinfo": "pkgbase = fixture\npkgname = fixture\n"
        "pkgver = 1\npkgrel = 1\npkgdesc = Fixture\narch = any\nlicense = MIT\n"
        "source = https://example.org/1.tar.gz\nsha256sums = " + "a" * 64 + "\n"}))
'''


@unittest.skipUnless(BINARY.exists(), "build caur first")
class PackageProgress(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="caur-progress-")
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        (self.root / ".git").mkdir()
        tools = self.root / "tools"
        tools.mkdir()
        for name in ("git", "gh", "docker", "python3"):
            path = tools / name
            path.write_text("#!/usr/bin/python3\n" + FAKE)
            path.chmod(0o755)
        (self.root / ".caur.yaml").write_text(
            "schema_version: 1\ntemplate_version: 1.1.0\n"
            "created_by: 1.0.0\nlast_upgraded_by: 1.0.0\n")
        (self.root / "repository.yaml").write_text(
            "schema_version: 1\n"
            "github:\n  owner: owner\n  repository: repo\n  default_branch: main\n"
            "  pages_url: https://owner.github.io/repo\n"
            "repository:\n  database_name: repo\n  architecture: x86_64\n"
            "updates:\n  schedule: '17 4 * * *'\n"
            "retention:\n  versions_per_package: 2\n  warning_budget_bytes: 1073741824\n"
            "signing:\n  fingerprint: '" + "A" * 40 + "'\n"
            "  public_key_file: repository-signing-key.asc\n")
        self.env = dict(os.environ, PATH=str(tools), TERM="xterm-256color",
                        FIXTURE_TOKEN="fixture-sensitive-value", CAUR_VERBOSE="1",
                        FIXTURE_ROOT=str(self.root))
        self.env.pop("CI", None)

    def command(self, verbose=False):
        return [str(BINARY), "package", "add", "owner/source"] + (["--verbose"] if verbose else [])

    def test_redirected_default_is_safe_and_verbose_is_explicit(self):
        for verbose in (False, True):
            result = subprocess.run(self.command(verbose), cwd=self.root, env=self.env,
                                    capture_output=True, text=True, timeout=10)
            self.assertNotEqual(result.returncode, 0)
            output = result.stdout + result.stderr
            self.assertIn("Cloning owner/source", output)
            self.assertEqual("clone-detail-19" in output, verbose)
            self.assertNotIn("fixture-sensitive-value", output)
            self.assertNotIn("credential-operation-hidden", output)
            self.assertNotIn("\x1b", output)

    def test_authentication_diagnostics_are_hidden_even_when_verbose(self):
        self.env["FIXTURE_AUTH_FAIL"] = "1"
        result = subprocess.run(self.command(True), cwd=self.root, env=self.env,
                                capture_output=True, text=True, timeout=10)
        self.assertIn("GitHub authentication failed", result.stderr)
        self.assertNotIn("credential-operation-hidden", result.stderr)

    def terminal_run(self, *, verbose=True, cancel=False, review=False,
                     term="xterm-256color", args=None):
        master, slave = pty.openpty()
        self.addCleanup(os.close, master)
        self.addCleanup(os.close, slave)
        fcntl.ioctl(slave, termios.TIOCSWINSZ, struct.pack("HHHH", 24, 100, 0, 0))
        env = dict(self.env, TERM=term, NO_COLOR="1")
        command = [str(BINARY), *args] if args is not None else self.command(verbose)
        process = subprocess.Popen(command, cwd=self.root, env=env,
                                   stdin=slave, stdout=slave, stderr=slave)
        self.addCleanup(lambda: process.kill() if process.poll() is None else None)
        output = bytearray()
        deadline = time.monotonic() + 10
        sent = False
        answered = False
        while time.monotonic() < deadline:
            if select.select([master], [], [], 0.05)[0]:
                output.extend(os.read(master, 65536))
            if cancel and not sent and b"waiting-for-cancellation" in output:
                process.send_signal(signal.SIGTERM)
                sent = True
            if review and not answered and b"Continue? [y/N]" in output:
                os.write(master, b"n\n")
                answered = True
            if process.poll() is not None:
                while select.select([master], [], [], 0)[0]:
                    output.extend(os.read(master, 65536))
                break
        else:
            self.fail("package display fixture timed out")
        return output.decode(), sent

    def test_terminal_reuses_five_rows_and_retains_failure_diagnostics(self):
        output, _ = self.terminal_run()
        redraw = "\x1b[1A\r\x1b[2K"
        self.assertGreater(output.count(redraw), 20)
        # Every redraw moves back exactly five rows; it never appends log rows.
        for part in output.split(redraw * 5)[1:-1]:
            self.assertEqual(part.count("\n"), 5)
        self.assertIn("clone-detail-19", output)
        self.assertNotIn("fixture-sensitive-value", output)
        self.assertNotIn("\x1b[2J", output)
        self.assertNotIn("credential-operation-hidden", output)
        self.assertTrue(output.endswith("see diagnostics above\r\n"), output[-200:])
        # High-level announcements are ordinary persistent lines before the
        # subprocess panel; they are not rendered into its five-row region.
        before_logs = output.split("clone-detail-0", 1)[0]
        self.assertNotIn(redraw, before_logs)
        self.assertIn("Checking required tools...\r\n", before_logs)
        self.assertIn("Cloning owner/source into temporary staging...\r\n", before_logs)

    def test_dumb_terminal_has_no_redraws(self):
        output, _ = self.terminal_run(term="dumb")
        self.assertNotIn("\x1b", output)

    def test_panel_is_cleared_before_confirmation_and_declining_changes_nothing(self):
        self.env["FIXTURE_REVIEW"] = "1"
        output, _ = self.terminal_run(review=True)
        self.assertIn("Inspecting fixture metadata", output)
        self.assertIn("Continue? [y/N]", output)
        self.assertIn("cancelled; no further changes applied", output)
        # Once the review plan is printed, redraws cannot overwrite it or input.
        self.assertNotIn("\x1b", output.split("Add fixture 1:", 1)[1])
        self.assertFalse((self.root / "packages").exists())

    def test_termination_allows_child_cleanup_and_leaves_normal_output(self):
        self.env["FIXTURE_WAIT"] = "1"
        cleanup = self.root / "cleanup"
        self.env["FIXTURE_CLEANUP"] = str(cleanup)
        output, sent = self.terminal_run(cancel=True)
        self.assertTrue(sent)
        self.assertEqual(cleanup.read_text(), "cleaned")
        self.assertIn("package addition cancelled", output)
        self.assertNotIn("\x1b[?25l", output)  # Never hide the terminal cursor.
