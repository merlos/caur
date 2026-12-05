"""Opt-in real Arch integration test. CAUR_TEST_DOCKER=1 runs it."""
import hashlib
import importlib.util
import io
import os
from pathlib import Path
import tempfile
import tarfile
import shlex
import unittest

spec = importlib.util.spec_from_file_location("automation", Path(__file__).parents[1] / "templates/automation.py")
a = importlib.util.module_from_spec(spec)
spec.loader.exec_module(a)


@unittest.skipUnless(os.environ.get("CAUR_TEST_DOCKER") == "1", "set CAUR_TEST_DOCKER=1 for Arch container test")
class ArchIntegration(unittest.TestCase):
    def test_arch_docker_package_install_has_no_init_mount_collision(self):
        with tempfile.TemporaryDirectory(prefix="caur-init-test-") as temp:
            with a.arch(Path(temp)) as container:
                # Explicitly install docker even if the base image lacks it.
                a.exec_arch(container, "pacman -S --noconfirm --needed docker"
                            " && pacman -Qo /usr/bin/docker-init"
                            " && ! mountpoint -q /usr/bin/docker-init", user="root")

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
            config = {"repository": {"database_name": "fixture"}}
            a.database(config, output)
            self.assertTrue((output / "fixture.db").is_file())
            self.assertFalse((output / "fixture.db").is_symlink())


if __name__ == "__main__":
    unittest.main()
