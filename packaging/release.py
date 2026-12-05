#!/usr/bin/env python3
"""Create a vendored, offline-buildable release and its Arch package definition.

No GitHub identity is inferred. Local packages are emitted by default; supply
--github-repository owner/project to emit the source URL for a public release.
Upload both resulting archives to that repository's vVERSION release. The
caur-VERSION-arch.src.tar.gz bundle supports caur's release-archive onboarding.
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
import tomllib


ROOT = Path(__file__).resolve().parents[1]


def run(*args, cwd):
    result = subprocess.run(args, cwd=cwd, check=True, capture_output=True, text=True)
    return result.stdout


def release_version(root, tag=None):
    version = tomllib.loads((root / "Cargo.toml").read_text())["package"]["version"]
    if not re.fullmatch(r"\d+\.\d+\.\d+", version):
        raise ValueError("stable releases require a numeric X.Y.Z Cargo version")
    if tag is not None and tag != f"v{version}":
        raise ValueError(f"release tag must equal v{version}, got {tag!r}")
    return version


def write_archive(archive, entries):
    """Write sorted regular files/directories with reproducible permissions."""
    with archive.open("wb") as file:
        with gzip.GzipFile(fileobj=file, mode="wb", mtime=0, filename="") as compressed:
            with tarfile.open(fileobj=compressed, mode="w") as tar:
                for path, name in sorted(entries, key=lambda item: item[1]):
                    if path.is_symlink() or not (path.is_file() or path.is_dir()):
                        raise ValueError(f"unsafe release file: {path}")
                    info = tar.gettarinfo(str(path), arcname=name)
                    info.uid = info.gid = 0
                    info.uname = info.gname = ""
                    info.mtime = 0
                    info.mode = 0o755 if info.isdir() or path.stat().st_mode & 0o111 else 0o644
                    if info.isfile():
                        with path.open("rb") as stream:
                            tar.addfile(info, stream)
                    else:
                        tar.addfile(info)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--github-repository", help="Explicit public owner/repository release identity")
    parser.add_argument("--output", type=Path, default=ROOT / "dist")
    parser.add_argument("--tag", help="Require this tag to match v<Cargo.toml version>")
    args = parser.parse_args()
    try:
        version = release_version(ROOT, args.tag)
    except ValueError as error:
        parser.error(str(error))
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
        write_archive(archive, [(path, path.relative_to(source.parent).as_posix())
                                for path in [source] + list(source.rglob("*"))])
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
        bundle = output / f"caur-{version}-arch.src.tar.gz"
        # Stable definition path across versions is required by archive updates.
        write_archive(bundle, [(output / name, name)
                               for name in ("PKGBUILD", ".SRCINFO", archive.name)])
        (output / "SHA256SUMS").write_text("".join(
            f"{hashlib.sha256(path.read_bytes()).hexdigest()}  {path.name}\n"
            for path in (archive, bundle)))
        print(f"Created {archive}\nSHA-256: {digest}\nPackage definition: {output / 'PKGBUILD'}")
        print(f"Arch source release: {bundle}")
        if not slug:
            print("Local source archive only. For GitHub onboarding, regenerate with --github-repository owner/project and publish the release archive.")


if __name__ == "__main__":
    main()
