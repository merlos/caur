---
title: Validate and publish changes
description: Review package changes and follow the protected build, signing, and Pages publication workflow.
---

**Goal:** publish a reviewed repository change while preserving signature
verification and credential isolation.

## 1. Review automatic validation

Package add/remove and upgrades create PRs automatically. On template 2.1.0,
PR CI checks configuration, generated catalog and public-key consistency.
Add/update builds only affected packages; disable/purge checks selection without
builds. Automation or build-workflow edits may affect all enabled packages.
Review these checks in the PR; duplicate local builds are not required.

For manually prepared changes or optional troubleshooting:

From the managed repository:

```sh
caur validate
caur validate --build
```

The first checks repository schemas, supported definitions, metadata, and
derived documentation. `--build` also regenerates metadata and performs clean
isolated builds. Downloading declared sources and dependencies uses network
access. On template 2.0.0 all build stages also have network access by default.
To restrict stages, change the package's `schema_version` to `3`, preserving all
existing metadata, and add:

```yaml
build:
  network:
    prepare: true
    build: false
    package: false
```

Omitted stages default to `true`; `network: false` disables all three stages.
`check()` follows `build`. Metadata inspection remains offline. Scripts can
reach external and Docker-reachable local services when networking is enabled;
no host home, Docker socket or secrets are passed to builds. Policies apply
container-wide, including background tasks. Build output shows stage policies,
and offline failures suggest explicit settings without automatically retrying.
Existing repositories need a reviewed `caur upgrade`; updating the CLI alone
does not replace their stored automation.

Review diffs and logs. Manual edits still need your own branch/commit/PR;
caur add/remove/upgrade requests already include those steps.

## 2. Review and merge

Check [branch and environment protection](../../start/secure/). Require a
successful `validate` check and review the diff yourself before merging into the
protected default branch.

A PR does not publish. Merging the reviewed change triggers `publish.yml`.
Main records accepted configuration, not a guarantee of deployment: if
publication fails, the live repository can still serve the previous state.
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
