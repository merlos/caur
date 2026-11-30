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
template_version: 1.0.0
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

For the initial template `1.0.0`, this is a no-op that reports the template is
current. Version 1 has no shipped historical migration.

`--to VERSION` requests a template target, but does not make an unshipped
migration available. Unsupported targets, downgrade requests, and missing
tested paths fail without changing files.

## 3. Follow an actual shipped migration

Future template changes must provide a tested ordered migration and explain
manual actions and rollback. Until such a migration ships, don't edit
`template_version` to suppress a compatibility error or blindly replace the
repository with newly generated files.

Review the release's migration instructions and preserve handwritten
documentation. Installing a CLI binary and upgrading generated repository
templates are separate tasks.
