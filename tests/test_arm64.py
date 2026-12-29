"""Architecture contracts with isolated files and mocked tools; no host recipes."""
import contextlib
import hashlib
import io
import json
from pathlib import Path
import shlex
import subprocess
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from test_archives import a
import test_automation as fixtures

ROOT = Path(__file__).parents[1]


def config():
    return {"schema_version": 3,
            "repository": {"database_name": "repo", "architecture": "x86_64",
                           "additional_architectures": ["aarch64"]},
            "github": {"owner": "owner", "pages_url": "https://owner.github.io/repo"},
            "signing": {"fingerprint": "A" * 40}, "website": {"style": "modern"},
            "retention": {"versions_per_package": 2}}


class Arm64(unittest.TestCase):
    def test_arm_builder_uses_verified_project_image_digest(self):
        self.assertEqual(
            a.IMAGES["aarch64"],
            "ghcr.io/merlos/archlinuxarm@sha256:"
            "9b1ca61fff766d10753c6733deea77f937cb082c5de1120dfd76756be7fdecc6")
        self.assertEqual(a.IMAGES["x86_64"], "archlinux:base")

    def info(self, arches):
        return a.srcinfo(fixtures.Architectures().metadata(arches))

    def test_target_dependencies_and_arm_only_sources(self):
        text = fixtures.Architectures().metadata(["aarch64"])
        text += "depends = common\ndepends_x86_64 = intel\ndepends_aarch64 = arm\n"
        for target, expected in (("aarch64", ["arm", "common"]), ("x86_64", ["common", "intel"])):
            with patch.object(a, "TARGET", target):
                info = a.srcinfo(text)
                self.assertEqual(info["dependencies"], expected)
                a.subset('pkgname=example\npkgver=1.2\npkgrel=1\n'
                         'source_aarch64=("https://example.org/$pkgver.tar.gz")\n', info)
                with self.assertRaisesRegex(RuntimeError, "invalid dependency"):
                    a.srcinfo(text + "depends_aarch64 = invalid dependency\n")

    def test_selection_skips_unsupported_and_any_has_one_producer(self):
        for arches, expected in ((["x86_64"], [True, False]),
                                 (["aarch64"], [False, True]),
                                 (["x86_64", "aarch64"], [True, True]),
                                 (["any"], [True, False])):
            entry = {"_info": self.info(arches)}
            actual = []
            for target in ("x86_64", "aarch64"):
                with patch.object(a, "TARGET", target):
                    actual.append(a.build_target(config(), entry))
            self.assertEqual(actual, expected)
        arm_only = config()
        arm_only["repository"] = {"database_name": "repo", "architecture": "aarch64"}
        with patch.object(a, "TARGET", "aarch64"):
            self.assertTrue(a.build_target(arm_only, {"_info": self.info(["any"])}))

    def test_native_container_checks_host_and_makepkg_target(self):
        with tempfile.TemporaryDirectory() as temp, patch.object(a, "TARGET", "aarch64"), \
                patch.object(a, "IMAGE", a.IMAGES["aarch64"]), \
                patch.object(a.os, "uname", return_value=SimpleNamespace(machine="aarch64")), \
                patch.object(a.os, "getuid", return_value=1001), patch.object(a.os, "getgid", return_value=1001), \
                patch.object(a, "run", return_value="container") as run, patch.object(a.subprocess, "run"):
            with a.arch(Path(temp)):
                pass
            command = run.call_args_list[0].args[0]
            self.assertIn(a.IMAGES["aarch64"], command)
            self.assertIn("@sha256:", a.IMAGES["aarch64"])
            self.assertNotIn("--init", command)
            self.assertEqual(len(run.call_args_list), 4)
            for index in (1, 3):
                keyring = run.call_args_list[index]
                self.assertEqual(keyring.args[0], ["docker", "exec", "container", "bash", "-euc",
                                 "gpgconf --homedir /etc/pacman.d/gnupg --kill all && "
                                 "pacman-key --init && pacman-key --populate archlinuxarm"])
                self.assertEqual(keyring.kwargs, {"secret": True})
            setup = run.call_args_list[2].args[0][-1]
            self.assertIn('test "$CARCH" = aarch64', setup)
            self.assertIn("pacman -Syu", setup)
            self.assertNotIn("SigLevel", setup)
            self.assertNotIn("allow-weak", setup)
        with tempfile.TemporaryDirectory() as temp, patch.object(a, "TARGET", "aarch64"), \
                patch.object(a.os, "uname", return_value=SimpleNamespace(machine="x86_64")), \
                patch.object(a, "run") as run, self.assertRaisesRegex(RuntimeError, "native"):
            with a.arch(Path(temp)):
                pass
        run.assert_not_called()

    def test_arm_keyring_failures_stop_before_recipes_and_cleanup(self):
        for responses in (["container", RuntimeError("keyring failed")],
                          ["container", "", RuntimeError("upgrade failed")],
                          ["container", "", "", RuntimeError("keyring failed")]):
            with self.subTest(operation=len(responses)), tempfile.TemporaryDirectory() as temp, \
                    patch.object(a, "TARGET", "aarch64"), \
                    patch.object(a.os, "uname", return_value=SimpleNamespace(machine="aarch64")), \
                    patch.object(a.os, "getuid", return_value=1001), \
                    patch.object(a.os, "getgid", return_value=1001), \
                    patch.object(a, "run", side_effect=responses) as run, \
                    patch.object(a.subprocess, "run") as cleanup:
                with self.assertRaisesRegex(RuntimeError, "failed"):
                    with a.arch(Path(temp)):
                        self.fail("failed setup must not yield a recipe container")
                self.assertEqual(run.call_count, len(responses))
                self.assertEqual(cleanup.call_args.args[0], ["docker", "rm", "-f", "container"])

    def test_arm_keyring_shell_stops_at_each_failed_operation(self):
        # Execute only fake tools, never GnuPG or pacman on the host.
        with patch.object(a, "run") as run:
            a.initialize_arm_keyring("container")
        script = run.call_args.args[0][-1]
        expected = ["gpgconf --homedir /etc/pacman.d/gnupg --kill all",
                    "pacman-key --init", "pacman-key --populate archlinuxarm"]
        for failure, count in (("", 3), ("gpgconf", 1), ("--init", 2), ("--populate", 3)):
            with self.subTest(failure=failure), tempfile.TemporaryDirectory() as temp:
                directory = Path(temp)
                log = directory / "calls"
                for name in ("gpgconf", "pacman-key"):
                    tool = directory / name
                    tool.write_text(
                        "#!/bin/bash\n"
                        'printf "%s %s\\n" "${0##*/}" "$*" >> "$CALL_LOG"\n'
                        'if [[ -n "$FAIL_AT" && ( "${0##*/}" = "$FAIL_AT" || '
                        '"$1" = "$FAIL_AT" ) ]]; then exit 1; fi\n')
                    tool.chmod(0o755)
                result = subprocess.run(
                    ["/bin/bash", "-euc", script],
                    env={"PATH": str(directory), "CALL_LOG": str(log), "FAIL_AT": failure},
                    capture_output=True, text=True, timeout=10)
                self.assertEqual(result.returncode, 1 if failure else 0)
                self.assertEqual(log.read_text().splitlines(), expected[:count])

    def test_x86_container_setup_is_unchanged(self):
        with tempfile.TemporaryDirectory() as temp, patch.object(a, "TARGET", "x86_64"), \
                patch.object(a.os, "uname", return_value=SimpleNamespace(machine="x86_64")), \
                patch.object(a.os, "getuid", return_value=1001), \
                patch.object(a.os, "getgid", return_value=1001), \
                patch.object(a, "run", return_value="container") as run, \
                patch.object(a.subprocess, "run"):
            with a.arch(Path(temp)):
                pass
            self.assertEqual(run.call_count, 2)
            self.assertIn("pacman -Syu", run.call_args.args[0][-1])

    def test_arm_keyring_diagnostics_are_hidden_in_verbose_mode(self):
        for returncode in (0, 1):
            with self.subTest(returncode=returncode), \
                    patch.dict(a.os.environ, {"CAUR_PROGRESS": "1", "CAUR_VERBOSE": "1"}), \
                    patch.object(a.subprocess, "run", return_value=SimpleNamespace(
                        returncode=returncode, stdout="private GPG stdout", stderr="private GPG stderr")), \
                    patch.object(a, "streamed_run") as stream, \
                    contextlib.redirect_stderr(io.StringIO()) as output:
                if returncode:
                    with self.assertRaisesRegex(RuntimeError, "credential diagnostics suppressed") as error:
                        a.initialize_arm_keyring("container")
                    self.assertNotIn("private GPG", str(error.exception))
                else:
                    a.initialize_arm_keyring("container")
                stream.assert_not_called()
                self.assertIn("Initializing", output.getvalue())
                self.assertNotIn("private GPG", output.getvalue())

    def test_x86_publication_does_not_suppress_arm_build(self):
        entry = {"name": "example", "enabled": True, "_info": self.info(["x86_64", "aarch64"])}
        previous = {"packages": [{"name": "example", "version": "1.2-1", "architecture": "x86_64"}]}
        with tempfile.TemporaryDirectory() as temp, patch.object(a, "TARGET", "aarch64"), \
                patch.object(a, "WORK", Path(temp)), patch.object(a, "load", return_value=(config(), [entry])), \
                patch.object(a, "check_docs"), patch.object(a, "keyring", return_value=contextlib.nullcontext()), \
                patch.object(a, "fetch_previous", return_value=previous), patch.object(a, "build") as build, \
                patch.object(a, "database"), patch.object(a, "render_site"), \
                contextlib.redirect_stdout(io.StringIO()):
            a.validate(True, True)
            build.assert_called_once()

    def test_wrong_target_build_artifact_is_rejected(self):
        text = fixtures.Architectures().metadata(["x86_64", "aarch64"])
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            source = root / "input"
            source.mkdir()
            (source / ".SRCINFO").write_text(text)
            (source / "PKGBUILD").write_text(
                'pkgname=example\npkgver=1.2\npkgrel=1\nsource=("https://example.org/$pkgver.tar.gz")\n')
            entry = {"name": "example", "_path": source}
            def network_build(directory, _policy):
                (directory / "example-1.2-1-aarch64.pkg.tar.zst").write_bytes(b"wrong target fixture")
            with patch.object(a, "TARGET", "x86_64"), \
                    patch.object(a, "arch", side_effect=lambda p: contextlib.nullcontext(p)), \
                    patch.object(a, "exec_arch", side_effect=lambda _c, command, **_kw: text if "--printsrcinfo" in command else ""), \
                    patch.object(a, "run"), patch.object(a, "network_build", side_effect=network_build), \
                    patch.object(a, "archive_info", return_value={"name": "example", "version": "1.2-1", "architecture": "aarch64"}), \
                    self.assertRaisesRegex(RuntimeError, "artifact metadata"):
                a.build(entry, root / "output")

    def test_missing_arm_publication_blocks_before_signing(self):
        entry = {"name": "example", "enabled": True, "source": {"repository": "owner/example"},
                 "_info": self.info(["x86_64", "aarch64"])}
        previous = {"packages": [{"name": "example", "version": "1.2-1", "architecture": "x86_64",
                                  "source_repository": "owner/example"}]}
        with tempfile.TemporaryDirectory() as temp, patch.object(a, "WORK", Path(temp)), \
                patch.object(a, "load", return_value=(config(), [entry])), patch.object(a, "check_docs"), \
                patch.object(a, "fetch_previous", return_value=previous), patch.object(a, "keyring") as signing, \
                self.assertRaisesRegex(RuntimeError, "missing aarch64 build artifact"):
            a.publish()
        signing.assert_not_called()

    def test_same_version_arm_binary_is_not_treated_as_existing_x86_binary(self):
        entry = {"name": "example", "enabled": True, "source": {"repository": "owner/example"},
                 "_info": self.info(["x86_64", "aarch64"])}
        previous = {"packages": [{"name": "example", "version": "1.2-1", "architecture": "x86_64",
                                  "source_repository": "owner/example"}]}
        with tempfile.TemporaryDirectory() as temp:
            work = Path(temp)
            (work / "build").mkdir()
            (work / "build/example-1.2-1-aarch64.pkg.tar.zst").write_bytes(b"fake arm binary")
            with patch.object(a, "WORK", work), patch.object(a, "load", return_value=(config(), [entry])), \
                    patch.object(a, "check_docs"), patch.object(a, "fetch_previous", return_value=previous), \
                    patch.object(a, "archive_info", return_value={"name": "example", "version": "1.2-1",
                                                                "architecture": "aarch64", "description": "Example"}), \
                    patch.object(a, "retain", side_effect=RuntimeError("stop before signing")) as retain, \
                    self.assertRaisesRegex(RuntimeError, "stop before signing"):
                a.publish()
            records = retain.call_args.args[2]
            self.assertEqual([r["architecture"] for r in records], ["x86_64", "aarch64"])

    def test_native_update_collection_validates_disjoint_plans_without_execution(self):
        settings = config()
        packages = []
        with tempfile.TemporaryDirectory() as temp:
            work = Path(temp)
            for target, name in (("x86_64", "intel"), ("aarch64", "arm")):
                packages.append({"name": name, "enabled": True, "source": {"repository": f"owner/{name}"},
                                 "_info": {"version": "1", "architectures": [target]}})
                source = work / "update-input" / f"caur-updates-{target}"
                definition = source / name
                definition.mkdir(parents=True)
                (definition / "PKGBUILD").write_text(
                    f'pkgname={name}\npkgver=2\npkgrel=1\nsource=("https://example.org/$pkgver.tar.gz")\n')
                text = fixtures.Architectures().metadata([target]).replace("example", name).replace("1.2", "2")
                (definition / ".SRCINFO").write_text(text)
                a.write_json(source / "plans.json", [{"name": name, "old": "1", "new": "2",
                                                    "source": f"owner/{name}",
                                                    "release": f"https://github.com/owner/{name}/releases/tag/v2"}])
                a.write_failures(source / "failures.json", [])
            with patch.object(a, "WORK", work), patch.object(a, "load", return_value=(settings, packages)), \
                    patch.object(a, "build") as build, patch.object(a, "run") as run:
                a.collect_updates()
            self.assertEqual([p["name"] for p in a.read_json(work / "updates/plans.json")], ["intel", "arm"])
            self.assertEqual(a.validated_failures(work / "updates/failures.json"), [])
            build.assert_not_called()
            run.assert_not_called()

    def test_collection_preserves_package_failure_without_blocking_valid_plan(self):
        packages = [{"name": name, "enabled": True, "source": {"repository": f"owner/{name}"},
                     "_info": {"version": "1", "architectures": [target]}}
                    for target, name in (("x86_64", "intel"), ("aarch64", "arm"))]
        with tempfile.TemporaryDirectory() as temp:
            work = Path(temp)
            for target in ("x86_64", "aarch64"):
                source = work / "update-input" / f"caur-updates-{target}"
                source.mkdir(parents=True)
                a.write_json(source / "plans.json", [])
                a.write_failures(source / "failures.json", [])
            source = work / "update-input/caur-updates-x86_64"
            definition = source / "intel"
            definition.mkdir()
            (definition / "PKGBUILD").write_text(
                'pkgname=intel\npkgver=2\npkgrel=1\nsource=("https://example.org/$pkgver.tar.gz")\n')
            (definition / ".SRCINFO").write_text(
                fixtures.Architectures().metadata(["x86_64"]).replace("example", "intel").replace("1.2", "2"))
            a.write_json(source / "plans.json", [{"name": "intel", "old": "1", "new": "2",
                                                "source": "owner/intel",
                                                "release": "https://github.com/owner/intel/releases/tag/v2"}])
            failure = {"phase": "prepare", "package": "arm", "source": "owner/arm", "message": "build failed"}
            a.write_failures(work / "update-input/caur-updates-aarch64/failures.json", [failure])
            with patch.object(a, "WORK", work), patch.object(a, "load", return_value=(config(), packages)):
                a.collect_updates()
            self.assertEqual(len(a.read_json(work / "updates/plans.json")), 1)
            self.assertEqual(a.validated_failures(work / "updates/failures.json"), [failure])

    def test_collection_rejects_wrong_producer_before_git_or_build(self):
        with tempfile.TemporaryDirectory() as temp:
            work = Path(temp)
            source = work / "update-input/caur-updates-x86_64"
            source.mkdir(parents=True)
            a.write_json(source / "plans.json", [{"name": "arm", "old": "1", "new": "2",
                                                "source": "owner/arm", "release": "unused"}])
            entry = {"name": "arm", "enabled": True, "_info": {"architectures": ["aarch64"]}}
            with patch.object(a, "WORK", work), patch.object(a, "load", return_value=(config(), [entry])), \
                    patch.object(a, "run") as run, patch.object(a, "build") as build, \
                    self.assertRaisesRegex(RuntimeError, "unexpected architecture"):
                a.collect_updates()
            run.assert_not_called()
            build.assert_not_called()

    def test_historical_native_migration_workflows_are_exact(self):
        for name, expected in (("validate", "9ac3f4d4def742ce039241c38d8adcec4c9d2c2c"),
                               ("check-updates", "78737223dc8b5f69931d41ab88744b3640b3a202"),
                               ("publish", "b712c8e3a66d9cc6fb2f5cf4621cfe7a902cf7eb")):
            data = (ROOT / f"templates/baselines/{name}-2.8.0.yml").read_bytes()
            actual = hashlib.sha1(b"blob " + str(len(data)).encode() + b"\0" + data).hexdigest()
            self.assertEqual(actual, expected)

    def test_database_filters_architectures_and_shares_any(self):
        with tempfile.TemporaryDirectory() as temp:
            directory = Path(temp)
            metadata = {}
            for target in ("x86_64", "aarch64", "any"):
                package = "independent" if target == "any" else "example"
                name = f"{package}-1-1-{target}.pkg.tar.zst"
                (directory / name).write_bytes(b"fake archive")
                metadata[name] = {"name": package, "version": "1-1", "architecture": target}
            commands = []
            def execute(_container, script):
                commands.append(script)
                tokens = shlex.split(script)
                db = tokens[1].removesuffix(".db.tar.gz")
                for kind in ("db", "files"):
                    (directory / f"{db}.{kind}.tar.gz").write_bytes(b"fake database")
            with patch.object(a, "archive_info", side_effect=lambda p: metadata[p.name]), \
                    patch.object(a, "arch", return_value=contextlib.nullcontext("container")), \
                    patch.object(a, "exec_arch", side_effect=execute), patch.object(a, "compare", return_value=0):
                a.database(config(), directory)
            self.assertIn("repo.db.tar.gz", commands[0])
            self.assertNotIn("aarch64.pkg", commands[0])
            self.assertIn("repo-aarch64.db.tar.gz", commands[1])
            self.assertNotIn("x86_64.pkg", commands[1])
            for command in commands:
                self.assertIn("any.pkg", command)
            self.assertEqual((directory / "repo-aarch64.db").read_bytes(), b"fake database")

    def test_database_rejects_equivalent_compatible_archives(self):
        with tempfile.TemporaryDirectory() as temp:
            directory = Path(temp)
            for target in ("x86_64", "any"):
                (directory / f"example-1-1-{target}.pkg.tar.zst").write_bytes(b"fixture")
            with patch.object(a, "archive_info", side_effect=lambda p: {
                "name": "example", "version": "1-1",
                "architecture": "any" if "-any." in p.name else "x86_64"}), \
                    patch.object(a, "compare", return_value=0), patch.object(a, "arch") as container, \
                    self.assertRaisesRegex(RuntimeError, "ambiguous compatible"):
                a.database(config(), directory)
            container.assert_not_called()

    def test_retention_is_per_architecture(self):
        records = [{"name": "example", "version": version, "architecture": target}
                   for target in ("x86_64", "aarch64", "any") for version in ("1", "2", "3")]
        with patch.object(a, "compare", side_effect=lambda x, y: int(x) - int(y)):
            kept = a.retain(config(), [], records)
        self.assertEqual(len(kept), 6)
        for target in ("x86_64", "aarch64", "any"):
            self.assertEqual([r["version"] for r in kept if r["architecture"] == target], ["3", "2"])
        self.assertEqual(a.retain(config(), [{"name": "example", "purge": True}], records), [])

    def test_manifest_architectures_are_versioned_and_strict(self):
        self.assertEqual(a.manifest_architectures({"schema_version": 1}), ["x86_64"])
        self.assertEqual(a.manifest_architectures({"schema_version": 2, "architectures": ["aarch64"]}), ["aarch64"])
        for targets in ([], ["arm64"], ["aarch64", "aarch64"], None, [3]):
            with self.assertRaisesRegex(RuntimeError, "manifest architectures"):
                a.manifest_architectures({"schema_version": 2, "architectures": targets})

    def test_repository_schema_parity_and_legacy_gating(self):
        settings = config()
        settings["github"].update(repository="repo", default_branch="main")
        settings["signing"]["public_key_file"] = "repository-signing-key.asc"
        settings["retention"]["warning_budget_bytes"] = 1024
        settings["updates"] = {"schedule": "17 4 * * *"}
        previous = Path.cwd()
        try:
            with tempfile.TemporaryDirectory() as temp:
                directory = Path(temp)
                a.os.chdir(directory)
                (directory / "packages").mkdir()
                (directory / "repository-signing-key.asc").write_text("fake key; no signing test")
                a.write_json(directory / ".caur.yaml", {"schema_version": 1, "template_version": "2.9.0",
                                                      "created_by": "0.6.0", "last_upgraded_by": "0.6.0"})
                with patch.object(a, "run", return_value=""):
                    for version in ("2.9.0", "2.10.0"):
                        a.write_json(directory / ".caur.yaml", {"schema_version": 1, "template_version": version,
                                                              "created_by": "0.6.0", "last_upgraded_by": "0.6.0"})
                        for additional in (["aarch64"], []):
                            settings["repository"]["additional_architectures"] = additional
                            (directory / "repository.yaml").write_text(a.yaml.safe_dump(settings))
                            actual, packages = a.load()
                            self.assertEqual(actual, settings)
                            self.assertEqual(packages, [])
                    for additional in (None, "aarch64", ["x86_64"], ["arm64"], [3]):
                        settings["repository"]["additional_architectures"] = additional
                        (directory / "repository.yaml").write_text(a.yaml.safe_dump(settings))
                        with self.assertRaises(RuntimeError):
                            a.load()
                    settings["schema_version"] = 2
                    settings["repository"]["additional_architectures"] = []
                    (directory / "repository.yaml").write_text(a.yaml.safe_dump(settings))
                    with self.assertRaises(RuntimeError):
                        a.load()
        finally:
            a.os.chdir(previous)

    def test_foreign_database_namespace_is_rejected(self):
        settings = config()
        value = {"schema_version": 2, "architectures": ["x86_64", "aarch64"],
                 "fingerprint": "A" * 40, "database_name": "repo", "packages": [],
                 "files": {"repo-aarch64.db": "a" * 64}}
        a.validate_manifest(settings, value)
        value["architectures"] = ["x86_64"]
        with self.assertRaisesRegex(RuntimeError, "unrelated"):
            a.validate_manifest(settings, value)

    def test_every_native_database_signature_is_verified(self):
        previous = Path.cwd()
        try:
            with tempfile.TemporaryDirectory() as temp:
                root = Path(temp)
                directory = root / "published"
                directory.mkdir()
                a.os.chdir(root)
                settings = config()
                settings["signing"]["public_key_file"] = "key.asc"
                (root / "key.asc").write_bytes(b"fake public key")
                (directory / "repository-signing-key.asc").write_bytes(b"fake public key")
                for target in a.architectures(settings):
                    for kind in ("db", "files"):
                        for suffix in ("", ".tar.gz"):
                            path = directory / f"{a.database_name(settings, target)}.{kind}{suffix}"
                            path.write_bytes(b"fake database")
                            Path(str(path) + ".sig").write_bytes(b"fake signature")
                value = {"schema_version": 2, "architectures": a.architectures(settings),
                         "fingerprint": "A" * 40, "database_name": "repo", "packages": [],
                         "files": {p.name: a.checksum(p) for p in directory.iterdir()}}
                a.write_json(directory / "manifest.json", value)
                with patch.object(a, "keyring", return_value=contextlib.nullcontext({})), \
                        patch.object(a, "verify_signature") as verify:
                    a.verify_directory(settings, directory)
                self.assertEqual(verify.call_count, 8)
                self.assertEqual({call.args[0].name for call in verify.call_args_list},
                                 {p.name for p in directory.iterdir()
                                  if ".db" in p.name or ".files" in p.name} - {p.name for p in directory.glob("*.sig")})
        finally:
            a.os.chdir(previous)

    def test_catalog_and_setup_for_both_targets_in_every_style(self):
        records = []
        for target in ("x86_64", "aarch64", "any"):
            filename = f"example-1.2-1-{target}.pkg.tar.zst"
            records.append({"name": "example", "description": "Example", "version": "1.2-1",
                            "architecture": target, "source_repository": "owner/example",
                            "artifact_filename": filename, "signature_filename": filename + ".sig",
                            "checksum": "a" * 64, "publication_time": "2026-12-01T00:00:00+00:00"})
        previous = Path.cwd()
        try:
            a.os.chdir(ROOT)
            for style in ("modern", "tui", "minimalist", "html"):
                with self.subTest(style=style), tempfile.TemporaryDirectory() as temp:
                    settings = config()
                    settings["website"]["style"] = style
                    directory = Path(temp)
                    for record in records:
                        (directory / record["artifact_filename"]).write_bytes(b"fake archive")
                    a.render_site(settings, [{"name": "example", "enabled": True}],
                                  directory, records, fixtures.METADATA)
                    text = (directory / "index.html").read_text()
                    self.assertEqual(text.count('<article class="package-card">'), 3)
                    self.assertIn("sudo pacman -S repo-aarch64/example", text)
                    self.assertIn("sudo pacman -S repo/example", text)
                    self.assertNotIn("Older versions</summary>", text)
                    self.assertEqual(json.loads((directory / "packages.json").read_text()), records)
                    script = (directory / "setup.sh").read_text()
                    self.assertIn("ARCHITECTURES='x86_64 aarch64'", script)
                    self.assertIn('DATABASE="$DATABASE-aarch64"', script)
                    self.assertNotIn("{{", script)
        finally:
            a.os.chdir(previous)

    def test_native_workflows_keep_required_check_and_secret_separation(self):
        workflows = {name: a.yaml.load((ROOT / f"templates/{name}.yml").read_text(), Loader=a.yaml.BaseLoader)
                     for name in ("validate", "check-updates", "publish")}
        validator = workflows["validate"]["jobs"]["validate"]
        self.assertEqual(validator["needs"], "build")
        self.assertEqual(validator["if"], "always()")
        publish = workflows["publish"]["jobs"]
        self.assertIn("consumer", publish["deploy"]["needs"])
        self.assertNotIn("environment", publish["consumer"])
        self.assertNotIn("secrets.", json.dumps(publish["consumer"]))
        for name, job in (("validate", "build"), ("publish", "build"), ("check-updates", "prepare")):
            matrix = workflows[name]["jobs"][job]["strategy"]["matrix"]["include"]
            self.assertEqual([row["architecture"] for row in matrix], ["x86_64", "aarch64"])
            self.assertEqual(matrix[1]["runner"], "ubuntu-24.04-arm")
        self.assertNotIn("secrets.", json.dumps(workflows["check-updates"]["jobs"]["collect"]))
        self.assertEqual(workflows["check-updates"]["jobs"]["pull-requests"]["needs"], "collect")
