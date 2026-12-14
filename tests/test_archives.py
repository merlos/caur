"""Release archive discovery uses fixtures only: no live GitHub or Docker."""
import contextlib
import hashlib
import importlib.util
import io
import os
from pathlib import Path
import tarfile
import tempfile
import unittest
from unittest.mock import patch

spec = importlib.util.spec_from_file_location("archive_automation", Path(__file__).parents[1] / "templates/automation.py")
a = importlib.util.module_from_spec(spec)
spec.loader.exec_module(a)
namespace = {"__name__": "archive_test"}
exec(a.ARCHIVE_UNPACK, namespace)
unpack = namespace["unpack"]


def bundle(files):
    stream = io.BytesIO()
    with tarfile.open(fileobj=stream, mode="w:gz") as archive:
        for name, value in files:
            member = tarfile.TarInfo(name)
            if value not in (tarfile.SYMTYPE, tarfile.LNKTYPE, tarfile.FIFOTYPE):
                member.size = len(value)
                archive.addfile(member, io.BytesIO(value))
            else:
                member.type = value
                member.linkname = "/etc/passwd"
                archive.addfile(member)
    return stream.getvalue()


def asset(name):
    return {"name": name}


class Patterns(unittest.TestCase):
    def test_smart_conventions_and_sidecars(self):
        names = ["tool-1-arch.src.tar.gz", "tool-1-arch-source.tar.gz",
                 "tool-1-arch.tar.gz", "tool-1-arch-x86_64.tar.gz",
                 "tool-arch-1.tar.gz", "different-1-arch.src.tar.gz"]
        assets = [asset(n) for n in names + ["tool-1-source.tar.gz",
                  "tool-1-macos-aarch64.tar.gz", "tool-1-arch.src.tar.gz.sha256",
                  "tool-1-arch.src.tar.gz.asc"]]
        self.assertEqual([v["name"] for v in a.matching_assets(assets, a.asset_patterns("tool"))], names)

    def test_union_is_deduplicated_and_override_is_exact(self):
        name = "tool-1-arch.src.tar.gz"
        self.assertEqual(len(a.matching_assets([asset(name)], ["*-arch*.tar.gz", "tool-*-arch.src.tar.gz"])), 1)
        with self.assertRaises(RuntimeError):
            a.matching_assets([asset(name)], ["other-*-arch.src.tar.gz"])
        with self.assertRaises(RuntimeError):
            a.matching_assets([asset(name), asset(name)], ["*-arch*.tar.gz"])

    def test_invalid_patterns_and_missing_asset(self):
        for pattern in ["*.tar.gz", "../*-arch.tar.gz", "*-arch*.tar.gz.asc",
                        "foo[ab]-arch.tar.gz", "a -arch.tar.gz"]:
            with self.assertRaises(RuntimeError):
                a.validate_asset_patterns([pattern])
        with self.assertRaisesRegex(RuntimeError, "available assets"):
            a.matching_assets([asset("tool-1-source.tar.gz")], ["*-arch*.tar.gz"])

    def test_provenance_validation(self):
        policy = dict(tag="v1", asset="tool-1-arch.src.tar.gz", sha256="a" * 64,
                      asset_patterns=["tool-*-arch.src.tar.gz"])
        a.archive_policy(policy)
        for field, value in [("sha256", "SKIP"), ("asset", "../tool-arch.tar.gz"),
                             ("tag", "v1\n"), ("asset_patterns", ["other-*-arch.tar.gz"])]:
            with self.assertRaises(RuntimeError):
                a.archive_policy(dict(policy, **{field: value}))


class Extraction(unittest.TestCase):
    def extract(self, files):
        with tempfile.TemporaryDirectory() as temp:
            archive = Path(temp) / "asset.tar.gz"
            archive.write_bytes(bundle(files))
            output = Path(temp) / "expanded"
            unpack(archive, output)
            return sorted(p.relative_to(output).as_posix() for p in output.rglob("*") if p.is_file())

    def test_root_named_src_and_arbitrary_subfolders(self):
        for parent in ["", "agenthub/", "src/", "random/release/linux/"]:
            names = [parent + "PKGBUILD", parent + ".SRCINFO", parent + "patches/fix.patch"]
            self.assertEqual(self.extract([(n, b"fixture") for n in names]), sorted(names))

    def test_srcinfo_optional_and_nested_archive_not_expanded(self):
        self.assertEqual(self.extract([("./src/PKGBUILD", b"fixture"),
                                      ("src/source.tar.gz", b"not recursively expanded")]),
                         ["src/PKGBUILD", "src/source.tar.gz"])

    def test_traversal_links_special_duplicates_and_collisions(self):
        fixtures = [
            [("../PKGBUILD", b"x")], [("/PKGBUILD", b"x")],
            [("x/../../PKGBUILD", b"x")], [("x\\PKGBUILD", b"x")],
            [("x\nPKGBUILD", b"x")], [("PKGBUILD", tarfile.SYMTYPE)],
            [("PKGBUILD", tarfile.LNKTYPE)], [("PKGBUILD", tarfile.FIFOTYPE)],
            [("PKGBUILD", b"x"), ("./PKGBUILD", b"y")],
            [("src", b"x"), ("src/PKGBUILD", b"y")],
            [("/".join(["deep"] * 33) + "/PKGBUILD", b"x")],
        ]
        for files in fixtures:
            with self.subTest(files=files), self.assertRaises(RuntimeError):
                self.extract(files)

    def test_definition_copy_preserves_src_support_files(self):
        with tempfile.TemporaryDirectory() as temp:
            source = Path(temp) / "source"
            (source / "src").mkdir(parents=True)
            (source / "src/fix.patch").write_text("fixture")
            a.copy_regular_tree(source, Path(temp) / "copy")
            self.assertEqual((Path(temp) / "copy/src/fix.patch").read_text(), "fixture")


