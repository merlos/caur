import importlib.util
import contextlib
import io
import json
import shutil
from pathlib import Path
import tempfile
import subprocess
import sys
import unittest
from unittest.mock import patch, Mock

spec = importlib.util.spec_from_file_location("automation", Path(__file__).parents[1] / "templates/automation.py")
a = importlib.util.module_from_spec(spec)
spec.loader.exec_module(a)

METADATA = {"schema_version": 1, "template_version": "2.9.0",
            "created_by": "0.7.0", "last_upgraded_by": "0.7.0"}


def release(tag, date="2026-01-01T00:00:00Z", **extra):
    return dict(tag_name=tag, published_at=date, html_url=f"https://github.com/a/b/releases/tag/{tag}",
                draft=False, prerelease=False, **extra)


class Releases(unittest.TestCase):
    def test_vercmp_not_lexical_order(self):
        result = a.eligible_release([release("v1.9"), release("v1.10", "2026-02-01T00:00:00Z")],
                                    "^v?(?P<version>.+)$", "1.8")
        self.assertEqual(result[0], "1.10")

    def test_drafts_prereleases_and_known_versions(self):
        draft = release("v4")
        draft["draft"] = True
        pre = release("v5")
        pre["prerelease"] = True
        self.assertIsNone(a.eligible_release([draft, pre, release("v2")], "^v?(?P<version>.+)$", "2"))
        self.assertIsNone(a.eligible_release([release("v2")], "^v?(?P<version>.+)$", "1", ["2"]))

    def test_conflicts_and_malformed_are_errors(self):
        for releases in ([release("v1"), release("1")], [release("v1-rc")], [release("v 1")], [{}]):
            with self.assertRaises(RuntimeError):
                a.eligible_release(releases, "^v?(?P<version>.+)$", "0")

    def test_non_monotonic_release_data(self):
        with self.assertRaises(RuntimeError):
            a.eligible_release([release("v1", "2026-02-01"), release("v2", "2026-01-01")],
                               "^v?(?P<version>.+)$", "0")

    def test_pattern_requires_only_named_capture(self):
        for pattern in ("v(?P<version>.+)", "^(.+)$", "^(v)?(?P<version>.+)$"):
            with self.assertRaises(RuntimeError):
                a.pattern(pattern)

    def test_update_pr_body_is_structured_markdown(self):
        body = a.update_pr_body({"old": "1.0", "release": "https://github.com/a/b/releases/tag/v2"}, "2.0")
        self.assertIn("## Version update", body)
        self.assertIn("| Previous | `1.0` |", body)
        self.assertIn("## Changes", body)
        self.assertIn("## Validation", body)
        self.assertIn("## Review and publication", body)
        self.assertIn("- Update preparation had no signing credentials.", body)


class Architectures(unittest.TestCase):
    def metadata(self, arches):
        return ("pkgbase = example\npkgname = example\npkgver = 1.2\npkgrel = 1\n"
                "pkgdesc = Example\nlicense = MIT\nsource = https://example.org/1.2.tar.gz\n"
                "sha256sums = " + "a" * 64 + "\n" +
                "".join(f"arch = {arch}\n" for arch in arches))

    def test_accepts_multi_arch_without_rewriting_metadata(self):
        for arches in (["x86_64"], ["aarch64"], ["any"], ["x86_64", "aarch64"],
                       ["aarch64", "armv7h", "x86_64"]):
            with self.subTest(arches=arches):
                info = a.srcinfo(self.metadata(arches))
                self.assertEqual(info["architectures"], arches)
                a.subset('pkgname=example\npkgver=1.2\npkgrel=1\n'
                         'source_x86_64=("https://example.org/$pkgver/x86.tar.gz")\n', info)

    def test_rejects_incompatible_or_malformed_architectures(self):
        for arches in ([], ["i686", "armv7h"], ["x86_64", "bad arch"],
                       ["x86_64", "../aarch64"], ["x86_64", ""]):
            with self.subTest(arches=arches), self.assertRaises(RuntimeError):
                a.srcinfo(self.metadata(arches))

    def test_selects_only_generic_and_x86_64_dependencies(self):
        text = self.metadata(["aarch64", "x86_64"])
        text += ("depends = shared\nmakedepends_x86_64 = compiler\n"
                 "depends_x86_64 = openssl>=3\ncheckdepends_x86_64 = tester\n"
                 "depends_aarch64 = arm-library\noptdepends_x86_64 = optional: Feature\n")
        self.assertEqual(a.srcinfo(text)["dependencies"],
                         ["compiler", "openssl>=3", "shared", "tester"])
        with self.assertRaisesRegex(RuntimeError, "invalid dependency"):
            a.srcinfo(text + "depends_x86_64 = bad dependency\n")


