---
title: Change settings and appearance
description: Find authoritative configuration and safely review repository or catalog customization.
---

**Goal:** change your managed repository without confusing generated files
with their authoritative inputs.

## 1. Find the right file

| Want to change… | Authoritative file |
| --- | --- |
| Repository identity, update schedule, retention, signing fingerprint | `repository.yaml` |
| Package update pattern, enabled state, provenance, build networking | `packages/NAME/package.yaml` |
| Package source and build instructions | `packages/NAME/PKGBUILD` |
| Generated consumer README layout | `templates/README.md.tmpl` |
| Generated package catalog layout | `templates/index.html.tmpl` |
| Handwritten maintainer notes | README outside `caur:generated` markers |
| Format compatibility and CLI provenance | `.caur.yaml`—not a customization knob |

Each YAML document has its own integer `schema_version`. There is no global
package registry. Do not hand-edit `.SRCINFO`; it is derived from the PKGBUILD.

## 2. Make one focused change on a branch

Defaults include:

```yaml
updates:
  schedule: '17 4 * * *'
retention:
  versions_per_package: 2
  warning_budget_bytes: 1073741824
```

GitHub cron schedules use UTC. If you change the schedule, reconcile the
schedule in `.github/workflows/check-updates.yml` as well: editing YAML alone
does not rewrite the existing workflow. Retention must preserve at least two
versions; the budget is a warning, not permission to discard current packages.

Template 2.9.0 supports `x86_64` and `aarch64` (Arch Linux ARM), standard or
custom-domain HTTPS GitHub Pages URLs, and `repository-signing-key.asc`.
Repository identity must agree with the Git remote and GitHub settings.

### Architecture targets (template 2.9.0)

New repositories use repository schema 3 and enable both targets:

```yaml
schema_version: 3
# Keep the other repository fields.
repository:
  database_name: caur-repo
  architecture: x86_64
  additional_architectures:
    - aarch64
```

Each package builds only for targets in its truthful `arch` list. An ARM-only
repository can use `architecture: aarch64` and omit `additional_architectures`.
`arch=any` has a single producer and is shared between target databases.
The native ARM runner uses the digest-pinned `base-devel` image from
`ghcr.io/merlos/archlinuxarm`, built from a signature-verified upstream rootfs.
The [images are project-maintained](https://github.com/merlos/arch-docker-images),
not Docker Official Images or upstream-maintained containers.
No QEMU/binfmt or host cross-compilation setup is installed.
Existing template 2.9.0 repositories need a reviewed manual backport of the image
reference in `.caur/automation.py`; rebuilding the CLI alone does not update it.

Existing repositories need a reviewed `caur upgrade` PR. It adds ARM64, updates
all three workflows and setup instructions, and preserves existing x86_64 URLs.
ARM consumers use `[caur-repo-aarch64]`, with the same HTTPS Server; do not add
both sections to one system. Retention keeps two versions per package architecture.
Target removal does not authorize silently discarding retained binaries:
incompatible retained artifacts block publication and require reviewed recovery.

`github.pages_url` is the repository's canonical HTTPS endpoint. Custom DNS
domains may use the root or a path, with no trailing slash, credentials, port,
query, fragment, encoded path or traversal. The CLI verifies the hostname/path
against GitHub Pages metadata. An HTTP URL returned by that API is informational:
the configured URL and actual downloads must still use HTTPS.

When upgrading a 1.0.0 repository already using a custom or inherited domain:

```sh
caur upgrade --pages-url https://www.merlos.org/caur-repo
```

This includes the URL change and regenerated documentation in the migration PR.
It does not change DNS, CNAME or GitHub settings. Do not add a project CNAME to
override an account-level inherited domain merely to suppress a mismatch.
Existing consumers need the new pacman `Server` URL; keep signature verification.

### Build-stage networking (template 2.0.0)

Networking defaults to enabled for all builds, including existing schema 1/2
packages after upgrading. To restrict it, preserve existing metadata and set
`schema_version: 3` in `packages/NAME/package.yaml`, then add:

```yaml
build:
  network:
    prepare: true
    build: false
    package: false
```

Omitted stages default to `true`. `network: false` disables all three stages.
`check()` follows `build`; do not add a `check` key. Use unquoted booleans.
Setup, system dependencies and declared source retrieval remain online;
metadata and archive inspection remain offline. Policies apply to the whole
container, including background processes, not a per-process sandbox.
Enabled scripts can reach external and Docker-reachable local services.
Build output shows stage policies and offline failures suggest an explicit
setting without retrying online. Upgrading the CLI alone does not replace
stored repository automation; review the `build-network-2.0.0` migration PR.

## 3. Preserve generated-content boundaries

Handwritten README notes belong outside:

```html
<!-- caur:generated:start -->
<!-- caur:generated:end -->
```

Templates, derived README sections, and site output must remain consistent.
Do not delete the markers or independently edit generated consumer URLs and
fingerprints.

:::note[Current regeneration limitation]
Version 1 has no standalone configuration or documentation-regeneration
command. Package maintenance regenerates documentation, but refuses already
stale generated content. Arbitrary template/configuration edits may therefore
require coordinated manual regeneration and review. Do not assume `validate`
or a no-op `upgrade` rewrites files for you. A shipped migration with
`--pages-url` explicitly regenerates its reviewed URL/documentation changes.
:::

## 4. Validate and submit

```sh
git diff
caur validate --build
```

Resolve schema or generated-content mismatches before submitting your PR.
For signing changes, use the
[key-rotation procedure](../credentials/#rotate-the-signing-key) instead.

This catalog is the managed repository's HTML template, **not** the Astro
marketing website in caur's source checkout.
