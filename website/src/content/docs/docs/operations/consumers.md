---
title: Help users install packages
description: Share a verified signing fingerprint and pacman configuration with package consumers.
---

**Goal:** let users install published packages without installing caur.

## 1. Share the repository's generated instructions

Use your managed repository's README or published catalog. These instructions
contain the actual database name, HTTPS URL, public-key URL, and full fingerprint.
Do not copy another repository's values.

Publish the fingerprint through a separate maintainer-controlled channel.
Downloading a key from the same website as the packages does not establish its
authenticity.

## 2. Require fingerprint verification before trusting the key

The following uses placeholders. Replace every placeholder with your repository's
actual values before sharing:

```sh
curl --fail --silent --show-error --location \
  --output /tmp/repository-signing-key.asc \
  https://OWNER.github.io/REPOSITORY/repository-signing-key.asc
gpg --show-keys --with-fingerprint /tmp/repository-signing-key.asc
```

**Stop and compare the full fingerprint with the independently obtained one.**
Do not proceed on a mismatch.

```sh
sudo pacman-key --add /tmp/repository-signing-key.asc
sudo pacman-key --finger 'FULL_FINGERPRINT'
```

**Compare the full fingerprint again before locally trusting it:**

```sh
sudo pacman-key --lsign-key 'FULL_FINGERPRINT'
rm /tmp/repository-signing-key.asc
```

## 3. Configure pacman

Add the repository to `/etc/pacman.conf`:

```ini
[DATABASE_NAME]
SigLevel = Required DatabaseRequired
Server = https://OWNER.github.io/REPOSITORY
```

Then:

```sh
sudo pacman -Syy
sudo pacman -S PACKAGE_NAME
```

`yay` and `paru` use the same configured binary repository through pacman.
This is **not** publication to the AUR.

The published catalog groups retained versions under each package. Its latest
command selects this repository explicitly. Older versions use `pacman -U` with
an exact archive URL; they may expire under retention and a later system upgrade
may replace them. The repository's `SigLevel` does not apply to a remote archive:
consumers must first verify and trust the signing key and ensure
`RemoteFileSigLevel = Required TrustedOnly` is effective in the `[options]`
section of `/etc/pacman.conf`. This affects all remote package files. Stop if
signature verification fails; never bypass it.

## 4. Troubleshoot without weakening trust

- **Unknown key:** repeat the fingerprint comparison and key-import steps.
- **Invalid signature:** stop; check key expiry, rotation announcements, and the
  publication outcome. Do not bypass verification.
- **Package not found:** confirm the package has actually been published,
  the database name and URL match, and the package is not purged.
- **Unsupported machine:** template 2.9.0 supports enabled x86_64 and aarch64
  Linux targets. ARM64 needs compatible Arch Linux ARM, not macOS. Use the
  catalog's architecture-specific pacman section; earlier templates are x86_64-only.

Test consumer installation on a separate disposable Arch environment. A local
catalog or a successful build is not proof of live public installation.
