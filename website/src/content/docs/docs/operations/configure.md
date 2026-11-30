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
| Package update pattern, enabled state, provenance | `packages/NAME/package.yaml` |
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

Version 1 supports x86_64, the standard GitHub Pages repository URL, and the
`repository-signing-key.asc` filename. Custom domains and other architectures
are not supported. Repository identity must agree with the Git remote and
GitHub settings.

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
or `upgrade` rewrites files for you.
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
