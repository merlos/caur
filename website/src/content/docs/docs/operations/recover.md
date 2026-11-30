---
title: Recover from failures
description: Finish partial initialization, diagnose update failures, and verify publication rollback.
---

**Goal:** recover deliberately using the actual resource report and workflow
logs, without broadening credentials or overwriting local work.

## Finish partial initialization

`caur init` can create local files, a key, or a public GitHub repository before
a later GitHub configuration step fails. Read its resource report first.

1. Inspect the reported local directory, `git status`, the remote, and GitHub
   settings. Preserve any key and revocation certificate already created.
2. If GitHub now allows selecting the repository, update the fine-grained PAT
   to select **only that repository** with the required permissions.
3. Configure the two protected environments and restrict them to protected
   branches. Store the update PAT only in `update-automation`:

   ```sh
   gh secret set CAUR_UPDATE_TOKEN --env update-automation --repo OWNER/REPOSITORY
   ```

4. Store `CAUR_SIGNING_KEY` (an armored secret export of the reported local key)
   and `CAUR_SIGNING_PASSPHRASE` in `publication`:

   ```sh
   gh secret set CAUR_SIGNING_KEY --env publication --repo OWNER/REPOSITORY
   gh secret set CAUR_SIGNING_PASSPHRASE --env publication --repo OWNER/REPOSITORY
   ```

   Supply secrets via stdin or hidden prompts, never `--body` or ordinary files
   in the repository. Verify the private key matches the committed fingerprint.
5. Set Pages source to GitHub Actions, review the scaffold, and commit and push
   only the intended files if that stage was not completed.
6. Finish the [security checklist](../../start/secure/), including reviewers
   and actual token access.

Version 1 has no `caur resume` command. Do not rerun initialization against
existing resources or delete them just to make the command succeed.

## Diagnose an update failure

Open `check-updates.yml` in GitHub Actions and find the package and failed stage.

| Failure | Next action |
| --- | --- |
| API or rate-limit error | Resolve access or wait for the reported limit; don't treat it as “no update” |
| Malformed/conflicting releases | Correct upstream release data or maintain the package manually |
| Unsupported PKGBUILD | Review a supported definition; don't guess computed versions |
| Source checksum or build failure | Inspect sources and isolated build logs; don't bypass integrity |
| PR-opening failure | Check scoped PAT access, expiry, and organization approval |
| Dispatch accepted but no run URL | Inspect `gh run list --workflow check-updates.yml` before retrying |

Automatic deduplicated failure-tracking issues are not implemented; logs are
the primary diagnostic record.

## Diagnose a publication failure

Inspect `publish.yml` and the commit it attempted to publish:

- **Build failure:** fix the package on a review branch. No new artifact should
  have been deployed.
- **Environment approval blocked:** obtain the required authorized review;
  do not remove protection.
- **Key mismatch, expiry, or revocation:** resolve signing material using the
  [credential guide](../credentials/).
- **Stale commit:** allow the current default-branch publication to proceed.
- **HTTPS verification failed:** inspect both deployment and rollback steps.

## Check rollback

Failed HTTPS verification attempts to deploy a verified predecessor and still
reports failure. Rollback depends on GitHub Pages availability. A first
deployment has no predecessor; CI rollback artifacts expire after 30 days.

Verify the live catalog, manifest, and signatures after any attempted rollback.
Do not assume a green deployment step means the recovery succeeded, and do not
redeploy unverified downloaded files.

There is no general-purpose `caur rollback` command in version 1. Manual
recovery must follow your reviewed workflow and preserve signature checks.
