---
title: Check for updates
description: Dispatch update preparation and review pull requests for newer stable GitHub Releases.
---

**Goal:** prepare a reviewed update, not automatically publish an upstream
release.

## 1. Dispatch a check

From your managed repository:

```sh
caur refresh example
```

Or check every enabled package:

```sh
caur refresh
```

The command verifies GitHub identity and Pages settings, asks for confirmation,
and dispatches `check-updates.yml` on the default branch. Scheduled runs use
the same workflow.

## 2. Inspect the workflow run

Follow the run URL printed by caur. If dispatch was accepted but your `gh`
version did not return a run URL:

```sh
gh run list --workflow check-updates.yml
```

Run that from the managed repository. Check GitHub Actions before retrying:
the first dispatch may already be running.

## 3. Review the update PR

Automation considers stable GitHub Releases, excluding drafts and prereleases.
It maps release tags to Arch versions and compares them with `vercmp`, not
lexical sorting or semantic-version assumptions.

For supported newer versions, preparation updates the literal version,
resets `pkgrel`, refreshes checksums, regenerates metadata, and performs a clean
build. A separate trusted job uses the PAT to open a PR without executing the
prepared definitions.

Review source changes, checksums, validation results, and upstream release notes.
Merge only after the required checks and review.

**No eligible update is a successful no-op.** API failures, malformed releases,
conflicting version data, or failed builds are failures, not “no update.”
Release publication timestamps must increase with version order.

Package failures are independent. Automation records a failed package, continues
preparing and opening review PRs for other valid updates, and marks the workflow
failed only after those PR attempts finish. A red run can therefore contain
successful update PRs: review those PRs and the failure summary. Repeating a
check for the same package and target version refreshes its deterministic branch
and existing open PR instead of creating a duplicate.

For archive packages, the saved pattern union must match exactly one upstream
asset and its archive must still contain the saved internal `PKGBUILD` path.
Missing assets, multiple matches or changed layout fail for review. Updates do
not import new upstream build functions, change onboarding provenance, or guess
changed source URLs. Narrow `source.release_archive.asset_patterns` in a reviewed
package change if the upstream now publishes several matching archives.

## Update a package manually

If a release scheme or computed definition is unsupported, make a reviewed
package change yourself. Keep it within the supported subset and use isolated
Arch tooling to regenerate metadata and verify source checksums. Never execute
the PKGBUILD on the host or hand-edit `.SRCINFO`.

If upstream changes its PKGBUILD, review and port those changes explicitly;
caur tracks releases, not upstream PKGBUILD synchronization.

**Next:** [Validate and publish](../publish/), or
[recover a failed run](../../operations/recover/).
