---
title: Add your first package
description: Import a reviewed single-package PKGBUILD and prepare a pull request.
---

**Goal:** add a package definition to your managed repository. This does not
publish a binary immediately.

If the project does not have a suitable recipe yet, first
[create a caur-compatible package](../create/). The
[AI prompt and skill](../ai/) can help draft one for review.

## 1. Check that the source is supported

Use a **public GitHub repository supplying a PKGBUILD in its checkout or an
Arch source-release archive**. caur supports
one output package for a configured `x86_64` or `aarch64` target (or `arch=any`),
a literal `pkgver`, a literal numeric `pkgrel`, and standard source and
checksum arrays.

Multi-architecture definitions such as `arch=('x86_64' 'aarch64')` are accepted
without rewriting their architecture list. Template 2.9.0 builds each configured
supported target natively and selects generic plus that target's dependencies.
ARM-only packages are accepted when aarch64 is enabled. Unsupported targets are
skipped; packages supporting none of the configured targets are rejected.
Earlier templates remain x86_64-only until a reviewed upgrade is merged.

Split packages, VCS versions, epochs, `pkgver()` functions, computed version
assignments, and ambiguous definitions are unsupported. Automatic updates
require source URLs deriving their version from `$pkgver` or `${pkgver}`.
Do not try to fix rejection by disabling integrity checks.

## 2. Let caur create the request

From the root of your managed repository, start on a clean configured default
branch (`main` by default), authenticated with `gh`:

```sh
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

### Progress and detailed output

High-level action messages stay visible as ordinary output. Only subprocess
content uses a five-line panel that updates in place on supported terminals,
instead of continuously scrolling. By default only safe progress messages appear.
Dependency installation can take several minutes.

To also see sanitized Git and isolated container output, use:

```sh
caur package add github-user/project-repo --verbose
```

Credential operations remain hidden in both modes. The subprocess panel clears
before each new high-level action, as well as for
selection/confirmation prompts and the completion summary; the last visible
diagnostics remain on failure. Redirected output, CI and `TERM=dumb` use normal
line-by-line output without terminal redraw commands.

### Arch source-release archives

Template 1.1.0 supports archives. Upgrade an existing 1.0.0 managed repository
with [the template migration](../../operations/upgrade/) before onboarding one.
When no checkout `PKGBUILD` exists, caur tries common package-specific filenames:

```text
NAME-*-arch.src.tar.gz
NAME-*-arch-source.tar.gz
NAME-*-arch.tar.gz
NAME-*-arch-*.tar.gz
NAME-arch-*.tar.gz
*-arch*.tar.gz
```

All matching assets form a deduplicated union. Priority orders inspection, not
selection. Repeated explicit patterns replace defaults and also request archive
onboarding when checkout definitions exist:

```sh
caur package add merlos/agenthub \
  --asset-pattern 'agenthub-*-arch.src.tar.gz' \
  --asset-pattern 'agenthub-*-arch-source.tar.gz' \
  --asset agenthub-0.2.0-1-arch.src.tar.gz \
  --pkgbuild agenthub/PKGBUILD
```

Quote globs so your shell does not expand them. They are case-sensitive basename
patterns using `*` and `?`, containing `-arch`, and ending `.tar.gz`. Checksum and
signature sidecars are not candidates.

caur safely expands archives in disposable containers and recursively discovers
regular `PKGBUILD` files in the root, `src/`, a package-named directory, or any
other nested directory. A sibling `.SRCINFO` is optional and always regenerated.
The selected directory and supporting files are imported; nested application
archives are not expanded during discovery.

One supported definition is proposed. Multiple require interactive selection or
explicit `--asset NAME` / `--pkgbuild PATH`; `--yes` never picks arbitrarily.
Saved concrete patterns govern future updates. Archive tag, commit, asset name,
SHA256 and definition path record onboarding provenance in package schema 2
on legacy templates, or schema 3 on template 2.0.0. New checkout imports on
template 2.0.0 also use schema 3, allowing optional build-network settings.

**Discovery is not a guarantee of build compatibility.** For example, Agenthub's
current upstream recipe also needs reviewed bundled-source, dependency-
fetch and license/LTO adjustments. caur does not silently rewrite application
recipes or weaken architecture/integrity checks.

## 3. Review the imported files in the PR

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

Review the full source, URLs, checksums, build logs, metadata, and generated
documentation in the PR URL printed by caur. PR CI builds the affected package
once; a duplicate local build is not required. On legacy templates, CI remains
broader until the reviewed template 2.1.0 upgrade is merged.

## 4. Submit the reviewed change

caur has already committed, pushed and created the PR in a separate worktree.
Your primary checkout stays clean on main; the request is not accepted state.
Review the CI checks and merge. Publication is a separate workflow after merge.
Dirty/divergent local state and conflicting pending requests are refused rather
than overwritten or silently stacked.

**Next:** [Validate and publish changes](../publish/).
