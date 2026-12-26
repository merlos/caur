---
title: Command reference
description: caur commands, their effects, and links to task-oriented guides.
---

Run `caur --help` or `caur COMMAND --help` for the installed CLI's flags.
`--yes` / `-y` is available globally for maintenance and never skips validation.
`init` rejects it in every position and always requires terminal confirmation.

| Command | What it does | Guide |
| --- | --- | --- |
| `caur init [NAME]` | Defaults to `caur-repo` and a new signing key; creates local/remote resources, workflows, and initial commit/push | [Create](../../start/create/) |
| `caur init NAME --resume` | Resumes a checkpointed setup from its original parent directory after verifying actual resource state | [Recover](../../operations/recover/) |
| `caur doctor` | Checks host runtime tools, PyYAML, GitHub authentication, and Docker access without changing anything | [Install](../../start/install/) |
| `caur package check OWNER/REPO [--build]` | Checks a public source in private staging, without import/PR/publication; optional clean build | [Check](../../packages/check/) |
| `caur package check --directory PATH [--build]` | Checks a local definition without modifying it or requiring a managed repository | [Check](../../packages/check/) |
| `caur package add github-user/project-repo` | Imports a supported definition and automatically commits/pushes a separate branch and creates a PR | [Add](../../packages/add/) |
| `caur validate` | Validates schemas, supported definitions, metadata, and documentation | [Validate](../../packages/publish/) |
| `caur validate --build` | Also regenerates isolated metadata and performs clean builds | [Validate](../../packages/publish/) |
| `caur refresh [NAME]` | Dispatches the update workflow for one or all enabled packages | [Update](../../packages/update/) |
| `caur package remove NAME` | Disables updates/catalog entry while preserving published binaries | [Remove](../../packages/remove/) |
| `caur package remove NAME --purge` | Requests exclusion of all its versions from the next active publication | [Purge](../../packages/remove/) |
| `caur upgrade [--to VERSION] [--pages-url HTTPS_URL] [--force]` | Migrates supported older templates to 2.2.0 in a separate worktree and creates a PR; `--force` replaces modified managed automation/workflow files after a warning | [Upgrade](../../operations/upgrade/) |

## Initialization options

| Flag | Meaning |
| --- | --- |
| `--owner OWNER` | Optional GitHub owner; defaults to the authenticated `gh` user |
| `--generate-key` | Explicitly select the default dedicated local key generation; conflicts with `--signing-key` |
| `--email EMAIL` | Confirmed generated-key identity; prompted if omitted |
| `--signing-key FINGERPRINT` | Existing local private key's full uppercase fingerprint |
| `--expected-fingerprint FINGERPRINT` | Optional check against the existing key; never bypasses confirmation and is not valid for a new unpredictable fingerprint |
| `--resume` | Reuse the private sibling checkpoint; reread secrets and verify retained resources without overwriting unrelated work |

`--pkgbuild RELATIVE_PATH` selects a PKGBUILD when importing or checking a public source. Unattended purge
also requires `--confirm-purge NAME`.

## Output modes

Every command accepts global `--safe` and `--verbose` flags, before or after the
command. Safe progress output is the default; `--safe` selects it explicitly.
`--verbose` adds sanitized non-credential Git/GitHub diagnostics and isolated
container logs to the bounded live subprocess panel. High-level action messages
remain outside it as ordinary output. The flags conflict.

```sh
caur validate --build --verbose
caur --verbose refresh --yes
caur upgrade --safe
```

Safe mode is **not a dry run**: neither flag changes mutations, confirmations,
or security checks. Credential operations, GPG output, and GitHub API response
bodies stay hidden even in verbose mode. `doctor --verbose` adds probe
announcements but suppresses all tool diagnostics. Redirected output, CI and
`TERM=dumb` use ordinary lines. The panel clears before prompts and completion
summaries, and retains visible diagnostics on failure or cancellation.

Archive onboarding supports repeated `--asset-pattern GLOB` values, replacing
smart defaults, and `--asset NAME` for exact asset selection. Globs use `*`/`?`,
contain `-arch`, and end `.tar.gz`. Quote them to avoid shell expansion.
`--pkgbuild` paths are relative to the checkout or expanded archive root.

## Local versus remote effects

Maintenance mutations start on a clean configured default branch. caur safely
fast-forwards accepted remote changes, prepares add/remove/upgrade requests in
separate worktrees, commits/pushes only intended files and prints the PR URL.
The primary checkout remains on main, without pending request changes.
`refresh` is a remote workflow dispatch. `validate` performs checks and isolated
work, not publication.
`package check` needs no managed repository and creates only temporary staging
and disposable containers. Remote checks read GitHub APIs and clone/fetch;
local checks require no GitHub authentication.

Initialization is a documented exception: after confirmation it creates
GitHub resources, configures settings/secrets, commits, and pushes the scaffold.
Add/remove/upgrade ask for confirmation before request creation; they do not
merge, change secrets/settings, or deploy.
Publishing otherwise happens through the reviewed default-branch workflow.

There are no standalone `caur publish`, `resume`, `rollback`, `rotate`, or
`enable` commands. Initialization recovery uses `init --resume`; follow the
relevant operating guide for other operations.
