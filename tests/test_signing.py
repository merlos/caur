import importlib.util
import os
from pathlib import Path
import shutil
import tempfile
import unittest
from unittest.mock import patch

spec = importlib.util.spec_from_file_location("automation", Path(__file__).parents[1] / "templates/automation.py")
a = importlib.util.module_from_spec(spec)
spec.loader.exec_module(a)


@unittest.skipUnless(shutil.which("gpg"), "GnuPG required")
class Signing(unittest.TestCase):
    def test_real_ephemeral_key_signatures_and_fingerprint_mismatch(self):
        with tempfile.TemporaryDirectory(prefix="caur-signing-test-") as temp:
            home = Path(temp) / "gpg"
            home.mkdir(mode=0o700)
            env = dict(os.environ, GNUPGHOME=str(home))
            a.run(["gpg", "--batch", "--pinentry-mode", "loopback", "--passphrase-fd", "0",
                   "--quick-generate-key", "caur test <fixture@example.invalid>", "ed25519", "sign", "1d"],
                  env=env, input="test-passphrase", secret=True)
            listing = a.run(["gpg", "--batch", "--with-colons", "--list-secret-keys"], env=env)
            fingerprint = next(line.split(":")[9] for line in listing.splitlines() if line.startswith("fpr:"))
            public = Path(temp) / "public.asc"
            public.write_text(a.run(["gpg", "--batch", "--armor", "--export", fingerprint], env=env))
            private = a.run(["gpg", "--batch", "--pinentry-mode", "loopback", "--passphrase-fd", "0",
                             "--armor", "--export-secret-keys", fingerprint],
                            env=env, input="test-passphrase", secret=True)
            config = {"signing": {"fingerprint": fingerprint, "public_key_file": str(public)}}
            artifact = Path(temp) / "fixture"
            artifact.write_bytes(b"signed fixture")
            with patch.dict(os.environ, CAUR_SIGNING_KEY=private, CAUR_SIGNING_PASSPHRASE="test-passphrase"):
                with a.keyring(config, private=True) as signing_env:
                    self.assertNotIn("CAUR_SIGNING_KEY", signing_env)
                    self.assertNotIn("CAUR_SIGNING_PASSPHRASE", signing_env)
                    a.sign(artifact, config, signing_env)
                    artifact.write_bytes(b"tampered fixture")
                    with self.assertRaises(RuntimeError):
                        a.verify_signature(artifact, signing_env)
            config["signing"]["fingerprint"] = "0" * 40
            with self.assertRaisesRegex(RuntimeError, "fingerprint"):
                with a.keyring(config):
                    pass
            a.run(["gpgconf", "--kill", "all"], env=env)


if __name__ == "__main__":
    unittest.main()
