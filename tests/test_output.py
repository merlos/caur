"""Completion formatting with fake tools only; no live GitHub or Docker."""
import os
import pty
import select
import subprocess
import time
import unittest

import test_package_progress as progress_fixture

BINARY = progress_fixture.BINARY

EXTRA_FAKE = r'''
import json, os, pathlib, sys, shutil
tool = pathlib.Path(sys.argv[0]).name
args = sys.argv[1:]
if os.environ.get("FIXTURE_DIAGNOSTICS"):
    if tool == "git":
        print("git-detail", file=sys.stderr, flush=True)
        print(os.environ["FIXTURE_TOKEN"], file=sys.stderr, flush=True)
        print("\x1b[2J", file=sys.stderr, flush=True)
    elif tool == "gh":
        print("gh-detail" if args[:2] != ["auth", "status"] else
              "credential-operation-hidden", file=sys.stderr, flush=True)
    elif tool == "python3":
        assert os.environ["CAUR_PROGRESS"] == "1"
        print("Safe automation progress", file=sys.stderr, flush=True)
        if os.environ["CAUR_VERBOSE"] == "1":
            print("container-detail", file=sys.stderr, flush=True)
if tool == "git" and "worktree" in args:
    index = args.index("worktree")
    if args[index + 1] == "add":
        destination = pathlib.Path(args[-2])
        shutil.copytree(os.environ["FIXTURE_ROOT"], destination, dirs_exist_ok=True)
    else:
        source = pathlib.Path(args[-1])
        snapshot = pathlib.Path(os.environ["FIXTURE_SNAPSHOT"])
        shutil.copytree(source, snapshot, dirs_exist_ok=True)
        shutil.rmtree(source)
    sys.exit(0)
if tool == "git" and args[:1] in (["status"], ["ls-files"]):
    root = pathlib.Path(os.getcwd())
    original = pathlib.Path(os.environ["FIXTURE_ROOT"])
    if root != original:
        changed = [str(p.relative_to(root)) for p in root.rglob("*")
                   if p.is_file() and not str(p.relative_to(root)).startswith((".git/", "tools/"))
                   and (not (original / p.relative_to(root)).exists()
                        or p.read_bytes() != (original / p.relative_to(root)).read_bytes())]
        if args[0] == "status":
            print("\n".join(" M " + p for p in changed))
        else:
            print("\0".join(changed), end="\0")
    sys.exit(0)
if tool == "git" and args == ["remote", "get-url", "origin"]:
    print("https://github.com/owner/repo")
    sys.exit(0)
if tool == "git" and os.environ.get("FIXTURE_UPGRADE"):
    if args[:1] == ["hash-object"]:
        print(os.environ.get("FIXTURE_BASELINE", "3fa0d898a9082c0cc575a303d0626a2356646f16"))
        sys.exit(0)
    if args[:1] == ["show-ref"]:
        sys.exit(1)
    if args == ["rev-parse", "HEAD"]:
        print("a" * 40)
        sys.exit(0)
if tool == "gh":
    if args[:2] == ["pr", "list"]:
        print("[]")
        sys.exit(0)
    if args[:2] == ["pr", "create"]:
        print("https://github.com/owner/repo/pull/42")
        sys.exit(0)
    if args[:2] == ["workflow", "run"]:
        print("https://github.com/owner/repo/actions/runs/123")
        sys.exit(0)
    if args == ["api", "repos/owner/repo"]:
        print(json.dumps({"private": False, "default_branch": "main", "full_name": "owner/repo"}))
        sys.exit(0)
    if args == ["api", "repos/owner/repo/pages"]:
        print(json.dumps({"html_url": "https://owner.github.io/repo/"}))
        sys.exit(0)
if tool == "python3" and len(args) > 1:
    if os.environ.get("FIXTURE_SILENT") and args[1] == "validate":
        import time
        time.sleep(11)
    if os.environ.get("FIXTURE_WAIT"):
        import signal, time
        def cancel(signum, frame):
            pathlib.Path(os.environ["FIXTURE_CLEANUP"]).write_text("cleaned")
            sys.exit(1)
        signal.signal(signal.SIGINT, cancel)
        print("waiting-for-cancellation", file=sys.stderr, flush=True)
        time.sleep(30)
    if os.environ.get("FIXTURE_PANEL"):
        for index in range(20):
            print(f"validation-progress-{index}", file=sys.stderr, flush=True)
    if args[1] == "published-versions":
        print('["1-1"]')
        sys.exit(0)
    if args[1] == "archive-discover":
        directory = pathlib.Path(args[args.index("--destination") + 1]) / "definition"
        directory.mkdir(parents=True)
        (directory / "PKGBUILD").write_text(
            'pkgname=fixture\npkgver=1\npkgrel=1\nsource=("https://example.org/$pkgver.tar.gz")\n')
        print(json.dumps({"warnings": [], "revision": "b" * 40, "definitions": [{
            "directory": str(directory), "pkgbuild_path": "src/PKGBUILD", "name": "fixture",
            "srcinfo": "pkgbase = fixture\npkgname = fixture\npkgver = 1\npkgrel = 1\n"
                "pkgdesc = Fixture\narch = x86_64\narch = aarch64\nlicense = MIT\n"
                "source = https://example.org/1.tar.gz\nsha256sums = " + "a" * 64 + "\n",
            "archive": {"tag": "v1", "asset": "source-1-arch.src.tar.gz", "sha256": "a" * 64,
                        "asset_patterns": ["source-*-arch.src.tar.gz", "*-arch*.tar.gz"]}
        }]}))
        sys.exit(0)
'''


