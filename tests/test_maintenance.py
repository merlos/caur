"""Real local Git worktrees with fake GitHub/container tools; never network."""
import json
import os
from pathlib import Path
import subprocess
import tomllib
import unittest
import yaml

import test_package_progress as fixture
from test_archives import a

CLI_VERSION = tomllib.loads((fixture.ROOT / "Cargo.toml").read_text())["package"]["version"]

SRCINFO = ("pkgbase = fixture\npkgname = fixture\npkgver = 1\npkgrel = 1\n"
           "pkgdesc = Fixture\narch = any\nlicense = MIT\n"
           "source = https://example.org/1.tar.gz\nsha256sums = " + "a" * 64 + "\n")
PKGBUILD = ('pkgname=fixture\npkgver=1\npkgrel=1\n'
            'source=("https://example.org/$pkgver.tar.gz")\n')

GIT = r'''
import os, sys
args = sys.argv[1:]
if args == ["remote", "get-url", "origin"]:
    print("https://github.com/owner/repo")
else:
    os.execv("/usr/bin/git", ["git", *args])
'''
GH = r'''
import json, os, pathlib, sys
args = sys.argv[1:]
with open(os.environ["FIXTURE_GH_LOG"], "a") as log:
    log.write(json.dumps(args) + "\n")
if args[:2] == ["auth", "status"]:
    sys.exit(0)
if args == ["api", "repos/owner/repo"]:
    print(json.dumps({"private": False, "default_branch": "main", "full_name": "owner/repo"}))
elif args == ["api", "repos/owner/repo/pages"]:
    print(json.dumps({"html_url": os.environ.get("FIXTURE_PAGES", "https://owner.github.io/repo")}))
elif args[:2] == ["pr", "list"]:
    print(os.environ.get("FIXTURE_PENDING", "[]"))
elif args[:2] == ["pr", "create"]:
    if os.environ.get("FIXTURE_PR_FAIL"):
        print("simulated PR creation failure", file=sys.stderr)
        sys.exit(1)
    print("https://github.com/owner/repo/pull/42")
elif args == ["api", "repos/owner/source"]:
    print(json.dumps({"private": False, "default_branch": "main"}))
else:
    sys.exit("unexpected fake gh operation")
'''
PYTHON = r'''
import json, os, pathlib, sys
args = sys.argv[1:]
with open(os.environ["FIXTURE_PY_LOG"], "a") as log:
    log.write(json.dumps(args) + "\n")
if args[1] == "published-versions":
    print('["1-1", "0.9-1"]')
elif args[1] == "archive-discover":
    path = pathlib.Path(args[args.index("--destination") + 1]) / "definition"
    path.mkdir(parents=True)
    (path / "PKGBUILD").write_text(os.environ["FIXTURE_PKGBUILD"])
    print(json.dumps({"warnings": [], "revision": "b"*40, "definitions": [{
        "directory": str(path), "pkgbuild_path": "src/PKGBUILD", "name": "fixture",
        "srcinfo": os.environ["FIXTURE_SRCINFO"],
        "archive": {"tag": "v1", "asset": "source-1-arch.src.tar.gz", "sha256": "a"*64,
                    "asset_patterns": ["*-arch*.tar.gz"]}}]}))
else:
    sys.exit("unexpected fake automation operation (no builds should run locally)")
'''


