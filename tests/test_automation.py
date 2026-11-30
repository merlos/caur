import importlib.util
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

spec = importlib.util.spec_from_file_location("automation", Path(__file__).parents[1] / "templates/automation.py")
a = importlib.util.module_from_spec(spec)
spec.loader.exec_module(a)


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


class Safety(unittest.TestCase):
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
        config = {"github": {"pages_url": "https://owner.github.io/repo"},
                  "repository": {"database_name": "repo"},
                  "signing": {"fingerprint": "A" * 40}}
        instructions = a.installation(config)
        self.assertLess(instructions.index("STOP:"), instructions.index("--lsign-key"))
        self.assertIn("SigLevel = Required DatabaseRequired", instructions)
        self.assertNotIn("TrustAll", instructions)
        rendered = a.markdown_html(instructions)
        self.assertIn("<strong>STOP:", rendered)
        self.assertIn("<pre><code>", rendered)


if __name__ == "__main__":
    unittest.main()
