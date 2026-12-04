---
title: Add your first package
description: Import a reviewed single-package PKGBUILD and prepare a pull request.
---

**Goal:** add a package definition to your managed repository. This does not
publish a binary immediately.

## 1. Check that the source is supported

Use a **public GitHub repository containing a PKGBUILD**. Version 1 supports
one output package for x86_64 (or an architecture-independent package usable
there), a literal `pkgver`, a literal numeric `pkgrel`, and standard source and
checksum arrays.

Split packages, VCS versions, epochs, `pkgver()` functions, computed version
assignments, and ambiguous definitions are unsupported. Automatic updates
require source URLs deriving their version from `$pkgver` or `${pkgver}`.
Do not try to fix rejection by disabling integrity checks.

## 2. Work on a review branch

From the root of your managed repository, start with a clean working tree:

```sh
git switch -c add-example
caur package add github-user/project-repo
```

Replace `github-user/project-repo` with the GitHub user or organization and
repository containing the package definition, not your managed repository.
A full URL such as `https://github.com/github-user/project-repo` also works.
If multiple PKGBUILDs exist, select the relative
path explicitly:

```sh
caur package add github-user/project-repo --pkgbuild packaging/PKGBUILD
```

caur inspects an immutable revision, validates the definition, generates
metadata in an isolated Arch environment, and asks you to confirm.
Never source an imported PKGBUILD or run its build functions on your host.

## 3. Inspect the imported files

```text
packages/example/
├── PKGBUILD
├── .SRCINFO
└── package.yaml
```

The imported PKGBUILD becomes authoritative in **your** repository. caur does
not continually mirror upstream PKGBUILD changes. `package.yaml` records
provenance and update policy; `.SRCINFO` is derived metadata, not something to
edit independently.

```sh
git diff
caur validate --build
```

Review the full source, URLs, checksums, build logs, metadata, and generated
documentation. Local validation can take time and needs Docker.

## 4. Submit the reviewed change

Commit and push only the files you reviewed, then open a pull request using
your usual Git workflow. caur does not commit or push this change for you.

**Next:** [Validate and publish changes](../publish/).
