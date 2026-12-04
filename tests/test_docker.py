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
        with tempfile.TemporaryDirectory(prefix="caur-test-") as temp:
            root = Path(temp)
            definition = root / "definition"
            definition.mkdir()
            source = b"caur integration fixture\n"
            (definition / "fixture-1.0.txt").write_bytes(source)
            checksum = hashlib.sha256(source).hexdigest()
            (definition / "PKGBUILD").write_text(f"""pkgname=caur-fixture
pkgver=1.0
pkgrel=1
pkgdesc='Disposable caur integration fixture'
arch=('any')
license=('MIT')
source=("fixture-$pkgver.txt")
sha256sums=('{checksum}')
package() {{
    install -Dm644 "$srcdir/fixture-$pkgver.txt" "$pkgdir/usr/share/caur-fixture/fixture.txt"
}}
""")
            text = a.inspect(definition)
            (definition / ".SRCINFO").write_text(text)
            info = a.srcinfo(text)
            entry = {"name": "caur-fixture", "_path": definition, "_info": info}
            output = root / "artifacts"
            metadata = a.build(entry, output)
            self.assertEqual(metadata["name"], "caur-fixture")
            self.assertEqual(metadata["version"], "1.0-1")
            config = {"repository": {"database_name": "fixture"}}
            a.database(config, output)
            self.assertTrue((output / "fixture.db").is_file())
            self.assertFalse((output / "fixture.db").is_symlink())


if __name__ == "__main__":
    unittest.main()
