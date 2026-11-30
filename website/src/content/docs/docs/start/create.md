---
title: Create a repository
description: Initialize a public GitHub repository with a dedicated signing key and generated workflows.
---

**Goal:** create a managed repository that will publish signed binary packages.
Have [caur and its dependencies installed](../install/) and authenticate with
`gh` first.

## 1. Choose a name and owner

From the directory where you want the new project created:

```sh
gh auth login
caur init my-repo --generate-key
```

The owner defaults to the account authenticated with `gh`. To use an
organization:

```sh
caur init my-repo --owner my-org --generate-key
```

The GitHub repository must not already exist. The local target must be absent
or empty.

## 2. Answer the setup prompts

- **Email:** supply the identity you want on the dedicated signing key.
- **Update PAT:** create a fine-grained token at
  [GitHub's token settings](https://github.com/settings/personal-access-tokens/new).
  Select **only the managed repository**, with **Contents** and
  **Pull requests** read/write. Expiry is recommended.
- **Signing passphrase:** enter a nonempty passphrase twice for the new key.
- **PAT scope:** explicitly confirm that you reviewed the selected repository
  and permissions.
- **Plans and fingerprint:** review and confirm before proceeding.

PAT and passphrase input is hidden. Cancelling a secret prompt stops setup;
it does not switch to visible input.

:::caution[New-repository PAT selection]
GitHub may not let you select the target repository until it exists. caur cannot
create fine-grained PATs for you or bypass that restriction. If setup creates
resources and then reports incomplete configuration, follow
[Recover partial initialization](../../operations/recover/#finish-partial-initialization).
Never broaden the PAT to all repositories.
:::

Initialization is interactive-only: stdin must be a terminal, and `--yes` / `-y`
are rejected even before `init`. Supplying credentials through environment
variables or inherited descriptors never bypasses confirmation. See
[maintenance without prompts](../../operations/unattended/) for later automation.

### Optional supplied credentials

Use a secret manager to supply environment values or inherited descriptors:

| Input | Value |
| --- | --- |
| `CAUR_UPDATE_TOKEN` | Repository-scoped fine-grained PAT |
| `CAUR_SIGNING_PASSPHRASE` | Nonempty signing-key passphrase |
| `CAUR_UPDATE_TOKEN_FD`, `CAUR_SIGNING_PASSPHRASE_FD` | Numeric inherited descriptors containing the respective secrets |
| `CAUR_TOKEN_SCOPE_CONFIRMED` | Optional `OWNER/REPOSITORY` attestation after human scope review; not secret |

Environment values take precedence over corresponding descriptors. Values must
be nonempty single-line strings without NUL characters. Keep stdin attached to
the terminal for confirmation; use separate inherited descriptors for secrets.
An explicit scope attestation must match the target and does not prove the PAT's
configured permissions. Disable shell tracing and never print secret inputs.

## 3. Record and back up signing material

caur prints the repository URL, Pages URL, full fingerprint, and local
private-key and revocation-certificate location. Generated private keys remain
outside the repository, under `~/.local/share/caur/keys/`.

The dedicated key uses an Ed25519 certification primary key and signing subkey;
both expire in two years. Back up the private key, passphrase, and revocation
certificate separately and securely. Publish the full fingerprint through an
independent maintainer-controlled channel.

Only the public key is committed. Initialization configures:

| GitHub environment | Secrets |
| --- | --- |
| `publication` | `CAUR_SIGNING_KEY`, `CAUR_SIGNING_PASSPHRASE` |
| `update-automation` | `CAUR_UPDATE_TOKEN` |

## 4. Inspect the result

```sh
cd my-repo
git status
```

Initialization is the exception to caur's no-commit/no-push rule: it creates
GitHub resources and commits and pushes the scaffold after confirmation.
Read `docs/maintainers.md` in the new repository.

If setup failed, inspect the resources listed in the error report before doing
anything else. **Do not rerun `init` blindly** against an existing target.

**Next:** [Secure GitHub settings](../secure/), then
[add a package](../../packages/add/).

## Use an existing key instead

Your private signing key must be available in your local GnuPG keyring:

```sh
caur init my-repo \
  --signing-key FULL_FINGERPRINT \
  --expected-fingerprint FULL_FINGERPRINT
```

Use the full uppercase fingerprint, not a short key ID. The passphrase is still
requested securely. Unattended existing-key use requires both matching flags.
