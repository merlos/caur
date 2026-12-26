"""Portable documentation release examples: local Git and archive inspection only."""
import hashlib
import importlib.util
import os
from pathlib import Path
import re
import subprocess
import tarfile
import tempfile
import unittest

import yaml

ROOT = Path(__file__).resolve().parents[1]
EXAMPLES = ROOT / "website/public/examples"


class ArchReleaseExample(unittest.TestCase):
    def setUp(self):
        spec = importlib.util.spec_from_file_location("arch_release_example", EXAMPLES / "arch-release.py")
        self.helper = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(self.helper)
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.git("init", "-b", "main")
        self.git("config", "user.email", "fixture@example.invalid")
        self.git("config", "user.name", "Fixture")
        (self.root / "packaging").mkdir()
        (self.root / "packaging/PKGBUILD").write_text(
            'pkgname=fixture\npkgver=1.2.3\npkgrel=2\narch=(\'x86_64\')\n'
            'source=("https://example.org/$pkgver.tar.gz")\n'
            'sha256sums=(\'REPLACE_WITH_VERIFIED_SHA256\')\n'
            'build() { touch /HOST_RECIPE_MUST_NOT_EXECUTE; }\n')
        (self.root / "README").write_text("Source fixture\n")
        self.git("add", ".")
        self.git("commit", "-m", "fixture")
        self.git("tag", "v1.2.3")

    def git(self, *args):
        return subprocess.run(["git", *args], cwd=self.root, check=True,
                              text=True, capture_output=True).stdout

    def assemble(self, output="output", tag="v1.2.3"):
        return self.helper.assemble(self.root, "owner/project", tag, self.root / output)

    def test_bundle_has_stable_recipe_path_and_exact_checksums(self):
        before = (self.root / "packaging/PKGBUILD").read_bytes()
        self.assertEqual(self.assemble(), "fixture")
        output = self.root / "output"
        with tarfile.open(output / "fixture-1.2.3-arch.src.tar.gz") as tar:
            self.assertEqual(tar.getnames(), ["PKGBUILD", "fixture-1.2.3.tar.gz"])
            self.assertTrue(all(info.isfile() for info in tar))
            recipe = tar.extractfile("PKGBUILD").read().decode()
        digest = hashlib.sha256((output / "fixture-1.2.3.tar.gz").read_bytes()).hexdigest()
        self.assertIn(digest, recipe)
        self.assertIn("pkgrel=1", recipe)
        self.assertIn("https://github.com/owner/project/releases/download/v$pkgver", recipe)
        self.assertIn("build() { touch /HOST_RECIPE_MUST_NOT_EXECUTE; }", recipe)
        check = (output / "check/PKGBUILD").read_text()
        self.assertIn('source=("$pkgname-$pkgver.tar.gz")', check)
        self.assertEqual(before, (self.root / "packaging/PKGBUILD").read_bytes())
        self.assertEqual(len((output / "SHA256SUMS").read_text().splitlines()), 2)

    def test_reproducible_and_no_output_overwrite(self):
        self.assemble("first")
        self.assemble("second")
        for name in ("fixture-1.2.3.tar.gz", "fixture-1.2.3-arch.src.tar.gz", "SHA256SUMS"):
            self.assertEqual((self.root / "first" / name).read_bytes(),
                             (self.root / "second" / name).read_bytes())
        with self.assertRaises(FileExistsError):
            self.assemble("first")

    def test_mismatch_prerelease_symlink_and_multiple_sources_fail(self):
        with self.assertRaises(ValueError):
            self.assemble(tag="v1.2.4")
        with self.assertRaises(ValueError):
            self.assemble(tag="v1.2.3-rc1")
        path = self.root / "packaging/PKGBUILD"
        original = path.read_text()
        path.write_text(original.replace('source=("https://example.org/$pkgver.tar.gz")',
                                         'source=("https://example.org/$pkgver.tar.gz" "patch")'))
        with self.assertRaises(ValueError):
            self.assemble()
        path.unlink()
        path.symlink_to(self.root / "README")
        with self.assertRaises(ValueError):
            self.assemble()


class WorkflowContract(unittest.TestCase):
    def test_permissions_pins_and_validation_before_publication(self):
        text = (EXAMPLES / "arch-release.yml").read_text()
        workflow = yaml.load(text, Loader=yaml.BaseLoader)
        self.assertEqual(workflow["on"], {"push": {"tags": ["v*"]}})
        self.assertEqual(workflow["permissions"], {"contents": "read"})
        package, publish = workflow["jobs"]["package"], workflow["jobs"]["publish"]
        self.assertNotIn("GH_TOKEN", str(package))
        self.assertNotIn("secrets.", str(package))
        self.assertEqual(publish["permissions"], {"contents": "write"})
        self.assertEqual(publish["needs"], "package")
        self.assertEqual(publish["environment"], "release")
        self.assertIn("package check --directory dist/arch-release/check --build", text)
        self.assertIn("git merge-base --is-ancestor", text)
        self.assertIn("--verify-tag --draft", text)
        self.assertNotIn("--clobber", text)
        self.assertNotIn("pull_request_target", text)
        for step in package["steps"] + publish["steps"]:
            if "uses" in step:
                self.assertRegex(step["uses"], r"^[^@]+@[a-f0-9]{40}$")
            if "run" in step:
                subprocess.run(["bash", "-n"], input=step["run"], text=True, check=True)

    def test_publication_checks_exact_files_and_digests(self):
        workflow = yaml.load((EXAMPLES / "arch-release.yml").read_text(), Loader=yaml.BaseLoader)
        run = workflow["jobs"]["publish"]["steps"][-1]["run"]
        script = re.search(r"python3 - <<'PY'\n(.*?)\nPY", run, re.S).group(1)
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            release = root / "release"
            release.mkdir()
            names = ["fixture-1.2.3.tar.gz", "fixture-1.2.3-arch.src.tar.gz"]
            for name in names:
                (release / name).write_bytes(b"fixture")
            sums = "".join(f"{hashlib.sha256(b'fixture').hexdigest()}  {name}\n" for name in names)
            (release / "SHA256SUMS").write_text(sums)
            env = dict(os.environ, PACKAGE="fixture", RELEASE_TAG="v1.2.3")
            result = subprocess.run(["/usr/bin/python3", "-c", script], cwd=root,
                                    env=env, capture_output=True)
            self.assertEqual(result.returncode, 0, result.stderr)
            for invalid in ("0" * 64 + "  " + names[0] + "\n",
                            sums.splitlines()[0] + "\n" + sums.splitlines()[0] + "\n"):
                (release / "SHA256SUMS").write_text(invalid)
                result = subprocess.run(["/usr/bin/python3", "-c", script], cwd=root,
                                        env=env, capture_output=True)
                self.assertNotEqual(result.returncode, 0)
