---
title: Create a caur-compatible package
description: Write a reviewed PKGBUILD that caur can import, build, and update from GitHub Releases.
---

**Goal:** provide a `PKGBUILD` that caur can import and build, with source URLs
that continue to work when the upstream version changes.

caur does not generate a recipe from arbitrary application code. You write and
review the recipe, then caur builds it in an isolated Arch environment. If you
want AI help drafting it, use the [package prompt and skill](../ai/).

## 1. Check the compatibility requirements

A caur-compatible recipe is an Arch `PKGBUILD` within a restricted subset:

| Requirement | What to write |
| --- | --- |
| One output package | One literal `pkgname`, not an array or split-package functions; if supplied, `pkgbase` must match |
| Fixed version | Exactly one literal `pkgver`, such as `pkgver=1.2.3` |
| Numeric package release | Exactly one literal numeric `pkgrel`; start with `pkgrel=1` |
| Supported architecture | Include `x86_64` and/or `aarch64`, or use `any` only for genuinely architecture-independent contents |
| Package metadata | Accurate description, license, and dependencies |
| Declared sources | Standard `source=(...)`, `source_x86_64=(...)` and/or `source_aarch64=(...)` arrays |
| Versioned remote sources | Each remote source URL directly uses `$pkgver` or `${pkgver}` |
| Integrity checks | Matching source/checksum arrays with real checksums; no `SKIP` |
| Predictable updates | Stable GitHub Releases with tags that map to valid Arch versions |

Do not use `epoch`, VCS sources such as `git+https`, a `pkgver()` function, or
computed `pkgname`, `pkgver`, or `pkgrel`. Source declarations must not contain
command substitution or backticks. An Arch `pkgver` cannot contain whitespace,
control characters, `/`, `-`, or `:`.

Preserve truthful architecture declarations. Template 2.9.0 builds configured
`x86_64` and `aarch64` targets natively, using generic plus the current target's
dependencies and sources. `arch=any` is built once and shared by both databases.
Do not mark a compiled native binary as `any` to get past validation.
ARM64 means Arch Linux ARM, not macOS. Use portable target CPU settings, not
`-march=native` on the CI runner; a successful ARM build alone does not prove
Raspberry Pi or Apple Silicon hardware compatibility.

GitHub Releases are the only automatic update source. Tags alone, draft releases,
and prereleases do not trigger updates. See [Check for updates](../update/).

## 2. Write the recipe for the actual application

Start from upstream's documented build and installation instructions. Determine:

- The exact release archive URL and its extracted directory layout.
- Runtime dependencies (`depends`), build tools (`makedepends`), and test tools
  (`checkdepends`).
- Commands for building, running tests, and installing into `$pkgdir`, not your
  host's `/usr`.
- The license and any license files that must be installed.
- Whether dependencies or source components must be fetched during the build.
  caur's build stages have network access by default; restrictions are explicit
  [managed-package settings](../publish/), not a hostile-recipe sandbox.

### Annotated starting point

This **incomplete example** assumes a CMake application with a `v1.2.3` GitHub
release tag, an extracted `example-tool-1.2.3` directory, and an MIT `LICENSE`
file. It is not a tested recipe for an actual project. Replace `OWNER`, metadata,
dependencies, build options, and the checksum with verified project values.

```bash
pkgname=example-tool
pkgver=1.2.3
pkgrel=1
pkgdesc='Replace with an accurate application description'
arch=('x86_64')
url='https://github.com/OWNER/example-tool'
license=('MIT')
depends=('glibc')
makedepends=('cmake' 'ninja')
source=("$pkgname-$pkgver.tar.gz::https://github.com/OWNER/example-tool/archive/refs/tags/v${pkgver}.tar.gz")
sha256sums=('REPLACE_WITH_VERIFIED_SHA256')

build() {
  cmake -S "$srcdir/$pkgname-$pkgver" -B build -G Ninja \
    -DCMAKE_BUILD_TYPE=Release \
    -DCMAKE_INSTALL_PREFIX=/usr
  cmake --build build
}

package() {
  DESTDIR="$pkgdir" cmake --install build
  install -Dm644 "$srcdir/$pkgname-$pkgver/LICENSE" \
    "$pkgdir/usr/share/licenses/$pkgname/LICENSE"
}
```

The checksum placeholder deliberately prevents this from being treated as a
finished package. Obtain the exact declared archive, verify its upstream
provenance, and compute its digest without executing its contents:

