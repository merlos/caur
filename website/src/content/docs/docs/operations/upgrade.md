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
template_version: 1.1.0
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

Template `1.1.0` is current. On `1.0.0`, this proposes the shipped
`archive-assets-1.1.0` migration. Existing checkout-package maintenance remains
supported on 1.0.0, but archive onboarding requires 1.1.0.

`--to VERSION` requests a template target, but does not make an unshipped
migration available. Unsupported targets, downgrade requests, and missing
tested paths fail without changing files.

## 3. Follow an actual shipped migration

Start with a clean working tree at the current remote default-branch commit.
The migration checks the supported 1.0.0 executable-automation baseline by Git
blob hash. Modified executable automation blocks it; preserve and reconcile those
changes rather than overwriting them. Documentation differences do not block it.

After confirmation, caur creates `caur/upgrade/archive-assets-1.1.0`, replaces
`.caur/automation.py`, preserves existing maintainer text and appends/updates a
marked maintenance section, updates `.caur.yaml`, regenerates
derived docs while preserving handwritten README content, validates, commits,
pushes without force, and opens a reviewable PR. Existing schema-1 packages and
workflows remain unchanged. Malformed optional maintainer-documentation markers
warn and leave that file unchanged. No merge, deployment, signing-key or GitHub-settings
change is implied.

Review and merge that PR before onboarding archive packages. An unsuccessful
migration retains its branch/files for inspection and does not automatically
reset anything. Abandoning an unmerged branch leaves main and the published
repository unchanged. Re-running on current 1.1.0 is a successful no-op.

Don't edit `template_version` merely to suppress a compatibility error or
blindly replace the repository with newly generated files.

Review the release's migration instructions and preserve handwritten
documentation. Installing a CLI binary and upgrading generated repository
templates are separate tasks.
