---
title: Disable or purge a package
description: Stop updates without breaking consumers, or explicitly remove a package from future publications.
---

**Goal:** choose whether to stop maintaining a package or remove its published
versions from the next active repository.

## Stop updates, keep binaries

From clean `main` (or the configured default branch) in your managed repository:

```sh
caur package remove example
```

This marks the package disabled, stops update checks, and removes it from the
active catalog. Existing published binaries remain available and indexed.
caur commits/pushes the request separately and prints its PR URL. Review that PR
and its lightweight CI checks, then merge. The primary checkout remains on main.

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

Interactive purge asks only `Continue? [y/N]`, not package-name typing.
caur creates the PR automatically; CI checks removal selection without builds.
Review and merge the PR. After successful publication, all live downloadable
versions and signatures, pacman database entries and the catalog listing are
removed. Installed copies on users' machines are unaffected.

Purging does **not** erase old GitHub Actions artifacts. Nothing changes live
merely because the request was created or merged; publication must succeed.

## Resume maintenance

There is no dedicated `enable` command in version 1. Review
`packages/example/package.yaml`, set `enabled: true`, and clear `purge: true`
if you are explicitly undoing a purge request. Reconcile the generated catalog,
validate, and submit the change through a PR. See the
[regeneration limitation](../../operations/configure/) before editing state
manually; enabling alone does not undo a purge decision.

**Next:** [Publish the reviewed change](../publish/).
