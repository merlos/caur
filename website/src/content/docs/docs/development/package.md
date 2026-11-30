---
title: Package and release caur
description: Generate an installable Arch package for the caur CLI itself, locally or for a public release.
---

**This packages caur itself.** It is not the procedure for adding another
application to your managed binary repository. For that, use
[Add a package](../../packages/add/).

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
| `caur-1.0.0.tar.gz` | Source archive containing the CLI, embedded templates, and locked Rust dependencies |
| `PKGBUILD` | Arch build/install instructions; records the source archive's actual SHA-256 checksum |
| `.SRCINFO` | Package metadata derived from that PKGBUILD |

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
https://github.com/YOUR_ACCOUNT/caur/releases/download/v1.0.0/caur-1.0.0.tar.gz
```

The version comes from `Cargo.toml`; the example reflects the current 1.0.0
version. The script generates local files only. It does not create a GitHub
release, upload assets, commit, or push.

After reviewing the output:

1. Create the matching public `v1.0.0` release in your actual source repository.
2. Upload the **exact generated archive** so its bytes match the checksum.
3. Commit the generated `PKGBUILD` and `.SRCINFO` to that source repository.
4. Verify the public archive download and checksum.

GitHub identity is not guessed. Without `--github-repository`, the generator
emits a local-archive package definition.

## Distribute caur through a managed repository

Once the public source repository contains the supported definition and its
matching release archive, a maintainer can import it like any other package:

```sh
caur package add YOUR_ACCOUNT/caur
```

Run that command from the **managed repository**, not caur's source checkout.
Review, validate, merge, and publish normally. There is no special
self-hosting mechanism and no automatic AUR submission.
