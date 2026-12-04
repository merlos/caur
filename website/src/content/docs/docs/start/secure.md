---
title: Secure GitHub settings
description: Verify branch protection, environment restrictions, and credential placement before publishing packages.
---

**Goal:** make reviewed changes the only path to signing and publication.
Run this checklist after initialization or recovery.

## 1. Protect the default branch

In your managed repository's GitHub settings, verify protection for the default
branch recorded in `repository.yaml`:

- Require the `validate` check.
- PR approvals are not required by default.
- Review your own diffs and check results, including bot-created updates.
- Disallow force pushes and deletion.
- Enforce the protection for administrators.

Organization policies may need an administrator. Do not treat successful local
validation as proof that these remote protections exist.

## 2. Protect both credential environments

Under **Settings → Environments**:

| Environment | What to verify |
| --- | --- |
| `publication` | Deployments restricted to protected branches; no mandatory reviewers; private signing key and passphrase stored here only |
| `update-automation` | Restricted to protected branches; scoped PAT stored here only |

Do not use repository-wide secrets for the PAT or signing material. A
same-repository pull request could otherwise change a workflow to request them.
Pull-request builds must not receive either environment's secrets.

For an optional manual publication gate,
add yourself as a required reviewer and leave **Prevent self-review** disabled:
otherwise you cannot approve your own runs.
Initialization does not configure reviewer rules; inspect any existing rules
when resuming an interrupted setup.

## 3. Check Pages and token access

- Set **Settings → Pages → Source** to **GitHub Actions**.
- Check the Pages URL against `repository.yaml`.
- Verify the PAT selects only this repository and grants Contents and Pull
  requests read/write.
- Complete any organization PAT approval requirement.

## 4. Inspect the workflows

The generated files are:

| File | Role |
| --- | --- |
| `.github/workflows/validate.yml` | Check package changes without signing or update credentials |
| `.github/workflows/check-updates.yml` | Prepare updates, then open PRs in a separate trusted job |
| `.github/workflows/publish.yml` | Build, sign, assemble, deploy, and verify the repository |

Keep third-party Actions pinned to immutable commits. Review workflow changes
as security-sensitive code.

**Done when:** protection, any optional approval policy, secret placement, Pages settings,
and actual credential access have been verified—not just requested.

**Next:** [Add a package](../../packages/add/).