@unittest.skipUnless(fixture.BINARY.exists(), "build caur first")
class Maintenance(unittest.TestCase):
    def setUp(self):
        fixture.PackageProgress.setUp(self)
        self.remote = self.root / "remote.git"
        self.git("init", "--bare", str(self.remote))
        self.git("init", "-b", "main")
        self.git("config", "user.name", "Fixture")
        self.git("config", "user.email", "fixture@example.org")
        self.git("remote", "add", "origin", str(self.remote))
        (self.root / ".gitignore").write_text("/tools/\n/remote.git/\n/scratch/\n/logs/\n/.caur-work/\n")
        (self.root / "scratch").mkdir()
        (self.root / "logs").mkdir()
        self.env.update(TMPDIR=str(self.root / "scratch"),
                        FIXTURE_GH_LOG=str(self.root / "logs/gh"),
                        FIXTURE_PY_LOG=str(self.root / "logs/python"),
                        FIXTURE_SRCINFO=SRCINFO, FIXTURE_PKGBUILD=PKGBUILD)
        for tool, script in (("git", GIT), ("gh", GH), ("python3", PYTHON)):
            (self.root / "tools" / tool).write_text("#!/usr/bin/python3\n" + script)
        metadata = self.root / ".caur.yaml"
        metadata.write_text(metadata.read_text().replace("1.1.0", "2.4.1"))
        repository = self.root / "repository.yaml"
        repository.write_text(repository.read_text().replace(
            "schema_version: 1\n", "schema_version: 2\n", 1) + "website:\n  style: modern\n")
        (self.root / "packages").mkdir()
        (self.root / "site").mkdir()
        (self.root / "templates").mkdir()
        for name in ("README.md.tmpl", "setup.sh.tmpl"):
            (self.root / "templates" / name).write_text((fixture.ROOT / "templates" / name).read_text())
        historical_web = {
            "index.html.tmpl": "a5997959c24bb25f1dfe70e77f2631552833d1b3",
            "modern.css": "4b51d56c3fc3f49adcdf52c2b201b53d8a73cf6b",
            "tui.css": "f8339010e4fba041b1e6b175da60544e0691f82b",
            "minimalist.css": "cf48c24475bd4c9acea30a3794abfca99b24035a",
            "html.css": "0eee899055eb18a74bc2e1298198e3979cd26659",
        }
        (self.root / "templates/index.html.tmpl").write_text(subprocess.check_output(
            ["/usr/bin/git", "cat-file", "-p", historical_web["index.html.tmpl"]],
            cwd=fixture.ROOT, text=True))
        (self.root / "templates/styles").mkdir()
        for name in ("modern.css", "tui.css", "minimalist.css", "html.css"):
            (self.root / "templates/styles" / name).write_text(subprocess.check_output(
                ["/usr/bin/git", "cat-file", "-p", historical_web[name]],
                cwd=fixture.ROOT, text=True))
        (self.root / "repository-signing-key.asc").write_text("Fixture public key")
        self.package()
        self.regenerate()
        self.commit()
        self.head = self.git("rev-parse", "HEAD").strip()

    def git(self, *args):
        return subprocess.check_output(["/usr/bin/git", *args], cwd=self.root,
                                       stderr=subprocess.DEVNULL, text=True)

    def package(self):
        directory = self.root / "packages/fixture"
        directory.mkdir(exist_ok=True)
        (directory / "PKGBUILD").write_text(PKGBUILD)
        (directory / ".SRCINFO").write_text(SRCINFO)
        (directory / "package.yaml").write_text(
            "schema_version: 1\nname: fixture\nsource:\n  repository: owner/fixture\n"
            "  imported_revision: " + "a" * 40 + "\n  pkgbuild_path: PKGBUILD\n"
            "updates:\n  source: github-releases\n  version_pattern: '^v?(?P<version>.+)$'\n"
            "  include_prereleases: false\nenabled: true\n")

    def update_workflow(self):
        workflows = self.root / ".github/workflows"
        workflows.mkdir(parents=True, exist_ok=True)
        (workflows / "check-updates.yml").write_text(
            (fixture.ROOT / "templates/baselines/check-updates-2.3.0.yml").read_text()
            .replace("@SCHEDULE@", "17 4 * * *").replace("@BRANCH@", "main"))

    def regenerate(self):
        # The generated README is byte-compatible with Rust generation.
        previous = Path.cwd()
        try:
            os.chdir(self.root)
            config = yaml.safe_load((self.root / "repository.yaml").read_text())
            packages = [yaml.safe_load(p.read_text()) for p in (self.root / "packages").glob("*/package.yaml")]
            (self.root / "README.md").write_text(f"{a.START}\n{a.readme_generated(config, packages)}\n{a.END}\n")
            (self.root / "site/index.html").write_text("Fixture")
            (self.root / "site/packages.json").write_text("[]\n")
            (self.root / "site/setup.sh").write_text(a.setup_script(config))
            (self.root / "site/style.css").write_text(a.selected_style(config))
        finally:
            os.chdir(previous)

    def commit(self):
        self.git("add", ".")
        self.git("-c", "core.hooksPath=/dev/null", "-c", "commit.gpgsign=false", "commit", "-m", "Fixture")
        self.git("push", "origin", "main")

    def run_caur(self, *args, answer=None):
        if answer is not None:
            import pty
            master, slave = pty.openpty()
            try:
                os.write(master, answer.encode())
                return subprocess.run([str(fixture.BINARY), *args], cwd=self.root, env=self.env,
                                      stdin=slave, capture_output=True, text=True, timeout=15)
            finally:
                os.close(master)
                os.close(slave)
        return subprocess.run([str(fixture.BINARY), *args], cwd=self.root, env=self.env,
                              capture_output=True, text=True, timeout=15)

    def assert_main(self):
        self.assertEqual(self.git("branch", "--show-current").strip(), "main")
        self.assertEqual(self.git("rev-parse", "HEAD").strip(), self.head)
        self.assertEqual(self.git("status", "--porcelain"), "")
        self.assertFalse((self.root / ".git/caur-maintenance.lock").exists())

    def test_disable_commits_pushes_and_opens_pr_without_changing_main(self):
        result = self.run_caur("package", "remove", "fixture", "--yes")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("https://github.com/owner/repo/pull/42", result.stdout)
        self.assert_main()
        branches = self.git("for-each-ref", "--format=%(refname)", "refs/heads/caur").splitlines()
        self.assertEqual(len(branches), 1)
        proposal = self.git("show", f"{branches[0]}:packages/fixture/package.yaml")
        self.assertIn("enabled: false", proposal)
        self.assertIn("enabled: true", (self.root / "packages/fixture/package.yaml").read_text())
        self.assertFalse((self.root / "logs/python").exists())

    def test_safely_fast_forwards_accepted_remote_main_before_creating_request(self):
        updater = self.root / "scratch/updater"
        self.git("worktree", "add", "-b", "fixture-accepted", str(updater), "main")
        (updater / "accepted-note").write_text("Already accepted upstream")
        for args in (["add", "accepted-note"],
                     ["-c", "commit.gpgsign=false", "commit", "-m", "Accepted"],
                     ["push", "origin", "HEAD:main"]):
            subprocess.check_call(["/usr/bin/git", *args], cwd=updater,
                                  stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        accepted = subprocess.check_output(["/usr/bin/git", "rev-parse", "HEAD"], cwd=updater, text=True).strip()
        self.assertNotEqual(accepted, self.head)
        result = self.run_caur("package", "remove", "fixture", "--yes")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.head = accepted
        self.assert_main()
        self.assertEqual((self.root / "accepted-note").read_text(), "Already accepted upstream")

    def test_existing_lock_is_not_removed_by_another_command(self):
        lock = self.root / ".git/caur-maintenance.lock"
        lock.write_text("Owned by another operation")
        result = self.run_caur("package", "remove", "fixture", "--yes")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("maintenance is already running", result.stderr)
        self.assertEqual(lock.read_text(), "Owned by another operation")

    def test_interactive_purge_only_requires_one_yes(self):
        result = self.run_caur("package", "remove", "fixture", "--purge", answer="y\n")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout.count("Continue? [y/N]"), 1)
        self.assertNotIn("Type fixture", result.stdout)
        self.assertIn("Remove all downloadable versions", result.stdout)
        self.assert_main()

    def test_decline_and_scripted_guard_create_no_request(self):
        for args, answer in ((("package", "remove", "fixture", "--purge"), "n\n"),
                             (("package", "remove", "fixture", "--purge", "--yes"), None),
                             (("package", "remove", "fixture", "--purge", "--yes",
                               "--confirm-purge", "other"), None)):
            result = self.run_caur(*args, answer=answer)
            self.assertNotEqual(result.returncode, 0)
            self.assert_main()
            self.assertEqual(self.git("for-each-ref", "refs/heads/caur"), "")

    def test_dirty_divergent_and_wrong_branch_are_preserved(self):
        original = self.root / "my-work"
        original.write_text("Keep this")
        result = self.run_caur("package", "remove", "fixture", "--yes")
        self.assertIn("clean working tree", result.stderr)
        self.assertEqual(original.read_text(), "Keep this")
        original.unlink()
        self.git("switch", "-c", "my-review")
        result = self.run_caur("package", "remove", "fixture", "--yes")
        self.assertIn("must start on main", result.stderr)
        self.assertEqual(self.git("branch", "--show-current").strip(), "my-review")
        self.git("switch", "main")
        original.write_text("Local-only commit")
        self.git("add", "my-work")
        self.git("-c", "commit.gpgsign=false", "commit", "-m", "Local-only")
        result = self.run_caur("package", "remove", "fixture", "--yes")
        self.assertIn("divergent commits", result.stderr)
        self.assertEqual(original.read_text(), "Local-only commit")

    def test_conflicting_pending_pr_is_reported_without_push(self):
        self.env["FIXTURE_PENDING"] = json.dumps([{
            "url": "https://github.com/owner/repo/pull/9",
            "files": [{"path": "packages/fixture/package.yaml"}]}])
        result = self.run_caur("package", "remove", "fixture", "--yes")
        self.assertIn("pending request", result.stderr)
        self.assertIn("/pull/9", result.stderr)
        self.assert_main()
        self.assertEqual(self.git("ls-remote", "--heads", "origin", "caur/*"), "")
        self.assertIn("Worktree:", result.stderr)

    def test_pr_creation_failure_retains_pushed_branch_and_main(self):
        self.env["FIXTURE_PR_FAIL"] = "1"
        result = self.run_caur("package", "remove", "fixture", "--yes")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("was pushed", result.stderr)
        self.assertIn("before retrying PR creation", result.stderr)
        self.assert_main()
        self.assertIn("refs/heads/caur/", self.git("ls-remote", "--heads", "origin", "caur/*"))

    def test_archive_add_is_a_request_not_local_accepted_state(self):
        # Start with no tracked definition, simulating a new accepted repository.
        for path in (self.root / "packages/fixture").iterdir():
            path.unlink()
        (self.root / "packages/fixture").rmdir()
        (self.root / "packages/.gitkeep").write_text("")
        self.regenerate()
        self.commit()
        self.head = self.git("rev-parse", "HEAD").strip()
        result = self.run_caur("package", "add", "owner/source", "--asset-pattern", "*-arch*.tar.gz", "--yes")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assert_main()
        self.assertFalse((self.root / "packages/fixture").exists())
        self.assertNotIn('"validate"', (self.root / "logs/python").read_text())

    def test_current_template_pages_change_gets_pr_and_preserves_main(self):
        metadata = self.root / ".caur.yaml"
        metadata.write_text(metadata.read_text().replace("2.4.1", "2.10.0"))
        self.commit()
        self.head = self.git("rev-parse", "HEAD").strip()
        self.env["FIXTURE_PAGES"] = "https://packages.example.org/repo"
        result = self.run_caur("upgrade", "--pages-url", self.env["FIXTURE_PAGES"], "--yes")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("Update Pages URL — pull request created", result.stdout)
        self.assert_main()
        self.assertIn("https://owner.github.io/repo", (self.root / "repository.yaml").read_text())

    def setup_2_9_baseline(self, blob="35a31f25355cbc3ee1a9d4362373cfe750d2c8b2"):
        (self.root / ".caur").mkdir(exist_ok=True)
        (self.root / ".caur/automation.py").write_bytes(subprocess.check_output(
            ["/usr/bin/git", "cat-file", "-p", blob], cwd=fixture.ROOT))
        metadata = self.root / ".caur.yaml"
        settings = yaml.safe_load(metadata.read_text())
        settings["template_version"] = "2.9.0"
        metadata.write_text(yaml.safe_dump(settings, sort_keys=False))
        (self.root / "templates/index.html.tmpl").write_bytes(subprocess.check_output(
            ["/usr/bin/git", "cat-file", "-p", "8415270d0eda622f278cfbe6b8d21251c032dac5"],
            cwd=fixture.ROOT))
        repository = self.root / "repository.yaml"
        config = yaml.safe_load(repository.read_text())
        config["schema_version"] = 3
        config["repository"]["additional_architectures"] = ["aarch64"]
        repository.write_text(yaml.safe_dump(config, sort_keys=False) + "# keep config\n")
        workflows = self.root / ".github/workflows"
        workflows.mkdir(parents=True, exist_ok=True)
        for name in ("validate", "check-updates", "publish"):
            (workflows / f"{name}.yml").write_text("# customized workflow\n")
        self.regenerate()

    def test_short_curl_migration_preserves_unrelated_content_for_all_styles(self):
        self.setup_2_9_baseline()
        index = self.root / "templates/index.html.tmpl"
        index.write_text(index.read_text() + "\n<!-- keep index -->\n")
        for style in ("modern", "tui", "minimalist", "html"):
            with self.subTest(style=style):
                repository = self.root / "repository.yaml"
                repository.write_text(repository.read_text().replace(
                    f"style: {yaml.safe_load(repository.read_text())['website']['style']}",
                    f"style: {style}"))
                self.regenerate()
                unchanged = {path: (self.root / path).read_bytes() for path in (
                    "repository.yaml", "packages/fixture/package.yaml",
                    "templates/setup.sh.tmpl", f"templates/styles/{style}.css",
                    ".github/workflows/validate.yml", ".github/workflows/check-updates.yml",
                    ".github/workflows/publish.yml")}
                self.commit()
                self.head = self.git("rev-parse", "HEAD").strip()
                before = set(self.git("for-each-ref", "--format=%(refname)", "refs/heads/caur").splitlines())
                result = self.run_caur("upgrade", "--yes")
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assert_main()
                after = set(self.git("for-each-ref", "--format=%(refname)", "refs/heads/caur").splitlines())
                proposal, = after - before
                self.assertIn("short-catalog-curl-2.10.0", proposal)
                for path, data in unchanged.items():
                    self.assertEqual(self.git("show", f"{proposal}:{path}").encode(), data)
                self.assertEqual(yaml.safe_load(self.git("show", f"{proposal}:.caur.yaml"))[
                    "template_version"], "2.10.0")
                self.assertIn("<!-- keep index -->", self.git("show", f"{proposal}:templates/index.html.tmpl"))
                self.assertIn("curl -fsSL https://owner.github.io/repo/setup.sh | bash",
                              self.git("show", f"{proposal}:site/index.html"))
                self.assertIn("· Template 2.10.0 —", self.git("show", f"{proposal}:site/index.html"))
                self.assertIn("Review setup.sh", self.git("show", f"{proposal}:site/index.html"))

    def test_short_curl_migration_accepts_only_known_automation(self):
        for blob in ("35a31f25355cbc3ee1a9d4362373cfe750d2c8b2",
                     "f28a66439da8252a320ca9c18c26d2fa52a87422",
                     "92ff1e6c6a7bb8a96ff6801c270cdfedb7a67c7c",
                     "80f206ce91049f862fbbeb83873ca4e8809af64a",
                     "c528e8caa1e0847f805c9d140eebfb94b0497472"):
            with self.subTest(blob=blob):
                self.setup_2_9_baseline(blob)
                self.commit()
                self.head = self.git("rev-parse", "HEAD").strip()
                result = self.run_caur("upgrade", "--yes")
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assert_main()
        automation = self.root / ".caur/automation.py"
        automation.write_text(automation.read_text() + "\n# custom automation\n")
        self.commit()
        self.head = self.git("rev-parse", "HEAD").strip()
        result = self.run_caur("upgrade", "--yes")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("supported 2.9.0 baselines", result.stderr)
        self.assert_main()
        result = self.run_caur("upgrade", "--force", "--yes")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assert_main()

    def test_short_curl_migration_rejects_custom_commands_and_discloses_force(self):
        self.setup_2_9_baseline()
        index = self.root / "templates/index.html.tmpl"
        index.write_text(index.read_text().replace("curl --fail", "curl --retry 3 --fail")
                         + "\n<!-- custom index -->\n")
        self.commit()
        self.head = self.git("rev-parse", "HEAD").strip()
        result = self.run_caur("upgrade", "--yes")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("entire index template", result.stderr)
        self.assert_main()
        result = self.run_caur("upgrade", "--force", "--yes")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("whole-index replacement", result.stdout)
        self.assert_main()
        proposal = self.git("for-each-ref", "--format=%(refname)", "refs/heads/caur").splitlines()[-1]
        self.assertEqual(self.git("show", f"{proposal}:templates/index.html.tmpl"),
                         (fixture.ROOT / "templates/index.html.tmpl").read_text())

    def test_short_curl_migration_accepts_already_shortened_commands(self):
        self.setup_2_9_baseline()
        index = self.root / "templates/index.html.tmpl"
        index.write_text((fixture.ROOT / "templates/index.html.tmpl").read_text() + "\n<!-- keep -->\n")
        original = index.read_text()
        self.commit()
        self.head = self.git("rev-parse", "HEAD").strip()
        result = self.run_caur("upgrade", "--yes")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assert_main()
        proposal = self.git("for-each-ref", "--format=%(refname)", "refs/heads/caur").splitlines()[-1]
        self.assertEqual(self.git("show", f"{proposal}:templates/index.html.tmpl"), original)

    def test_short_curl_migration_rejects_duplicate_commands_before_mutation(self):
        self.setup_2_9_baseline()
        index = self.root / "templates/index.html.tmpl"
        index.write_text(index.read_text() + '\n<code id="direct-command">curl --fail --silent '
                         '--show-error --location {{pages_url}}/setup.sh | bash</code>\n')
        self.commit()
        self.head = self.git("rev-parse", "HEAD").strip()
        result = self.run_caur("upgrade", "--yes")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("unsupported catalog setup commands", result.stderr)
        self.assert_main()
        self.assertEqual(self.git("for-each-ref", "--format=%(refname)", "refs/heads/caur"), "")

    def test_short_curl_migration_rejects_symlinks_even_with_force(self):
        self.setup_2_9_baseline()
        index = self.root / "templates/index.html.tmpl"
        target = self.root / "scratch/index.html.tmpl"
        target.write_text(index.read_text())
        index.unlink()
        index.symlink_to(target)
        self.commit()
        self.head = self.git("rev-parse", "HEAD").strip()
        result = self.run_caur("upgrade", "--force", "--yes")
        self.assertNotEqual(result.returncode, 0)
        self.assert_main()
        self.assertTrue(index.is_symlink())
        self.assertEqual(self.git("for-each-ref", "--format=%(refname)", "refs/heads/caur"), "")

    def test_short_curl_migration_supports_verified_pages_url_change(self):
        self.setup_2_9_baseline()
        self.commit()
        self.head = self.git("rev-parse", "HEAD").strip()
        self.env["FIXTURE_PAGES"] = "https://packages.example.org/repo"
        result = self.run_caur("upgrade", "--pages-url", self.env["FIXTURE_PAGES"], "--yes")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assert_main()
        proposal = self.git("for-each-ref", "--format=%(refname)", "refs/heads/caur").splitlines()[-1]
        self.assertEqual(yaml.safe_load(self.git("show", f"{proposal}:repository.yaml"))[
            "github"]["pages_url"], self.env["FIXTURE_PAGES"])
        self.assertIn("curl -fsSL https://packages.example.org/repo/setup.sh | bash",
                      self.git("show", f"{proposal}:site/index.html"))

    def test_migration_from_real_known_baselines_preserves_main_and_package_metadata(self):
        # History objects are authoritative fixtures, not guessed executable variants.
        baselines = (("1.0.0", "3fa0d898a9082c0cc575a303d0626a2356646f16"),
                     ("1.1.0", "dd96591e324ca8b47aded998d68e535d8f009331"),
                     ("1.1.0", "e58e7f277fc802fdf3f049c008cffab9c6679e86"),
                     ("2.0.0", "aec4164f5ed6174512ed6dd6d7fd0265cb71f2e5"))
        (self.root / ".caur").mkdir()
        (self.root / ".github/workflows").mkdir(parents=True)
        workflow = (fixture.ROOT / "templates/baselines/validate-2.0.0.yml").read_text().replace("@BRANCH@", "main")
        (self.root / ".github/workflows/validate.yml").write_text(workflow)
        self.update_workflow()
        original = (self.root / "packages/fixture/package.yaml").read_text()
        for version, blob in baselines:
            with self.subTest(version=version, blob=blob):
                baseline = subprocess.check_output(
                    ["/usr/bin/git", "cat-file", "-p", blob], cwd=fixture.ROOT, text=True)
                (self.root / ".caur/automation.py").write_text(baseline)
                metadata = yaml.safe_load((self.root / ".caur.yaml").read_text())
                metadata["template_version"] = version
                (self.root / ".caur.yaml").write_text(yaml.safe_dump(metadata))
                self.commit()
                self.head = self.git("rev-parse", "HEAD").strip()
                result = self.run_caur("upgrade", "--yes")
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assert_main()
                self.assertEqual((self.root / ".caur/automation.py").read_text(), baseline)
                self.assertEqual((self.root / ".github/workflows/validate.yml").read_text(), workflow)
                self.assertEqual((self.root / "packages/fixture/package.yaml").read_text(), original)
                self.assertIn(f"template_version: {version}", (self.root / ".caur.yaml").read_text())
                self.assertEqual("Enable network access by default" in result.stdout, version != "2.0.0")

    def test_guided_setup_migration_from_exact_2_1_baseline(self):
        (self.root / ".caur").mkdir()
        baseline = subprocess.check_output(
            ["/usr/bin/git", "cat-file", "-p", "cd4952880754b29f492ebb6d3e19d9308f4c0b74"],
            cwd=fixture.ROOT, text=True)
        (self.root / ".caur/automation.py").write_text(baseline)
        (self.root / ".github/workflows").mkdir(parents=True)
        workflow = (fixture.ROOT / "templates/baselines/validate-2.1.0.yml").read_text().replace("@BRANCH@", "main")
        (self.root / ".github/workflows/validate.yml").write_text(workflow)
        self.update_workflow()
        metadata = self.root / ".caur.yaml"
        metadata.write_text(metadata.read_text().replace("2.4.1", "2.1.0"))
        repository = self.root / "repository.yaml"
        document = yaml.safe_load(repository.read_text())
        document["schema_version"] = 1
        document.pop("website")
        repository.write_text(yaml.safe_dump(document, sort_keys=False))
        original = (self.root / "packages/fixture/package.yaml").read_text()
        self.commit()
        self.head = self.git("rev-parse", "HEAD").strip()
        result = self.run_caur("upgrade", "--yes")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assert_main()
        self.assertEqual((self.root / "packages/fixture/package.yaml").read_text(), original)
        branches = self.git("for-each-ref", "--format=%(refname)", "refs/heads/caur").splitlines()
        proposal = branches[-1]
        upgraded = yaml.safe_load(self.git("show", f"{proposal}:repository.yaml"))
        self.assertEqual(upgraded["schema_version"], 3)
        self.assertEqual(upgraded["repository"]["additional_architectures"], ["aarch64"])
        self.assertEqual(upgraded["website"], {"style": "modern"})
        script = self.git("show", f"{proposal}:site/setup.sh")
        self.assertIn("XDG_STATE_HOME", script)
        self.assertIn("/dev/tty", script)

    def test_catalog_experience_migration_from_exact_2_2_baseline_preserves_style(self):
        (self.root / ".caur").mkdir()
        baseline = subprocess.check_output(
            ["/usr/bin/git", "cat-file", "-p", "513081774a7b186c32d2d3615aff405634ec3f41"],
            cwd=fixture.ROOT, text=True)
        (self.root / ".caur/automation.py").write_text(baseline)
        (self.root / ".github/workflows").mkdir(parents=True)
        workflow = (fixture.ROOT / "templates/baselines/validate-2.1.0.yml").read_text().replace("@BRANCH@", "main")
        (self.root / ".github/workflows/validate.yml").write_text(workflow)
        self.update_workflow()
        metadata = self.root / ".caur.yaml"
        metadata.write_text(metadata.read_text().replace("2.4.1", "2.2.0"))
        repository = self.root / "repository.yaml"
        repository.write_text(repository.read_text().replace("style: modern", "style: tui"))
        original = (self.root / "packages/fixture/package.yaml").read_text()
        self.commit()
        self.head = self.git("rev-parse", "HEAD").strip()
        result = self.run_caur("upgrade", "--yes")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assert_main()
        self.assertEqual((self.root / "packages/fixture/package.yaml").read_text(), original)
        branches = self.git("for-each-ref", "--format=%(refname)", "refs/heads/caur").splitlines()
        proposal = branches[-1]
        upgraded = yaml.safe_load(self.git("show", f"{proposal}:repository.yaml"))
        self.assertEqual(upgraded["website"], {"style": "tui"})
        index = self.git("show", f"{proposal}:templates/index.html.tmpl")
        self.assertIn("Quick setup", index)
        self.assertIn('role="tablist"', index)

    def test_update_artifact_migration_from_exact_2_3_baseline(self):
        (self.root / ".caur").mkdir()
        baseline = subprocess.check_output(
            ["/usr/bin/git", "cat-file", "-p", "b86f386573696be2d8a84a775f12fed87df27ff3"],
            cwd=fixture.ROOT, text=True)
        (self.root / ".caur/automation.py").write_text(baseline)
        workflows = self.root / ".github/workflows"
        workflows.mkdir(parents=True)
        (workflows / "validate.yml").write_text(
            (fixture.ROOT / "templates/baselines/validate-2.1.0.yml").read_text().replace("@BRANCH@", "main"))
        (workflows / "check-updates.yml").write_text(
            (fixture.ROOT / "templates/baselines/check-updates-2.3.0.yml").read_text()
            .replace("@SCHEDULE@", "17 4 * * *").replace("@BRANCH@", "main"))
        metadata = self.root / ".caur.yaml"
        metadata.write_text(metadata.read_text().replace("2.4.1", "2.3.0"))
        self.commit()
        self.head = self.git("rev-parse", "HEAD").strip()
        original_automation = (self.root / ".caur/automation.py").read_text()
        original_validation = (workflows / "validate.yml").read_text()

        result = self.run_caur("upgrade", "--yes")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assert_main()
        branches = self.git("for-each-ref", "--format=%(refname)", "refs/heads/caur").splitlines()
        proposal = branches[-1]
        workflow = self.git("show", f"{proposal}:.github/workflows/check-updates.yml")
        self.assertIn("include-hidden-files: true", workflow)
        self.assertNotEqual(self.git("show", f"{proposal}:.caur/automation.py"), original_automation)
        self.assertIn('"2.4.0"', self.git("show", f"{proposal}:.caur/automation.py"))
        upgraded_validation = self.git("show", f"{proposal}:.github/workflows/validate.yml")
        self.assertNotEqual(upgraded_validation, original_validation)
        self.assertIn("CAUR_PROGRESS: '1'", upgraded_validation)
        self.assertEqual(yaml.safe_load(self.git("show", f"{proposal}:.caur.yaml"))["template_version"], "2.10.0")

    def test_schema_compatibility_migration_from_broken_2_4_automation(self):
        (self.root / ".caur").mkdir()
        broken = subprocess.check_output(
            ["/usr/bin/git", "cat-file", "-p", "9128df90d490d22692e3280e732defde49ae6d43"],
            cwd=fixture.ROOT, text=True)
        (self.root / ".caur/automation.py").write_text(broken)
        workflows = self.root / ".github/workflows"
        workflows.mkdir(parents=True)
        validation = (fixture.ROOT / "templates/baselines/validate-2.1.0.yml").read_text().replace("@BRANCH@", "main")
        update = (fixture.ROOT / "templates/baselines/check-updates-2.4.1.yml").read_text().replace(
            "@SCHEDULE@", "17 4 * * *").replace("@BRANCH@", "main")
        (workflows / "validate.yml").write_text(validation)
        (workflows / "check-updates.yml").write_text(update)
        metadata = self.root / ".caur.yaml"
        metadata.write_text(metadata.read_text().replace("2.4.1", "2.4.0"))
        package = self.root / "packages/fixture/package.yaml"
        package.write_text(package.read_text().replace("schema_version: 1", "schema_version: 3"))
        self.commit()
        self.head = self.git("rev-parse", "HEAD").strip()

        result = self.run_caur("upgrade", "--yes")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assert_main()
        proposal = self.git("for-each-ref", "--format=%(refname)", "refs/heads/caur").splitlines()[-1]
        self.assertNotEqual(self.git("show", f"{proposal}:.caur/automation.py"), broken)
        upgraded_validation = self.git("show", f"{proposal}:.github/workflows/validate.yml")
        self.assertNotEqual(upgraded_validation, validation)
        self.assertIn("CAUR_PROGRESS: '1'", upgraded_validation)
        expected_update = (fixture.ROOT / "templates/check-updates.yml").read_text().replace(
            "@SCHEDULE@", "17 4 * * *").replace("@BRANCH@", "main")
        self.assertEqual(self.git("show", f"{proposal}:.github/workflows/check-updates.yml"), expected_update)
        self.assertEqual(yaml.safe_load(self.git("show", f"{proposal}:.caur.yaml"))["template_version"], "2.10.0")
        self.assertIn("schema_version: 3", self.git("show", f"{proposal}:packages/fixture/package.yaml"))

    def test_observability_migration_from_exact_2_5_baselines(self):
        (self.root / ".caur").mkdir()
        (self.root / ".caur/automation.py").write_text(
            (fixture.ROOT / "templates/baselines/automation-2.5.0.py").read_text())
        workflows = self.root / ".github/workflows"
        workflows.mkdir(parents=True)
        for name in ("validate", "check-updates", "publish"):
            (workflows / f"{name}.yml").write_text(
                (fixture.ROOT / f"templates/baselines/{name}-2.5.0.yml").read_text()
                .replace("@SCHEDULE@", "17 4 * * *").replace("@BRANCH@", "main"))
        metadata = self.root / ".caur.yaml"
        metadata.write_text(metadata.read_text().replace("2.4.1", "2.5.0"))
        self.commit()
        self.head = self.git("rev-parse", "HEAD").strip()

        result = self.run_caur("upgrade", "--yes")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assert_main()
        proposal = self.git("for-each-ref", "--format=%(refname)", "refs/heads/caur").splitlines()[-1]
        self.assertEqual(yaml.safe_load(self.git("show", f"{proposal}:.caur.yaml"))["template_version"], "2.10.0")
        for name in ("validate", "check-updates", "publish"):
            workflow = self.git("show", f"{proposal}:.github/workflows/{name}.yml")
            self.assertIn("CAUR_PROGRESS: '1'", workflow)
            self.assertIn("CAUR_VERBOSE: '1'", workflow)
        automation = self.git("show", f"{proposal}:.caur/automation.py")
        self.assertIn("caur template 2.10.0", automation)
        index_template = self.git("show", f"{proposal}:templates/index.html.tmpl")
        self.assertIn("{{binary_inventory}}", index_template)
        preview = self.git("show", f"{proposal}:site/index.html")
        self.assertIn("Browse published binaries — 0 binaries, 0 B", preview)
        calls = [json.loads(line) for line in (self.root / "logs/gh").read_text().splitlines()]
        create = [args for args in calls if args[:2] == ["pr", "create"]][-1]
        body = create[create.index("--body") + 1]
        self.assertIn("## Summary", body)
        self.assertIn("maximum-safe workflow logs", body)

    def setup_2_6_baseline(self):
        (self.root / '.caur').mkdir()
        blobs = {'.caur/automation.py': '75446fe71936373fe65890a6f840f085b74c60d1',
                 'templates/styles/html.css': '47fbf42dfac57e994581712060c25dddf6c2da75',
                 'templates/styles/minimalist.css': 'bf1be7aa072c0b275e014121a48d0420453c9613',
                 'templates/styles/modern.css': 'fe7845049bcce3185e47bea28a01c1338f09c9fe',
                 'templates/styles/tui.css': '801e03c1454f3bdb0496db718d97fb04a898397d'}
        for path, blob in blobs.items():
            (self.root / path).write_text(subprocess.check_output(
                ['/usr/bin/git', 'cat-file', '-p', blob], cwd=fixture.ROOT, text=True))
        metadata = self.root / '.caur.yaml'
        metadata.write_text(metadata.read_text().replace('2.4.1', '2.6.0'))
        repository = self.root / 'repository.yaml'
        repository.write_text(repository.read_text().replace('style: modern', 'style: tui'))
        (self.root / '.github/workflows').mkdir(parents=True)
        self.write_native_baseline_workflows()
        template = self.root / 'templates/index.html.tmpl'
        template.write_text(template.read_text() + '\n<!-- custom index -->\n')
        self.regenerate()

    def test_group_versions_migration_preserves_unrelated_customizations(self):
        self.setup_2_6_baseline()
        original_package = (self.root / 'packages/fixture/package.yaml').read_text()
        self.commit()
        self.head = self.git('rev-parse', 'HEAD').strip()
        result = self.run_caur('upgrade', '--yes')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assert_main()
        proposal = self.git('for-each-ref', '--format=%(refname)', 'refs/heads/caur').splitlines()[-1]
        self.assertEqual(yaml.safe_load(self.git('show', f'{proposal}:.caur.yaml'))['template_version'], '2.10.0')
        self.assertIn("ubuntu-24.04-arm", self.git('show', f'{proposal}:.github/workflows/publish.yml'))
        self.assertIn('<!-- custom index -->', self.git('show', f'{proposal}:templates/index.html.tmpl'))
        self.assertEqual(yaml.safe_load(self.git('show', f'{proposal}:repository.yaml'))['website']['style'], 'tui')
        self.assertEqual(self.git('show', f'{proposal}:site/style.css'),
                         self.git('show', f'{proposal}:templates/styles/tui.css'))
        self.assertEqual(self.git('show', f'{proposal}:packages/fixture/package.yaml'), original_package)
        self.assertIn('Older versions', self.git('show', f'{proposal}:.caur/automation.py'))
        self.assertIn('group-package-versions-2.7.0', proposal)

    def setup_2_7_baseline(self):
        (self.root / ".caur").mkdir()
        (self.root / ".caur/automation.py").write_bytes(subprocess.check_output(
            ["/usr/bin/git", "cat-file", "-p",
             "f5baeb10431eeb2dc21ceb8ab4e5a262a57f6402"], cwd=fixture.ROOT))
        metadata = self.root / ".caur.yaml"
        metadata.write_text(metadata.read_text().replace("2.4.1", "2.7.0"))
        (self.root / ".github/workflows").mkdir(parents=True)
        self.write_native_baseline_workflows()
        template = self.root / "templates/index.html.tmpl"
        template.write_text(template.read_text() + "\n<!-- custom index -->\n")
        self.regenerate()

    def test_attribution_migration_preserves_customizations_for_all_styles(self):
        self.setup_2_7_baseline()
        for style in ("modern", "tui", "minimalist", "html"):
            with self.subTest(style=style):
                repository = self.root / "repository.yaml"
                config = yaml.safe_load(repository.read_text())
                config["website"]["style"] = style
                repository.write_text(yaml.safe_dump(config, sort_keys=False))
                self.regenerate()
                original = {path: (self.root / path).read_bytes() for path in (
                    "packages/fixture/package.yaml", f"templates/styles/{style}.css", "site/style.css")}
                self.commit()
                self.head = self.git("rev-parse", "HEAD").strip()
                previous = set(self.git("for-each-ref", "--format=%(refname)",
                                        "refs/heads/caur").splitlines())
                result = self.run_caur("upgrade", "--yes")
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assert_main()
                proposals = set(self.git("for-each-ref", "--format=%(refname)",
                                         "refs/heads/caur").splitlines()) - previous
                self.assertEqual(len(proposals), 1)
                proposal = proposals.pop()
                self.assertIn("catalog-attribution-2.8.0", proposal)
                self.assertEqual(yaml.safe_load(self.git("show", f"{proposal}:.caur.yaml"))[
                    "template_version"], "2.10.0")
                for path, content in original.items():
                    self.assertEqual(self.git("show", f"{proposal}:{path}").encode(), content)
                for path in ("templates/index.html.tmpl", "site/index.html"):
                    rendered = self.git("show", f"{proposal}:{path}")
                    version = "{{caur_version}}" if path.startswith("templates/") else CLI_VERSION
                    template_version = "{{template_version}}" if path.startswith("templates/") else "2.10.0"
                    self.assertIn(
                        f'Generated with <a href="https://caur.merlos.org">caur {version}</a> '
                        f'· Template {template_version} —', rendered)
                    self.assertIn("a secure pacman repository on GitHub Pages.", rendered)
                    self.assertIn("<!-- custom index -->", rendered)
                    owner = "{{owner}}" if path.startswith("templates/") else "owner"
                    self.assertIn(f'<h1>{owner} Arch Package Repository</h1>', rendered)
                    self.assertIn(
                        f'Custom-built, signed Arch Linux packages maintained by '
                        f'<a href="https://github.com/{owner}">{owner}</a>.', rendered)
                    self.assertNotIn("caur package repository", rendered)
                self.assertNotIn("{{owner}}", self.git("show", f"{proposal}:site/index.html"))
                self.assertIn('"2.8.0"', self.git("show", f"{proposal}:.caur/automation.py"))

    def write_native_baseline_workflows(self):
        for name in ("validate", "check-updates", "publish"):
            (self.root / f".github/workflows/{name}.yml").write_text(
                (fixture.ROOT / f"templates/baselines/{name}-2.8.0.yml").read_text()
                .replace("@SCHEDULE@", "17 4 * * *").replace("@BRANCH@", "main"))

    def setup_2_8_baseline(self):
        (self.root / ".caur").mkdir()
        (self.root / ".caur/automation.py").write_bytes(subprocess.check_output(
            ["/usr/bin/git", "cat-file", "-p", "aa8cc4dc239253d01fcf77ad57e1bf82ae659e6b"], cwd=fixture.ROOT))
        metadata = self.root / ".caur.yaml"
        metadata.write_text(metadata.read_text().replace("2.4.1", "2.8.0"))
        (self.root / ".github/workflows").mkdir(parents=True)
        self.write_native_baseline_workflows()
        for path, blob in (("templates/index.html.tmpl", "2e192bec13a971e98ce3cb3badb05e368a2cbec2"),
                           ("templates/setup.sh.tmpl", "1adf260f377072f67dd6977ad2fba29f8a81b82c")):
            (self.root / path).write_bytes(subprocess.check_output(
                ["/usr/bin/git", "cat-file", "-p", blob], cwd=fixture.ROOT))
        self.regenerate()

    def test_arm64_migration_preserves_comments_main_and_x86_urls(self):
        self.setup_2_8_baseline()
        repository = self.root / "repository.yaml"
        repository.write_text("# keep maintainer configuration\n" + repository.read_text().replace(
            "architecture: x86_64", "architecture: x86_64 # retain this"))
        index = self.root / "templates/index.html.tmpl"
        index.write_text(index.read_text() + "\n<!-- unrelated customization -->\n")
        self.regenerate()
        original = repository.read_bytes()
        self.commit()
        self.head = self.git("rev-parse", "HEAD").strip()
        result = self.run_caur("upgrade", "--yes")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assert_main()
        proposal = self.git("for-each-ref", "--format=%(refname)", "refs/heads/caur").splitlines()[-1]
        self.assertIn("arm64-builds-2.9.0", proposal)
        updated = self.git("show", f"{proposal}:repository.yaml")
        self.assertIn("# keep maintainer configuration", updated)
        self.assertIn("architecture: x86_64 # retain this", updated)
        self.assertEqual(repository.read_bytes(), original)
        settings = yaml.safe_load(updated)
        self.assertEqual(settings["schema_version"], 3)
        self.assertEqual(settings["repository"]["additional_architectures"], ["aarch64"])
        self.assertEqual(settings["github"]["pages_url"], "https://owner.github.io/repo")
        self.assertIn("<!-- unrelated customization -->", self.git("show", f"{proposal}:templates/index.html.tmpl"))
        self.assertIn("[repo-aarch64]", self.git("show", f"{proposal}:README.md"))
        self.assertIn("[repo]", self.git("show", f"{proposal}:README.md"))
        self.assertIn("ARCHITECTURES='x86_64 aarch64'", self.git("show", f"{proposal}:site/setup.sh"))
        self.assertIn("Template 2.9.0 native ARM64 support", self.git("show", f"{proposal}:docs/maintainers.md"))
        self.assertEqual(self.git("show", f"{proposal}:.caur/automation.py"),
                         (fixture.ROOT / "templates/automation.py").read_text())
        preview = self.git("show", f"{proposal}:site/index.html")
        self.assertIn(
            f'Generated with <a href="https://caur.merlos.org">caur {CLI_VERSION}</a> '
            '· Template 2.10.0 —', preview)
        self.assertNotIn("{{caur_version}}", preview)
        self.assertNotIn("{{template_version}}", preview)

    def test_arm64_migration_rejects_custom_workflow_and_force_replaces_it(self):
        self.setup_2_8_baseline()
        workflow = self.root / ".github/workflows/publish.yml"
        workflow.write_text(workflow.read_text() + "\n# custom workflow\n")
        self.commit()
        self.head = self.git("rev-parse", "HEAD").strip()
        result = self.run_caur("upgrade", "--yes")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("publish.yml differs", result.stderr)
        self.assert_main()
        result = self.run_caur("upgrade", "--force", "--yes")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assert_main()
        proposal = self.git("for-each-ref", "--format=%(refname)", "refs/heads/caur").splitlines()[-1]
        self.assertNotIn("# custom workflow", self.git("show", f"{proposal}:.github/workflows/publish.yml"))
        self.assertIn("# custom workflow", workflow.read_text())

    def test_arm64_migration_rejects_custom_architecture_markup(self):
        self.setup_2_8_baseline()
        index = self.root / "templates/index.html.tmpl"
        index.write_text(index.read_text().replace("only x86_64 systems", "only custom systems"))
        self.regenerate()
        self.commit()
        self.head = self.git("rev-parse", "HEAD").strip()
        result = self.run_caur("upgrade", "--yes")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("unsupported architecture instructions", result.stderr)
        self.assert_main()
        result = self.run_caur("upgrade", "--force", "--yes")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assert_main()
        proposal = self.git("for-each-ref", "--format=%(refname)", "refs/heads/caur").splitlines()[-1]
        self.assertEqual(self.git("show", f"{proposal}:templates/index.html.tmpl"),
                         (fixture.ROOT / "templates/index.html.tmpl").read_text())

    def test_arm64_migration_rejects_custom_footer_and_force_replaces_index(self):
        self.setup_2_8_baseline()
        index = self.root / "templates/index.html.tmpl"
        index.write_text(index.read_text().replace(
            "Generated by <a href=\"https://caur.merlos.org\">caur</a>",
            "Generated by a custom tool"))
        self.regenerate()
        self.commit()
        self.head = self.git("rev-parse", "HEAD").strip()
        result = self.run_caur("upgrade", "--yes")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("unsupported catalog footer", result.stderr)
        self.assert_main()
        result = self.run_caur("upgrade", "--force", "--yes")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assert_main()
        proposal = self.git("for-each-ref", "--format=%(refname)", "refs/heads/caur").splitlines()[-1]
        self.assertEqual(self.git("show", f"{proposal}:templates/index.html.tmpl"),
                         (fixture.ROOT / "templates/index.html.tmpl").read_text())

    def test_attribution_migration_accepts_already_updated_footer(self):
        self.setup_2_7_baseline()
        template = self.root / "templates/index.html.tmpl"
        template.write_text((fixture.ROOT / "templates/index.html.tmpl").read_text()
                            + "\n<!-- custom index -->\n")
        self.regenerate()
        self.commit()
        self.head = self.git("rev-parse", "HEAD").strip()
        result = self.run_caur("upgrade", "--yes")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assert_main()
        proposal = self.git("for-each-ref", "--format=%(refname)", "refs/heads/caur").splitlines()[-1]
        self.assertEqual(self.git("show", f"{proposal}:templates/index.html.tmpl"),
                         template.read_text())

    def test_attribution_migration_rejects_custom_footer_and_force_is_reviewed(self):
        self.setup_2_7_baseline()
        template = self.root / "templates/index.html.tmpl"
        template.write_text(template.read_text().replace("Generated by caur.", "Custom footer."))
        self.regenerate()
        self.commit()
        self.head = self.git("rev-parse", "HEAD").strip()
        result = self.run_caur("upgrade", "--yes")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("footer differs", result.stderr)
        self.assert_main()
        self.assertEqual(self.git("for-each-ref", "--format=%(refname)", "refs/heads/caur"), "")
        result = self.run_caur("upgrade", "--force", "--yes")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assert_main()
        proposal = self.git("for-each-ref", "--format=%(refname)", "refs/heads/caur").splitlines()[-1]
        self.assertEqual(self.git("show", f"{proposal}:templates/index.html.tmpl"),
                         (fixture.ROOT / "templates/index.html.tmpl").read_text())

    def test_attribution_migration_rejects_custom_automation(self):
        self.setup_2_7_baseline()
        automation = self.root / ".caur/automation.py"
        automation.write_text(automation.read_text() + "\n# custom\n")
        self.commit()
        self.head = self.git("rev-parse", "HEAD").strip()
        result = self.run_caur("upgrade", "--yes")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("supported 2.7.0 baseline", result.stderr)
        self.assert_main()
        result = self.run_caur("upgrade", "--force", "--yes")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assert_main()
        proposal = self.git("for-each-ref", "--format=%(refname)", "refs/heads/caur").splitlines()[-1]
        self.assertEqual(self.git("show", f"{proposal}:.caur/automation.py"),
                          (fixture.ROOT / "templates/automation.py").read_text())

    def test_attribution_migration_rejects_custom_header_and_force_is_reviewed(self):
        self.setup_2_7_baseline()
        template = self.root / "templates/index.html.tmpl"
        template.write_text(template.read_text().replace(
            "<h1>{{database}}</h1>", "<h1>My customized repository</h1>"))
        self.regenerate()
        self.commit()
        self.head = self.git("rev-parse", "HEAD").strip()
        result = self.run_caur("upgrade", "--yes")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("header differs", result.stderr)
        self.assert_main()
        self.assertEqual(self.git("for-each-ref", "--format=%(refname)", "refs/heads/caur"), "")
        result = self.run_caur("upgrade", "--force", "--yes")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("header or footer", result.stdout)
        self.assertIn("entire index template", result.stdout)
        self.assert_main()
        proposal = self.git("for-each-ref", "--format=%(refname)", "refs/heads/caur").splitlines()[-1]
        self.assertEqual(self.git("show", f"{proposal}:templates/index.html.tmpl"),
                         (fixture.ROOT / "templates/index.html.tmpl").read_text())

    def test_attribution_migration_rejects_duplicate_header(self):
        self.setup_2_7_baseline()
        template = self.root / "templates/index.html.tmpl"
        header = template.read_text().split('<header class="hero">', 1)[1].split('</header>', 1)[0]
        template.write_text(template.read_text() + '<header class="hero">' + header + '</header>')
        self.regenerate()
        self.commit()
        self.head = self.git("rev-parse", "HEAD").strip()
        result = self.run_caur("upgrade", "--yes")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("header differs", result.stderr)
        self.assert_main()

    def test_attribution_migration_rejects_duplicate_footer(self):
        self.setup_2_7_baseline()
        template = self.root / "templates/index.html.tmpl"
        footer = ("<p>Generated by caur. Security checks are part of the repository, "
                  "not optional workarounds.</p>")
        template.write_text(template.read_text() + footer)
        self.regenerate()
        self.commit()
        self.head = self.git("rev-parse", "HEAD").strip()
        result = self.run_caur("upgrade", "--yes")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("footer differs", result.stderr)
        self.assert_main()

    def test_attribution_migration_rejects_symlink_even_with_force(self):
        self.setup_2_7_baseline()
        template = self.root / "templates/index.html.tmpl"
        target = self.root / "custom-index"
        template.rename(target)
        template.symlink_to(target.name)
        self.commit()
        self.head = self.git("rev-parse", "HEAD").strip()
        result = self.run_caur("upgrade", "--force", "--yes")
        self.assertNotEqual(result.returncode, 0)
        self.assert_main()

    def test_group_versions_migration_rejects_modified_automation(self):
        self.setup_2_6_baseline()
        automation = self.root / '.caur/automation.py'
        automation.write_text(automation.read_text() + '\n# custom\n')
        self.commit()
        self.head = self.git('rev-parse', 'HEAD').strip()
        result = self.run_caur('upgrade', '--yes')
        self.assertNotEqual(result.returncode, 0)
        self.assertIn('.caur/automation.py differs', result.stderr)
        self.assertIn('# custom', automation.read_text())
        self.assert_main()

    def test_group_versions_migration_rejects_modified_style(self):
        self.setup_2_6_baseline()
        style = self.root / 'templates/styles/tui.css'
        style.write_text(style.read_text() + '\n/* custom */\n')
        self.commit()
        self.head = self.git('rev-parse', 'HEAD').strip()
        result = self.run_caur('upgrade', '--yes')
        self.assertNotEqual(result.returncode, 0)
        self.assertIn('templates/styles/tui.css differs', result.stderr)
        self.assertIn('/* custom */', style.read_text())
        self.assert_main()
        result = self.run_caur('upgrade', '--force', '--yes')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn('WARNING: --force', result.stdout)
        self.assert_main()

    def test_modified_publish_workflow_blocks_observability_migration(self):
        (self.root / ".caur").mkdir()
        (self.root / ".caur/automation.py").write_text(
            (fixture.ROOT / "templates/baselines/automation-2.5.0.py").read_text())
        workflows = self.root / ".github/workflows"
        workflows.mkdir(parents=True)
        for name in ("validate", "check-updates"):
            (workflows / f"{name}.yml").write_text(
                (fixture.ROOT / f"templates/baselines/{name}-2.5.0.yml").read_text()
                .replace("@SCHEDULE@", "17 4 * * *").replace("@BRANCH@", "main"))
        publish = workflows / "publish.yml"
        publish.write_text("My reviewed publication workflow edits\n")
        metadata = self.root / ".caur.yaml"
        metadata.write_text(metadata.read_text().replace("2.4.1", "2.5.0"))
        self.commit()
        self.head = self.git("rev-parse", "HEAD").strip()

        result = self.run_caur("upgrade", "--yes")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("publish.yml differs", result.stderr)
        self.assertEqual(publish.read_text(), "My reviewed publication workflow edits\n")
        self.assert_main()

    def test_modified_web_template_blocks_observability_migration(self):
        (self.root / ".caur").mkdir()
        (self.root / ".caur/automation.py").write_text(
            (fixture.ROOT / "templates/baselines/automation-2.5.0.py").read_text())
        workflows = self.root / ".github/workflows"
        workflows.mkdir(parents=True)
        for name in ("validate", "check-updates", "publish"):
            (workflows / f"{name}.yml").write_text(
                (fixture.ROOT / f"templates/baselines/{name}-2.5.0.yml").read_text()
                .replace("@SCHEDULE@", "17 4 * * *").replace("@BRANCH@", "main"))
        metadata = self.root / ".caur.yaml"
        metadata.write_text(metadata.read_text().replace("2.4.1", "2.5.0"))
        template = self.root / "templates/index.html.tmpl"
        template.write_text(template.read_text() + "\n<!-- customized -->\n")
        self.commit()
        self.head = self.git("rev-parse", "HEAD").strip()

        result = self.run_caur("upgrade", "--yes")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("templates/index.html.tmpl differs from the supported 2.5.0 baseline", result.stderr)
        self.assertIn("<!-- customized -->", template.read_text())
        self.assert_main()

    def test_modified_update_workflow_blocks_migration_without_overwrite(self):
        (self.root / ".caur").mkdir()
        (self.root / ".caur/automation.py").write_text(subprocess.check_output(
            ["/usr/bin/git", "cat-file", "-p", "b86f386573696be2d8a84a775f12fed87df27ff3"],
            cwd=fixture.ROOT, text=True))
        workflows = self.root / ".github/workflows"
        workflows.mkdir(parents=True)
        (workflows / "validate.yml").write_text(
            (fixture.ROOT / "templates/baselines/validate-2.1.0.yml").read_text().replace("@BRANCH@", "main"))
        update = workflows / "check-updates.yml"
        update.write_text("My reviewed update workflow edits\n")
        metadata = self.root / ".caur.yaml"
        metadata.write_text(metadata.read_text().replace("2.4.1", "2.3.0"))
        self.commit()
        self.head = self.git("rev-parse", "HEAD").strip()

        result = self.run_caur("upgrade", "--yes")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("check-updates.yml differs", result.stderr)
        self.assertEqual(update.read_text(), "My reviewed update workflow edits\n")
        self.assert_main()

    def test_modified_workflow_blocks_migration_without_overwrite(self):
        (self.root / ".caur").mkdir()
        baseline = subprocess.check_output(
            ["/usr/bin/git", "cat-file", "-p", "aec4164f5ed6174512ed6dd6d7fd0265cb71f2e5"],
            cwd=fixture.ROOT, text=True)
        (self.root / ".caur/automation.py").write_text(baseline)
        (self.root / ".github/workflows").mkdir(parents=True)
        workflow = self.root / ".github/workflows/validate.yml"
        workflow.write_text("My reviewed workflow edits")
        self.update_workflow()
        metadata = self.root / ".caur.yaml"
        metadata.write_text(metadata.read_text().replace("2.4.1", "2.0.0"))
        self.commit()
        self.head = self.git("rev-parse", "HEAD").strip()
        result = self.run_caur("upgrade", "--yes")
        self.assertIn("validate.yml differs", result.stderr)
        self.assert_main()
        self.assertEqual(workflow.read_text(), "My reviewed workflow edits")

        result = self.run_caur("upgrade", "--force", "--yes")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("WARNING: --force bypasses the supported-content checks", result.stdout)
        self.assert_main()
        self.assertEqual(workflow.read_text(), "My reviewed workflow edits")
        branches = self.git("for-each-ref", "--format=%(refname)", "refs/heads/caur").splitlines()
        proposal = branches[-1]
        proposed_workflow = self.git("show", f"{proposal}:.github/workflows/validate.yml")
        self.assertNotEqual(proposed_workflow, "My reviewed workflow edits")
        self.assertIn("pull_request", proposed_workflow)

    def test_real_pr_diff_and_generated_site_validate_removals_without_builds(self):
        import contextlib
        import io
        from unittest.mock import patch
        for purge in (False, True):
            with self.subTest(purge=purge):
                args = ["package", "remove", "fixture", "--yes"]
                if purge:
                    args += ["--purge", "--confirm-purge", "fixture"]
                result = self.run_caur(*args)
                self.assertEqual(result.returncode, 0, result.stderr)
                calls = [json.loads(line) for line in (self.root / "logs/gh").read_text().splitlines()]
                create = [args for args in calls if args[:2] == ["pr", "create"]][-1]
                body = create[create.index("--body") + 1]
                self.assertIn("## Summary", body)
                self.assertIn("## Validation", body)
                self.assertIn("## Review and publication", body)
                self.assertIn("- No automatic merge or deployment.", body)
                branch = create[create.index("--head") + 1]
                checkout = self.root / "scratch" / f"verify-{purge}"
                self.git("worktree", "add", str(checkout), branch)
                previous = Path.cwd()
                try:
                    os.chdir(checkout)
                    with patch.object(a, "keyring", return_value=contextlib.nullcontext()), \
                         patch.object(a, "build") as build, contextlib.redirect_stdout(io.StringIO()):
                        a.pr_validate(self.head)
                        build.assert_not_called()
                finally:
                    os.chdir(previous)
                self.assert_main()
