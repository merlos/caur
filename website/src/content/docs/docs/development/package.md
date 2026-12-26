---
title: Package and release caur
description: Generate an installable Arch package for the caur CLI itself, locally or for a public release.
---

**This packages caur itself.** It is not the procedure for adding another
application to your managed binary repository. For that, use
[Add a package](../../packages/add/).
To install an existing release rather than generate one, use
[Install from source or a release archive](../../start/source/).

Run the commands here from caur's source checkout on an Arch machine with
Rust, Cargo, Python, and `makepkg` available.

## Build a local installable package

Choose a **new output directory**. The release generator refuses to overwrite
an existing directory:

```sh
python3 packaging/release.py --output dist/local-release
cd dist/local-release
makepkg -s
```

If `dist/local-release` already exists, choose another path. `makepkg -s`
builds the package and installs missing build dependencies if necessary.
It does **not** install the resulting caur package.

To build and install it intentionally:

```sh
makepkg -si
```

Use the source tree you trust. This is caur's own generated package definition;
imported third-party PKGBUILDs must still be built in isolation.

## Understand the generated files

| File | Purpose |
| --- | --- |
| `caur-X.Y.Z.tar.gz` | Source archive containing the CLI, embedded templates, and locked Rust dependencies |
| `PKGBUILD` | Arch build/install instructions; records the source archive's actual SHA-256 checksum |
| `.SRCINFO` | Package metadata derived from that PKGBUILD |
| `caur-X.Y.Z-arch.src.tar.gz` | Discoverable Arch source bundle with root-level `PKGBUILD`, `.SRCINFO`, and the vendored source archive |
| `SHA256SUMS` | SHA-256 checksums of both archives |

Vendored Rust dependencies let the **Cargo compilation step** run offline.
Creating the archive may need network access to obtain dependencies, and
`makepkg -s` may need network access for Arch build dependencies.

The checksum lets `makepkg` verify that the archive matches the generated
definition. It is computed from actual archive bytes—not an assumed release.

## Prepare a public source release

Supply your real upstream identity and a fresh output directory:

```sh
python3 packaging/release.py \
  --github-repository YOUR_ACCOUNT/caur \
  --output dist/public-release
```

This changes the generated PKGBUILD's source from a local archive to:

```text
https://github.com/YOUR_ACCOUNT/caur/releases/download/vX.Y.Z/caur-X.Y.Z.tar.gz
```

The version comes from `Cargo.toml`; replace `X.Y.Z` in the example with that
version. The script generates local files only. It does not create a GitHub
release, upload assets, commit, or push.

After reviewing the output:

1. Create the matching public `vX.Y.Z` release in your actual source repository.
2. Upload **both exact generated archives** and `SHA256SUMS` so the source bytes match the checksum.
3. Keep the bundle's root-level `PKGBUILD` path stable across releases. No generated definition needs to be committed to the source checkout.
4. Verify the public archive download and checksum.

GitHub identity is not guessed. Without `--github-repository`, the generator
emits a local-archive package definition.

## Distribute caur through a managed repository

Once the public release contains the `-arch.src.tar.gz` bundle and matching
vendored source archive, a maintainer can import it like any other package:

```sh
caur package add YOUR_ACCOUNT/caur
```

Run that command from the **managed repository**, not caur's source checkout.
Review, validate, merge, and publish normally. There is no special
self-hosting mechanism and no automatic AUR submission.

## Automated releases in merlos/caur

The release workflow runs on pushed **lightweight or annotated** `vX.Y.Z` tags. The version
must exactly match `Cargo.toml`, and the tagged commit must already belong to
`main`. Merge the version change and review the commit before tagging:

```sh
git tag vX.Y.Z COMMIT_ON_MAIN
git push origin vX.Y.Z
```

Replace the example with the actual new version and reviewed commit. Existing
release tags and assets must not be overwritten.

The read-only build job runs Rust 1.80 and Python tests, generates the archives
twice to check reproducibility, and uses disposable Arch containers to validate
the bundle and clean-build with networking disabled. Containers receive no host
home, Docker socket, or credentials. Dependency setup and vendoring need network
access; Cargo build and tests use the vendored locked dependencies offline.

Only the publication job has `contents: write`. It verifies checksums and the
tagged commit, creates a draft release, uploads both archives and `SHA256SUMS`,
then publishes. A failed upload can leave a draft; inspect it before retrying
rather than replacing existing public assets.

From your managed repository:

```sh
caur package add merlos/caur
```

The default asset patterns discover the Arch bundle. Future refreshes use the
stable `PKGBUILD` path and update the managed recipe's version and checksums,
without importing new upstream build functions. This does not change managed
templates or schemas. Live publication and end-to-end consumption remain
separate acceptance checks.
