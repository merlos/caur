"""Opt-in real Arch integration test. CAUR_TEST_DOCKER=1 runs it."""
import hashlib
import importlib.util
import io
import os
from pathlib import Path
import tempfile
import tarfile
import shlex
import signal
import subprocess
import unittest
from unittest import mock

spec = importlib.util.spec_from_file_location("automation", Path(__file__).parents[1] / "templates/automation.py")
a = importlib.util.module_from_spec(spec)
spec.loader.exec_module(a)

PYTHON_HTTP_IMAGE = (
    "python:3.13-slim@sha256:"
    "8ecf205d1da0963036b80808e1d91b2a92c6eb305ecf9e663b5b4934e33d0f1f"
)


@unittest.skipUnless(os.environ.get("CAUR_TEST_DOCKER") == "1", "set CAUR_TEST_DOCKER=1 for Arch container test")
class ArchIntegration(unittest.TestCase):
    def run_check_fixture(self, command, root):
        process = subprocess.Popen(command, cwd=root, text=True,
                                   stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        try:
            stdout, stderr = process.communicate(timeout=600)
        except subprocess.TimeoutExpired:
            # Let the CLI interrupt its Python helper and unwind container cleanup
            # rather than subprocess.run's immediate SIGKILL orphaning containers.
            process.send_signal(signal.SIGTERM)
            try:
                stdout, stderr = process.communicate(timeout=15)
            except subprocess.TimeoutExpired:
                process.kill()
                stdout, stderr = process.communicate()
            self.fail("package check fixture timed out; requested handled cleanup:\n" +
                      stdout + stderr)
        return subprocess.CompletedProcess(command, process.returncode, stdout, stderr)

    def test_local_package_check_builds_without_modifying_input(self):
        binary = Path(os.environ.get(
            "CAUR_TEST_BINARY", Path(__file__).parents[1] / "target/debug/caur")).resolve()
        if not binary.exists():
            self.skipTest("build caur first")
        with tempfile.TemporaryDirectory(prefix="caur-check-test-") as temp:
            root = Path(temp)
            source = b"caur package check fixture\n"
            (root / "fixture-1.0.txt").write_bytes(source)
            (root / "PKGBUILD").write_text(f"""pkgname=caur-check-fixture
pkgver=1.0
pkgrel=1
pkgdesc='Disposable package check fixture'
arch=('any')
license=('MIT')
source=("fixture-$pkgver.txt")
sha256sums=('{hashlib.sha256(source).hexdigest()}')
package() {{
    install -Dm644 "$srcdir/fixture-$pkgver.txt" "$pkgdir/usr/share/caur-check-fixture/data"
}}
""")
            (root / ".SRCINFO").write_text("keep existing user metadata")
            before = {path.name: path.read_bytes() for path in root.iterdir()}
            result = self.run_check_fixture(
                [str(binary), "package", "check", "--directory", str(root), "--build"],
                root)
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            self.assertIn("clean isolated build", result.stdout)
            self.assertEqual(before, {path.name: path.read_bytes() for path in root.iterdir()})
            (root / "fixture-1.0.txt").write_bytes(b"corrupted source")
            result = self.run_check_fixture(
                [str(binary), "package", "check", "--directory", str(root)],
                root)
            self.assertNotEqual(result.returncode, 0)
            self.assertNotIn("checks passed", result.stdout)

    def test_runner_uid_1001_can_cleanup_sticky_temp_directory(self):
        # No package downloads or nested Docker. This reproduces the hosted
        # runner's sticky-directory ownership boundary in an isolated container.
        with tempfile.TemporaryDirectory(prefix="caur-uid-test-") as temp:
            workspace = Path(temp) / "workspace"
            workspace.mkdir()
            owner = workspace.stat()
            container = a.run(["docker", "run", "-d", "--rm", "--network=none",
                               "--cap-drop=ALL", "--cap-add=CHOWN", "--cap-add=SETUID",
                               "--cap-add=SETGID", "--cap-add=DAC_OVERRIDE", "--cap-add=FOWNER",
                               "--security-opt=no-new-privileges",
                               "-v", f"{workspace}:/work:rw", a.IMAGE, "sleep", "infinity"]).strip()
            try:
                a.run(["docker", "exec", container, "bash", "-euc",
                       a.builder_identity_setup(1001, 1001) +
                       " && chown 0:0 /work && chmod 1777 /work"
                       " && install -d -m 700 -o 1000 -g 1000 /work/legacy-temp"
                       " && install -d -m 700 -o 1001 -g 1001 /work/runner-temp"])
                a.run(["docker", "exec", "--user", "builder", container, "bash", "-euc",
                       "test \"$(id -u)\" = 1001 && test \"$(id -g)\" = 1001"
                       " && if rmdir /work/legacy-temp; then exit 1; fi"
                       " && touch /work/runner-temp/output"
                       " && rm /work/runner-temp/output && rmdir /work/runner-temp"])
                self.assertEqual(workspace.stat().st_uid, 0)
            finally:
                try:
                    a.run(["docker", "exec", container, "bash", "-euc",
                           "rm -f /work/runner-temp/output\n"
                           "rmdir /work/runner-temp /work/legacy-temp 2>/dev/null || true\n"
                           f"chown {owner.st_uid}:{owner.st_gid} /work\nchmod 700 /work"])
                finally:
                    a.run(["docker", "rm", "-f", container])

    def test_archive_expansion_and_recursive_layouts_in_container(self):
        with tempfile.TemporaryDirectory(prefix="caur-archive-test-") as temp:
            root = Path(temp)
            data = io.BytesIO()
            with tarfile.open(fileobj=data, mode="w:gz") as archive:
                for name in ["PKGBUILD", ".SRCINFO", "src/PKGBUILD",
                             "agenthub/PKGBUILD", "random/subfolder/PKGBUILD"]:
                    item = tarfile.TarInfo(name)
                    item.size = len(b"fixture")
                    archive.addfile(item, io.BytesIO(b"fixture"))
            (root / "asset.tar.gz").write_bytes(data.getvalue())
            with a.arch(root) as container:
                a.run(["docker", "network", "disconnect", "bridge", container])
                a.exec_arch(container, "python -c " + shlex.quote(a.ARCHIVE_UNPACK) +
                            " asset.tar.gz expanded")
            self.assertEqual(sorted(p.relative_to(root / "expanded").as_posix()
                                    for p in (root / "expanded").rglob("PKGBUILD")),
                             ["PKGBUILD", "agenthub/PKGBUILD", "random/subfolder/PKGBUILD",
                              "src/PKGBUILD"])

    def test_remote_archive_install_requires_a_trusted_signature(self):
        # Two containers share only an isolated loopback network and anonymous
        # volume. No host keyring, pacman configuration or filesystem is used.
        container = a.run(["docker", "run", "-d", "--network=none", "--mount", "type=volume,dst=/work",
                           a.IMAGE, "sleep", "infinity"]).strip()
        server = None
        try:
            setup = r'''set -eu
export GNUPGHOME=/tmp/fixture-key
install -d -m 700 "$GNUPGHOME" /work/root/usr/share/caur-signature-test
printf 'fixture\n' > /work/root/usr/share/caur-signature-test/data
cat > /work/root/.PKGINFO <<'EOF'
pkgname = caur-signature-test
pkgbase = caur-signature-test
pkgver = 1.0-1
pkgdesc = isolated signature test
url = https://example.org
builddate = 1
packager = Fixture
size = 8
arch = any
EOF
bsdtar --zstd -cf /work/caur-signature-test-1.0-1-any.pkg.tar.zst -C /work/root .PKGINFO usr
rm -rf /work/root
gpg --batch --pinentry-mode loopback --passphrase '' --quick-generate-key 'Caur fixture <fixture@example.org>' default default never
fingerprint=$(gpg --batch --with-colons --list-keys | awk -F: '$1 == "fpr" { print $10; exit }')
gpg --batch --export "$fingerprint" > /work/fixture.asc
gpg --batch --pinentry-mode loopback --passphrase '' --detach-sign /work/caur-signature-test-1.0-1-any.pkg.tar.zst
cp /work/caur-signature-test-1.0-1-any.pkg.tar.zst /work/missing.pkg.tar.zst
cp /work/caur-signature-test-1.0-1-any.pkg.tar.zst /work/invalid.pkg.tar.zst
printf x >> /work/invalid.pkg.tar.zst
cp /work/caur-signature-test-1.0-1-any.pkg.tar.zst.sig /work/invalid.pkg.tar.zst.sig
pacman-key --init
pacman-key --add /work/fixture.asc
pacman-key --lsign-key "$fingerprint"
export GNUPGHOME=/tmp/untrusted-key
install -d -m 700 "$GNUPGHOME"
gpg --batch --pinentry-mode loopback --passphrase '' --quick-generate-key 'Untrusted fixture <untrusted@example.org>' default default never
gpg --batch --export > /work/untrusted.asc
pacman-key --add /work/untrusted.asc
cp /work/caur-signature-test-1.0-1-any.pkg.tar.zst /work/untrusted.pkg.tar.zst
gpg --batch --pinentry-mode loopback --passphrase '' --detach-sign /work/untrusted.pkg.tar.zst
sed -i '/^\[options\]/a RemoteFileSigLevel = Required TrustedOnly' /etc/pacman.conf
'''
            a.run(["docker", "exec", container, "bash", "-euc", setup], secret=True)
            server = a.run(["docker", "run", "-d", "--network=container:" + container,
                            "--volumes-from", container, PYTHON_HTTP_IMAGE, "python3", "-m",
                            "http.server", "18080", "--bind", "127.0.0.1", "--directory", "/work"]).strip()
            base = "http://127.0.0.1:18080/"
            a.run(["docker", "exec", container, "bash", "-euc",
                   "for i in {1..100}; do curl -fsS http://127.0.0.1:18080/fixture.asc >/dev/null 2>&1 && exit 0; sleep .1; done; exit 1"])
            a.run(["docker", "exec", container, "pacman", "-U", "--noconfirm",
                   base + "caur-signature-test-1.0-1-any.pkg.tar.zst"])
            for filename in ("missing.pkg.tar.zst", "invalid.pkg.tar.zst", "untrusted.pkg.tar.zst"):
                with self.subTest(filename=filename), self.assertRaises(RuntimeError) as error:
                    a.run(["docker", "exec", container, "pacman", "-U", "--noconfirm", base + filename])
                diagnostic = str(error.exception).lower()
                self.assertTrue("signature" in diagnostic or (filename + ".sig") in diagnostic, diagnostic)
        finally:
            if server:
                a.run(["docker", "rm", "-f", server])
            a.run(["docker", "rm", "-fv", container])

    def test_isolated_metadata_clean_build_and_database(self):
        self.build_fixture(["any"])

    def test_multi_arch_definition_builds_only_x86_64(self):
        self.build_fixture(["aarch64", "x86_64"])

    def test_mixed_network_stages_preserve_shell_state_and_check(self):
        self.build_fixture(["any"], {"prepare": True, "build": False, "package": True})

    def test_reconnect_for_build_and_offline_package(self):
        self.build_fixture(["any"], {"prepare": False, "build": True, "package": False})

    def test_all_stages_offline(self):
        self.build_fixture(["any"], False)

    def build_fixture(self, arches, network=True):
        with tempfile.TemporaryDirectory(prefix="caur-test-") as temp:
            root = Path(temp)
            definition = root / "definition"
            definition.mkdir()
            source = b"caur integration fixture\n"
            (definition / "fixture-1.0.txt").write_bytes(source)
            checksum = hashlib.sha256(source).hexdigest()
            policy = a.build_network({"build": {"network": network}})
            (definition / "PKGBUILD").write_text(f"""pkgname=caur-fixture
pkgver=1.0
pkgrel=1
pkgdesc='Disposable caur integration fixture'
arch=({' '.join(repr(arch) for arch in arches)})
license=('MIT')
depends_x86_64=('glibc')
depends_aarch64=('caur-nonexistent-arm-dependency')
source=("fixture-$pkgver.txt")
sha256sums=('{checksum}')
assert_network() {{
    local connected=0
    if awk '$2 == "00000000" {{ found=1 }} END {{ exit !found }}' /proc/net/route; then
        connected=1
    fi
    test "$connected" = "$1"
}}
prepare() {{
    shared_state=preserved
    printf '%s' prepared > "$srcdir/prepared"
    assert_network {int(policy["prepare"])}
}}
build() {{
    test "$shared_state" = preserved
    assert_network {int(policy["build"])}
}}
check() {{
    test "$shared_state" = preserved
    assert_network {int(policy["build"])}
}}
package() {{
    test "$(cat "$srcdir/prepared")" = prepared
    assert_network {int(policy["package"])}
    install -Dm644 "$srcdir/fixture-$pkgver.txt" "$pkgdir/usr/share/caur-fixture/fixture.txt"
}}
""")
            text = a.inspect(definition)
            (definition / ".SRCINFO").write_text(text)
            info = a.srcinfo(text)
            self.assertEqual(info["architectures"], arches)
            self.assertNotIn("caur-nonexistent-arm-dependency", info["dependencies"])
            entry = {"name": "caur-fixture", "_path": definition, "_info": info}
            entry["build"] = {"network": network}
            output = root / "artifacts"
            metadata = a.build(entry, output)
            self.assertEqual(metadata["name"], "caur-fixture")
            self.assertEqual(metadata["version"], "1.0-1")
            self.assertEqual(metadata["architecture"], "any" if arches == ["any"] else "x86_64")
            config = {"repository": {"database_name": "fixture", "architecture": "x86_64"}}
            a.database(config, output)
            self.assertTrue((output / "fixture.db").is_file())
            self.assertFalse((output / "fixture.db").is_symlink())


class ContainerFixtureCleanup(unittest.TestCase):
    def test_checker_timeout_requests_handled_cleanup_before_reporting_failure(self):
        fixture = ArchIntegration(methodName="test_local_package_check_builds_without_modifying_input")
        process = mock.MagicMock()
        process.communicate.side_effect = [
            subprocess.TimeoutExpired(["caur"], 600),
            ("cancelled with cleanup", ""),
        ]
        with mock.patch.object(subprocess, "Popen", return_value=process):
            with self.assertRaisesRegex(AssertionError, "requested handled cleanup"):
                fixture.run_check_fixture(["caur"], Path("."))
        process.send_signal.assert_called_once_with(signal.SIGTERM)
        process.kill.assert_not_called()


if __name__ == "__main__":
    unittest.main()
