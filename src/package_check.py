"""CLI-only isolated metadata/source/build checks; never writes to the input tree."""
import importlib.util
import json
from pathlib import Path
import sys
import tempfile
from importlib.machinery import SourceFileLoader


def load_automation(path):
    spec = importlib.util.spec_from_loader("caur_check_automation", SourceFileLoader("caur_check_automation", path))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def check(automation, directory, build):
    text = automation.inspect(directory)
    info = automation.srcinfo(text)
    if automation.TARGET not in info["architectures"] and "any" not in info["architectures"]:
        automation.fail(f"package does not support native check target {automation.TARGET}")
    automation.subset(automation.regular(directory / "PKGBUILD").read_text(), info)
    # directory is private CLI staging, not the caller's source tree.
    (directory / ".SRCINFO").write_text(text)
    automation.progress("Verifying declared source bytes and checksums in an isolated Arch container...")
    if build:
        with tempfile.TemporaryDirectory(prefix="caur-check-build-") as output:
            automation.build({"name": info["name"], "_path": directory}, Path(output))
    else:
        with tempfile.TemporaryDirectory(prefix="caur-check-sources-") as temp:
            scratch = Path(temp) / "definition"
            automation.copy_regular_tree(directory, scratch)
            with automation.arch(scratch) as container:
                automation.exec_arch(container, "makepkg --verifysource --noconfirm")
    return {"srcinfo": text, "sources_verified": True, "built": build}


if __name__ == "__main__":
    automation = load_automation(sys.argv[1])
    try:
        print(json.dumps(check(automation, Path(sys.argv[2]), sys.argv[3] == "build")))
    except Exception as error:
        print(f"caur package check: {automation.safe_diagnostic(str(error))}", file=sys.stderr)
        sys.exit(1)