class Safety(unittest.TestCase):
    def test_verbose_is_explicit_and_never_streams_credential_commands(self):
        result = subprocess.CompletedProcess([], 0, "metadata", "")
        for progress, verbose, secret, program, expected in (
                ("1", "0", False, "docker", False),
                ("0", "1", False, "docker", False),
                ("1", "1", True, "docker", False),
                ("1", "1", False, "gh", False),
                ("1", "1", False, "git", True),
                ("1", "1", False, "docker", True)):
            with self.subTest(progress=progress, verbose=verbose, secret=secret, program=program), \
                    patch.dict(a.os.environ, {"CAUR_PROGRESS": progress, "CAUR_VERBOSE": verbose}), \
                    patch.object(a, "streamed_run", return_value=result) as streaming, \
                    patch.object(a.subprocess, "run", return_value=result):
                self.assertEqual(a.run([program, "fixture"], secret=secret), "metadata")
                self.assertEqual(streaming.called, expected)

    def test_verbose_drains_both_pipes_and_keeps_returned_stdout_unchanged(self):
        output = io.StringIO()
        code = ("import os, sys\n"
                "sys.stdout.write('metadata\\n'); sys.stdout.flush()\n"
                "sys.stderr.write('installing\\r' + 'x' * 20000 + '\\n')\n"
                "sys.stderr.write(os.environ['FIXTURE_TOKEN'] + '\\n\\x1b[2J\\n')\n")
        with patch.dict(a.os.environ, {"CAUR_PROGRESS": "1", "FIXTURE_TOKEN": "credential-fixture"}), \
                contextlib.redirect_stderr(output):
            result = a.streamed_run([sys.executable, "-c", code])
        self.assertEqual(result.returncode, 0)
        self.assertEqual(result.stdout, "metadata\n")
        self.assertIn("installing", output.getvalue())
        self.assertIn("metadata", output.getvalue())
        self.assertIn("[REDACTED]", output.getvalue())
        self.assertNotIn("credential-fixture", output.getvalue())
        self.assertNotIn("x" * 100, output.getvalue())
        self.assertNotIn("\x1b", output.getvalue())

    def test_default_failure_does_not_expose_raw_package_logs(self):
        result = subprocess.CompletedProcess([], 1, "", "untrusted raw package output")
        with patch.dict(a.os.environ, {"CAUR_PROGRESS": "1", "CAUR_VERBOSE": "0"}), \
                patch.object(a.subprocess, "run", return_value=result):
            with self.assertRaisesRegex(RuntimeError, "--verbose") as error:
                a.run(["docker", "exec", "fixture"])
        self.assertNotIn("untrusted raw package output", str(error.exception))

    def test_verbose_timeout_kills_and_reaps_process(self):
        process = Mock()
        process.__enter__ = Mock(return_value=process)
        process.__exit__ = Mock(return_value=False)
        process.poll.return_value = None
        with patch.object(a.subprocess, "Popen", return_value=process), \
                patch.object(a.selectors, "DefaultSelector", a.selectors.SelectSelector), \
                patch.object(a.time, "monotonic", side_effect=[0, 1801]):
            with self.assertRaises(subprocess.TimeoutExpired):
                # Use real, readable pipes for selector registration.
                with open(__file__, "rb") as stdout, open(__file__, "rb") as stderr:
                    process.stdout, process.stderr = stdout, stderr
                    a.streamed_run(["docker", "fixture"])
        process.kill.assert_called_once()
        process.wait.assert_called_once()

    def test_progress_is_opt_in_and_keeps_json_stdout_clean(self):
        stdout, stderr = io.StringIO(), io.StringIO()
        with patch.dict(a.os.environ, {"CAUR_PROGRESS": "1"}), \
                contextlib.redirect_stdout(stdout), contextlib.redirect_stderr(stderr):
            a.progress("Installing Arch dependencies...")
            print(json.dumps({"srcinfo": "fixture"}))
            a.progress("Inspecting metadata...")
        self.assertEqual(json.loads(stdout.getvalue()), {"srcinfo": "fixture"})
        self.assertEqual(stderr.getvalue(), "  Installing Arch dependencies...\n  Inspecting metadata...\n")

    def test_progress_is_quiet_by_default_and_escapes_terminal_controls(self):
        output = io.StringIO()
        with patch.dict(a.os.environ, {"CAUR_PROGRESS": "0"}), contextlib.redirect_stderr(output):
            a.progress("quiet")
        self.assertEqual(output.getvalue(), "")
        with patch.dict(a.os.environ, {"CAUR_PROGRESS": "1"}), contextlib.redirect_stderr(output):
            a.progress("release\n\x1b[31m")
        self.assertEqual(output.getvalue(), "  release\\n\\x1b[31m\n")

    def test_builder_matches_host_uid_gid_without_chowning_workspace(self):
        for uid in (1000, 1001):
            setup = a.builder_identity_setup(uid, uid)
            self.assertIn(f"getent group {uid}", setup)
            self.assertIn(f"--uid {uid} --gid {uid} builder", setup)
            self.assertNotIn("chown", setup)
            self.assertNotIn("chmod", setup)

    def test_builder_reuses_existing_group_without_assuming_gid_is_free(self):
        setup = a.builder_identity_setup(1001, 1234)
        self.assertIn("(getent group 1234 >/dev/null || groupadd --gid 1234 builder)", setup)
        self.assertIn("--gid 1234", setup)

    def test_builder_rejects_root_and_invalid_ids_before_docker(self):
        for uid, gid in [(0, 1001), (-1, 1001), (1001, -1), (True, 1001),
                         ("1001;echo", 1001), (1001, 4294967295)]:
            with self.assertRaises(RuntimeError):
                a.builder_identity_setup(uid, gid)

    def test_arch_uses_host_identity_and_keeps_cleanup_on_setup_failure(self):
        with tempfile.TemporaryDirectory() as temp, \
                patch.object(a.os, "getuid", return_value=1001), \
                patch.object(a.os, "getgid", return_value=1234), \
                patch.object(a, "run", side_effect=["fixture-container", RuntimeError("setup failed")]) as run, \
                patch.object(a.subprocess, "run") as cleanup:
            with self.assertRaisesRegex(RuntimeError, "setup failed"):
                with a.arch(Path(temp)):
                    self.fail("setup must fail before yielding")
            container_args = run.call_args_list[0].args[0]
            self.assertNotIn("--init", container_args)
            self.assertEqual(container_args[:5], ["docker", "run", "-d", "--rm", "--cap-drop=ALL"])
            script = run.call_args_list[1].args[0][-1]
            self.assertIn("--uid 1001 --gid 1234 builder", script)
            self.assertNotIn("chown", script)
            cleanup.assert_called_once()
            self.assertEqual(cleanup.call_args.args[0], ["docker", "rm", "-f", "fixture-container"])

    def test_symlink_artifacts_are_rejected(self):
        with tempfile.TemporaryDirectory() as temp:
            target = Path(temp) / "file"
            target.write_text("payload")
            link = Path(temp) / "link"
            link.symlink_to(target)
            with self.assertRaises(RuntimeError):
                a.regular(link)

    def test_path_traversal_is_rejected(self):
        for name in ("../key", "/key", ".", "a/b", "name;echo", ""):
            with self.assertRaises(RuntimeError):
                a.safe_filename(name)

    def test_duplicate_yaml_fields_rejected(self):
        with self.assertRaises(RuntimeError):
            a.yaml.load("schema_version: 1\nschema_version: 2", Loader=a.UniqueLoader)

    def test_secret_diagnostics_suppressed(self):
        with self.assertRaisesRegex(RuntimeError, "credential diagnostics suppressed"):
            a.run(["python3", "-c", "import sys; sys.stderr.write('SECRET'); sys.exit(1)"], secret=True)

    def test_copy_rejects_definition_symlink(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp) / "source"
            root.mkdir()
            (root / "escape").symlink_to("/etc/passwd")
            with self.assertRaises(RuntimeError):
                a.copy_regular_tree(root, Path(temp) / "dest")