```sh
sha256sum /path/to/reviewed-source.tar.gz
```

Put that digest in `sha256sums`. A checksum pins bytes; it does not by itself
prove who published them. Keep additional upstream signature verification where
provided. Never substitute `SKIP` or disable verification to make a build pass.

Add `prepare()` or `check()` only when appropriate for the actual project.
Top-level declarations should be data, not actions; put build operations in the
standard functions. Do not run `sudo`, modify host settings, download executable
install scripts, or access credentials from a recipe.

## 3. Make version updates work

Use a version-dependent URL:

```bash
source=("https://github.com/OWNER/example-tool/releases/download/v${pkgver}/example-tool-${pkgver}.tar.gz")
```

Do not hard-code a version in the URL or hide it behind a computed helper that
the updater cannot recognize. Each remote entry must directly reference
`$pkgver` or `${pkgver}`; local patches may be declared alongside versioned
sources with their own checksums.

For a new release, caur changes `pkgver`, resets `pkgrel` to `1`, regenerates
checksums and `.SRCINFO`, and opens a review pull request. It does **not** rewrite
your build functions or continually import upstream recipe changes.

If a new version needs different dependencies, patches, source layout, or build
commands, review and update the managed recipe explicitly. Unsupported version
schemes require a reviewed manual update, not guessed normalization.

## 4. Make the recipe discoverable

Choose either distribution method:

### Commit a PKGBUILD to a public GitHub repository

For example:

```text
your-project/
└── packaging/
    ├── PKGBUILD
    └── fix-build.patch
```

Keep any referenced local files beside the definition. From your **managed
caur repository**, import it with:

```sh
caur package add github-user/your-project --pkgbuild packaging/PKGBUILD
```

### Attach an Arch source bundle to a GitHub Release

Use an asset name such as `example-tool-1.2.3-arch.src.tar.gz` containing a regular
`PKGBUILD` and its supporting files. `.SRCINFO` is optional on input and must
always be derived from the recipe in isolation, never handwritten.

```text
example-tool-1.2.3-arch.src.tar.gz
├── PKGBUILD
├── .SRCINFO             # optional, generated
└── example-tool-1.2.3.tar.gz  # optional bundled application sources
```

An Arch source bundle is not a prebuilt `.pkg.tar.zst` binary. Keep the internal
`PKGBUILD` path stable across releases and publish an unambiguous matching asset
for each version. Do not include symlinks, special files, traversal paths, or
duplicate normalized paths. caur discovers definitions inside the outer bundle;
it does not recursively unpack nested application archives during onboarding.

To bundle reviewed regular files, explicitly select only the files needed:

```sh
tar -czf example-tool-1.2.3-arch.src.tar.gz \
  -C packaging PKGBUILD fix-build.patch
```

Adapt the filenames to your recipe; do not include secrets or build outputs.
Publishing the release is a separate, deliberate action.
See [archive discovery and selection](../add/#arch-source-release-archives) for
supported patterns and ambiguous layouts.

## 5. Validate through caur

Check before import, without creating a managed repository or a PR:

```sh
caur package check --directory packaging --build
caur package check github-user/your-project --build
```

See [Check package compatibility](../check/) for source selection, archive checks,
prerequisites, and the distinction between source verification and build success.

Before importing, review the whole recipe and all supporting files. Never
`source PKGBUILD`, run its functions, `makepkg --printsrcinfo`, or `updpkgsums`
on the host for an imported or AI-generated recipe: these can execute code.
Use a disposable Arch container without secrets, host home directories, or a
Docker socket for recipe execution and metadata generation.

`caur package add` performs isolated inspection and metadata generation, then
creates a branch, pushes it, and opens a pull request after confirmation.
It is not a read-only lint command. Run it only when ready to propose the import,
from a clean configured default branch in your managed repository.

Review the resulting definition, generated `.SRCINFO`, and required CI build
checks. For an already imported package, optional `caur validate --build` runs
isolated validation from the managed repository; it is not a standalone recipe
validator and may use the network and generate files.

Do not call a recipe “verified” based on static review alone.
Record which metadata checks and isolated builds actually passed and what
remains untested. Merge only after review and successful checks, then confirm
publication separately.

**Next:** [Add your package](../add/), [use the AI prompt and skill](../ai/), or
[publish a compatible source release](../releases/).
