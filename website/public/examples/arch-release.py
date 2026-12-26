#!/usr/bin/env python3
"""Example release assembler for a single-source PKGBUILD; never executes the recipe."""
import argparse
import gzip
import hashlib
import io
import os
from pathlib import Path
import re
import subprocess
import tarfile


def replace_assignment(text, field, value):
    pattern = rf"(?m)^{field}=[^\n]*$"
    if len(re.findall(pattern, text)) != 1:
        raise ValueError(f"expected exactly one single-line {field}= assignment")
    return re.sub(pattern, lambda _: f"{field}={value}", text)


def assemble(root, slug, tag, output):
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9-]*/[A-Za-z0-9][A-Za-z0-9._-]*", slug):
        raise ValueError("invalid explicit GitHub owner/repository")
    if not re.fullmatch(r"v[0-9]+\.[0-9]+\.[0-9]+", tag):
        raise ValueError("example requires a stable vX.Y.Z tag")
    version = tag[1:]
    recipe = root / "packaging/PKGBUILD"
    if recipe.is_symlink() or not recipe.is_file():
        raise ValueError("packaging/PKGBUILD must be a regular file")
    text = recipe.read_text()
    name = re.findall(r"(?m)^pkgname=([a-z0-9][a-z0-9@._+\-]*)$", text)
    if len(name) != 1:
        raise ValueError("example requires one unquoted literal pkgname")
    name = name[0]
    current = re.findall(r"(?m)^pkgver=([0-9]+\.[0-9]+\.[0-9]+)$", text)
    if current != [version]:
        raise ValueError("recipe pkgver must match the release tag")
    if re.search(r"(?m)^\s*(?:source_|[a-z0-9]+sums_|epoch\s*=|(?:function\s+)?pkgver\s*\()", text):
        raise ValueError("example does not support architecture-specific sources/checksums or dynamic versions")
    # This deliberately narrow example replaces one source archive and its checksum.
    source = re.findall(r'(?m)^source=\(\s*"([^"\n]+)"\s*\)$', text)
    if len(source) != 1 or ("$pkgver" not in source[0] and "${pkgver}" not in source[0]):
        raise ValueError("example requires one double-quoted, version-dependent source entry")
    if re.search(r"(?m)^(?:md5|sha1|sha224|sha384|sha512|b2)sums\s*=", text):
        raise ValueError("example supports only sha256sums; customize for additional integrity policies")
    # Preserve recipe code; never source it, run makepkg, or invoke its functions here.
    commit = subprocess.run(["git", "rev-parse", f"refs/tags/{tag}^{{commit}}"],
                            cwd=root, check=True, text=True, capture_output=True).stdout.strip()
    if not re.fullmatch(r"[a-f0-9]{40}", commit):
        raise ValueError("invalid release commit")
    archive = subprocess.run(["git", "archive", "--format=tar",
                              f"--prefix={name}-{version}/", commit],
                             cwd=root, check=True, capture_output=True).stdout
    # Refuse output reuse, including symlinks, rather than overwrite user work.
    output.mkdir(parents=True, exist_ok=False)
    source_name = f"{name}-{version}.tar.gz"
    source_path = output / source_name
    with source_path.open("wb") as file:
        with gzip.GzipFile(fileobj=file, mode="wb", filename="", mtime=0) as compressed:
            compressed.write(archive)
    digest = hashlib.sha256(source_path.read_bytes()).hexdigest()
    text = replace_assignment(text, "pkgrel", "1")
    text = replace_assignment(text, "source",
                              f'("$pkgname-$pkgver.tar.gz::https://github.com/{slug}/releases/download/v$pkgver/$pkgname-$pkgver.tar.gz")')
    text = replace_assignment(text, "sha256sums", f"('{digest}')")
    bundle = output / f"{name}-{version}-arch.src.tar.gz"
    with bundle.open("wb") as file:
        with gzip.GzipFile(fileobj=file, mode="wb", filename="", mtime=0) as compressed:
            with tarfile.open(fileobj=compressed, mode="w") as tar:
                for filename, data in [("PKGBUILD", text.encode()), (source_name, source_path.read_bytes())]:
                    info = tarfile.TarInfo(filename)
                    info.size = len(data)
                    info.mode = 0o644
                    tar.addfile(info, io.BytesIO(data))
    # Before publication the future source URL does not exist. Validate identical
    # build functions and checksum against bundled bytes via a local source entry.
    check = output / "check"
    check.mkdir()
    (check / "PKGBUILD").write_text(replace_assignment(text, "source", '("$pkgname-$pkgver.tar.gz")'))
    (check / source_name).write_bytes(source_path.read_bytes())
    (output / "SHA256SUMS").write_text("".join(
        f"{hashlib.sha256(path.read_bytes()).hexdigest()}  {path.name}\n"
        for path in (source_path, bundle)))
    return name


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repository", required=True)
    parser.add_argument("--tag", required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    name = assemble(Path.cwd(), args.repository, args.tag, args.output)
    if os.environ.get("GITHUB_OUTPUT"):
        with open(os.environ["GITHUB_OUTPUT"], "a") as file:
            file.write(f"package={name}\n")
    print(f"Created release archives for {name}; isolated validation is still required.")


if __name__ == "__main__":
    main()
