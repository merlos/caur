---
title: Publish a caur-compatible release
description: Adapt a GitHub Actions workflow to assemble, check, and publish Arch source-release archives.
---

**Goal:** let maintainers import your application from a stable GitHub Release
containing a reviewed `PKGBUILD`. This is your application's release workflow,
not the publication workflow inside a managed caur repository.

## Download the examples

- [GitHub Actions workflow](../../../examples/arch-release.yml):
  save as `.github/workflows/arch-release.yml`.
- [Release assembler](../../../examples/arch-release.py):
  save as `packaging/arch-release.py`.

These are **examples to customize**, not a universal build generator.
Review them with your [package recipe](../create/).
The [AI prompt and skill](../ai/) include workflow generation as a default
deliverable, but require evidence and adaptation to your actual application.

## What the example supports

It expects:

- A public GitHub project with a reviewed `packaging/PKGBUILD`.
- One unquoted literal `pkgname`, `pkgver=X.Y.Z`, and a matching `vX.Y.Z` tag.
- A single double-quoted, version-dependent source entry on one line.
- One single-line `sha256sums` declaration, without other checksum policies or
  architecture-specific source arrays.
- Source code that can be distributed using `git archive`, with the root
  directory `NAME-X.Y.Z`.

The assembler computes the real source checksum, resets `pkgrel` to `1`, and
renders a release-asset source URL. It preserves build functions and never
executes the recipe. It creates:

```text
NAME-X.Y.Z.tar.gz
NAME-X.Y.Z-arch.src.tar.gz
SHA256SUMS
```

The Arch bundle has a stable root-level `PKGBUILD` and the application source
archive. `.SRCINFO` is optional; metadata is regenerated during checking/import.
Output directories must be new; the helper does not overwrite existing output.

If your project needs patches, submodules, vendored dependencies, generated
sources, multiple sources, or upstream signature verification, adapt the helper
and validation carefully. `git archive` does not bundle submodule contents.
Do not remove an existing integrity policy simply to fit this example.

## Configure the workflow

1. Set `CAUR_CLI_REF` to a **reviewed full caur commit SHA** that includes
   `caur package check`. The example deliberately rejects its placeholder.
   The CLI source is checked out at that pin and built with locked Rust
   dependencies. Older caur releases without `package check` cannot run it.
2. Check the repository's default branch. Change `origin/main` if necessary.
   The workflow requires the release tag to resolve to a commit on that branch.
3. Confirm the recipe version, extracted source directory, build options,
   dependencies, license, and source layout.
4. Configure GitHub's `release` environment to allow only authorized release tags.
   Protect tag creation and require review if appropriate for your project.
5. Keep third-party Actions pinned to immutable commits.

The workflow's package job has read-only repository permissions. It prepares
archives and runs:

```sh
caur package check --directory dist/arch-release/check --build
```

Before publication, the future release download URL does not exist. The helper
creates a temporary check recipe with a local source entry referencing the same
archive bytes and checksum, leaving build functions unchanged. The published
recipe points to the intended HTTPS release asset.

The isolated check proves the staged source/build combination, not availability
of the future URL. Verify the actual release assets after publishing.

Only the separate publication job receives release-write permission. It checks
exact filenames and checksums, rechecks tag identity, creates a draft, uploads
the two archives and `SHA256SUMS`, and then publishes the release. It does not
use signing keys or deployment credentials.

## Integrate with an existing release workflow

If your project already creates GitHub Releases, integrate the assembly,
validation, and artifact jobs into it instead of adding a competing publisher.
Keep build/validation read-only and publication separate.

The example refuses an existing release rather than overwriting assets. Adapt
your existing publisher to upload the verified Arch assets without `--clobber`
and without weakening its review or signature policy. A failed upload may leave
a draft; inspect it before retrying.

## Review, release, and verify

1. Review and merge the recipe, helper, workflow, and version change.
2. Create the matching tag on that reviewed default-branch commit.
3. Inspect the isolated checks and publication outcome in GitHub Actions.
4. Confirm the public asset URLs and checksums.
5. Check the public import path:

   ```sh
   caur package check github-user/project \
     --asset-pattern '*-arch.src.tar.gz' --build
   ```

If checkout recipes also exist, the explicit pattern selects release-archive
checking. Import into a managed repository only after reviewing the result.

The workflow publishes **source archives**, not signed pacman binaries.
The managed repository builds, signs, and publishes binaries after its own
review and merge process. Future releases must retain the saved internal
`PKGBUILD` path; imported build functions are not automatically replaced.

Local example tests do not prove live GitHub release publication or consumer
installation.

**Next:** [Check compatibility](../check/), [import the package](../add/), or
[use the AI prompt and skill](../ai/).
