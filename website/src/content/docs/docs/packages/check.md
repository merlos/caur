---
title: Check package compatibility
description: Check a public GitHub source or local PKGBUILD without importing, opening a PR, or publishing.
---

**Goal:** verify a recipe before adding it to a managed repository.
`caur package check` works from any directory; it does not need `caur init`.
It never changes the input checkout, commits, pushes, opens PRs, signs, or publishes.

## Check a public GitHub repository

```sh
caur package check github-user/project
caur package check github-user/project --build
```

The command authenticates with `gh`, verifies public repository identity, and
checks out the default branch at an immutable commit in temporary staging.
It finds a recipe, generates metadata in a disposable Arch container, validates
the supported subset, and verifies declared source bytes and checksums.
`--build` additionally performs a clean isolated build and checks the binary's
metadata. Without it, success does **not** mean the package builds.
Checks use the host's native `x86_64` or `aarch64` Linux architecture. Run ARM
checks on compatible Arch Linux ARM with Docker; cross-compilation and automatic
QEMU/binfmt setup are not supported. A recipe supporting only another target
fails explicitly. Success on one target is not proof it builds on the other.

If several definitions exist, select explicitly:

```sh
caur package check github-user/project --pkgbuild packaging/PKGBUILD
```

There is no selection prompt: ambiguous sources fail with guidance.
A full `https://github.com/github-user/project` URL also works.

## Check an Arch source-release archive

If no checkout `PKGBUILD` exists, check searches the newest eligible stable
release using the same archive discovery rules as package import.
To explicitly select archive onboarding:

```sh
caur package check github-user/project \
  --asset-pattern '*-arch.src.tar.gz' \
  --asset example-tool-1.2.3-arch.src.tar.gz \
  --pkgbuild PKGBUILD --build
```

Quote globs. Repeated `--asset-pattern` values replace defaults.
Archive expansion stays inside disposable containers; invalid paths and
unsupported or ambiguous definitions fail closed.
See [archive import rules](../add/#arch-source-release-archives).

## Check a local definition

```sh
caur package check --directory packaging
caur package check --directory packaging --build
```

The directory must contain a regular `PKGBUILD` and its supporting files.
The command copies them into private staging, ignoring supplied `.SRCINFO` and
`package.yaml`, and regenerates metadata there. The input remains unchanged.
Local checks require Python with PyYAML and Docker access, but not GitHub
authentication. `--directory` cannot be combined with a repository, `--pkgbuild`,
or archive-selection flags.

## Understand the result

- **Default:** metadata, supported recipe structure, and source integrity passed.
- **With `--build`:** those checks plus a clean isolated build passed.
- **Nonzero exit:** a prerequisite, discovery, metadata, integrity, or build check
  failed. Fix it rather than bypassing validation.

Checks may download source files, Arch images, and dependencies, and take several
minutes. Recipes execute only in disposable containers without signing keys,
host home directories, or a Docker socket. Docker access itself is privileged;
use your system's [Docker setup policy](../../start/install/#runtime-tools).

The command validates version-dependent source structure, not every future
release, upstream build change, signing policy, or live installation.
Checkout/local checks do not require an existing GitHub Release; archive checks
do. Never treat a passing check as proof of publication.

Use `--verbose` for sanitized non-credential diagnostics. Safe output is the
default; redirected output uses ordinary lines.

**Next:** [Add the reviewed package](../add/) or
[publish a caur-compatible source release](../releases/).
