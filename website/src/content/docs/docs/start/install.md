---
title: Install caur
description: Prepare an Arch Linux machine to maintain a signed package repository.
---

**Goal:** have the `caur` command available on an Arch Linux machine with the
tools needed to inspect package definitions safely.

## 1. Choose how to install

If your maintainer provides a signed caur package, follow their repository's
fingerprint-verification and installation instructions. Do not assume caur is
available in Arch's official repositories or the AUR.

To build from a source checkout, install Rust 1.80 or newer and run:

```sh
cargo build --release --locked
./target/release/caur --help
```

The binary is `target/release/caur`. Put the built binary on your `PATH` using
your preferred installation method, or use its absolute path in the guides.
This builds **caur itself**, not packages for your managed repository.

Alternatively, install into `~/.cargo/bin` from the source checkout:

```sh
cargo install --path . --locked
caur --help
```

For an installable local Arch package, follow
[Package and release caur](../../development/package/).

## 2. Install runtime tools

On your Arch maintainer machine:

```sh
sudo pacman -S --needed git github-cli gnupg docker python python-yaml \
  pacman base-devel devtools pacman-contrib libarchive
```

A running Docker engine must be available to your account. Check it without
building or executing a package:

```sh
docker info
gh --version
gpg --version
caur --help
```

Docker daemon access is privileged. Follow your system's Docker setup policy;
do not expose its socket to untrusted package builds.

## 3. Authenticate GitHub

```sh
gh auth login
gh auth status
```

The account needs permission to create and configure a public repository.
An organization may require administrator approval.

Run `caur doctor` from any directory to check runtime tools, Python's PyYAML
module, GitHub authentication, and Docker engine access. It reports all failures
with corrective instructions and exits nonzero if prerequisites fail. It does
not install anything or validate your update PAT, signing keys, or live publication.

The GitHub CLI login and the update automation PAT serve different purposes:
your login lets caur manage GitHub settings; the scoped PAT lets trusted update
automation open pull requests. Neither replaces the repository signing key.

**Next:** [Create your repository](../create/).
