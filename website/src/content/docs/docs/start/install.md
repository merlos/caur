---
title: Install caur
description: Install the signed caur package, prepare runtime tools, and keep the CLI updated.
---

**Goal:** have the `caur` command and its prerequisites ready on Arch Linux
x86_64 or compatible Arch Linux ARM aarch64. For the complete first-run workflow,
use [Get started](../get-started/). ARM64 is Linux support, not macOS support.

## Install from the caur repository

caur is distributed in a repository built with caur itself:
[caur-repo.merlos.org](https://caur-repo.merlos.org).
This provides a signed binary package for pacman, not an AUR submission.
Check the live catalog for your architecture; adding ARM support to caur does not
itself publish an ARM binary there. If it is unavailable, use the
[source installation alternatives](../source/).

**Review the [setup script](https://caur-repo.merlos.org/setup.sh) before running
the command below:** it downloads and immediately executes code on your machine.

Obtain the expected full signing fingerprint through a separate
maintainer-controlled channel before trusting the key. Downloading the script
and public key from the same website does not establish authenticity.

```sh
curl -fsSL https://caur-repo.merlos.org/setup.sh | bash
```

The short curl flags keep the same protections as their long forms:

| Flag | Long form | Purpose |
| --- | --- | --- |
| `-f` | `--fail` | Fail on HTTP errors instead of sending an error page to Bash. |
| `-s` | `--silent` | Hide the progress meter and ordinary error output. |
| `-S` | `--show-error` | Still show errors when `-s` is used. |
| `-L` | `--location` | Follow redirects. |

Keep all four flags. There is no `--output` option because the downloaded script
goes directly to Bash.

For a safer alternative, download the script, review the saved contents, and
execute that same file only after review:

```sh
curl -fsSL -o caur-setup.sh https://caur-repo.merlos.org/setup.sh
less caur-setup.sh
bash caur-setup.sh
```

Here, `-o` (`--output`) saves the download to the named file.

The script previews its actions, asks for confirmation through the terminal,
and logs each step. Compare the complete fingerprint when prompted and stop on
a mismatch. It imports and locally trusts the verified key, configures the
repository in `/etc/pacman.conf`, and refreshes package databases.

Then upgrade your system and install caur:

```sh
sudo pacman -Syu caur-repo/caur
caur --version
```

Do not install packages against refreshed databases without a full system
upgrade. Keep package and database signature checks enabled.

For a step-by-step explanation or installation without the script, follow
[the repository's manual setup](https://caur-repo.merlos.org/#manual-setup).
The [consumer setup guide](../../operations/consumers/) explains key verification
and pacman configuration for any repository created by caur.

## Other installation methods

- [Install from source](../source/#install-from-a-source-checkout) with Cargo.
- [Build from a GitHub release archive](../source/#build-from-a-release-archive).
  Releases contain an Arch **source bundle**, not a prebuilt pacman package.
- Download a binary package from the
  [published catalog](https://caur-repo.merlos.org/#published-packages).
  Prefer repository installation above; direct archive installation requires
  independently verified key trust and effective
  `RemoteFileSigLevel = Required TrustedOnly`. Follow the catalog's verification
  instructions and [remote archive policy](../../operations/consumers/).

## Runtime tools

On your Arch maintainer machine, install missing tools alongside a full upgrade:

```sh
sudo pacman -Syu --needed git github-cli gnupg docker python python-yaml \
  pacman base-devel devtools pacman-contrib libarchive
```

A running Docker engine must be available to your account. Follow your system's
Docker setup policy, then check access without executing a package:

```sh
docker info
```

Docker daemon access is privileged. Do not expose its socket to untrusted
package builds. caur uses disposable Arch containers to inspect and build
imported definitions; never execute imported PKGBUILDs on your host.

## Authenticate and check prerequisites

```sh
gh auth login
gh auth status
caur doctor
```

Your GitHub account needs permission to create and configure a public repository.
An organization may require administrator approval.

`caur doctor` runs from any directory. It checks runtime tools, Python's PyYAML,
GitHub authentication, and Docker engine access, and reports corrective actions.
It does not install anything or validate your update PAT, signing keys, or live
publication.

The GitHub CLI login manages GitHub settings; the repository-scoped update PAT
lets trusted automation open pull requests. Neither replaces the signing key.

## Update the CLI

For a pacman-installed caur, use your normal full system upgrade:

```sh
sudo pacman -Syu
caur --version
```

The published repository may lag the latest GitHub source release.
`caur upgrade` updates a managed repository's **templates**, not the CLI.
Updating the CLI does not update the automation stored in existing managed
repositories; see [Upgrade repository templates](../../operations/upgrade/).

If the reported version is unexpectedly old, check for a
[Cargo-installed copy earlier on your PATH](../../operations/recover/#the-wrong-caur-version-runs).

**Next:** [Create your repository](../create/) or return to
[Get started](../get-started/#3-create-your-repository).
