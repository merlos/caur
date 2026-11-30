#!/usr/bin/env python3
"""Create a vendored, offline-buildable release and its Arch package definition.

No GitHub identity is inferred. Local packages are emitted by default; supply
--github-repository owner/project to emit the source URL for a public release.
Upload the resulting caur-VERSION.tar.gz to that repository's vVERSION release,
then commit generated PKGBUILD and .SRCINFO to the source repository.
"""
import argparse
import gzip
import hashlib
from pathlib import Path
import re
import shutil
import subprocess
import tarfile
import tempfile


ROOT = Path(__file__).resolve().parents[1]


def run(*args, cwd):
    result = subprocess.run(args, cwd=cwd, check=True, capture_output=True, text=True)
    return result.stdout


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--github-repository", help="Explicit public owner/repository release identity")
    parser.add_argument("--output", type=Path, default=ROOT / "dist")
    args = parser.parse_args()
    version = re.search(r'(?m)^version = "([^"]+)"$', (ROOT / "Cargo.toml").read_text())[1]
    slug = args.github_repository
    if slug and not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9-]*/[A-Za-z0-9][A-Za-z0-9._-]*", slug):
        parser.error("expected owner/repository, not a URL")
    output = args.output.resolve()
    if output.exists():
        parser.error("output already exists; choose a new empty output path (no overwrite)")
    with tempfile.TemporaryDirectory(prefix="caur-release-") as temp:
        source = Path(temp) / f"caur-{version}"
        source.mkdir()
        for filename in ("Cargo.toml", "Cargo.lock", "LICENSE", "README.md"):
            shutil.copyfile(ROOT / filename, source / filename)
        for directory in ("src", "templates"):
            shutil.copytree(ROOT / directory, source / directory,
                            ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
        configuration = run("cargo", "vendor", "--locked", str(source / "vendor"), cwd=ROOT)
        (source / ".cargo").mkdir()
        (source / ".cargo/config.toml").write_text(configuration.replace(str(source / "vendor"), "vendor"))
        output.mkdir(parents=True)
        archive = output / f"caur-{version}.tar.gz"
        # Stable tar metadata and gzip timestamp make checksum regeneration repeatable.
        with archive.open("wb") as file:
            with gzip.GzipFile(fileobj=file, mode="wb", mtime=0, filename="") as compressed:
                with tarfile.open(fileobj=compressed, mode="w") as tar:
                    for path in [source] + sorted(source.rglob("*")):
                        info = tar.gettarinfo(str(path), arcname=str(path.relative_to(source.parent)))
                        info.uid = info.gid = 0
                        info.uname = info.gname = ""
                        info.mtime = 0
                        if info.isfile():
                            with path.open("rb") as stream:
                                tar.addfile(info, stream)
                        else:
                            tar.addfile(info)
        digest = hashlib.sha256(archive.read_bytes()).hexdigest()
        url = f"https://github.com/{slug}" if slug else "https://github.com"
        source_url = (f"https://github.com/{slug}/releases/download/v$pkgver/caur-$pkgver.tar.gz"
                      if slug else "caur-$pkgver.tar.gz")
        template = (ROOT / "packaging/PKGBUILD.in").read_text()
        for key, value in {"VERSION": version, "URL": url, "SOURCE": source_url, "CHECKSUM": digest}.items():
            template = template.replace("@" + key + "@", value)
        (output / "PKGBUILD").write_text(template)
        # This is our trusted generated package template, not imported upstream shell.
        text = run("makepkg", "--printsrcinfo", cwd=output)
        (output / ".SRCINFO").write_text(text)
        print(f"Created {archive}\nSHA-256: {digest}\nPackage definition: {output / 'PKGBUILD'}")
        if not slug:
            print("Local source archive only. For GitHub onboarding, regenerate with --github-repository owner/project and publish the release archive.")


if __name__ == "__main__":
    main()