class Discovery(unittest.TestCase):
    def test_recurses_across_assets_and_reports_unsupported_candidates(self):
        release = dict(id=1, tag_name="v1", draft=False, prerelease=False,
                       published_at="2026-01-01", html_url="https://github.com/a/tool/releases/tag/v1")
        assets = [asset("tool-1-arch.src.tar.gz"), asset("tool-1-arch-source.tar.gz")]
        payloads = [bundle([("random/src/PKGBUILD", b"fixture"),
                            ("root/PKGBUILD", b"unsupported")]),
                    bundle([("PKGBUILD", b"fixture")])]
        def api(endpoint):
            if "/assets?" in endpoint:
                return assets
            if "/commits/" in endpoint:
                return {"sha": "a" * 40}
            return [release]
        @contextlib.contextmanager
        def container(directory):
            yield Path(directory)
        def execute(directory, script):
            unpack(directory / "asset.tar.gz", directory / "expanded")
        def inspect(directory):
            if directory.name == "root":
                raise RuntimeError("unsupported recipe")
            return "fixture-srcinfo"
        with tempfile.TemporaryDirectory() as temp, \
                patch.object(a, "gh_api", side_effect=api), \
                patch.object(a, "eligible_release", return_value=("1", release)), \
                patch.object(a, "fetch_archive", side_effect=[(d, hashlib.sha256(d).hexdigest()) for d in payloads]), \
                patch.object(a, "arch", side_effect=container), \
                patch.object(a, "run"), patch.object(a, "exec_arch", side_effect=execute), \
                patch.object(a, "inspect", side_effect=inspect), \
                patch.object(a, "srcinfo", return_value={"name": "tool", "version": "1"}):
            result = a.discover_archives("a/tool", Path(temp) / "archives", [])
            self.assertEqual([d["pkgbuild_path"] for d in result["definitions"]],
                             ["random/src/PKGBUILD", "PKGBUILD"])
            self.assertEqual(len(result["warnings"]), 1)
            self.assertEqual(result["revision"], "a" * 40)

    def test_update_ambiguity_fails_before_download(self):
        policy = dict(tag="v1", asset="tool-1-arch.src.tar.gz", sha256="a" * 64,
                      asset_patterns=["*-arch*.tar.gz"])
        with patch.object(a, "release_assets", return_value=[
                asset("tool-2-arch.src.tar.gz"), asset("tool-2-arch-source.tar.gz")]), \
                patch.object(a, "fetch_archive") as download:
            with self.assertRaisesRegex(RuntimeError, "multiple"):
                a.require_update_archive("a/tool", {"tag_name": "v2"}, policy, "PKGBUILD")
            download.assert_not_called()

    def test_asset_pagination(self):
        with patch.object(a, "gh_api", side_effect=[[asset(f"tool-{i}-arch.tar.gz") for i in range(100)], []]) as api:
            self.assertEqual(len(a.release_assets("a/tool", {"id": 1})), 100)
            self.assertIn("page=2", api.call_args[0][0])

    def test_update_layout_changes_fail_without_executing_recipe(self):
        policy = dict(tag="v1", asset="tool-1-arch.src.tar.gz", sha256="a" * 64,
                      asset_patterns=["*-arch*.tar.gz"])
        @contextlib.contextmanager
        def container(directory):
            yield Path(directory)
        def execute(directory, script):
            unpack(directory / "asset.tar.gz", directory / "expanded")
        with patch.object(a, "release_assets", return_value=[asset("tool-2-arch.src.tar.gz")]), \
                patch.object(a, "fetch_archive", return_value=(bundle([("new/PKGBUILD", b"do not execute")]), "b" * 64)), \
                patch.object(a, "arch", side_effect=container), \
                patch.object(a, "run"), patch.object(a, "exec_arch", side_effect=execute), \
                patch.object(a, "inspect") as inspect:
            with self.assertRaisesRegex(RuntimeError, "layout changed"):
                a.require_update_archive("a/tool", {"tag_name": "v2"}, policy, "old/PKGBUILD")
            a.require_update_archive("a/tool", {"tag_name": "v2"}, policy, "new/PKGBUILD")
            inspect.assert_not_called()

    def test_fetch_is_bounded_and_checks_size_digest_and_url(self):
        name = "tool-1-arch.tar.gz"
        payload = b"fixture"
        value = dict(name=name, size=len(payload), state="uploaded",
                     browser_download_url=f"https://github.com/a/tool/releases/download/v1/{name}",
                     digest="sha256:" + hashlib.sha256(payload).hexdigest())
        class Response(io.BytesIO):
            url = "https://release-assets.githubusercontent.com/fixture"
        with patch.object(a, "https_open", side_effect=lambda *args, **kwargs: Response(payload)):
            self.assertEqual(a.fetch_archive("a/tool", "v1", value)[0], payload)
            for changes in [dict(size=268435457), dict(size=2), dict(digest="sha256:" + "a" * 64),
                            dict(browser_download_url="https://example.com/asset"),
                            dict(state="new")]:
                with self.assertRaises(RuntimeError):
                    a.fetch_archive("a/tool", "v1", dict(value, **changes))


