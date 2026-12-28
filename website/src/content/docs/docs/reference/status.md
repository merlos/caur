---
title: Security and current limitations
description: Understand caur's isolation, signing policy, supported formats, and remaining verification gaps.
---

## Supported scope

- Maintainer CLI on Arch Linux / Arch Linux ARM. Template 2.9.0 publishes for
  configured `x86_64` and `aarch64` targets, with native builds and separate signed
  databases. Older templates remain x86_64-only until a reviewed upgrade.
- Public managed repositories and package-definition sources on GitHub.
- GitHub Actions builds and standard or verified custom-domain GitHub Pages
  repository URLs over HTTPS.
- Stable GitHub Releases as the automatic update source.
- A restricted, deterministic single-output-package PKGBUILD format.
- Template 1.1.0 archive onboarding with multi-pattern discovery and recursive
  package-definition layouts; legacy archive packages use schema 2 and new
  template 2.0.0 and newer imports use schema 3.
- Automatic add/remove/upgrade PRs, kept separate from the clean local default
  branch. Template 2.1.0 builds only affected packages in PR CI; disable/purge
  checks selection without builds.

caur is not an AUR publisher, a general PKGBUILD interpreter, or a replacement
for pacman. Architectures other than x86_64/aarch64, macOS, computed/VCS versions,
and split packages are unsupported.
Custom domains require HTTPS and reviewed configuration/docs changes; caur does
not configure DNS or domain ownership. API metadata reporting HTTP does not
permit HTTP downloads or redirects.

## Security boundaries

Untrusted package definitions never run on the maintainer host. Builds use
disposable Arch containers without host home directories, signing material,
update credentials, deployment credentials, or a mounted Docker socket.

Template 2.0.0 and newer enable network access throughout builds by default. Package schema
3 can restrict prepare/build/package individually; check follows build. Network
access includes external and Docker-reachable local services. Stage policies
apply to the whole container, not individual background processes or hostile
recipes tampering with makepkg internals. Metadata inspection remains offline.
Arch release archives are expanded only in isolated containers after bounded
header validation. Links, special files, traversal and duplicate paths fail.
Nested application archives are not automatically expanded during discovery.
The Docker daemon is trusted infrastructure, and containers are not a complete
defense against kernel escapes. Use disposable runners.

Protected signing verifies the committed full fingerprint. Package/database
signatures and prior repository-file verification remain mandatory. Secret
input is hidden interactively; supplied secrets are restricted to environment
values or inherited descriptors. Initialization always requires terminal
confirmation and rejects `--yes`. Private keys are generated locally, never in CI.

Third-party GitHub Actions are pinned to immutable commits. Builds and
credential-bearing jobs are separate. Required reviews and environment
restrictions must actually be configured and verified.

## Publication guarantees and boundaries

The workflow assembles a complete Pages artifact before deployment, checks
commit freshness, serializes publication, and retains two package versions by
per package architecture by default. The 1 GiB default warning budget does not authorize removing current
versions; GitHub can still reject artifacts beyond its platform limits.

Failed pre-deployment work deploys nothing. Failed HTTPS verification attempts
rollback but still reports failure. Rollback needs an available Pages service
and a verified predecessor. First deployments have no predecessor.

## What local tests establish

Rust/Python tests cover parsing, schema validation, template consistency,
mocked automation, real local GnuPG signatures, and secure pseudo-terminal
prompt behavior. Opt-in Docker tests cover isolated metadata, clean builds,
and database creation.
Real local Git/fake-GitHub tests also cover isolated request branches/worktrees,
clean main, known migration baselines, failure preservation and pending conflicts.

These are not proof of live GitHub creation, PAT permission handling,
protected-environment policy, public Pages rollback, or complete consumer
installation. Those acceptance checks still require a dedicated GitHub test
account and disposable consumer environment.

## Known gaps

- Native ARM64 CI/container build and installation, and real Raspberry Pi /
  Apple Silicon Linux compatibility, require separate acceptance testing.
  Architecture declarations do not guarantee board/kernel support or portable
  CPU flags. The ARM container is a pinned third-party Arch Linux ARM image.

- No enforced source-URL allowlist during retrieval.
- Consumer smoke tests install from the assembled artifact over loopback HTTP;
  deployed HTTPS bytes/signatures are checked separately. Full installation
  against the public HTTPS endpoint is not yet repeated by automation.
- No automatic deduplicated update-failure tracking issues.
- No automatic credential-expiry notifications.
- Migration `request-ci-2.1.0` accepts the known 2.0.0 automation and historical
  validation workflow. Older paths include `build-network-2.0.0` on specified 1.1.0 executable baselines;
  the supported 1.0.0 path includes `archive-assets-1.1.0` first. Other automation requires
  reconciliation. Documentation differences do not block migration.
- Archive discovery does not fix application-specific recipe incompatibilities
  or independently authenticate an upstream signing key.
- No standalone config/documentation regeneration command.
- No automatic request resume or refresh wait/report-PR-URLs mode. Inspect the
  specific run URL or retained request resources before retrying.
- Requests with overlapping generated files are conservatively rejected; merge
  or close the earlier PR first. Potentially truncated PR/file lists fail closed.
- Key rotation needs explicit staging because old-key predecessor verification
  fails after changing the configured fingerprint.

Release versions must have monotonic publication timestamps. Conflicting data
fails instead of being treated as “no update.”

Do not disable signature checks, broaden PAT scope, or bypass review to work
around a failure.
