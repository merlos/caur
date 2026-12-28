import importlib.util
import hashlib
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock, patch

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
        config = {"schema_version": 2, "github": {"pages_url": "https://packages.example.org/arch"},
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

    def test_download_forces_cdn_revalidation_without_weakening_https(self):
        response = Mock()
        response.__enter__ = Mock(return_value=response)
        response.__exit__ = Mock(return_value=False)
        response.url = "https://packages.example.org/repo.db"
        response.headers = {}
        response.read.return_value = b"database"
        with patch.object(a, "https_open", return_value=response) as fetch:
            self.assertEqual(a.download("https://packages.example.org/repo.db"), b"database")
        request = fetch.call_args.args[0]
        self.assertEqual(request.full_url, "https://packages.example.org/repo.db")
        self.assertEqual(request.get_header("Accept-encoding"), "deflate")
        self.assertEqual(request.get_header("Cache-control"), "no-cache, no-store, max-age=0")
        self.assertEqual(request.get_header("Pragma"), "no-cache")

        response.headers = {"Content-Encoding": "deflate"}
        with patch.object(a, "https_open", return_value=response), \
                self.assertRaisesRegex(RuntimeError, "exact-byte verification"):
            a.download("https://packages.example.org/repo.db")

    def test_predecessor_alias_uses_identical_canonical_archive(self):
        payload = b"canonical database"
        digest = hashlib.sha256(payload).hexdigest()
        config = {"github": {"pages_url": "https://packages.example.org"},
                  "repository": {"database_name": "repo"},
                  "signing": {"fingerprint": "A" * 40}}
        manifest = {"schema_version": 1, "database_name": "repo", "fingerprint": "A" * 40,
                    "files": {"repo.db": digest, "repo.db.tar.gz": digest}, "packages": []}
        with tempfile.TemporaryDirectory() as temp, \
                patch.object(a, "manifest", return_value=manifest), \
                patch.object(a, "download_verified", return_value=payload) as download, \
                patch.object(a, "verify_directory"):
            self.assertEqual(a.fetch_previous(config, Path(temp)), manifest)
        self.assertEqual(download.call_args_list[0].args[0],
                         ["https://packages.example.org/repo.db",
                          "https://packages.example.org/repo.db.tar.gz"])

        other = b"different canonical database"
        manifest["files"]["repo.db.tar.gz"] = hashlib.sha256(other).hexdigest()
        with tempfile.TemporaryDirectory() as temp, \
                patch.object(a, "manifest", return_value=manifest), \
                patch.object(a, "download_verified", side_effect=[payload, other]) as download, \
                patch.object(a, "verify_directory"):
            a.fetch_previous(config, Path(temp))
            self.assertEqual(download.call_args_list[0].args[0],
                             ["https://packages.example.org/repo.db"])

    def test_verified_download_rejects_mismatches_across_bounded_variants(self):
        expected = hashlib.sha256(b"verified").hexdigest()
        with patch.object(a, "download", side_effect=[b"", b"stale", b"verified"]) as download:
            self.assertEqual(a.download_verified(["https://packages.example.org/file"], expected),
                             b"verified")
        self.assertEqual([call.kwargs["accept_encoding"] for call in download.call_args_list],
                         ["deflate", "identity", "br"])
        with patch.object(a, "download", return_value=b"stale"), \
                self.assertRaisesRegex(RuntimeError, "checksum mismatch"):
            a.download_verified(["https://packages.example.org/file"], expected)


if __name__ == "__main__":
    unittest.main()
