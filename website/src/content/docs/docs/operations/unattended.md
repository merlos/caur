---
title: Run without prompts
description: Run maintenance commands deterministically without weakening validation.
---

**Goal:** automate maintenance of an existing managed repository.

## 1. Initialize interactively first

`caur init` always requires a terminal and explicit confirmation before creating
resources. It rejects `--yes` / `-y` in every position, including before `init`.
Redirected stdin fails even when all identities and credentials are supplied.
Follow [Create a repository](../../start/create/) for guided setup.

Secret environment values and inherited descriptors remain available during
interactive initialization, but never bypass plan or fingerprint confirmation.
Never put secrets in command-line arguments, shell history, repository files,
or ordinary configuration files.

## 2. Use --yes for maintenance

Global `--yes` (or `-y`) suppresses maintenance confirmation prompts, **not**
validation. Missing or ambiguous required input fails instead of prompting.
Run commands from the root of your managed repository:

```sh
caur package add github-user/project-repo --yes
caur refresh --yes
caur package remove example --yes
caur upgrade --yes
```

Adding a package requires an unambiguous supported PKGBUILD; use
`--pkgbuild RELATIVE_PATH` to select one when necessary. Ordinary maintenance
still leaves local changes for your review and commit; `refresh` dispatches the
remote update workflow.

## 3. Confirm destructive intent explicitly

Purging requires the package name again, even with `--yes`:

```sh
caur package remove example --purge --yes --confirm-purge example
```

This excludes its versions from the next active publication; it does not delete
historical CI artifacts. See [Disable or purge](../../packages/remove/).

## 4. Handle failures explicitly

Check exit statuses and preserve actionable diagnostics. Do not treat API,
validation, or permission failures as successful no-ops.
For partial initialization, inspect the resource report and follow
[recovery](../recover/) rather than retrying blindly. Checkpointed attempts can
use `caur init REPOSITORY --resume` from the original parent directory; resume
still requires terminal input and explicit confirmation.
