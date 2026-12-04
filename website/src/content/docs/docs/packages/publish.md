---
title: Validate and publish changes
description: Review package changes and follow the protected build, signing, and Pages publication workflow.
---

**Goal:** publish a reviewed repository change while preserving signature
verification and credential isolation.

## 1. Validate before submitting

From the managed repository:

```sh
caur validate
caur validate --build
```

The first checks repository schemas, supported definitions, metadata, and
derived documentation. `--build` also regenerates metadata and performs clean
isolated builds. Downloading declared sources and dependencies uses network
access; the packaging phase runs offline.

Review diffs and logs. Commit and push the reviewed changes to a branch and open
a PR. Maintenance commands do not do that for you.

## 2. Review and merge

Check [branch and environment protection](../../start/secure/). Require a
successful `validate` check and review the diff yourself before merging into the
protected default branch.

A PR does not publish. Merging the reviewed change triggers `publish.yml`.
Manual publication runs must also use the default branch and receive
publication-environment authorization.

## 3. Follow publication in GitHub Actions

The generated workflow:

1. **Builds** missing package versions without signing or deployment credentials.
2. **Checks freshness** so an older commit cannot replace a newer publication.
3. **Restores and verifies** any previous repository files before reusing them.
4. **Signs** package files and repository databases in the protected environment.
5. **Retains** the newest two versions per package by default.
6. **Assembles and tests** a complete catalog and pacman-compatible Pages artifact.
7. **Deploys** the artifact and verifies its HTTPS bytes and signatures.

If you configured an optional environment approval gate, approve requests only
for the reviewed commit you intend to publish. Leave self-review prevention
disabled if you approve your own runs. Workflows serialize publication; do not weaken those controls.

## 4. Check the published result

Open the Pages URL stored in `repository.yaml`. Verify that the expected package
is listed and the signing fingerprint matches your independent record. Check
the Actions run's final outcome; a deployed page alone is not proof of success.

Use the generated consumer instructions to test on a separate Arch environment.
Never disable package or database signature checks.

**Done when:** the publication run succeeds, the expected catalog is served,
and you have verified consumer access for your repository.

Failures before deployment publish nothing. A failed post-deployment HTTPS
check attempts rollback to a verified predecessor and still marks the run
failed. A first deployment has no predecessor.

**Next:** [Help users install packages](../../operations/consumers/) or
[recover a failure](../../operations/recover/).
