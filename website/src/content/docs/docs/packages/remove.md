---
title: Disable or purge a package
description: Stop updates without breaking consumers, or explicitly remove a package from future publications.
---

**Goal:** choose whether to stop maintaining a package or remove its published
versions from the next active repository.

## Stop updates, keep binaries

From a review branch in your managed repository:

```sh
caur package remove example
```

This marks the package disabled, stops update checks, and removes it from the
active catalog. Existing published binaries remain available and indexed.
Review the diff, validate it, and submit it through your normal PR process.

This is the default because stopping maintenance should not unexpectedly
break users who still depend on the package.

## Remove it from future publications

:::danger[Consumer-facing removal]
Purging excludes all of this package's versions from the next active published
repository. Warn consumers and review dependencies first.
:::

Interactively:

```sh
caur package remove example --purge
```

Unattended use needs an exact additional confirmation:

```sh
caur package remove example --purge --yes --confirm-purge example
```

Review, validate, commit, and merge the change. Removal takes effect through
publication, not immediately when you run the local command.

Purging does **not** erase CI history or imply deletion of historical artifacts.

## Resume maintenance

There is no dedicated `enable` command in version 1. Review
`packages/example/package.yaml`, set `enabled: true`, and clear `purge: true`
if you are explicitly undoing a purge request. Reconcile the generated catalog,
validate, and submit the change through a PR. See the
[regeneration limitation](../../operations/configure/) before editing state
manually; enabling alone does not undo a purge decision.

**Next:** [Publish the reviewed change](../publish/).
