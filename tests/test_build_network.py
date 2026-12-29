"""Build networking policy and controller tests without Docker or downloads."""
import contextlib
import importlib.util
import io
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

spec = importlib.util.spec_from_file_location("network_automation",
    Path(__file__).parents[1] / "templates/automation.py")
a = importlib.util.module_from_spec(spec)
spec.loader.exec_module(a)


class BuildNetwork(unittest.TestCase):
    def test_build_config_overrides_distribution_package_extension(self):
        # Source only synthetic configuration; never execute a host recipe.
        for extension in (".pkg.tar.xz", ".pkg.tar.zst"):
            with self.subTest(extension=extension), tempfile.TemporaryDirectory() as temp:
                config = Path(temp) / "makepkg.conf"
                config.write_text(f"PKGEXT='{extension}'\nCARCH=aarch64\n")
                script = ("run_function_safe() { :; }\n" +
                          a.NETWORK_CONFIG.replace("source /etc/makepkg.conf",
                                                   'source "$1"') +
                          '\nprintf "%s\\n%s\\n" "$PKGEXT" "$CARCH"\n')
                result = subprocess.run(["bash", "-euc", script, "test", str(config)],
                                        check=True, capture_output=True, text=True)
                self.assertEqual(result.stdout, ".pkg.tar.zst\naarch64\n")

    def test_defaults_boolean_and_partial_stages(self):
        for entry in ({}, {"build": {}}, {"build": {"network": True}},
                      {"build": {"network": {}}}):
            self.assertEqual(a.build_network(entry),
                             dict(prepare=True, build=True, package=True))
        self.assertEqual(a.build_network({"build": {"network": False}}),
                         dict(prepare=False, build=False, package=False))
        self.assertEqual(a.build_network({"build": {"network": {"build": False}}}),
                         dict(prepare=True, build=False, package=True))

    def test_rejects_invalid_and_unknown_settings(self):
        for settings in (None, False, [], {"unknown": True},
                         {"network": None}, {"network": "true"}, {"network": 1},
                         {"network": []}, {"network": {"check": False}},
                         {"network": {"prepare": "false"}},
                         {"network": {"build": None}}):
            with self.subTest(settings=settings), self.assertRaises(RuntimeError):
                a.build_network({"build": settings})

    def controller(self, policy, script):
        real_popen = subprocess.Popen
        output = io.StringIO()
        with patch.object(a, "exec_arch") as setup, \
                patch.object(a, "run") as run, \
                patch.object(a.subprocess, "Popen",
                             side_effect=lambda *args, **kwargs:
                             real_popen([sys.executable, "-u", "-c", script], **kwargs)), \
                patch.dict(os.environ, {"CAUR_PROGRESS": "1", "CAUR_VERBOSE": "0"}), \
                contextlib.redirect_stderr(output):
            a.network_build("container", policy)
        return run.call_args_list, output.getvalue(), setup.call_args_list

    def test_transitions_and_safe_progress(self):
        script = """import sys
for stage in ['prepare', 'build', 'build', 'package']:
    print(stage, flush=True)
    assert sys.stdin.readline() == 'ok\\n'
print('private build log', file=sys.stderr)
"""
        calls, output, setup = self.controller(
            dict(prepare=True, build=False, package=True), script)
        self.assertEqual([call.args[0] for call in calls], [
            ["docker", "network", "disconnect", "bridge", "container"],
            ["docker", "network", "connect", "bridge", "container"]])
        self.assertIn("build stage: network disabled", output)
        self.assertNotIn("private build log", output)
        self.assertTrue(all(call.kwargs["user"] == "root" for call in setup))

    def test_offline_policy_disconnects_before_makepkg(self):
        calls, _, _ = self.controller(dict(prepare=False, build=False, package=False),
                                     "print('package', flush=True)\n"
                                     "assert input() == 'ok'")
        self.assertEqual(len(calls), 1)
        self.assertEqual(calls[0].args[0][2], "disconnect")

    def test_failure_retains_diagnostics_and_offline_hint(self):
        with self.assertRaisesRegex(RuntimeError,
                r"build stage failed.*Networking was disabled") as error:
            self.controller(dict(prepare=True, build=False, package=True),
                            "import sys\nprint('build', flush=True)\ninput()\n"
                            "print('starting\\ngetaddrinfo EAI_AGAIN registry.npmjs.org', "
                            "file=sys.stderr)\nsys.exit(1)")
        self.assertIn("build.network.build: true", str(error.exception))
        self.assertIn("EAI_AGAIN", str(error.exception))

    def test_invalid_protocol_is_rejected(self):
        for message in ("unknown", "x" * 33):
            with self.subTest(message=message), self.assertRaises(RuntimeError):
                self.controller(dict(prepare=True, build=True, package=True),
                                f"print({message!r}, flush=True)")

    def test_failed_build_redacts_secrets_and_discards_oversized_lines(self):
        secret = "github_pat_abcdef0123456789"
        with self.assertRaises(RuntimeError) as error:
            self.controller(dict(prepare=True, build=True, package=True),
                "import sys\nprint('build', flush=True)\ninput()\n"
                f"print({secret!r}, file=sys.stderr)\n"
                "print('oversized-marker' + 'x' * 9000, file=sys.stderr)\n"
                "print('useful final error', file=sys.stderr)\nsys.exit(1)")
        self.assertNotIn(secret, str(error.exception))
        self.assertNotIn("oversized-marker", str(error.exception))
        self.assertIn("[REDACTED]", str(error.exception))
        self.assertIn("useful final error", str(error.exception))

    def test_timeout_kills_and_reaps_the_controller(self):
        with patch.object(a.time, "monotonic", side_effect=[0, 1801]), \
                self.assertRaisesRegex(RuntimeError, "prepare stage timed out"):
            self.controller(dict(prepare=True, build=True, package=True),
                            "import time\ntime.sleep(60)")

    def test_incomplete_protocol_is_rejected(self):
        with self.assertRaisesRegex(RuntimeError, "incomplete"):
            self.controller(dict(prepare=True, build=True, package=True),
                            "import sys\nsys.stdout.write('build')\nsys.stdout.flush()")


if __name__ == "__main__":
    unittest.main()
