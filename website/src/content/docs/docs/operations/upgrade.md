---
title: Upgrade repository templates
description: Distinguish the installed caur CLI version from your managed repository's template version.
---

**Goal:** check compatibility and create a reviewed migration pull request.

## 1. Identify the two versions

```sh
caur --version
```

This reports the installed **CLI version**. Your managed repository's
`.caur.yaml` records its **template version**:

```yaml
schema_version: 1
template_version: 2.2.0
created_by: 1.0.0
last_upgraded_by: 1.0.0
```

Installing a newer CLI does not automatically rewrite an existing repository.
`schema_version` is another distinct value: it describes the YAML document.

## 2. Check the managed repository

From its root:

```sh
caur upgrade
```

To include an existing custom-domain endpoint in the same migration PR:

```sh
caur upgrade --pages-url https://www.merlos.org/caur-repo
```

The proposed HTTPS hostname/path must match GitHub Pages metadata. API-only
HTTP is informational; actual downloads remain HTTPS. The override does not
alter DNS or GitHub settings and preserves unrelated YAML/comments.

Template `2.2.0` is current. A known `2.0.0` baseline gets `request-ci-2.1.0`,
which builds only affected enabled packages in PR CI and avoids builds for
disable/purge. On supported `1.1.0`, the path includes `build-network-2.0.0`;
on `1.0.0`, it also includes `archive-assets-1.1.0` first.
Legacy checkout/archive maintenance remains supported on 1.0.0/1.1.0 respectively.

**When upgrading from 1.x:** all prepare/build/check/package stages gain network access,
including existing packages. Review this exposure before merging. Package schema
3 accepts `build.network: false` or individual prepare/build/package booleans;
omitted stages default true and check follows build. Existing schema 1/2 metadata
stays unchanged, but its builds also become network-enabled. Upgrading from 2.0.0
preserves network policies. An already-current `--pages-url` change creates its
own configuration/documentation PR; no URL change is a no-op.

`--to VERSION` requests a template target, but does not make an unshipped
migration available. Unsupported targets, downgrade requests, and missing
tested paths fail without changing files.

## 3. Follow an actual shipped migration

Start with a clean configured default branch. caur fetches and safely
fast-forwards it, rejecting divergent or local-only commits.
The migration checks supported executable-automation baselines by Git blob hash.
Modified executable automation blocks it by default, and the historical validation
workflow must also match its known baseline. Documentation differences do not block it.

If you have reviewed and preserved the custom files and intentionally want the
migration PR to replace them, use:

```sh
caur upgrade --force
```

`--force` bypasses only the content-fingerprint checks for
`.caur/automation.py` and `.github/workflows/validate.yml`. The confirmation
warns that those files will be replaced. It does not bypass safe-path checks,
the clean and synchronized default-branch requirement, validation, confirmation,
non-force pushing, or PR review. Reapply required custom behavior to the new
versions after reviewing the migration diff.

After confirmation, caur creates a uniquely named `caur/upgrade/…` branch in
a separate worktree, replaces
`.caur/automation.py`, preserves existing maintainer text and appends/updates a
marked maintenance section, updates `.caur.yaml`, regenerates
derived docs while preserving handwritten README content, validates, commits,
pushes without force, and prints the reviewable PR URL. Existing package schemas
remain unchanged; `validate.yml` gains operation-specific CI. Malformed optional maintainer-documentation markers
warn and leave that file unchanged. No merge, deployment, signing-key or GitHub-settings
change is implied.

Review and merge that PR before onboarding archive packages. An unsuccessful
migration retains its branch/files for inspection and does not automatically
reset anything. Abandoning an unmerged branch leaves main and the published
repository unchanged. The primary checkout stays on main, without pending
migration changes. Re-running on current 2.2.0 is a successful no-op.

Don't edit `template_version` merely to suppress a compatibility error or
blindly replace the repository with newly generated files.

Review the release's migration instructions and preserve handwritten
documentation. Installing a CLI binary and upgrading generated repository
templates are separate tasks.
