#!/usr/bin/env python3
"""Generate and clean-build a release in disposable, secret-free Arch containers."""
import argparse
import importlib.util
from pathlib import Path
import shlex
import shutil
import tempfile

from release import release_version


ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("automation", ROOT / "templates/automation.py")
automation = importlib.util.module_from_spec(spec)
spec.loader.exec_module(automation)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--github-repository", required=True)
    parser.add_argument("--tag", required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    version = release_version(ROOT, args.tag)
    output = args.output.resolve()
    if output.exists():
        parser.error("output already exists; choose a new output path")
    with tempfile.TemporaryDirectory(prefix="caur-release-validation-") as temp:
        scratch = Path(temp)
        source = scratch / "source"
        source.mkdir()
        for name in ("Cargo.toml", "Cargo.lock", "LICENSE", "README.md"):
            shutil.copyfile(ROOT / name, source / name)
        for name in ("src", "templates", "packaging"):
            automation.copy_regular_tree(ROOT / name, source / name)
        with automation.arch(scratch) as container:
            automation.exec_arch(container, "pacman -S --noconfirm --needed rust git python-yaml",
                                 user="root")
            command = ("python source/packaging/release.py --github-repository " +
                       shlex.quote(args.github_repository) + " --tag " + shlex.quote(args.tag))
            for directory in ("first", "second"):
                automation.exec_arch(container, command + " --output " + directory)
            for name in (f"caur-{version}.tar.gz", f"caur-{version}-arch.src.tar.gz",
                         "PKGBUILD", ".SRCINFO", "SHA256SUMS"):
                if (scratch / "first" / name).read_bytes() != (scratch / "second" / name).read_bytes():
                    raise RuntimeError(f"non-reproducible release output: {name}")
            automation.run(["docker", "network", "disconnect", "bridge", container])
            automation.exec_arch(
                container, "python -c " + shlex.quote(automation.ARCHIVE_UNPACK) +
                f" first/caur-{version}-arch.src.tar.gz expanded")
            definition = scratch / "expanded"
            paths = list(definition.rglob("PKGBUILD"))
            if paths != [definition / "PKGBUILD"]:
                raise RuntimeError("release must contain exactly one root-level PKGBUILD")
            metadata = automation.exec_arch(container, "cd expanded && makepkg --printsrcinfo")
            info = automation.srcinfo(metadata)
            automation.subset((definition / "PKGBUILD").read_text(), info)
            if info["name"] != "caur" or info["version"] != version:
                raise RuntimeError("release package identity/version mismatch")
            if metadata != (definition / ".SRCINFO").read_text():
                raise RuntimeError("release .SRCINFO mismatch")
            # Sources are cached; Git and PyYAML support the unit-test fixtures.
            # --nodeps avoids installing the remaining runtime-only dependencies.
            automation.exec_arch(container, "cd expanded && makepkg --nodeps --noconfirm")
        output.parent.mkdir(parents=True, exist_ok=True)
        shutil.copytree(scratch / "first", output)
    print(f"Reproducible archives and offline clean Arch build validated: {output}")


if __name__ == "__main__":
    main()
