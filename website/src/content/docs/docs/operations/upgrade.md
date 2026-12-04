---
title: Upgrade repository templates
description: Distinguish the installed caur CLI version from your managed repository's template version.
---

**Goal:** check compatibility without inventing or forcing an unsupported
migration.

## 1. Identify the two versions

```sh
caur --version
```

This reports the installed **CLI version**. Your managed repository's
`.caur.yaml` records its **template version**:

```yaml
schema_version: 1
template_version: 2.0.0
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

Template `2.0.0` is current. On a supported `1.1.0` baseline, this proposes
`build-network-2.0.0`. On `1.0.0`, the path includes `archive-assets-1.1.0` first.
Legacy checkout/archive maintenance remains supported on 1.0.0/1.1.0 respectively.

**Changed default:** all prepare/build/check/package stages have network access,
including existing packages. Review this exposure before merging. Package schema
3 accepts `build.network: false` or individual prepare/build/package booleans;
omitted stages default true and check follows build. Existing schema 1/2 metadata
stays unchanged, but its builds also become network-enabled.

`--to VERSION` requests a template target, but does not make an unshipped
migration available. Unsupported targets, downgrade requests, and missing
tested paths fail without changing files.

## 3. Follow an actual shipped migration

Start with a clean working tree at the current remote default-branch commit.
The migration checks the supported 1.0.0 or 1.1.0 executable-automation baselines by Git
blob hash. Modified executable automation blocks it; preserve and reconcile those
changes rather than overwriting them. Documentation differences do not block it.

After confirmation, caur creates `caur/upgrade/build-network-2.0.0` (or the
combined ordered-migration branch from 1.0.0), replaces
`.caur/automation.py`, preserves existing maintainer text and appends/updates a
marked maintenance section, updates `.caur.yaml`, regenerates
derived docs while preserving handwritten README content, validates, commits,
pushes without force, and opens a reviewable PR. Existing schema-1/2 packages and
workflows remain unchanged. Malformed optional maintainer-documentation markers
warn and leave that file unchanged. No merge, deployment, signing-key or GitHub-settings
change is implied.

Review and merge that PR before onboarding archive packages. An unsuccessful
migration retains its branch/files for inspection and does not automatically
reset anything. Abandoning an unmerged branch leaves main and the published
repository unchanged. Re-running on current 2.0.0 is a successful no-op.

Don't edit `template_version` merely to suppress a compatibility error or
blindly replace the repository with newly generated files.

Review the release's migration instructions and preserve handwritten
documentation. Installing a CLI binary and upgrading generated repository
templates are separate tasks.
