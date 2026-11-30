---
title: What do you need to do?
description: Task-oriented guides for creating, maintaining, and operating a caur repository.
---

**caur is the CLI. Your managed repository is the GitHub project it creates.**
Run `caur init` from a parent directory; run maintenance commands from the root of
your managed repository, not from caur's source checkout.

Your users install published packages with `pacman`, `yay`, or `paru`. They do
not need caur.

## Set up your first repository

1. [Install caur and check prerequisites](./start/install/).
2. [Create a repository and signing key](./start/create/).
3. [Secure GitHub settings](./start/secure/).
4. [Add your first package](./packages/add/).
5. [Review, merge, and publish](./packages/publish/).

## Maintain packages

| I want to… | Guide |
| --- | --- |
| Import another PKGBUILD | [Add a package](./packages/add/) |
| Prepare newer upstream versions | [Check for updates](./packages/update/) |
| Validate a change and publish it | [Validate and publish](./packages/publish/) |
| Stop updates or remove published versions | [Disable or purge](./packages/remove/) |
| Give users installation instructions | [Help users install packages](./operations/consumers/) |

## Operate safely

- [Change settings and the generated catalog](./operations/configure/).
- [Rotate signing keys and update credentials](./operations/credentials/).
- [Recover partial setup or a failed publication](./operations/recover/).
- [Check template compatibility](./operations/upgrade/).
- [Run without interactive prompts](./operations/unattended/).

## Understand the boundaries

Version 1 targets **public GitHub repositories and Arch Linux x86_64**. Updates
use stable GitHub Releases and a restricted single-package PKGBUILD format.
Read the [security model and current limitations](./reference/status/) before
depending on the automation.

The marketing site and these docs describe caur itself. The package catalog
created by caur belongs to **your managed repository** and is separate from this
Astro site.

If you are contributing to caur rather than maintaining packages, use the
[developer build guide](./development/build/) and
[caur packaging guide](./development/package/).
