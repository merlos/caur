"""Read-only package-check contracts with fake tools; no live GitHub or Docker."""
import importlib.util
import json
import os
from pathlib import Path
import signal
import subprocess
import tempfile
import unittest
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
BINARY = Path(os.environ.get("CAUR_TEST_BINARY", ROOT / "target/debug/caur")).resolve()
INFO = ("pkgbase = fixture\npkgname = fixture\npkgver = 1.2.3\npkgrel = 1\n"
        "pkgdesc = Fixture\narch = x86_64\nlicense = MIT\n"
        "source = https://example.org/1.2.3.tar.gz\nsha256sums = " + "a" * 64 + "\n")
RECIPE = ('pkgname=fixture\npkgver=1.2.3\npkgrel=1\n'
          'source=("https://example.org/$pkgver.tar.gz")\n')
FAKE = r'''
import json, os, pathlib, signal, sys, time
tool = pathlib.Path(sys.argv[0]).name
args = sys.argv[1:]
with open(os.environ["LOG"], "a") as log:
    log.write(json.dumps([tool, args, os.environ.get("CAUR_PROGRESS"), os.environ.get("CAUR_VERBOSE")]) + "\n")
if tool == "gh":
    if args[:2] == ["auth", "status"]:
        print("credential-hidden", file=sys.stderr)
    elif "/commits/" in args[1]:
        print(json.dumps({"sha": os.environ.get("REVISION", "a" * 40)}))
    else:
        print(json.dumps({"private": bool(os.environ.get("PRIVATE")),
                          "full_name": "owner/repo", "default_branch": "main"}))
elif tool == "git" and args[0] == "clone":
    path = pathlib.Path(args[-1])
    path.mkdir()
    if not os.environ.get("ARCHIVE"):
        (path / "PKGBUILD").write_text(os.environ["RECIPE"])
        if os.environ.get("AMBIGUOUS"):
            (path / "second").mkdir()
            (path / "second/PKGBUILD").write_text(os.environ["RECIPE"])
elif tool == "python3":
    if os.environ.get("WAIT"):
        def stopped(signum, frame):
            pathlib.Path(os.environ["CLEANUP"]).write_text("stopped")
            sys.exit(1)
        signal.signal(signal.SIGINT, stopped)
        signal.signal(signal.SIGTERM, stopped)
        print("waiting-for-package-check-cancellation", file=sys.stderr, flush=True)
        time.sleep(30)
    if "archive-discover" in args:
        dest = pathlib.Path(args[args.index("--destination") + 1])
        definition = dest / "0/expanded"
        definition.mkdir(parents=True)
        (definition / "PKGBUILD").write_text(os.environ["RECIPE"])
        if os.environ.get("UNSAFE"):
            definition = pathlib.Path(os.environ["UNSAFE"])
        print(json.dumps({"revision": "a" * 40, "warnings": [],
            "definitions": [{"directory": str(definition), "pkgbuild_path": "PKGBUILD",
                "srcinfo": os.environ["INFO"], "name": "fixture",
                "archive": {"tag": "v1.2.3", "asset": "fixture-1.2.3-arch.src.tar.gz",
                    "sha256": "a" * 64, "asset_patterns": ["*-arch*.tar.gz"]}}]}))
    elif os.environ.get("FAIL_CHECK"):
        print("source checksum mismatch", file=sys.stderr)
        sys.exit(1)
    else:
        print(json.dumps({"srcinfo": os.environ["INFO"], "sources_verified": True,
                          "built": args[-1] == "build"}))
'''


