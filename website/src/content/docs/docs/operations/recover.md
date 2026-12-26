---
title: Recover from failures
description: Finish partial initialization, diagnose update failures, and verify publication rollback.
---

**Goal:** recover deliberately using the actual resource report and workflow
logs, without broadening credentials or overwriting local work.

## The wrong caur version runs

If pacman reports a newer caur package than `caur --version`, a Cargo-installed
binary may appear before `/usr/bin` on your `PATH`:

```sh
type -a caur
caur --version
/usr/bin/caur --version
```

To use the Arch package, deliberately remove the Cargo-installed copy and
refresh your shell's command cache:

```sh
cargo uninstall caur
hash -r
caur --version
```

Alternatively, keep both and explicitly run `/usr/bin/caur`.
For shells without `hash -r`, open a new terminal or use the shell's equivalent.
`caur upgrade` changes managed-repository templates, not your installed CLI;
see [Update the CLI](../../start/install/#update-the-cli).

## Finish partial initialization

`caur init` can create local files, a key, or a public GitHub repository before
a later GitHub configuration step fails. Read its resource report first.

For checkpointed setups, run from the **original parent directory**:

```sh
caur init REPOSITORY --resume
```

The private `.caur-init-REPOSITORY.json` checkpoint is beside, not inside, the
managed repository. It stores only non-secret resource identities, signing
choices/key location, and progress metadata. Supply credentials again on resume.
caur verifies immutable account/repository identity and remote refs, reuses a
validated retained signing key and initial commit, and refuses modified or
unrelated local files instead of overwriting them.

Cancellation does not delete resources. An ambiguous creation request requires
inspection and explicit confirmation before adopting a matching empty repository.
A partial keyring or partially written file may need manual inspection. An
uncatchable interruption can leave `.caur-init-REPOSITORY.lock`; remove it only
after confirming no initializer is running. If a token was generated in the
browser but never pasted, retain it securely for resume or revoke it in GitHub.

Actions stay disabled until branch protection succeeds. If cancellation happens
during the final stage, inspect the actual Actions/protection settings before
running workflows. Enabling Actions does not replay the initial scaffold push.

For older setups **without a checkpoint**, recover manually:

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
6. Finish the [security checklist](../../start/secure/), including branch
   protection, any optional approval gate, and actual token access.

There is no separate `caur resume` command: use `caur init REPOSITORY --resume`
only for a checkpointed attempt. Do not delete existing resources just to make
fresh initialization succeed.

This build does not support resuming earlier in-progress scaffolds with the old
maintainer document; differing files are rejected, not overwritten.
For already-completed setups, adopt the current defaults manually in GitHub settings:
keep `validate`, administrator enforcement, and force-push/deletion restrictions,
but remove mandatory PR approvals. Publication reviewers are optional; leave
self-review prevention disabled if you are your own reviewer.
Completed `init --resume` does not reconfigure protection or reviewer rules.

## Diagnose an update failure

Open `check-updates.yml` in GitHub Actions and find the package and failed stage.
The workflow may have opened or refreshed PRs for other packages before ending
red. Review the run summary and those valid PRs; fixing one package does not
invalidate independently prepared updates.

| Failure | Next action |
| --- | --- |
| API or rate-limit error | Resolve access or wait for the reported limit; don't treat it as “no update” |
| Malformed/conflicting releases | Correct upstream release data or maintain the package manually |
| Unsupported PKGBUILD | Review a supported definition; don't guess computed versions |
| Source checksum or build failure | Inspect sources and isolated build logs; don't bypass integrity |
| PR-opening failure | Check scoped PAT access, expiry, and organization approval |
| PR opening reports a missing `.caur-work/updates/PACKAGE/.SRCINFO` | Install a caur CLI that supports template 2.4.0, run `caur upgrade`, review and merge its migration PR, then rerun the update check |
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
- **Previous published file checksum mismatch:** rerun once after confirming the
  live manifest and named file now agree. Older template 2.3.0 automation can see
  a transient GitHub Pages CDN mix between consecutive deployments; apply the
  reviewed cache-revalidated predecessor-fetch backport before repeated publication.
  Never bypass the checksum or signature checks.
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
