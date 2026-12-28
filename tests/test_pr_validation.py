"""Operation-specific CI scope/selection tests without Docker or GitHub."""
import contextlib
import copy
import io
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from test_archives import a

BASE = "a" * 40


class PrValidation(unittest.TestCase):
    def plan(self, changed, packages, old=None):
        old = old or {}
        def run(args):
            if args[1] == "cat-file":
                return ""
            if args[1] == "diff":
                return "\0".join(changed) + "\0"
            if args[1] == "ls-tree":
                return "\0".join(f"packages/{name}/package.yaml" for name in old) + "\0"
            if args[1] == "show":
                name = args[2].split("/")[1]
                return a.yaml.safe_dump(old[name])
            self.fail(f"unexpected operation: {args}")
        with patch.object(a, "run", side_effect=run):
            return a.pr_plan(BASE, packages)

    def test_only_affected_enabled_packages_build(self):
        packages = [{"name": "one", "enabled": True}, {"name": "two", "enabled": True}]
        for file in ("PKGBUILD", ".SRCINFO", "package.yaml", "src/fix.patch"):
            selected, _ = self.plan([f"packages/one/{file}"], packages)
            self.assertEqual([p["name"] for p in selected], ["one"])
        selected, _ = self.plan(["README.md"], packages)
        self.assertEqual(selected, [])
        selected, _ = self.plan(["repository.yaml"], packages)
        self.assertEqual(selected, packages)

    def test_disable_purge_never_builds_and_preserves_other_packages(self):
        old = {"one": {"name": "one", "enabled": True}, "two": {"name": "two", "enabled": True}}
        records = [{"name": name, "version": version} for name in old for version in ("1", "2")]
        for purge in (False, True):
            packages = [dict(old["one"], enabled=False, purge=purge), old["two"]]
            selected, _ = self.plan(["packages/one/package.yaml", "README.md"], packages, old)
            self.assertEqual(selected, [])
            kept = a.publication_candidates(packages, records)
            self.assertEqual([r for r in kept if r["name"] == "two"],
                             [r for r in records if r["name"] == "two"])
            self.assertEqual(any(r["name"] == "one" for r in kept), not purge)

    def test_automation_and_build_workflow_changes_affect_all_enabled_packages(self):
        packages = [{"name": "one", "enabled": True}, {"name": "two", "enabled": True},
                    {"name": "off", "enabled": False}]
        for path in (".caur/automation.py", ".github/workflows/validate.yml", ".github/workflows/publish.yml"):
            selected, _ = self.plan([path], packages)
            self.assertEqual([p["name"] for p in selected], ["one", "two"])

    def test_initial_commit_and_invalid_base_are_explicit(self):
        packages = [{"name": "one", "enabled": True}, {"name": "off", "enabled": False}]
        selected, _ = a.pr_plan("0" * 40, packages)
        self.assertEqual([p["name"] for p in selected], ["one"])
        with self.assertRaisesRegex(RuntimeError, "immutable"):
            a.pr_plan("main;echo bad", packages)

    def test_definition_deletion_fails_closed(self):
        with self.assertRaisesRegex(RuntimeError, "disable or purge"):
            self.plan(["packages/one/package.yaml"], [], {"one": {"name": "one", "enabled": True}})

    def test_pr_check_uses_no_build_for_removal_and_builds_each_selected_once(self):
        config = {"repository": {"architecture": "x86_64"}}
        packages = [{"name": "one", "enabled": False, "purge": True},
                     {"name": "two", "enabled": True, "_info": {"architectures": ["x86_64"]}}]
        with tempfile.TemporaryDirectory() as temp:
            readme = Path(temp) / "README.md"
            readme.write_text(f"{a.START}\n- `two` — [source]\n{a.END}")
            with patch.object(a, "load", return_value=(config, packages)), \
                 patch.object(a, "check_docs"), patch.object(a, "check_definition_site"), patch.object(a, "keyring", return_value=contextlib.nullcontext()), \
                 patch.object(a, "regular", return_value=readme), patch.object(a, "WORK", Path(temp)), \
                 patch.object(a, "pr_plan", return_value=([], {"one": {"name": "one"}, "two": {"name": "two"}})), \
                 patch.object(a, "build") as build, contextlib.redirect_stdout(io.StringIO()):
                a.pr_validate(BASE)
                build.assert_not_called()
            with patch.object(a, "load", return_value=(config, packages)), \
                 patch.object(a, "check_docs"), patch.object(a, "check_definition_site"), patch.object(a, "keyring", return_value=contextlib.nullcontext()), \
                 patch.object(a, "regular", return_value=readme), patch.object(a, "WORK", Path(temp)), \
                 patch.object(a, "pr_plan", return_value=([packages[1]], {})), \
                 patch.object(a, "build") as build, contextlib.redirect_stdout(io.StringIO()):
                a.pr_validate(BASE)
                self.assertEqual(build.call_count, 1)

    def test_generated_workflow_preserves_required_job_and_secret_isolation(self):
        workflow = (Path(__file__).parents[1] / "templates/validate.yml").read_text()
        self.assertIn("  validate:", workflow)
        self.assertIn('pr-validate --base "$CAUR_BASE_SHA"', workflow)
        self.assertIn("fetch-depth: 0", workflow)
        self.assertIn("persist-credentials: false", workflow)
        self.assertNotIn("secrets.", workflow)
        self.assertNotIn("pull_request_target", workflow)
        self.assertNotIn("validate --build", workflow)
        self.assertIn("CAUR_PROGRESS: '1'", workflow)
        self.assertIn("CAUR_VERBOSE: '1'", workflow)

    def test_update_artifact_includes_generated_srcinfo(self):
        workflow = (Path(__file__).parents[1] / "templates/check-updates.yml").read_text()
        baseline = (Path(__file__).parents[1] / "templates/baselines/check-updates-2.3.0.yml").read_text()
        self.assertIn("path: .caur-work/updates/", workflow)
        self.assertIn("include-hidden-files: true", workflow)
        self.assertNotIn("include-hidden-files", baseline)

    def test_update_workflow_delays_package_failure_until_after_pr_attempts(self):
        workflow = (Path(__file__).parents[1] / "templates/check-updates.yml").read_text()
        self.assertIn("CAUR_PROGRESS: '1'", workflow)
        self.assertIn("CAUR_VERBOSE: '1'", workflow)
        self.assertIn("run: python3 .caur/automation.py open-prs", workflow)
        self.assertIn("if: always()\n        run: python3 .caur/automation.py update-status", workflow)
        status = workflow.split("Report package failures after processing valid updates", 1)[1]
        self.assertNotIn("GH_TOKEN", status)

    def test_all_workflows_enable_maximum_safe_automation_logs(self):
        root = Path(__file__).parents[1] / "templates"
        for name in ("validate.yml", "check-updates.yml", "publish.yml"):
            with self.subTest(workflow=name):
                workflow = (root / name).read_text()
                self.assertIn("CAUR_PROGRESS: '1'", workflow)
                self.assertIn("CAUR_VERBOSE: '1'", workflow)