@unittest.skipUnless(BINARY.exists(), "build caur first")
class PackageCheck(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        tools = self.root / "tools"
        tools.mkdir()
        for tool in ("git", "gh", "docker", "python3"):
            path = tools / tool
            path.write_text("#!/usr/bin/python3\n" + FAKE)
            path.chmod(0o755)
        self.log = self.root / "calls"
        self.env = dict(os.environ, PATH=str(tools), LOG=str(self.log),
                        INFO=INFO, RECIPE=RECIPE, CAUR_VERBOSE="1", TERM="dumb")
        self.definition = self.root / "definition"
        self.definition.mkdir()
        (self.definition / "PKGBUILD").write_text(RECIPE)
        (self.definition / ".SRCINFO").write_text("user metadata must remain")
        (self.root / ".caur.yaml").write_text("unrelated invalid managed config")

    def run_check(self, *args):
        return subprocess.run([str(BINARY), "package", "check", *args],
                              cwd=self.root, env=self.env, text=True,
                              capture_output=True, timeout=10)

    def calls(self):
        return [json.loads(line) for line in self.log.read_text().splitlines()]

    def test_local_check_needs_no_managed_repository_or_github(self):
        before = {p.name: p.read_bytes() for p in self.definition.iterdir()}
        result = self.run_check("--directory", str(self.definition))
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("build not requested", result.stdout)
        self.assertIn("No commit, push, PR", result.stdout)
        self.assertEqual(before, {p.name: p.read_bytes() for p in self.definition.iterdir()})
        self.assertFalse(any(c[0] in ("git", "gh") for c in self.calls()))
        python = next(c for c in self.calls() if c[0] == "python3")
        self.assertEqual(python[2:], ["1", "0"])

    def test_remote_check_only_clones_fetches_and_reads_apis(self):
        result = self.run_check("owner/repo", "--build", "--verbose")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("clean isolated build", result.stdout)
        self.assertNotIn("credential-hidden", result.stdout + result.stderr)
        for tool, args, _, _ in self.calls():
            if tool == "gh":
                self.assertTrue(args[:2] == ["auth", "status"] or args[0] == "api")
            if tool == "git":
                self.assertTrue(args[0] in ("clone", "fetch", "-c"))

    def test_ambiguous_definition_fails_without_prompting(self):
        self.env["AMBIGUOUS"] = "1"
        result = self.run_check("owner/repo")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("--pkgbuild", result.stderr)
        result = self.run_check("owner/repo", "--pkgbuild", "second/PKGBUILD")
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_archive_fallback_and_explicit_selection(self):
        self.env["ARCHIVE"] = "1"
        for args in ([], ["--asset-pattern", "*-arch*.tar.gz", "--asset", "fixture-1.2.3-arch.src.tar.gz"]):
            result = self.run_check("owner/repo", *args)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertIn("fixture-1.2.3-arch.src.tar.gz", result.stdout)

    def test_unsafe_archive_returned_paths_are_rejected(self):
        self.env.update(ARCHIVE="1", UNSAFE=str(self.definition))
        result = self.run_check("owner/repo")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("unsafe definition path", result.stderr)

    def test_private_invalid_revision_and_checksum_failures(self):
        for variable, value in (("PRIVATE", "1"), ("REVISION", "--upload-pack=bad"), ("FAIL_CHECK", "1")):
            self.env[variable] = value
            result = self.run_check("owner/repo")
            self.assertNotEqual(result.returncode, 0, variable)
            self.assertNotIn("checks passed", result.stdout)
            self.env.pop(variable)

    def test_local_symlinks_and_unsupported_definitions_fail(self):
        (self.definition / "link").symlink_to(self.definition / "PKGBUILD")
        result = self.run_check("--directory", str(self.definition))
        self.assertNotEqual(result.returncode, 0)
        (self.definition / "link").unlink()
        (self.definition / "PKGBUILD").write_text(RECIPE + "epoch=1\n")
        result = self.run_check("--directory", str(self.definition))
        self.assertNotEqual(result.returncode, 0)

    def test_handled_cancellation_stops_helper_and_preserves_input(self):
        cleanup = self.root / "cleanup"
        self.env.update(WAIT="1", CLEANUP=str(cleanup))
        before = {p.name: p.read_bytes() for p in self.definition.iterdir()}
        process = subprocess.Popen(
            [str(BINARY), "package", "check", "--directory", str(self.definition)],
            cwd=self.root, env=self.env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
            text=True)
        self.addCleanup(lambda: process.kill() if process.poll() is None else None)
        output = []
        for line in process.stdout:
            output.append(line)
            if "waiting-for-package-check-cancellation" in line:
                process.send_signal(signal.SIGTERM)
                break
        remaining, _ = process.communicate(timeout=10)
        self.assertNotEqual(process.returncode, 0)
        self.assertIn("package check subprocess cancelled", "".join(output) + remaining)
        self.assertEqual(cleanup.read_text(), "stopped")
        self.assertEqual(before, {p.name: p.read_bytes() for p in self.definition.iterdir()})


class IsolatedHelper(unittest.TestCase):
    def test_verification_and_build_reuse_automation_without_host_recipe_execution(self):
        spec = importlib.util.spec_from_file_location("package_check", ROOT / "src/package_check.py")
        helper = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(helper)
        with tempfile.TemporaryDirectory() as temp:
            directory = Path(temp)
            (directory / "PKGBUILD").write_text(RECIPE)
            automation = mock.MagicMock()
            automation.inspect.return_value = INFO
            automation.TARGET = "x86_64"
            automation.srcinfo.return_value = {"name": "fixture", "architectures": ["x86_64"]}
            automation.regular.side_effect = lambda path: path
            for build in (False, True):
                result = helper.check(automation, directory, build)
                self.assertEqual(result, {"srcinfo": INFO, "sources_verified": True, "built": build})
            automation.exec_arch.assert_called_once()
            self.assertIn("makepkg --verifysource", automation.exec_arch.call_args.args[1])
            automation.build.assert_called_once()

    def test_source_failure_cannot_be_reported_as_success(self):
        spec = importlib.util.spec_from_file_location("package_check", ROOT / "src/package_check.py")
        helper = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(helper)
        with tempfile.TemporaryDirectory() as temp:
            directory = Path(temp)
            (directory / "PKGBUILD").write_text(RECIPE)
            automation = mock.MagicMock()
            automation.inspect.side_effect = RuntimeError("invalid source")
            with self.assertRaisesRegex(RuntimeError, "invalid source"):
                helper.check(automation, directory, False)
