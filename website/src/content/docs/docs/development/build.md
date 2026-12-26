---
title: Build and test the CLI
description: Contributor workflow for caur's Rust CLI and embedded Python automation.
---

This guide is for **developers of caur itself**, not normal package maintenance.
Run these commands from caur's source checkout, not your managed repository.
If you only want to install caur, use
[Install from source or a release archive](../../start/source/) instead.

## 1. Read the specification

`specs/spec.md` is the authoritative design. `src/` contains the Rust CLI;
`templates/` contains embedded workflows, Python automation, and generated
repository documentation. `tests/` contains Python automation, signing, and
opt-in Arch container tests.

The Rust MSRV is 1.80. Preserve the locked dependency graph.

## 2. Build the binary

```sh
cargo +1.80.0 build --release --locked
./target/release/caur --help
```

Rust embeds templates and the secure terminal helper at compile time. Rebuild
after changing them; an already installed binary does not read your edited
checkout files.

## 3. Run checks

```sh
cargo fmt --check
cargo clippy --locked --all-targets -- -D warnings
cargo +1.80.0 test --locked
cargo +1.80.0 build --release --locked
python3 -m unittest discover -s tests -v
```

Python tests require PyYAML, signing tests require GnuPG, and Arch version
comparison uses host `vercmp` or a disposable Docker fallback.

For isolation, build, or repository-database changes:

```sh
CAUR_TEST_DOCKER=1 python3 -m unittest discover -s tests -p test_docker.py -v
```

This downloads Arch dependencies and may take several minutes. Keep imported
PKGBUILDs off the host and keep test fixtures separate from host secrets.

## 4. Document the change

Update the specification for approved behavior/security/schema changes and
keep implementation, tests, and task guides consistent. Generated-template
changes need a template-version and migration decision. Don't fabricate
historical migrations or overwrite handwritten repository documentation. Record
generated-output changes, migrations, and required manual backports in the
[template change history](../template-history/). Keep same-version compatibility
fixes separate from versioned migrations.

Report passed, failed, skipped, and pending checks. Local tests do not prove
live GitHub/Pages acceptance.

**Next:** [Build an Arch package for caur](../package/) or
[work on the website](../website/).
