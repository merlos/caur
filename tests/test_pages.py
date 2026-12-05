import importlib.util
from pathlib import Path
import unittest
from unittest.mock import patch

spec = importlib.util.spec_from_file_location("pages_automation", Path(__file__).parents[1] / "templates/automation.py")
a = importlib.util.module_from_spec(spec)
spec.loader.exec_module(a)


class PagesURLs(unittest.TestCase):
    def test_custom_https_domains_and_paths(self):
        for url in ["https://owner.github.io/repo", "https://packages.example.org",
                    "https://www.merlos.org/caur-repo", "https://packages.example.org/releases/arch",
                    "https://PACKAGES.example.org/repo"]:
            a.validate_pages_url(url, "owner", "repo")

    def test_invalid_or_wrong_identity_urls(self):
        for url in ["http://packages.example.org/repo", "https://packages.example.org/",
                    "https://user:pass@packages.example.org/repo", "https://packages.example.org:443/repo",
                    "https://packages.example.org/repo?x=1", "https://packages.example.org/repo#x",
                    "https://packages.example.org/a/../repo", "https://packages.example.org/a/./repo",
                    "https://packages.example.org/a//repo", "https://packages.example.org/%2e%2e/repo",
                    "https://localhost/repo", "https://127.0.0.1/repo", "https://other.github.io/repo",
                    "https://owner.github.io/other", "https://owner.github.io", "https://packages.example.org\\repo"]:
            with self.subTest(url=url), self.assertRaises(RuntimeError):
                a.validate_pages_url(url, "owner", "repo")

    def test_custom_domain_is_used_in_consumer_instructions(self):
        config = {"github": {"pages_url": "https://packages.example.org/arch"},
                  "repository": {"database_name": "repo"}, "signing": {"fingerprint": "A" * 40}}
        instructions = a.installation(config)
        self.assertIn("Server = https://packages.example.org/arch", instructions)
        self.assertIn("https://packages.example.org/arch/repository-signing-key.asc", instructions)
        self.assertIn("SigLevel = Required DatabaseRequired", instructions)

    def test_fetch_never_uses_configured_http_endpoint(self):
        with patch.object(a, "https_open") as fetch:
            with self.assertRaises(RuntimeError):
                a.download("http://packages.example.org/manifest.json")
            fetch.assert_not_called()

    def test_https_redirects_cannot_downgrade_even_temporarily(self):
        handler = a.HTTPSOnlyRedirect()
        request = a.urllib.request.Request("https://packages.example.org/manifest.json")
        with self.assertRaisesRegex(RuntimeError, "insecure transport"):
            handler.redirect_request(request, None, 302, "", {}, "http://packages.example.org/manifest.json")
        redirected = handler.redirect_request(request, None, 302, "", {},
                                              "https://cdn.example.org/manifest.json")
        self.assertEqual(redirected.full_url, "https://cdn.example.org/manifest.json")


if __name__ == "__main__":
    unittest.main()
