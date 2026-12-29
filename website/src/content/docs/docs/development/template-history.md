---
title: Template change history
description: History of caur's managed repository templates, migrations, and compatibility fixes.
---

This is the contributor log for templates embedded in the caur CLI. It covers
the generated files installed in a **managed repository**, not changes confined
to the CLI, this documentation website, or caur's own release packaging.

The CLI version and template version are independent. A CLI release may contain
several template versions, and a fix may retain the current template version
when it does not change schemas or the managed compatibility contract. The
authoritative requirements and exact accepted migration baselines remain in
[`specs/spec.md`](https://github.com/merlos/caur/blob/main/specs/spec.md).

## Version history

| Template | Added | Migration | Change | First tagged CLI |
| --- | --- | --- | --- | --- |
| 2.10.0 | 2026-12-29 | `short-catalog-curl-2.10.0` | Shortens catalog curl flags while preserving their behavior and review guidance. | Not tagged yet |
| 2.9.0 | 2026-12-27 | `arm64-builds-2.9.0` | Adds native aarch64 builds, architecture-specific repositories, and catalog CLI/template version attribution. | `v0.7.0` |
| 2.8.0 | 2026-12-25 | `catalog-attribution-2.8.0` | Adds an owner-based catalog header/profile link and a linked caur description to the footer. | `v0.6.0` |
| 2.7.0 | 2026-12-22 | `group-package-versions-2.7.0` | Groups retained versions per package and adds version-specific installation guidance. | `v0.5.0` |
| 2.6.0 | 2026-12-20 | `workflow-logs-and-readable-prs-2.6.0` | Adds maximum-safe workflow logs, structured PR descriptions, and a published-binary storage inventory. | `v0.4.0` |
| 2.5.0 | 2026-12-20 | `partial-update-prs-2.5.0` | Opens valid package update PRs before reporting independent package failures. | `v0.3.0` |
| 2.4.1 | 2026-12-15 | `restore-package-schema-compatibility-2.4.1` | Restores schema-3 and release-archive compatibility after the 2.4.0 automation update. | Superseded by 2.5.0 before a tag |
| 2.4.0 | 2026-12-15 | `update-artifact-dotfiles-2.4.0` | Includes hidden generated files, especially `.SRCINFO`, in update artifacts. | `v0.2.1` |
| 2.3.0 | 2026-12-13 | `catalog-experience-2.3.0` | Redesigns the generated catalog around Quick setup and semantic package cards. | `v0.2.0` |
| 2.2.0 | 2026-12-13 | `guided-setup-styles-2.2.0` | Adds repository schema 2, guided setup, and four selectable catalog styles. | Superseded by 2.3.0 before a tag |
| 2.1.0 | 2026-12-05 | `request-ci-2.1.0` | Adds affected-package pull-request validation and request-based maintenance. | `v0.1.0` |
| 2.0.0 | 2026-12-05 | `build-network-2.0.0` | Makes build networking available by default and adds schema-3 stage controls. | `v0.1.0` |
| 1.1.0 | 2026-12-04 | `archive-assets-1.1.0` | Adds source-release archive onboarding and maintenance. | `v0.1.0` |
| 1.0.0 | 2026-11-30 | Initial scaffold | Establishes the original managed repository layout and checkout-package support. | Before the first tagged CLI release |

### 2.10.0 — Shorter catalog setup commands

The catalog's direct setup command uses `curl -fsSL ... | bash`; its safer
download/review/run alternative uses `curl -fsSL -o caur-setup.sh ...`.
The short flags preserve HTTP error handling, visible errors, redirects, and
file output. Review warnings, the script link, and manual setup remain unchanged
in all four styles. Migration `short-catalog-curl-2.10.0` accepts only the known
2.9.0 automation baselines and old or already-shortened command snippets.
It preserves unrelated index edits, styles, workflows, setup templates, package
metadata, architecture settings, and build/signature policies. It updates stored
automation's version support and template metadata and regenerates the catalog.
Customized automation or unsupported commands block migration without reviewed
`--force`; unsupported commands require disclosed whole-index replacement.
Older supported migrations append this step without broadening historical gates.
No schemas change. Use `caur upgrade` and review the PR; updating the local CLI
alone does not change a live catalog.

The clean-build makepkg configuration now explicitly sets
`PKGEXT='.pkg.tar.zst'` after sourcing the distribution configuration. Arch Linux
ARM defaults to `.pkg.tar.xz`, which previously left caur's `.zst` artifact
discovery empty after a successful build. This compatibility fix preserves the
existing artifact format, template 2.10.0, schemas, and historical migration
gates; it adds no migration. Existing managed repositories (including 2.9.0)
need a reviewed manual `.caur/automation.py` backport and a CI rerun. Rebuild the
CLI to embed the fix; synthetic configuration tests are not native ARM acceptance.

### 2.9.0 — Native ARM64 builds

Introduced by [`9731abf`](https://github.com/merlos/caur/commit/9731abf).
This template and the catalog stylesheet fixes below ship with CLI `v0.7.0`.

New repositories enable x86_64 and aarch64. Each package builds only for its
declared supported targets; `arch=any` has one producer and is shared by both
databases. ARM uses native `ubuntu-24.04-arm` runners and a digest-pinned
third-party Arch Linux ARM container. Existing x86_64 URLs stay unchanged; ARM
uses the `<database>-aarch64` pacman section with the same root Server.

Repository schema 3 adds `additional_architectures`. Manifest schema 2 records
the target list; restoration still accepts the old x86_64 manifest. Retention,
missing-build detection and idempotence distinguish package architectures.
Required `validate` aggregates native checks, and deployment waits for native
credential-free consumer verification. Update preparation has one native producer
per package; a secret-free collector combines validated plans before PR creation.

The catalog footer displays the caur CLI version that most recently installed or
upgraded the managed template and the managed template version, sourced from
`.caur.yaml` as `last_upgraded_by` and `template_version`.
This is included in template 2.9.0 and CLI 0.7.0, with no new migration identifier.
Existing 2.9.0 repositories need a reviewed manual backport of the index template
and stored automation; updating the local CLI alone does not change them.

Migration accepts exact 2.8.0 automation and branch-rendered workflows, plus
known setup, index architecture notices and catalog footers. It preserves unrelated index edits,
styles, package metadata, configuration comments and x86_64 consumer settings.
Customized targeted files require reviewed `--force`; unsupported architecture
markup or an unsupported footer requires disclosed whole-index replacement. Older supported migration
paths append this step, preserving their historical gates. Previously preserved
2.6.0/2.7.0 workflow customizations now require reconciliation or reviewed force
because all workflows change. No merge, deployment or hosting change is automatic.
Native ARM builds and real target-hardware installation remain separate acceptance
checks; x86_64 tests do not establish them.

The catalog styles also use responsive hero-heading sizes so an owner name of up
to 20 characters remains on one desktop line without causing narrow-screen
horizontal overflow. This is a compatibility-preserving stylesheet fix: the
template version and migration path remain unchanged, and existing managed
repositories need a reviewed manual stylesheet backport.

Preformatted setup and package commands wrap at narrow widths as well, so
browser-specific handling of scrollable `<pre>` content cannot create page-level
horizontal overflow. This is also a compatibility-preserving stylesheet fix
with no migration; existing managed repositories need a reviewed manual
stylesheet backport.

Preformatted blocks constrain their code content and clip only their own
horizontal overflow; intentional scrolling inside binary-inventory tables is
unchanged.

The modern style removes its decorative outer card shadow below 38rem so older
Chromium versions cannot count the paint outside the cards as page-level
horizontal overflow.

All four styles allow breaks within the hero's owner name when fallback fonts
make it wider than the available heading width. Browser regression checks cover
default and wider monospace heading fonts at 360px, measuring overflow before
temporarily testing the desktop no-wrap constraint. This compatibility-preserving
fix retains template 2.9.0 and its migration gates; existing repositories need a
reviewed manual stylesheet backport.

#### CLI 0.7.1 — ARM container keyring repair (same template)

The ARM image removes its local pacman certification private key before shipping.
Automation initializes the disposable ARM keyring and populates `archlinuxarm`
trust before and after the full system upgrade, before installing recipe
dependencies. GPG diagnostics remain suppressed even in verbose mode; failures
stop the operation and remove the container. Signature and cryptographic policy,
x86_64 setup, schemas, workflow permissions and migration gates are unchanged.

This fix retains template **2.9.0**, with no new migration. Existing 2.9.0
repositories need a reviewed manual backport of `initialize_arm_keyring` and its
two calls in `arch` to `.caur/automation.py`, preserving customizations and rerunning
native ARM CI. Updating the local CLI alone does not change stored automation,
and `caur upgrade` on 2.9.0 remains a no-op. An unmerged older-template upgrade PR
can be closed and regenerated with the rebuilt CLI 0.7.1.

#### CLI 0.7.2 — ARM container GnuPG daemon restart (same template)

Native ARM [PR #21](https://github.com/merlos/caur-repo/pull/21) confirmed both
initialization steps succeeded, but dependency verification still failed after
the system upgrade. The log reports an older running `gpg-agent` and rejected
SHA-1 key certifications; neither establishes the sole cause.

CLI 0.7.2 stops GnuPG daemons with an explicit
`/etc/pacman.d/gnupg` homedir inside the disposable container before each
initialization. Stop, init and populate are ordered and fail closed; diagnostics
remain hidden and no weak-signature exception is added. Template **2.9.0** and
historical migration gates remain unchanged. Existing repositories or pending
upgrade PRs need a reviewed backport of the updated helper.

Isolated tests cover shell short-circuiting with fake tools, call ordering, hidden
GPG diagnostics, unchanged x86_64 setup and cleanup on failures. A native ARM
dependency-installation rerun is still required to verify the candidate correction.

#### CLI 0.7.3 — ARM builder image correction (same template)

CLI 0.7.3 ships the digest-pinned `base-devel` image from
[`merlos/arch-docker-images`](https://github.com/merlos/arch-docker-images) at
`ghcr.io/merlos/archlinuxarm`, replacing the original third-party image.
The upstream rootfs is signature-verified; published images have signatures and
provenance and passed native image smoke tests. This compatibility correction
retains template **2.9.0** and all migration gates. Existing repositories need a
reviewed manual image-reference backport in `.caur/automation.py`; updating the
local CLI alone does not change stored automation. Full caur native ARM
acceptance remains separate.

### 2.8.0 — Catalog attribution

The catalog header reads `<github.owner> Arch Package Repository`, with
“Custom-built, signed Arch Linux packages maintained by” and a link to the
configured owner's GitHub profile (user or organization). It replaces the previous
eyebrow, database heading and description without an extra explanatory line.
The database name remains in the repository identity footer.
This change ships with CLI `v0.6.0` as part of template 2.8.0 and its existing
migration.

The catalog footer explains what caur does and links to
[caur.merlos.org](https://caur.merlos.org/).
`caur upgrade` opens a review PR that updates the known header and footer, automation's
supported template versions, template metadata, and the site preview.
Unrelated index edits, workflows, styles, package metadata, security policies
and hosting settings are preserved. Customized automation or an unsupported
header or footer blocks migration unless reviewed `--force` is supplied; an unsupported
header or footer then causes replacement of the entire index template. Review the diff
and reapply any required customizations before merging.
Older supported upgrades include this step; updating the local CLI alone does
not change an existing repository's stored template or automation.

### 2.7.0 — Group package versions

The catalog shows one full-width package entry with its latest version and a
native disclosure for older retained versions. Latest installation selects the
repository explicitly; older-version commands target the exact archive and explain
pacman's separate remote-file signature policy. Older archives may expire, and
system upgrades can replace a downgraded version. The flat machine-readable
catalog and complete binary storage inventory are unchanged.

Existing 2.6.0 repositories use `caur upgrade`. The migration checks the exact
managed automation and four stylesheet baselines, replacing those files only
with reviewed `--force` when customized. Workflows, the index template, package
metadata and the selected style are preserved.

### 2.6.0 — Workflow logs and readable PRs

Every managed automation invocation in validation, update and publication
workflows now emits detailed phase and package milestones. Sanitized Git and
isolated Docker diagnostics are available while credentials, signing operations,
GitHub/API responses and machine-readable output remain suppressed. Generated
maintenance and package-update PR descriptions use Markdown sections, tables and
bullets instead of dense paragraphs. The generated catalog has a native disclosure
listing every retained package binary with its publication date and exact size,
plus aggregate binary storage. Restored pre-upgrade binaries are measured from
their verified files; signatures, databases and website assets are excluded.

Existing 2.5.0 repositories use `caur upgrade`. The migration replaces managed
automation, all three workflows, and managed web templates after exact fingerprint
checks, then regenerates the site preview. Package metadata, workflow permissions,
build policy, selected style and Pages settings are unchanged; customized files
require explicit reviewed `--force` replacement.

### 2.5.0 — Partial update PRs

Package-level preparation and PR failures no longer block independently valid
updates. The workflow carries structured, sanitized failures alongside prepared
definitions, opens or refreshes every valid PR, and then ends failed so GitHub
notifications still fire. Global configuration, credential and artifact
integrity failures remain fail closed. Existing 2.4.1 repositories use
`caur upgrade`; package metadata and build/publication policy are unchanged.

### 2.4.1 — Restore package schema compatibility

Introduced by [`592bc36`](https://github.com/merlos/caur/commit/592bc36).
The 2.4.0 automation accidentally narrowed accepted package definitions. This
repair restores package schema 3 and release-archive definitions. It replaces
only `.caur/automation.py` and template/provenance metadata; workflows, package
metadata, build policy, Pages output, and settings remain unchanged.

Existing 2.4.0 repositories use `caur upgrade`. Customized automation fails
closed unless the maintainer explicitly selects `--force` and reviews the pull
request. This template was superseded by 2.5.0 before a tagged CLI release.

### 2.4.0 — Preserve `.SRCINFO` in update requests

Introduced by [`bfcc1c5`](https://github.com/merlos/caur/commit/bfcc1c5).
The update workflow now passes hidden files through its artifact, allowing the
separate pull-request job to receive generated `.SRCINFO`. Stored automation is
also updated to recognize template 2.4.0. Schemas, commands, build policy,
workflow permissions, Pages URL, DNS, and GitHub settings do not change.

Existing 2.3.0 repositories use `caur upgrade`. The migration preserves package
metadata, the selected catalog style, and handwritten content.

### 2.3.0 — Catalog experience

Introduced by [`0a38270`](https://github.com/merlos/caur/commit/0a38270).
The generated consumer site gains Quick and Manual setup tabs, clipboard
controls, review steps, semantic package cards, human-friendly publication
dates, and clearer verification information. Setup instructions remain usable
without JavaScript. Schemas, package behavior, build-network policy, Pages URL,
DNS, and GitHub Pages settings do not change.

Existing 2.2.0 repositories use `caur upgrade`. The migration regenerates only
managed site and documentation files while preserving package metadata, the
selected style, and handwritten README content.

### 2.2.0 — Guided setup and catalog styles

Introduced by [`96d491e`](https://github.com/merlos/caur/commit/96d491e).
Repository schema 2 adds `website.style`, a logged consumer setup script, shared
semantic catalog markup, and modern, TUI, minimalist, and pure-HTML styles. The
migration selects `modern` for an older repository. Package schemas and the
build-network policy are unchanged.

Existing 2.1.0 repositories use `caur upgrade`. The migration preserves package
metadata and handwritten README content and does not merge, deploy, change DNS,
or modify GitHub Pages settings.

### 2.1.0 — Request CI

Introduced by [`f48be63`](https://github.com/merlos/caur/commit/f48be63).
Maintenance commands create reviewable requests, and validation builds only
affected enabled packages. Disabling or purging a package requires no package
build. The migration replaces stored automation and the validation workflow;
schemas and build-network defaults remain unchanged.

Existing 2.0.0 repositories use `caur upgrade`. Older supported templates apply
their preceding migrations first in the same reviewed upgrade request.

### 2.0.0 — Build network policy

Introduced by [`a68e9cd`](https://github.com/merlos/caur/commit/a68e9cd).
This major policy change enables network access by default during prepare,
build, and package stages, including for existing packages. Package schema 3
adds strict per-stage `build.network` controls; schemas 1 and 2 remain valid and
unchanged.

Existing 1.1.0 repositories use `caur upgrade` and must review the changed
default. The migration does not rewrite package metadata, recipes, source URLs,
workflow permissions, secrets, or host settings.

### 1.1.0 — Release archive assets

Introduced by [`6f8e28b`](https://github.com/merlos/caur/commit/6f8e28b).
This version adds onboarding and update support for Arch source-release archives
plus marked maintainer instructions. Existing schema-1 checkout definitions are
preserved; archive imports use package schema 2. Custom HTTPS Pages endpoints
were incorporated before this template was published.

Existing 1.0.0 repositories use `caur upgrade` before importing archives.
Documentation differences do not gate the migration: text outside managed
markers is preserved.

### 1.0.0 — Initial template

Introduced by [`cf784f9`](https://github.com/merlos/caur/commit/cf784f9).
The initial scaffold establishes repository configuration and metadata,
checkout-based package definitions, signing and publication workflows, generated
maintainer documentation, and the consumer package catalog.

## Compatibility fixes without a template bump

These changes deliberately retained their existing template version and did
not create another migration:

- **Template 2.3.0 Pages predecessor fetch:**
  [`cc39177`](https://github.com/merlos/caur/commit/cc39177) adds bounded CDN
  revalidation to avoid mixing files from consecutive atomic deployments.
  Existing repositories need a reviewed manual `.caur/automation.py` backport;
  installing a newer CLI does not rewrite their stored automation.
- **Template 2.3.0 catalog follow-up:**
  [`fa4d9e6`](https://github.com/merlos/caur/commit/fa4d9e6) renames the consumer
  helper to `setup.sh`, adds a setup link control, and corrects modern-style link
  contrast while retaining template 2.3.0.
- **Rolling Arch builder compatibility:**
  [`c04b460`](https://github.com/merlos/caur/commit/c04b460) removes Docker's
  injected init binary from rolling Arch build containers to avoid a `pacman`
  file conflict. This is a compatibility fix rather than a schema or template
  migration.
- **Host builder identity:**
  [`66149c4`](https://github.com/merlos/caur/commit/66149c4) corrects container
  UID/GID handling and cleanup without changing schemas or the template version.

## Maintain this log

When generated repository output changes:

1. Decide explicitly whether the change needs a new template version and tested
   migration, or is a compatibility-preserving fix.
2. Update the authoritative specification, implementation, migration tests, and
   affected user documentation together.
3. Add the version or same-version fix here, including its effect on existing
   managed repositories and whether `caur upgrade` or a reviewed manual backport
   is required.
4. Add the introducing commit and first tagged CLI release once known. Never
   invent a historical migration or describe a CLI-only change as a template
   change.