@unittest.skipUnless(BINARY.exists(), "build caur first")
class CommandOutput(unittest.TestCase):
    def setUp(self):
        progress_fixture.PackageProgress.setUp(self)
        metadata = self.root / ".caur.yaml"
        metadata.write_text(metadata.read_text().replace("template_version: 1.1.0",
                                                            "template_version: 2.10.0"))
        repository = self.root / "repository.yaml"
        repository.write_text(repository.read_text().replace(
            "schema_version: 1\n", "schema_version: 2\n", 1) + "website:\n  style: modern\n")
        for tool in ("git", "gh", "python3"):
            (self.root / "tools" / tool).write_text(
                "#!/usr/bin/python3\n" + EXTRA_FAKE + progress_fixture.FAKE)
        self.env.pop("NO_COLOR", None)
        (self.root / "packages").mkdir()
        (self.root / "templates").mkdir()
        (self.root / "site").mkdir()
        (self.root / "templates/README.md.tmpl").write_text("Fixture")
        (self.root / "templates/index.html.tmpl").write_text("Fixture")
        (self.root / "templates/setup.sh.tmpl").write_text(
            (progress_fixture.ROOT / "templates/setup.sh.tmpl").read_text())
        (self.root / "templates/styles").mkdir()
        for path in (progress_fixture.ROOT / "templates/styles").iterdir():
            (self.root / "templates/styles" / path.name).write_text(path.read_text())
        (self.root / "site/setup.sh").write_text("Fixture")
        (self.root / "site/style.css").write_text("Fixture")
        (self.root / "README.md").write_text(
            "<!-- caur:generated:start -->\nFixture\n<!-- caur:generated:end -->\n")
        (self.root / ".github/workflows").mkdir(parents=True)
        (self.root / ".github/workflows/validate.yml").write_text(
            (progress_fixture.ROOT / "templates/baselines/validate-2.0.0.yml")
            .read_text().replace("@BRANCH@", "main"))
        (self.root / ".github/workflows/check-updates.yml").write_text(
            (progress_fixture.ROOT / "templates/check-updates.yml")
            .read_text().replace("@SCHEDULE@", "17 4 * * *").replace("@BRANCH@", "main"))
        self.env["FIXTURE_REVIEW"] = "1"
        import tempfile
        self.snapshot = tempfile.TemporaryDirectory(prefix="caur-output-snapshot-")
        self.addCleanup(self.snapshot.cleanup)
        self.env["FIXTURE_SNAPSHOT"] = self.snapshot.name

    def run_command(self, args):
        result = subprocess.run([str(BINARY), *args], cwd=self.root, env=self.env,
                                capture_output=True, text=True, timeout=10)
        # Fake acceptance between independent formatting cases, not real Git.
        # Real checkout isolation is exercised by test_maintenance.py.
        if result.returncode == 0 and args[:2] == ["package", "add"]:
            import shutil
            from pathlib import Path
            for name in ("packages", "README.md", "site"):
                source = Path(self.snapshot.name) / name
                if source.is_dir():
                    shutil.copytree(source, self.root / name, dirs_exist_ok=True)
                else:
                    shutil.copyfile(source, self.root / name)
        return result

    def test_package_add_and_disable_create_prs_with_numbered_review_steps(self):
        added = self.run_command(["package", "add", "owner/source", "--yes"])
        self.assertEqual(added.returncode, 0, added.stderr)
        self.assertIn("Add fixture — pull request created.", added.stdout)
        self.assertIn("Nothing published.", added.stdout)
        self.assertIn("Next:\n1. Review the pull request and required CI checks, then merge.", added.stdout)
        self.assertIn("Pull request: https://github.com/owner/repo/pull/42", added.stdout)
        self.assertNotIn('["any"]', added.stdout)
        disabled = self.run_command(["package", "remove", "fixture", "--yes"])
        self.assertEqual(disabled.returncode, 0, disabled.stderr)
        self.assertIn("Disable fixture — pull request created.", disabled.stdout)
        self.assertIn("Existing published binaries remain available.", disabled.stdout)
        self.assertIn("Local checkout: main", disabled.stdout)
        self.assertNotIn("\x1b", added.stdout + added.stderr + disabled.stdout + disabled.stderr)

    def test_validation_and_current_template_summaries_are_accurate(self):
        for build in (False, True):
            result = self.run_command(["validate"] + (["--build"] if build else []))
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertIn("Repository validation passed.\nChecks:", result.stdout)
            self.assertIn("Nothing published.", result.stdout)
            self.assertEqual("Next:" in result.stdout, not build)
            self.assertNotIn("\x1b", result.stdout + result.stderr)
        result = self.run_command(["upgrade"])
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("Template 2.10.0 is current", result.stdout)
        self.assertNotIn("Next:", result.stdout)

    def test_archive_summary_and_readable_metadata_lists(self):
        result = self.run_command([
            "package", "add", "owner/source", "--asset-pattern", "*-arch*.tar.gz", "--yes"])
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("Patterns:\n  • source-*-arch.src.tar.gz\n  • *-arch*.tar.gz", result.stdout)
        self.assertIn("Architecture: x86_64, aarch64\nLicenses: MIT", result.stdout)
        self.assertIn("Add fixture — pull request created.", result.stdout)
        self.assertNotIn("Run caur validate --build", result.stdout)

    def test_refresh_reports_dispatch_not_publication(self):
        result = self.run_command(["refresh", "--yes"])
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("Update workflow dispatched.", result.stdout)
        self.assertIn("Update workflow: https://github.com/owner/repo/actions/runs/123", result.stdout)
        self.assertIn("Dispatch is not a completed update or publication.", result.stdout)
        self.assertIn("Next:\n1. Review the workflow results", result.stdout)

    def test_modes_apply_to_validate_refresh_remove_and_current_upgrade(self):
        self.assertEqual(self.run_command(
            ["package", "add", "owner/source", "--yes"]).returncode, 0)
        self.env["FIXTURE_DIAGNOSTICS"] = "1"
        for args in (["validate", "--build"], ["refresh", "--yes"],
                     ["package", "remove", "fixture", "--yes"], ["upgrade"]):
            for flag in (None, "--safe", "--verbose"):
                with self.subTest(command=args, mode=flag):
                    result = self.run_command(args + ([flag] if flag else []))
                    self.assertEqual(result.returncode, 0, result.stderr)
                    output = result.stdout + result.stderr
                    self.assertEqual("git-detail" in output, flag == "--verbose")
                    if args[0] == "refresh":
                        self.assertEqual("gh-detail" in output, flag == "--verbose")
                        self.assertNotIn('"private"', output)
                    if args[0] == "validate":
                        self.assertIn("Safe automation progress", output)
                        self.assertEqual("container-detail" in output, flag == "--verbose")
                        self.assertNotIn('"srcinfo"', output)
                    self.assertNotIn("fixture-sensitive-value", output)
                    self.assertNotIn("credential-operation-hidden", output)
                    self.assertNotIn("\x1b", output)

    def test_doctor_verbose_announces_probes_but_never_displays_tool_output(self):
        for name in ("git", "gh", "gpg", "docker", "python3", "pacman", "makepkg",
                     "repo-add", "vercmp", "arch-nspawn", "bsdtar", "gcc", "make", "fakeroot"):
            path = self.root / "tools" / name
            path.write_text(
                "#!/usr/bin/python3\nimport sys\n"
                "print('credential-operation-hidden')\n"
                "print('credential-operation-hidden', file=sys.stderr)\n")
            path.chmod(0o755)
        for flag in ("--safe", "--verbose"):
            result = self.run_command(["doctor", flag])
            self.assertEqual(result.returncode, 0, result.stderr)
            output = result.stdout + result.stderr
            self.assertEqual("subprocess diagnostics suppressed" in output, flag == "--verbose")
            self.assertNotIn("credential-operation-hidden", output)
            self.assertIn("No changes made.", output)

    def test_silent_validation_reports_wait_in_safe_and_verbose_modes(self):
        self.env["FIXTURE_SILENT"] = "1"
        for flag in ("--safe", "--verbose"):
            with self.subTest(mode=flag):
                result = subprocess.run(
                    [str(BINARY), "validate", "--build", flag], cwd=self.root,
                    env=self.env, capture_output=True, text=True, timeout=20)
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertIn("Still waiting for automation subprocess (10s elapsed; "
                              "no new output).", result.stderr)
                self.assertNotIn("Still waiting", result.stdout)
                self.assertIn("Repository validation passed.", result.stdout)
                self.assertNotIn("\x1b", result.stderr)

    def test_validation_shares_bounded_panel_and_cancellation_cleanup(self):
        self.env["FIXTURE_PANEL"] = "1"
        output, _ = progress_fixture.PackageProgress.terminal_run(
            self, args=["validate", "--verbose"])
        self.assertGreater(output.count("\x1b[1A\r\x1b[2K"), 20)
        self.assertIn("validation-progress-19", output)
        self.assertNotIn("\x1b", output.split("Repository validation passed.", 1)[1])
        self.env["FIXTURE_WAIT"] = "1"
        cleanup = self.root / "cleanup"
        self.env["FIXTURE_CLEANUP"] = str(cleanup)
        output, sent = progress_fixture.PackageProgress.terminal_run(
            self, args=["validate", "--verbose"], cancel=True)
        self.assertTrue(sent)
        self.assertEqual(cleanup.read_text(), "cleaned")
        self.assertIn("automation subprocess cancelled", output)

    def test_purge_summary_is_local_and_preserves_historical_artifacts(self):
        added = self.run_command(["package", "add", "owner/source", "--yes"])
        self.assertEqual(added.returncode, 0, added.stderr)
        result = self.run_command([
            "package", "remove", "fixture", "--purge", "--yes", "--confirm-purge", "fixture"])
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("Purge fixture — pull request created.", result.stdout)
        self.assertIn("Nothing published.", result.stdout)
        self.assertIn("Old GitHub Actions artifacts are not deleted.", result.stdout)
        self.assertIn("Next:\n1. Review the pull request", result.stdout)

    def test_migration_summary_distinguishes_pr_from_deployment(self):
        self.env["FIXTURE_UPGRADE"] = "1"
        metadata = self.root / ".caur.yaml"
        metadata.write_text(metadata.read_text().replace("2.10.0", "1.0.0"))
        (self.root / ".github/workflows/check-updates.yml").write_text(
            (progress_fixture.ROOT / "templates/baselines/check-updates-2.3.0.yml")
            .read_text().replace("@SCHEDULE@", "17 4 * * *").replace("@BRANCH@", "main"))
        (self.root / ".caur").mkdir()
        (self.root / ".caur/automation.py").write_text("Fixture baseline")
        self.env["FIXTURE_DIAGNOSTICS"] = "1"
        result = self.run_command(["upgrade", "--yes", "--verbose"])
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("Upgrade caur template to 2.10.0 — pull request created.", result.stdout)
        self.assertIn("Enable network access by default", result.stdout)
        self.assertIn("caur/upgrade/from-1.0.0-to-2.10.0", result.stdout)
        self.assertIn("Pull request: https://github.com/owner/repo/pull/42", result.stdout)
        self.assertIn("No automatic merge or deployment.", result.stdout)
        self.assertIn("Next:\n1. Review the pull request", result.stdout)
        self.assertIn("git-detail", result.stderr)
        self.assertIn("gh-detail", result.stderr)
        self.assertNotIn("container-detail", result.stderr)
        self.assertNotIn("fixture-sensitive-value", result.stdout + result.stderr)
        self.assertNotIn('"private"', result.stdout + result.stderr)

    def test_network_migration_warns_and_preserves_package_metadata(self):
        self.assertEqual(self.run_command(
            ["package", "add", "owner/source", "--yes"]).returncode, 0)
        package = self.root / "packages/fixture/package.yaml"
        original = package.read_text().replace("schema_version: 3", "schema_version: 1")
        package.write_text(original)
        (self.root / ".caur").mkdir()
        baseline = self.root / ".caur/automation.py"
        metadata = self.root / ".caur.yaml"
        self.env["FIXTURE_UPGRADE"] = "1"
        historical_update = (progress_fixture.ROOT / "templates/baselines/check-updates-2.3.0.yml").read_text().replace(
            "@SCHEDULE@", "17 4 * * *").replace("@BRANCH@", "main")
        for fingerprint in ("dd96591e324ca8b47aded998d68e535d8f009331",
                            "e58e7f277fc802fdf3f049c008cffab9c6679e86"):
            with self.subTest(fingerprint=fingerprint):
                metadata.write_text(metadata.read_text().replace("2.10.0", "1.1.0"))
                (self.root / ".github/workflows/check-updates.yml").write_text(historical_update)
                baseline.write_text("Fixture baseline")
                self.env["FIXTURE_BASELINE"] = fingerprint
                result = self.run_command(["upgrade", "--yes"])
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertIn("caur/upgrade/from-1.1.0-to-2.10.0", result.stdout)
                self.assertIn("Enable network access by default", result.stdout)
                self.assertEqual(package.read_text(), original)
                self.assertIn("template_version: 1.1.0", metadata.read_text())
        metadata.write_text(metadata.read_text().replace("2.10.0", "1.1.0"))
        (self.root / ".github/workflows/check-updates.yml").write_text(historical_update)
        baseline.write_text("Maintainer work")
        self.env["FIXTURE_BASELINE"] = "0" * 40
        result = self.run_command(["upgrade", "--yes"])
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("differs from the supported 1.1.0 baseline", result.stderr)
        self.assertEqual(baseline.read_text(), "Maintainer work")
        self.assertIn("template_version: 1.1.0", metadata.read_text())

    def terminal_output(self, args, **overrides):
        master, slave = pty.openpty()
        env = dict(self.env, **overrides)
        process = subprocess.Popen([str(BINARY), *args], cwd=self.root, env=env,
                                   stdin=slave, stdout=slave, stderr=slave)
        os.close(slave)
        output = bytearray()
        try:
            deadline = time.monotonic() + 10
            while time.monotonic() < deadline:
                if select.select([master], [], [], 0.05)[0]:
                    try:
                        data = os.read(master, 65536)
                    except OSError:
                        break
                    if not data:
                        break
                    output.extend(data)
                elif process.poll() is not None:
                    break
            else:
                self.fail("output fixture timed out")
            process.wait(timeout=5)
            return output.decode()
        finally:
            if process.poll() is None:
                process.kill()
                process.wait()
            os.close(master)

    def test_terminal_palette_and_plain_modes(self):
        output = self.terminal_output(["validate"])
        self.assertIn("\x1b[32mRepository validation passed.", output)
        self.assertIn("\x1b[1;36mNext:", output)
        self.assertIn("\x1b[1;36mcaur validate --build\x1b[0m", output)
        self.assertIn("\x1b[33mSigning and live publication", output)
        for override in ({"NO_COLOR": "1"}, {"TERM": "dumb"}):
            output = self.terminal_output(["validate"], **override)
            # NO_COLOR disables color, not the shared panel's cursor movements.
            plain = output.replace("\x1b[1A\r\x1b[2K", "")
            self.assertNotIn("\x1b", plain)
            if override.get("TERM") == "dumb":
                self.assertNotIn("\x1b", output)
            self.assertIn("Next:\r\n1.", output)
        failure = self.terminal_output(["package", "remove", "unknown", "--yes"])
        self.assertIn("\x1b[31mcaur: unknown package name", failure)
