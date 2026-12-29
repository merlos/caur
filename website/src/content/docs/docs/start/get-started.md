---
title: Get started
description: Install caur, create your first pacman repository, and publish a package.
---

caur is a command-line tool that builds Arch Linux packages and publishes them
to a signed pacman repository on GitHub Pages. This guide takes you from
installing caur to publishing your first package.

You need **Arch Linux x86_64 or compatible Arch Linux ARM aarch64**, a GitHub account that can create public
repositories, and a reviewed `PKGBUILD` in a public GitHub repository or supported
Arch source-release archive.

## 1. Install caur

**caur is distributed through a repository built with caur itself:**
[caur-repo.merlos.org](https://caur-repo.merlos.org).
**Review the [setup script](https://caur-repo.merlos.org/setup.sh) before running
the command below:** it downloads and immediately executes code on your machine.

Before running it, obtain the repository's full signing fingerprint through a
separate maintainer-controlled channel. The script download and the key from
the same website do not establish authenticity. Compare the full fingerprint
when prompted; **stop on a mismatch**.

```sh
curl -fsSL https://caur-repo.merlos.org/setup.sh | bash
sudo pacman -Syu caur-repo/caur
caur --version
```

For a safer alternative, download and review the script before executing the
saved file:

```sh
curl -fsSL -o caur-setup.sh https://caur-repo.merlos.org/setup.sh
less caur-setup.sh
bash caur-setup.sh
```

Then run the `sudo pacman -Syu caur-repo/caur` and `caur --version` commands above.
The [installation guide](../install/) explains each curl flag.

The script previews actions and asks for confirmation. It imports and locally
trusts the verified signing key, adds the repository to pacman's configuration,
and refreshes package databases. The pacman command upgrades your system and
installs caur; do not perform a partial Arch upgrade.

To understand or perform these steps yourself, see
[manual repository setup](https://caur-repo.merlos.org/#manual-setup).
For prerequisites, CLI updates, and alternatives, see
[Install caur](../install/) or [Install from source or a release archive](../source/).

## 2. Check your machine

Install any missing [runtime tools and configure Docker access](../install/#runtime-tools).
Then authenticate and check prerequisites:

```sh
gh auth login
caur doctor
```

Resolve reported failures before continuing. `caur doctor` checks tools,
authentication, and Docker access without installing anything or changing GitHub.
Docker access is privileged; follow your system's Docker setup policy.

## 3. Create your repository

Run this from the directory where you want the new project:

```sh
caur init
```

Follow the interactive prompts. Setup creates `your-github-user/caur-repo` and a
local `caur-repo` directory with configuration, GitHub Actions workflows, signing
setup, and package website templates.

You will supply a repository-scoped GitHub token for update pull requests and a
signing-key passphrase. caur prints instructions for creating the token. Keep
the generated signing material and back it up securely.

See [Create a repository](../create/) for prompt details and recovery.
Before publishing, verify the [GitHub security checklist](../secure/), including
branch protection, protected credential environments, and Pages settings.

## 4. Add your first package

```sh
cd caur-repo
caur package add github-user/project
```

Replace `github-user/project` with the repository supplying the package's
`PKGBUILD`, not your new `caur-repo`. caur imports the definition and opens a
pull request after confirmation; it does not publish immediately.

No suitable `PKGBUILD` yet? Follow [Create a caur-compatible package](../../packages/create/),
with an optional [AI prompt and skill](../../packages/ai/).

See [Add a package](../../packages/add/) for supported definitions, archive
inputs, and selecting a `PKGBUILD` when several exist.

## 5. Review, merge, and check publication

1. Open the pull request reported by caur.
2. Review the `PKGBUILD` and changes, and wait for the required build checks.
3. Merge the pull request.
4. Wait for the publication workflow to succeed in GitHub Actions.
5. Open the Pages URL from your repository's `repository.yaml` and check that
   the package is listed.

Merging triggers publication; it is not proof that publication succeeded.
Your package website provides signing-key verification, repository setup, and
pacman installation instructions for users. They do not need the caur CLI.

See [Validate and publish](../../packages/publish/) for the full workflow and
[Help users install packages](../../operations/consumers/) for consumer setup.

## Next steps

- [Add more packages](../../packages/add/).
- [Review automatic release updates](../../packages/update/).
- [Change repository settings](../../operations/configure/).
- [Recover from setup or workflow failures](../../operations/recover/).
- [Read security and current limitations](../../reference/status/).
