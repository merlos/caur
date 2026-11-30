---
title: Rotate keys and credentials
description: Replace the scoped update PAT or plan an explicit signing-key rotation.
---

**Goal:** maintain access without exposing credentials or silently breaking
consumer trust.

## Replace the update PAT

1. Create a replacement fine-grained PAT selecting only the managed repository,
   with Contents and Pull requests read/write.
2. Obtain organization approval if required and confirm its scope.
3. From the managed repository, replace the protected environment secret:

   ```sh
   gh secret set CAUR_UPDATE_TOKEN --env update-automation
   ```

   Supply the value through stdin or the CLI's hidden prompt—not `--body`.
4. Run `caur refresh` and inspect the trusted PR-opening job.
5. Revoke the old token after verifying the replacement, unless it is
   compromised and must be revoked immediately.

Record token expiry in your own operations calendar. Automatic credential-expiry
notifications are not implemented.

## Rotate the signing key

This is an explicit manual operation, not a `caur rotate` command.
Plan the transition before the old key expires; publication warns within
90 days of key expiry.

1. Generate a new dedicated passphrase-protected key **outside the managed
   repository**. Confirm its full fingerprint and securely back up the private
   key and revocation certificate.
2. Announce the new fingerprint through the established independent channel.
   Make the new public key available alongside the old one for a transition.
3. Tell consumers to independently verify, import, and locally trust the new key
   before retiring the old one.
4. Prepare a reviewed change to `repository.yaml`, the public-key file, and
   generated installation instructions. Keep all fingerprints consistent.
5. Coordinate replacement of `CAUR_SIGNING_KEY` and
   `CAUR_SIGNING_PASSPHRASE` in the protected `publication` environment. Use stdin
   for the armored private-key export and passphrase; never commit them.
6. Rebuild and re-sign the repository, verify it in a fresh Arch environment,
   and publish a retirement date and migration instructions.

:::caution[Version 1 rotation boundary]
Restore verification uses the configured fingerprint. After rotation, an
old-key predecessor is rejected. Stage and verify a complete new-key artifact
before resuming automation; do not assume a normal publication run silently
converts or trusts the old repository.
:::

Consult your generated `docs/maintainers.md` and GnuPG's key-management guidance
for your exact keyring and backup procedure. Do not generate private keys in
GitHub Actions.

## If a credential is compromised

Stop affected automation, revoke the credential, inspect workflow and repository
history, and notify consumers if signing trust is affected. Follow a deliberate
new-key transition rather than merely swapping a secret and resuming publication.

Never respond to an expired, revoked, or mismatched signing key by weakening
signature verification.
