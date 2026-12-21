"""Release packaging and publication contracts without network or host makepkg."""
import hashlib
import importlib.util
import contextlib
import io
import os
from pathlib import Path
import subprocess
import sys
import tarfile
import tempfile
import unittest
from unittest.mock import patch

import yaml


ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("release", ROOT / "packaging/release.py")
release = importlib.util.module_from_spec(spec)
spec.loader.exec_module(release)
with patch.dict(sys.modules, {"release": release}):
    validation_spec = importlib.util.spec_from_file_location(
        "validate_release", ROOT / "packaging/validate_release.py")
    validation = importlib.util.module_from_spec(validation_spec)
    validation_spec.loader.exec_module(validation)


class ReleaseTests(unittest.TestCase):
    def fixture(self, root):
        (root / "Cargo.toml").write_text('[package]\nname = "caur"\nversion = "1.2.3"\n')
        for name in ("Cargo.lock", "LICENSE", "README.md"):
            (root / name).write_text("fixture\n")
        for name in ("src", "templates", "packaging"):
            (root / name).mkdir()
        (root / "src/main.rs").write_text("fn main() {}\n")
        (root / "packaging/PKGBUILD.in").write_text(
            (ROOT / "packaging/PKGBUILD.in").read_text())

    def fake_run(self, *args, cwd):
        if args[:2] == ("cargo", "vendor"):
            vendor = Path(args[-1])
            vendor.mkdir()
            (vendor / "fixture.rs").write_text("vendored\n")
            return f'[source.vendored-sources]\ndirectory = "{vendor}"\n'
        self.assertEqual(args, ("makepkg", "--printsrcinfo"))
        return "pkgbase = caur\npkgver = 1.2.3\npkgname = caur\n"

    def test_arch_bundle_checksums_stable_layout_and_reproducibility(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            self.fixture(root)
            outputs = [root / "first", root / "second"]
            with patch.object(release, "ROOT", root), patch.object(release, "run", self.fake_run):
                for output in outputs:
                    with patch.object(sys, "argv", ["release.py", "--github-repository", "merlos/caur",
                                                  "--tag", "v1.2.3", "--output", str(output)]), \
                            contextlib.redirect_stdout(io.StringIO()):
                        release.main()
            for name in ("caur-1.2.3.tar.gz", "caur-1.2.3-arch.src.tar.gz",
                         "PKGBUILD", ".SRCINFO", "SHA256SUMS"):
                self.assertEqual((outputs[0] / name).read_bytes(), (outputs[1] / name).read_bytes())
            output = outputs[0]
            with tarfile.open(output / "caur-1.2.3-arch.src.tar.gz") as archive:
                self.assertEqual(archive.getnames(), [".SRCINFO", "PKGBUILD", "caur-1.2.3.tar.gz"])
                self.assertEqual(archive.extractfile("PKGBUILD").read(), (output / "PKGBUILD").read_bytes())
                for member in archive:
                    self.assertTrue(member.isfile())
                    self.assertEqual((member.uid, member.gid, member.mtime), (0, 0, 0))
            digest = hashlib.sha256((output / "caur-1.2.3.tar.gz").read_bytes()).hexdigest()
            recipe = (output / "PKGBUILD").read_text()
            self.assertIn(digest, recipe)
            self.assertIn("https://github.com/merlos/caur/releases/download/v$pkgver/caur-$pkgver.tar.gz", recipe)
            self.assertNotIn("SKIP", recipe)
            with tarfile.open(output / "caur-1.2.3.tar.gz") as archive:
                self.assertIn("caur-1.2.3/vendor/fixture.rs", archive.getnames())
                self.assertNotIn("PKGBUILD", [Path(name).name for name in archive.getnames()])
                config = archive.extractfile("caur-1.2.3/.cargo/config.toml").read()
                self.assertIn(b'directory = "vendor"', config)
            for line in (output / "SHA256SUMS").read_text().splitlines():
                checksum, name = line.split("  ")
                self.assertEqual(checksum, hashlib.sha256((output / name).read_bytes()).hexdigest())

    def test_tag_validation_and_no_overwrite(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            self.fixture(root)
            self.assertEqual(release.release_version(root, "v1.2.3"), "1.2.3")
            for tag in ("1.2.3", "v1.2.4", "v1.2.3-rc1", "v1.2.3\n"):
                with self.assertRaises(ValueError):
                    release.release_version(root, tag)
            with patch.object(release, "ROOT", root), patch.object(release, "run") as run:
                for extra in ([], ["--github-repository", "https://github.com/merlos/caur"]):
                    with patch.object(sys, "argv", ["release.py", "--output", str(root)] + extra), \
                            contextlib.redirect_stderr(io.StringIO()):
                        with self.assertRaises(SystemExit):
                            release.main()
                run.assert_not_called()

    def test_version_bump_script_updates_manifest_and_only_caur_lock_entry(self):
        cases = {"-x": "2.0.0", "-xy": "1.3.0", "-xyz": "1.2.4"}
        script = ROOT / "scripts/bump.sh"
        for option, expected in cases.items():
            with self.subTest(option=option), tempfile.TemporaryDirectory() as temp:
                root = Path(temp)
                (root / "scripts").mkdir()
                (root / "scripts/bump.sh").write_bytes(script.read_bytes())
                (root / "Cargo.toml").write_text(
                    '[package]\nname = "caur"\nversion = "1.2.3"\n\n'
                    '[dependencies]\nfixture = "1.2.3"\n')
                (root / "Cargo.lock").write_text(
                    'version = 3\n\n[[package]]\nname = "caur"\nversion = "1.2.3"\n'
                    'dependencies = [\n "fixture",\n]\n\n[[package]]\n'
                    'name = "fixture"\nversion = "1.2.3"\n')

                result = subprocess.run(["sh", str(root / "scripts/bump.sh"), option],
                                        cwd="/", capture_output=True, text=True)
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertIn(f"1.2.3 -> {expected}", result.stdout)
                self.assertIn("ask the agent to update", result.stdout)
                self.assertIn(f'version = "{expected}"', (root / "Cargo.toml").read_text())
                self.assertIn('fixture = "1.2.3"', (root / "Cargo.toml").read_text())
                lock = (root / "Cargo.lock").read_text()
                self.assertIn(f'name = "caur"\nversion = "{expected}"', lock)
                self.assertIn('name = "fixture"\nversion = "1.2.3"', lock)

    def test_version_bump_script_rejects_invalid_input_without_changes(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            (root / "scripts").mkdir()
            (root / "scripts/bump.sh").write_bytes((ROOT / "scripts/bump.sh").read_bytes())
            manifest = '[package]\nname = "caur"\nversion = "1.2.3"\n'
            lock = 'version = 3\n\n[[package]]\nname = "caur"\nversion = "9.9.9"\n'
            (root / "Cargo.toml").write_text(manifest)
            (root / "Cargo.lock").write_text(lock)
            result = subprocess.run(["sh", str(root / "scripts/bump.sh"), "-xyz"],
                                    capture_output=True, text=True)
            self.assertNotEqual(result.returncode, 0)
            self.assertEqual((root / "Cargo.toml").read_text(), manifest)
            self.assertEqual((root / "Cargo.lock").read_text(), lock)

    def test_archive_rejects_symlinks(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            (root / "link").symlink_to("/etc/passwd")
            with self.assertRaises(ValueError):
                release.write_archive(root / "archive.tar.gz", [(root / "link", "link")])

    def test_container_validation_never_mounts_checkout_or_builds_online(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            self.fixture(root)
            (root / ".secret").write_text("must not be mounted")
            output = root / "result"
            events = []
            mounted = None

            @contextlib.contextmanager
            def arch(scratch):
                nonlocal mounted
                mounted = Path(scratch)
                self.assertNotEqual(mounted, root)
                self.assertFalse((mounted / "source/.secret").exists())
                events.append("start")
                yield "fixture-container"

            def execute(container, command, **kwargs):
                self.assertEqual(container, "fixture-container")
                events.append(command)
                for directory in ("first", "second"):
                    if command.endswith("--output " + directory):
                        dest = mounted / directory
                        dest.mkdir()
                        for name in ("caur-1.2.3.tar.gz", "caur-1.2.3-arch.src.tar.gz",
                                     "PKGBUILD", ".SRCINFO", "SHA256SUMS"):
                            (dest / name).write_text("fixture")
                if "first/caur-1.2.3-arch.src.tar.gz expanded" in command:
                    dest = mounted / "expanded"
                    dest.mkdir()
                    (dest / "PKGBUILD").write_text("fixture")
                    (dest / ".SRCINFO").write_text("metadata")
                if command.endswith("makepkg --printsrcinfo"):
                    return "metadata"
                if command.endswith("makepkg --nodeps --noconfirm"):
                    self.assertIn("disconnect", events)
                return ""

            with patch.object(validation, "ROOT", root), \
                    patch.object(validation.automation, "arch", arch), \
                    patch.object(validation.automation, "exec_arch", execute), \
                    patch.object(validation.automation, "run",
                                 side_effect=lambda *args: events.append("disconnect")), \
                    patch.object(validation.automation, "srcinfo",
                                 return_value={"name": "caur", "version": "1.2.3"}), \
                    patch.object(validation.automation, "subset") as subset, \
                    patch.object(sys, "argv", ["validate_release.py", "--github-repository",
                                              "merlos/caur", "--tag", "v1.2.3",
                                              "--output", str(output)]), \
                    contextlib.redirect_stdout(io.StringIO()):
                validation.main()
            subset.assert_called_once()
            self.assertIn("pacman -S --noconfirm --needed rust git python-yaml", events)
            self.assertTrue((output / "caur-1.2.3-arch.src.tar.gz").is_file())
            self.assertLess(events.index("disconnect"),
                            next(i for i, event in enumerate(events)
                                 if "first/caur-1.2.3-arch.src.tar.gz expanded" in event))


class ReleaseWorkflowTests(unittest.TestCase):
    def test_tag_validation_accepts_both_types_and_preserves_security_checks(self):
        workflow = yaml.load((ROOT / ".github/workflows/release.yml").read_text(),
                             Loader=yaml.BaseLoader)
        step = next(step for step in workflow["jobs"]["build"]["steps"]
                    if step.get("name") == "Validate release tag and reviewed ancestry")
        for tag_type in ("lightweight", "annotated"):
            with self.subTest(tag_type=tag_type), tempfile.TemporaryDirectory() as temp:
                root = Path(temp)
                env = dict(os.environ, GIT_CONFIG_NOSYSTEM="1", GIT_CONFIG_GLOBAL="/dev/null",
                           GIT_AUTHOR_NAME="Release fixture", GIT_AUTHOR_EMAIL="fixture@example.com",
                           GIT_COMMITTER_NAME="Release fixture",
                           GIT_COMMITTER_EMAIL="fixture@example.com")

                def git(*args):
                    return subprocess.run(["git", *args], cwd=root, env=env, check=True,
                                          capture_output=True, text=True).stdout.strip()

                git("init", "-b", "main")
                (root / "Cargo.toml").write_text('[package]\nversion = "0.1.0"\n')
                (root / "packaging").mkdir()
                (root / "packaging/release.py").write_text(
                    (ROOT / "packaging/release.py").read_text())
                git("add", ".")
                git("-c", "commit.gpgsign=false", "commit", "-m", "Reviewed release")
                reviewed = git("rev-parse", "HEAD")
                git("update-ref", "refs/remotes/origin/main", reviewed)

                def tag(name):
                    if tag_type == "annotated":
                        git("-c", "tag.gpgsign=false", "tag", "-a", name, "-m", name)
                    else:
                        git("tag", "--no-sign", name)

                tag("v0.1.0")
                tag("v0.1.1")

                def validate(name, sha):
                    return subprocess.run(["bash", "-e", "-c", step["run"]], cwd=root,
                                          env=dict(env, RELEASE_TAG=name, GITHUB_SHA=sha),
                                          capture_output=True, text=True)

                result = validate("v0.1.0", reviewed)
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertNotEqual(validate("v0.1.1", reviewed).returncode, 0)
                git("-c", "commit.gpgsign=false", "commit", "--allow-empty",
                    "-m", "Unreviewed commit")
                unreviewed = git("rev-parse", "HEAD")
                self.assertNotEqual(validate("v0.1.0", unreviewed).returncode, 0)
                git("tag", "-d", "v0.1.0")
                tag("v0.1.0")
                self.assertNotEqual(validate("v0.1.0", unreviewed).returncode, 0)

    def test_trigger_security_and_publication_order(self):
        workflow = yaml.load((ROOT / ".github/workflows/release.yml").read_text(),
                             Loader=yaml.BaseLoader)
        self.assertEqual(workflow["on"], {"push": {"tags": ["v*"]}})
        self.assertEqual(workflow["permissions"], {"contents": "read"})
        self.assertEqual(workflow["concurrency"]["cancel-in-progress"], "false")
        build, publish = workflow["jobs"]["build"], workflow["jobs"]["publish"]
        self.assertNotIn("permissions", build)
        self.assertEqual(publish["permissions"], {"contents": "write"})
        self.assertEqual(publish["needs"], "build")
        self.assertEqual(build["steps"][0]["with"]["persist-credentials"], "false")
        self.assertEqual(build["steps"][0]["with"]["ref"], "${{ github.sha }}")
        for job in (build, publish):
            self.assertIn("github.repository == 'merlos/caur'", job["if"])
            for step in job["steps"]:
                if "uses" in step:
                    self.assertRegex(step["uses"], r"^[\w/-]+@[0-9a-f]{40}$")
        commands = "\n".join(step.get("run", "") for step in build["steps"])
        self.assertIn("git merge-base --is-ancestor", commands)
        self.assertIn('test "$(git rev-parse "refs/tags/$RELEASE_TAG^{commit}")" = "$GITHUB_SHA"',
                      commands)
        self.assertIn("cargo +1.80.0 test --locked", commands)
        self.assertIn("packaging/validate_release.py", commands)
        publish_command = publish["steps"][-1]["run"]
        self.assertLess(publish_command.index("sha256sum --check"), publish_command.index("gh release create"))
        self.assertLess(publish_command.index("gh release upload"), publish_command.index("--draft=false"))
        self.assertIn("--verify-tag --draft", publish_command)
        self.assertNotIn("--clobber", publish_command)
        self.assertNotIn("GH_TOKEN", str(build))


if __name__ == "__main__":
    unittest.main()