class UpdateFailures(unittest.TestCase):
    def test_preparation_keeps_valid_plan_when_another_package_fails(self):
        def entry(root, name):
            directory = root / name
            directory.mkdir()
            (directory / "PKGBUILD").write_text(
                f"pkgname={name}\npkgver=1\npkgrel=1\nsource=(\"https://example.org/$pkgver.tar.gz\")\n")
            (directory / ".SRCINFO").write_text(
                f"pkgbase = {name}\npkgname = {name}\npkgver = 1\npkgrel = 1\n"
                "arch = x86_64\nsource = https://example.org/1.tar.gz\nsha256sums = " + "a" * 64 + "\n")
            return {"name": name, "enabled": True, "source": {"repository": f"owner/{name}"},
                    "updates": {"version_pattern": "^v?(?P<version>.+)$"},
                    "_info": {"version": "1", "architectures": ["x86_64"]}, "_path": directory}

        with tempfile.TemporaryDirectory() as temp:
            root, work = Path(temp), Path(temp) / "work"
            packages = [entry(root, "broken"), entry(root, "valid")]

            def api(path):
                if path == "repos/owner/broken":
                    raise RuntimeError("upstream unavailable")
                if path.startswith("repos/owner/") and "/releases" not in path:
                    return {"private": False}
                return [release("v2")]

            def build(package, _output, update=False):
                self.assertTrue(update)
                name = package["name"]
                (package["_path"] / ".SRCINFO").write_text(
                    f"pkgbase = {name}\npkgname = {name}\npkgver = 2\npkgrel = 1\n"
                    "arch = x86_64\nsource = https://example.org/2.tar.gz\nsha256sums = " + "b" * 64 + "\n")

            candidate = release("v2")
            candidate["html_url"] = "https://github.com/owner/valid/releases/tag/v2"
            config = {"repository": {"architecture": "x86_64"}}
            with patch.object(a, "WORK", work), patch.object(a, "load", return_value=(config, packages)), \
                    patch.object(a, "github_identity"), patch.object(a, "manifest", return_value=None), \
                    patch.object(a, "gh_api", side_effect=api), patch.object(a, "build", side_effect=build), \
                    patch.object(a, "eligible_release", return_value=("2", candidate)), \
                    contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
                a.updates()
            self.assertEqual([plan["name"] for plan in a.read_json(work / "updates/plans.json")], ["valid"])
            failures = a.validated_failures(work / "updates/failures.json")
            self.assertEqual([(item["package"], item["phase"]) for item in failures],
                             [("broken", "prepare")])

    def test_failure_artifact_is_strict_and_annotations_are_escaped(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "failures.json"
            failures = [{"phase": "prepare", "package": "example", "source": "a/b",
                         "message": "download failed 100%\\nretry"}]
            a.write_failures(path, failures)
            self.assertEqual(a.validated_failures(path), failures)
            self.assertEqual(a.workflow_escape("download failed 100%\nretry"),
                             "download failed 100%25%0Aretry")
            failures.append(dict(failures[0]))
            a.write_failures(path, failures)
            with self.assertRaisesRegex(RuntimeError, "duplicate"):
                a.validated_failures(path)

    def test_final_status_fails_only_after_reporting_recorded_failures(self):
        with tempfile.TemporaryDirectory() as temp:
            work = Path(temp)
            (work / "updates").mkdir()
            a.write_json(work / "updates/plans.json", [])
            a.write_failures(work / "updates/failures.json", [
                {"phase": "prepare", "package": "example", "source": "a/b", "message": "404"}
            ])
            summary = work / "summary.md"
            output = io.StringIO()
            with patch.object(a, "WORK", work), patch.object(a, "load", return_value=({}, [])), \
                    patch.dict(a.os.environ, {"GITHUB_STEP_SUMMARY": str(summary)}), \
                    contextlib.redirect_stdout(output), self.assertRaisesRegex(RuntimeError, "still processed"):
                a.update_status()
            self.assertIn("::error title=caur prepare failed::example: 404", output.getvalue())
            self.assertIn("| `example` | prepare | 404 |", summary.read_text())

    def test_final_status_accepts_clean_noop(self):
        with tempfile.TemporaryDirectory() as temp:
            work = Path(temp)
            (work / "updates").mkdir()
            a.write_json(work / "updates/plans.json", [])
            a.write_failures(work / "updates/failures.json", [])
            with patch.object(a, "WORK", work), patch.object(a, "load", return_value=({}, [])), \
                    patch.dict(a.os.environ, {}, clear=True), contextlib.redirect_stdout(io.StringIO()):
                a.update_status()


class Publication(unittest.TestCase):
    def test_retains_two_and_purge_is_explicit(self):
        records = [{"name": "example", "version": v} for v in ("1.9-1", "1.10-1", "1.8-1")]
        config = {"retention": {"versions_per_package": 2}}
        disabled = [{"name": "example", "enabled": False}]
        self.assertEqual([p["version"] for p in a.retain(config, disabled, records)], ["1.10-1", "1.9-1"])
        self.assertEqual(a.retain(config, [{"name": "example", "purge": True}], records), [])

    def test_duplicate_versions_do_not_create_duplicate_database_entries(self):
        with self.assertRaises(RuntimeError):
            a.retain({"retention": {"versions_per_package": 2}}, [],
                     [{"name": "example", "version": "1-1"}] * 2)

    def test_network_failure_is_not_empty_repository(self):
        with patch.object(a, "download", side_effect=RuntimeError("rate limit")):
            with self.assertRaises(RuntimeError):
                a.manifest({"github": {"pages_url": "https://owner.github.io/repo"}}, optional=True)

    def test_installation_fingerprint_comparison_precedes_trust(self):
        config = {"schema_version": 2, "github": {"pages_url": "https://owner.github.io/repo"},
                  "repository": {"database_name": "repo", "architecture": "x86_64"},
                  "signing": {"fingerprint": "A" * 40}}
        instructions = a.installation(config)
        self.assertLess(instructions.index("STOP:"), instructions.index("--lsign-key"))
        self.assertIn("SigLevel = Required DatabaseRequired", instructions)
        self.assertNotIn("TrustAll", instructions)
        rendered = a.markdown_html(instructions)
        self.assertIn("<strong>STOP:", rendered)
        self.assertIn("<pre><code>", rendered)

    def test_guided_setup_is_logged_confirmed_and_verifies_before_trust(self):
        config = {"schema_version": 2, "github": {"pages_url": "https://owner.github.io/repo"},
                  "repository": {"database_name": "repo", "architecture": "x86_64"},
                  "signing": {"fingerprint": "A" * 40},
                  "website": {"style": "modern"}}
        previous = Path.cwd()
        try:
            import os
            os.chdir(Path(__file__).parents[1])
            script = a.setup_script(config)
        finally:
            os.chdir(previous)
        self.assertIn("/dev/tty", script)
        self.assertIn("XDG_STATE_HOME", script)
        self.assertIn("STEP $STEP", script)
        self.assertIn("NO_COLOR", script)
        self.assertIn("caur", script)
        self.assertLess(script.index("ACTUAL="), script.index("pacman-key --add"))
        self.assertLess(script.index("pacman-key --add"), script.index("pacman-key --lsign-key"))
        self.assertNotIn("TrustAll", script)
        subprocess.run(["bash", "-n"], input=script, text=True, check=True)

    def test_all_styles_share_one_html_template_and_are_reviewable(self):
        root = Path(__file__).parents[1]
        html_template = (root / "templates/index.html.tmpl").read_text()
        self.assertEqual(html_template.count('<link rel="stylesheet" href="style.css">'), 1)
        self.assertEqual(html_template.lower().count("<script>"), 1)
        self.assertNotIn("src=", html_template.lower().split("<script>", 1)[1])
        self.assertIn("curl -fsSL {{pages_url}}/setup.sh | bash", html_template)
        self.assertIn("curl -fsSL -o caur-setup.sh {{pages_url}}/setup.sh", html_template)
        self.assertLess(html_template.index("Warning:"), html_template.index("| bash"))
        self.assertIn('role="tablist"', html_template)
        self.assertIn('aria-selected="true" aria-controls="quick-setup"', html_template)
        self.assertIn("Steps to review", html_template)
        self.assertIn("review the <code>setup.sh</code> script", html_template)
        self.assertIn('<a href="setup.sh">Review setup.sh</a>', html_template)
        self.assertIn('Generated with <a href="https://caur.merlos.org">caur {{caur_version}}</a>', html_template)
        self.assertIn("Template {{template_version}}", html_template)
        self.assertIn("a secure pacman repository on GitHub Pages", html_template)
        self.assertNotIn('class="button"', html_template)
        self.assertIn("# Download the script", html_template)
        self.assertIn("# Review the contents", html_template)
        self.assertIn("# Run it", html_template)
        self.assertIn('data-tab-target="manual-tab"', html_template)
        self.assertLess(html_template.index("Published packages"), html_template.index("Repository identity"))
        for style in ("modern", "tui", "minimalist", "html"):
            with self.subTest(style=style):
                path = root / "templates/styles" / f"{style}.css"
                self.assertTrue(path.is_file())
                self.assertNotIn("<", path.read_text())
                self.assertIn(".binary-inventory", path.read_text())
                if style == "modern":
                    self.assertIn(".warning a { color:#4532a8; }", path.read_text())
                    self.assertIn(".warning a { color:#d8d2ff; }", path.read_text())
                config = {"website": {"style": style}}
                previous = Path.cwd()
                try:
                    import os
                    os.chdir(root)
                    self.assertEqual(a.selected_style(config), path.read_text())
                finally:
                    os.chdir(previous)

    def test_short_setup_commands_render_for_all_styles(self):
        config = {"schema_version": 2, "github": {"owner": "owner", "pages_url": "https://owner.github.io/repo"},
                  "repository": {"database_name": "repo", "architecture": "x86_64"},
                  "signing": {"fingerprint": "A" * 40}, "website": {"style": "modern"}}
        root = Path(__file__).parents[1]
        previous = Path.cwd()
        try:
            import os
            os.chdir(root)
            with tempfile.TemporaryDirectory() as temp:
                directory = Path(temp)
                for style in ("modern", "tui", "minimalist", "html"):
                    with self.subTest(style=style):
                        config["website"]["style"] = style
                        a.render_site(config, [], directory, [], METADATA)
                        rendered = (directory / "index.html").read_text()
                        self.assertIn('id="direct-command">curl -fsSL https://owner.github.io/repo/setup.sh | bash', rendered)
                        self.assertIn("curl -fsSL -o caur-setup.sh https://owner.github.io/repo/setup.sh", rendered)
                        self.assertLess(rendered.index("Warning:"), rendered.index("| bash"))
                        self.assertIn('<a href="setup.sh">Review setup.sh</a>', rendered)
                        self.assertIn("less caur-setup.sh", rendered)
                        self.assertIn("bash caur-setup.sh", rendered)
                        self.assertEqual((directory / "style.css").read_text(),
                                         (root / "templates/styles" / f"{style}.css").read_text())
        finally:
            os.chdir(previous)

    def test_rendered_catalog_uses_cards_and_preserves_verification_details(self):
        config = {"schema_version": 2, "github": {"owner": "owner", "pages_url": "https://owner.github.io/repo"},
                  "repository": {"database_name": "repo", "architecture": "x86_64"},
                  "signing": {"fingerprint": "A" * 40},
                  "website": {"style": "modern"}}
        packages = [{"name": "example", "enabled": True}]
        records = [{"name": "example", "description": "An example", "version": "1.2-1",
                    "architecture": "x86_64", "source_repository": "owner/example",
                    "artifact_filename": "example-1.2-1-x86_64.pkg.tar.zst",
                    "signature_filename": "example-1.2-1-x86_64.pkg.tar.zst.sig",
                    "checksum": "a" * 64, "publication_time": "2026-12-01T12:30:00+00:00"}]
        root = Path(__file__).parents[1]
        previous = Path.cwd()
        try:
            import os
            os.chdir(root)
            with tempfile.TemporaryDirectory() as temp:
                directory = Path(temp)
                (directory / records[0]["artifact_filename"]).write_bytes(b"x" * 1536)
                a.render_site(config, packages, directory, records, METADATA)
                rendered = (directory / "index.html").read_text()
        finally:
            os.chdir(previous)
        self.assertIn('<article class="package-card">', rendered)
        self.assertNotIn("<table", rendered.split('<details class="binary-inventory">', 1)[0])
        self.assertIn("sudo pacman -S repo/example", rendered)
        self.assertNotIn("Older versions</summary>", rendered)
        self.assertIn("Package files and verification", rendered)
        self.assertIn('datetime="2026-12-01T12:30:00+00:00"', rendered)
        self.assertIn('title="2026-12-01T12:30:00+00:00"', rendered)
        self.assertIn("01 Dec 2026", rendered)
        self.assertIn("Browse published binaries — 1 binary, 1.5 KiB (1,536 bytes)", rendered)
        self.assertIn('data-bytes="1536"', rendered)
        self.assertIn("Total package storage", rendered)
        self.assertIn(
            'Generated with <a href="https://caur.merlos.org">caur 0.7.0</a> '
            '· Template 2.9.0 —', rendered)
        self.assertNotIn("{{caur_version}}", rendered)
        self.assertNotIn("{{template_version}}", rendered)

    def test_catalog_groups_versions_in_arch_order_for_all_styles(self):
        config = {"schema_version": 2, "github": {"owner": "owner", "pages_url": "https://owner.github.io/repo"},
                  "repository": {"database_name": "repo", "architecture": "x86_64"},
                  "signing": {"fingerprint": "A" * 40},
                  "website": {"style": "modern"}}
        packages = [{"name": "example", "enabled": True}, {"name": "disabled", "enabled": False}]
        def record(name, version):
            filename = f"{name}-{version}-x86_64.pkg.tar.zst"
            return {"name": name, "description": f"{name} description", "version": version,
                    "architecture": "x86_64", "source_repository": "owner/" + name,
                    "artifact_filename": filename, "signature_filename": filename + ".sig",
                    "checksum": "a" * 64, "publication_time": "2026-12-01T12:30:00+00:00"}
        records = [record("example", "1.9-1"), record("disabled", "2-1"),
                   record("example", "1.10-1"), record("example", "1.8-1")]
        root = Path(__file__).parents[1]
        previous = Path.cwd()
        try:
            import os
            os.chdir(root)
            for style in ("modern", "tui", "minimalist", "html"):
                with self.subTest(style=style), tempfile.TemporaryDirectory() as temp:
                    config["website"]["style"] = style
                    directory = Path(temp)
                    for entry in records:
                        (directory / entry["artifact_filename"]).write_bytes(b"x")
                    a.render_site(config, packages, directory, records, METADATA)
                    rendered = (directory / "index.html").read_text()
                    catalog = rendered.split('<div class="package-grid"', 1)[1].split('<details class="binary-inventory"', 1)[0]
                    self.assertEqual(catalog.count('<article class="package-card">'), 1)
                    self.assertIn('Latest: 1.10-1', catalog)
                    self.assertLess(catalog.index('Version 1.9-1'), catalog.index('Version 1.8-1'))
                    self.assertEqual(catalog.count('sudo pacman -S repo/example'), 1)
                    self.assertIn('sudo pacman -U https://owner.github.io/repo/example-1.9-1-x86_64.pkg.tar.zst', catalog)
                    self.assertIn('RemoteFileSigLevel = Required TrustedOnly', catalog)
                    self.assertIn('example-1.9-1-x86_64.pkg.tar.zst.sig', catalog)
                    self.assertNotIn('disabled-2-1', catalog)
                    self.assertIn('disabled-2-1', rendered.split('<details class="binary-inventory"', 1)[1])
                    self.assertEqual(json.loads((directory / 'packages.json').read_text()),
                                     [entry for entry in records if entry['name'] == 'example'])
                    css = (directory / 'style.css').read_text()
                    self.assertNotIn('repeat(auto-fit,minmax(min(100%,28rem),1fr))', css)
                    self.assertIn('.older-versions', css)
        finally:
            os.chdir(previous)

    @unittest.skipUnless(shutil.which("chromium"), "Chromium is required for catalog layout checks")
    def test_catalog_layout_in_browser_for_all_styles(self):
        config = {"schema_version": 2, "github": {"owner": "abcdefghijklmnopqrst", "pages_url": "https://owner.github.io/repo"},
                  "repository": {"database_name": "repo", "architecture": "x86_64"},
                  "signing": {"fingerprint": "A" * 40}, "website": {"style": "modern"}}
        packages = [{"name": name, "enabled": True} for name in ("alpha", "beta")]
        records = []
        for name, version in (("alpha", "1.10-1"), ("alpha", "1.9-1"), ("beta", "2-1")):
            filename = f"{name}-{version}-x86_64.pkg.tar.zst"
            records.append({"name": name, "description": "Fixture package", "version": version,
                            "architecture": "x86_64", "source_repository": "owner/" + name,
                            "artifact_filename": filename, "signature_filename": filename + ".sig",
                            "checksum": "a" * 64, "publication_time": "2026-12-01T12:30:00+00:00"})
        root = Path(__file__).parents[1]
        previous = Path.cwd()
        try:
            import os
            os.chdir(root)
            with tempfile.TemporaryDirectory() as temp:
                directory = Path(temp)
                for record in records:
                    (directory / record["artifact_filename"]).write_bytes(b"x")
                for style in ("modern", "tui", "minimalist", "html"):
                    config["website"]["style"] = style
                    a.render_site(config, packages, directory, records, METADATA)
                    index = directory / "index.html"
                    text = index.read_text().replace('</body>', '''<script>
                      document.querySelectorAll('.older-versions,.package-details').forEach(item => item.open = true);
                      const cards = [...document.querySelectorAll('.package-card')].map(item => item.getBoundingClientRect());
                      document.body.dataset.singleColumn = String(cards.length === 2 && Math.abs(cards[0].left - cards[1].left) < 1 && cards[1].top >= cards[0].bottom);
                      document.body.dataset.viewportWidth = String(document.documentElement.clientWidth);
                      document.body.dataset.fitsViewport = String(document.documentElement.scrollWidth <= document.documentElement.clientWidth);
                      const ownerHeading = document.querySelector('.hero h1');
                      document.body.dataset.ownerHeading = String(ownerHeading.textContent === 'abcdefghijklmnopqrst Arch Package Repository');
                      document.body.dataset.ownerLink = String(document.querySelector('.hero a').href === 'https://github.com/abcdefghijklmnopqrst');
                      document.body.dataset.ownerHeadingWraps = String(ownerHeading.scrollWidth <= ownerHeading.clientWidth + 1);
                      document.body.dataset.overflow = [...document.querySelectorAll('body *')].filter(el => el.scrollWidth > el.clientWidth + 1 || el.getBoundingClientRect().right > document.documentElement.clientWidth + 1).map(el => el.tagName + '.' + el.className).slice(0, 15).join(',');
                      ownerHeading.style.whiteSpace = 'nowrap';
                      document.body.dataset.ownerHeadingFits = String(ownerHeading.scrollWidth <= ownerHeading.clientWidth + 1);
                      ownerHeading.style.whiteSpace = '';
                    </script></body>''')
                    for width, font in ((1280, "default"), (360, "default"), (360, "monospace")):
                        with self.subTest(style=style, width=width, font=font):
                            # A wider fallback font makes unbroken-owner overflow
                            # reproducible regardless of the host's installed fonts.
                            index.write_text(text if font == "default" else text.replace(
                                '</head>', '<style>.hero h1 { font-family:monospace; }</style></head>'))
                            # Chrome enforces a 500px minimum window; use a same-origin
                            # iframe to exercise a real 360px CSS viewport instead.
                            wrapper = directory / 'viewport.html'
                            wrapper.write_text(f'''<!doctype html><body><iframe src="index.html"
                              style="width:{width}px;height:800px;border:0"
                              onload="Object.assign(document.body.dataset, this.contentDocument.body.dataset)"></iframe></body>''')
                            result = subprocess.run([shutil.which("chromium"), "--headless", "--no-sandbox",
                                                     "--allow-file-access-from-files", "--disable-gpu", "--disable-dev-shm-usage",
                                                     f"--user-data-dir={directory}/profile-{style}-{width}-{font}",
                                                     "--window-size=1280,900", "--dump-dom", wrapper.as_uri()],
                                                    capture_output=True, text=True, timeout=30, check=True)
                            body = result.stdout.split('<body ', 1)[1].split('>', 1)[0]
                            self.assertIn('data-single-column="true"', body)
                            self.assertIn('data-fits-viewport="true"', body)
                            self.assertIn('data-owner-heading="true"', body)
                            self.assertIn('data-owner-link="true"', body)
                            self.assertIn('data-owner-heading-wraps="true"', body)
                            if width == 1280:
                                self.assertIn('data-owner-heading-fits="true"', body)
                            if width == 360:
                                self.assertRegex(body, r'data-viewport-width="3[0-6][0-9]"')
        finally:
            os.chdir(previous)

    def test_catalog_rejects_versions_that_compare_equal(self):
        config = {"schema_version": 2, "github": {"pages_url": "https://owner.github.io/repo"},
                  "repository": {"database_name": "repo", "architecture": "x86_64"},
                  "signing": {"fingerprint": "A" * 40}, "website": {"style": "modern"}}
        packages = [{"name": "example", "enabled": True}]
        records = [{"name": "example", "version": version, "architecture": "x86_64"} for version in ("1.0-1", "1.00-1")]
        with tempfile.TemporaryDirectory() as temp, self.assertRaisesRegex(RuntimeError, "compare equal"):
            a.render_site(config, packages, Path(temp), records, METADATA)

    def test_binary_inventory_counts_retained_and_disabled_binaries_only(self):
        config = {"schema_version": 2, "github": {"owner": "owner", "pages_url": "https://owner.github.io/repo"},
                  "repository": {"database_name": "repo", "architecture": "x86_64"},
                  "signing": {"fingerprint": "A" * 40},
                  "website": {"style": "modern"}}
        packages = [{"name": "example", "enabled": True}, {"name": "disabled", "enabled": False}]
        records = [
            {"name": "example", "description": "Example", "version": "2-1", "architecture": "x86_64",
             "source_repository": "owner/example", "artifact_filename": "example-2-1-x86_64.pkg.tar.zst",
             "signature_filename": "example-2-1-x86_64.pkg.tar.zst.sig", "checksum": "a" * 64,
             "publication_time": "2026-12-02T00:00:00+00:00"},
            {"name": "disabled", "description": "Disabled", "version": "1-1", "architecture": "x86_64",
             "source_repository": "owner/disabled", "artifact_filename": "disabled-1-1-x86_64.pkg.tar.zst",
             "signature_filename": "disabled-1-1-x86_64.pkg.tar.zst.sig", "checksum": "b" * 64,
             "publication_time": "2026-11-01T00:00:00+00:00"},
        ]
        root = Path(__file__).parents[1]
        previous = Path.cwd()
        try:
            import os
            os.chdir(root)
            with tempfile.TemporaryDirectory() as temp:
                directory = Path(temp)
                (directory / records[0]["artifact_filename"]).write_bytes(b"x" * 1024)
                (directory / records[1]["artifact_filename"]).write_bytes(b"x" * 2048)
                (directory / records[0]["signature_filename"]).write_bytes(b"signature")
                a.render_site(config, packages, directory, records, METADATA)
                rendered = (directory / "index.html").read_text()
        finally:
            os.chdir(previous)
        self.assertIn("Browse published binaries — 2 binaries, 3.0 KiB (3,072 bytes)", rendered)
        self.assertIn(records[1]["artifact_filename"], rendered)
        self.assertNotIn('href="' + records[0]["signature_filename"] + '">', rendered.split("binary-inventory", 1)[1])

    def test_owner_header_for_all_styles(self):
        config = {"schema_version": 2, "github": {"owner": "merlos", "pages_url": "https://owner.github.io/repo"},
                  "repository": {"database_name": "caur-repo", "architecture": "x86_64"},
                  "signing": {"fingerprint": "A" * 40}, "website": {"style": "modern"}}
        root = Path(__file__).parents[1]
        previous = Path.cwd()
        try:
            import os
            os.chdir(root)
            for style in ("modern", "tui", "minimalist", "html"):
                for owner in ("merlos", "Acme-Packages", 'unsafe<&"'):
                    with self.subTest(style=style, owner=owner), tempfile.TemporaryDirectory() as temp:
                        config["website"]["style"] = style
                        config["github"]["owner"] = owner
                        directory = Path(temp)
                        a.render_site(config, [], directory, [], METADATA)
                        rendered = (directory / "index.html").read_text()
                        hero = rendered.split('<header class="hero">', 1)[1].split('</header>', 1)[0]
                        escaped = a.html.escape(owner, quote=True)
                        self.assertIn(f'<h1>{escaped} Arch Package Repository</h1>', hero)
                        self.assertIn(
                            f'Custom-built, signed Arch Linux packages maintained by '
                            f'<a href="https://github.com/{escaped}">{escaped}</a>.', hero)
                        self.assertNotIn("eyebrow", hero)
                        self.assertNotIn("caur-repo", hero)
                        self.assertNotIn("x86_64", hero)
                        self.assertNotIn("{{owner}}", rendered)
                        self.assertIn('<dt>Database</dt><dd><code>caur-repo</code>', rendered)
                        self.assertEqual((directory / "style.css").read_text(), a.selected_style(config))
        finally:
            os.chdir(previous)

    def test_catalog_versions_use_repository_metadata_for_all_styles(self):
        config = {"schema_version": 2, "github": {"owner": "owner", "pages_url": "https://owner.github.io/repo"},
                  "repository": {"database_name": "repo", "architecture": "x86_64"},
                  "signing": {"fingerprint": "A" * 40}, "website": {"style": "modern"}}
        metadata = dict(METADATA, created_by="0.1.0", last_upgraded_by="0.8.1",
                        template_version="2.9.0")
        previous = Path.cwd()
        try:
            a.os.chdir(Path(__file__).parents[1])
            for style in ("modern", "tui", "minimalist", "html"):
                with self.subTest(style=style), tempfile.TemporaryDirectory() as temp:
                    config["website"]["style"] = style
                    directory = Path(temp)
                    with patch.object(a, "document", return_value=metadata) as read_metadata:
                        a.render_site(config, [], directory, [])
                    self.assertEqual(read_metadata.call_args.args[0], ".caur.yaml")
                    rendered = (directory / "index.html").read_text()
                    self.assertIn(
                        'Generated with <a href="https://caur.merlos.org">caur 0.8.1</a> '
                        '· Template 2.9.0 —', rendered)
                    self.assertNotIn("caur 0.1.0", rendered)
                    self.assertNotIn("{{", rendered)
                    (directory / "index.html").write_text(rendered.replace(
                        a.markdown_html(a.installation(config)),
                        "<pre>" + a.html.escape(a.installation(config), quote=True).replace("&#x27;", "&#39;") + "</pre>").replace(
                        "<p>No enabled packages published yet.</p>",
                        "<p>No packages published yet. Package definitions are not the published catalog.</p>"))
                    with patch.object(a, "regular", side_effect=lambda path:
                                      directory / Path(path).name if str(path).startswith("site/") else Path(path)):
                        a.check_definition_site(config, metadata)
                        (directory / "index.html").write_text(
                            (directory / "index.html").read_text().replace("caur 0.8.1", "caur 0.1.0"))
                        with self.assertRaisesRegex(RuntimeError, "definition website is stale"):
                            a.check_definition_site(config, metadata)
        finally:
            a.os.chdir(previous)


if __name__ == "__main__":
    unittest.main()
