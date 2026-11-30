---
title: Run without prompts
description: Provide confirmed identities and secure credential inputs for unattended caur commands.
---

**Goal:** run a command deterministically without weakening validation.
Interactive users do not need this setup: `caur init` prompts securely.

## 1. Understand what --yes does

Global `--yes` (or `-y`) suppresses confirmation prompts, **not** validation.
Missing required input fails instead of prompting. Redirected stdin does not
trigger hidden secret prompts either.

Only use unattended initialization where creating a public GitHub repository,
configuring secrets, and pushing the scaffold are authorized.

## 2. Supply credentials securely

Use your secret manager to provide either environment values or inherited
file descriptors:

| Input | Value |
| --- | --- |
| `CAUR_UPDATE_TOKEN` | Fine-grained PAT for only the managed repository, Contents and Pull requests read/write |
| `CAUR_SIGNING_PASSPHRASE` | Nonempty signing-key passphrase |
| `CAUR_UPDATE_TOKEN_FD` | Numeric descriptor containing the PAT |
| `CAUR_SIGNING_PASSPHRASE_FD` | Numeric descriptor containing the passphrase |
| `CAUR_TOKEN_SCOPE_CONFIRMED` | `OWNER/REPOSITORY`, after human scope review; not secret |

Environment values take precedence over the corresponding descriptors.
Descriptor `0` reads stdin; supply independent descriptors for two different
secrets. Values must be nonempty single-line strings without NUL characters.

Do not put secret values in command-line arguments, shell history, repository
files, or ordinary configuration files. Disable shell tracing and avoid
printing environment variables. A scope attestation is not automatic proof
of a PAT's configured permissions.

## 3. Choose a signing identity

Generate a dedicated key:

```sh
caur init my-repo --generate-key --email confirmed@example.com --yes
```

Your `gh` login determines the owner unless `--owner` is supplied.
The new fingerprint cannot be predicted; caur prints it for your records.

Use an existing local key:

```sh
caur init my-repo --signing-key FULL_FINGERPRINT \
  --expected-fingerprint FULL_FINGERPRINT --yes
```

Both full fingerprints must match.

## 4. Handle failures explicitly

Check the exit status and preserve the resource report. Initialization is not
an idempotent resume command. For partial resources, follow
[recovery](../recover/) instead of retrying blindly.

Ordinary maintenance still leaves changes for your review and commit.
Purging requires the package name again, even with `--yes`:

```sh
caur package remove example --purge --yes --confirm-purge example
```
