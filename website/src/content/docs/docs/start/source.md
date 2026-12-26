---
title: Install from source or a release archive
description: Alternative installation methods for caur itself using Cargo or an Arch source bundle.
---

These methods build **caur itself**, not packages for your managed repository.
For the signed prebuilt package, use [repository installation](../install/).
You still need caur's [runtime prerequisites](../install/#runtime-tools).

## Install from a source checkout

Install Git and Rust/Cargo 1.80 or newer. Clone the source:

```sh
git clone https://github.com/merlos/caur.git
cd caur
```

Choose a reviewed release tag from
[GitHub Releases](https://github.com/merlos/caur/releases), then check it out:

```sh
git checkout vX.Y.Z
cargo install --path . --locked
```

Replace `vX.Y.Z` with the selected tag. Do not copy it literally.
Cargo installs into its binary directory, normally `~/.cargo/bin`; ensure that
directory is on your `PATH`.

```sh
caur --version
caur doctor
```

To build without installing:

```sh
cargo build --release --locked
./target/release/caur --help
```

To update a Cargo installation, fetch and check out the next reviewed release
tag, then repeat `cargo install --path . --locked`. Check for uncommitted work
before switching tags; do not discard it.

Avoid keeping an older Cargo binary ahead of `/usr/bin/caur` if you later install
the Arch package. See [version/PATH troubleshooting](../../operations/recover/#the-wrong-caur-version-runs).
For contributing, see [Build and test the CLI](../../development/build/).

## Build from a release archive

[GitHub Releases](https://github.com/merlos/caur/releases/latest) provide:

| Asset | Purpose |
| --- | --- |
| `caur-X.Y.Z-arch.src.tar.gz` | Arch source bundle with `PKGBUILD`, `.SRCINFO`, and vendored sources |
| `caur-X.Y.Z.tar.gz` | Vendored source archive used by the bundle |
| `SHA256SUMS` | Checksums for both archives |

The `-arch.src.tar.gz` file is **not a binary package** for `pacman -U`.
It must be built with `makepkg`. Use Arch Linux with `base-devel`, Rust/Cargo,
and the build dependencies listed in the recipe.

1. Download both archives and `SHA256SUMS` from the same reviewed release into
   a new directory.
2. Verify the downloaded bytes:

   ```sh
   sha256sum --check SHA256SUMS
   ```

   Stop on any mismatch. Checksums verify consistency with the downloaded
   checksum file, not independent publisher identity; use the release you trust.
3. Extract the Arch source bundle into a separate empty directory:

   ```sh
   mkdir caur-build
   tar -xzf caur-X.Y.Z-arch.src.tar.gz -C caur-build
   cd caur-build
   less PKGBUILD
   ```

   Replace `X.Y.Z` with the downloaded version. Review the recipe before building.
4. As your normal user, build and install:

   ```sh
   makepkg -si
   ```

   Do not run `makepkg` as root. It may download sources and install missing
   dependencies; vendored Cargo compilation can run offline.
5. Check the installation:

   ```sh
   caur --version
   caur doctor
   ```

These instructions apply to caur's own reviewed release recipe. Imported
third-party PKGBUILDs must remain in disposable containers.
For release engineering details, see [Package and release caur](../../development/package/).

**Next:** [Get started: check your machine](../get-started/#2-check-your-machine).