class Schemas(unittest.TestCase):
    def test_checkout_and_archive_package_versions(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            config = dict(schema_version=1,
                          github=dict(owner="owner", repository="repo", default_branch="main",
                                      pages_url="https://owner.github.io/repo"),
                          repository=dict(database_name="repo", architecture="x86_64"),
                          updates=dict(schedule="17 4 * * *"),
                          retention=dict(versions_per_package=2, warning_budget_bytes=1),
                          signing=dict(fingerprint="A" * 40, public_key_file="repository-signing-key.asc"))
            metadata = dict(schema_version=1, template_version="1.1.0",
                            created_by="1.0.0", last_upgraded_by="1.0.0")
            package = dict(schema_version=1, name="tool", enabled=True,
                           source=dict(repository="a/tool", imported_revision="a" * 40,
                                       pkgbuild_path="random/src/PKGBUILD"),
                           updates=dict(source="github-releases", version_pattern="^v?(?P<version>.+)$",
                                        include_prereleases=False))
            policy = dict(tag="v1", asset="tool-1-arch.src.tar.gz", sha256="b" * 64,
                          asset_patterns=["tool-*-arch.src.tar.gz"])
            directory = root / "packages/tool"
            directory.mkdir(parents=True)
            (root / "repository-signing-key.asc").write_text("public key fixture")
            (root / "repository.yaml").write_text(a.yaml.safe_dump(config))
            (directory / "PKGBUILD").write_text('pkgname=tool\npkgver=1\npkgrel=1\nsource=("fixture-$pkgver.txt")\n')
            (directory / ".SRCINFO").write_text(
                "pkgbase = tool\npkgname = tool\npkgver = 1\npkgrel = 1\n"
                "pkgdesc = fixture\narch = any\nlicense = MIT\nsource = fixture-1.txt\nsha256sums = " + "a" * 64 + "\n")
            previous = Path.cwd()
            try:
                os.chdir(root)
                with patch.object(a, "run"):
                    for schema, archive, template, valid in [
                            (1, None, "1.0.0", True), (1, None, "1.1.0", True),
                            (2, policy, "1.1.0", True), (1, policy, "1.1.0", False),
                            (2, None, "1.1.0", False), (2, policy, "1.0.0", False),
                            (1, None, "2.0.0", True), (2, policy, "2.0.0", True),
                            (3, None, "2.0.0", True), (3, policy, "2.0.0", True),
                            (3, None, "2.4.0", True), (3, policy, "2.4.0", True),
                            (3, None, "2.4.1", True), (3, policy, "2.4.1", True),
                            (3, None, "1.1.0", False), (3, policy, "1.0.0", False)]:
                        package["schema_version"] = schema
                        metadata["template_version"] = template
                        package["source"].pop("release_archive", None)
                        package.pop("build", None)
                        if schema == 3:
                            package["build"] = {"network": {"build": False}}
                        if archive is not None:
                            package["source"]["release_archive"] = archive
                        (root / ".caur.yaml").write_text(a.yaml.safe_dump(metadata))
                        (directory / "package.yaml").write_text(a.yaml.safe_dump(package))
                        if valid:
                            self.assertEqual(a.load()[1][0]["name"], "tool")
                        else:
                            with self.assertRaises(RuntimeError):
                                a.load()
            finally:
                os.chdir(previous)


if __name__ == "__main__":
    unittest.main()
