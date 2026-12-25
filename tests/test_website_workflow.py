"""Guard the product site's deployment scope and credential separation."""

from pathlib import Path
import re
import unittest

import yaml


ROOT = Path(__file__).resolve().parents[1]


class WebsiteWorkflowTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        # BaseLoader keeps GitHub's YAML `on` key and scalar strings intact.
        cls.workflow = yaml.load(
            (ROOT / ".github/workflows/website.yml").read_text(),
            Loader=yaml.BaseLoader,
        )

    def test_triggers_and_repository_scope(self):
        workflow = self.workflow
        self.assertEqual(set(workflow["on"]), {"push", "workflow_dispatch"})
        self.assertEqual(workflow["on"]["push"]["branches"], ["main"])
        self.assertEqual(
            workflow["on"]["push"]["paths"],
            ["website/**", ".github/workflows/website.yml"],
        )
        for job in workflow["jobs"].values():
            self.assertEqual(
                job["if"],
                "github.repository == 'merlos/caur' && github.ref == 'refs/heads/main'",
            )

    def test_build_configuration_and_validation_before_upload(self):
        workflow = self.workflow
        self.assertEqual(workflow["permissions"], {"contents": "read"})
        build = workflow["jobs"]["build"]
        self.assertNotIn("permissions", build)
        self.assertNotIn("environment", build)
        self.assertEqual(
            build["env"],
            {"CAUR_WEBSITE_URL": "https://caur.merlos.org", "CAUR_WEBSITE_BASE": "/"},
        )
        self.assertEqual(build["defaults"]["run"]["working-directory"], "website")
        steps = build["steps"]
        self.assertEqual(
            [step["run"] for step in steps if "run" in step],
            ["npm ci", "npm run check", "npm run build", "npm test"],
        )
        self.assertTrue(steps[-1]["uses"].startswith("actions/upload-pages-artifact@"))
        self.assertEqual(steps[-1]["with"]["path"], "website/dist")
        self.assertEqual(steps[0]["with"]["persist-credentials"], "false")
        self.assertEqual(steps[0]["with"]["ref"], "${{ github.sha }}")

    def test_protected_serialized_deployment(self):
        workflow = self.workflow
        self.assertEqual(workflow["concurrency"]["cancel-in-progress"], "false")
        deploy = workflow["jobs"]["deploy"]
        self.assertEqual(deploy["needs"], "build")
        self.assertEqual(
            deploy["permissions"],
            {"contents": "read", "pages": "write", "id-token": "write"},
        )
        self.assertEqual(
            deploy["environment"],
            {"name": "github-pages", "url": "https://caur.merlos.org/"},
        )
        check, publish = deploy["steps"]
        self.assertEqual(check["id"], "current")
        self.assertIn("git/ref/heads/main", check["run"])
        self.assertIn('[ "$latest" = "$GITHUB_SHA" ]', check["run"])
        self.assertEqual(publish["if"], "steps.current.outputs.publish == 'true'")
        self.assertTrue(publish["uses"].startswith("actions/deploy-pages@"))

    def test_actions_are_immutable_and_domain_is_configured_in_pages_settings(self):
        for job in self.workflow["jobs"].values():
            for step in job["steps"]:
                if "uses" in step:
                    self.assertRegex(step["uses"], re.compile(r"^[\w/-]+@[0-9a-f]{40}$"))
        self.assertFalse((ROOT / "website/public/CNAME").exists())


if __name__ == "__main__":
    unittest.main()
