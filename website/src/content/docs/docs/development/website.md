---
title: Work on this website
description: Develop, check, and build caur's Astro marketing site and Starlight documentation.
---

This website lives in `website/` in caur's source checkout. It explains the
CLI and its maintainer workflows. It is **separate from** the package catalog
that caur generates inside a managed repository.

## Develop locally

Use Node.js 22.23.4 or newer and npm:

```sh
cd website
npm ci
npm run dev
```

Astro prints the local address. The marketing page is `/`; Starlight docs start
at `/docs/`.

## Edit a task guide

Pages live in `src/content/docs/docs/`. Each has a title and description.
Use action-oriented titles, prerequisites, numbered steps, expected results,
and recovery links. Keep developer/release instructions in `development/`,
not in the maintainer's getting-started path.

Update the sidebar in `astro.config.mjs` when adding a task. Use relative links
in Markdown and `import.meta.env.BASE_URL` in Astro components so project-path
deployments work.

## Check and build

```sh
npm run check
npm run build
npm test
npm run preview
```

`check` runs Astro/TypeScript diagnostics. `build` creates the static site and
Starlight's local search index. `test` checks built internal links, fragments,
and local asset references. `preview` serves the built site.

## Configure a deployment

No public URL or GitHub owner is assumed, and there is no automatic deployment
workflow. Supply the actual site identity when building for hosting:

```sh
CAUR_WEBSITE_URL=https://YOUR_ACCOUNT.github.io \
CAUR_WEBSITE_BASE=/caur/ npm run build
CAUR_WEBSITE_BASE=/caur/ npm test
```

For a custom-domain root deployment, use your actual domain and base `/`.
Static output is `website/dist/`. Deploy it through your chosen static host
after review and authorization.

This website's hosting configuration is independent of version 1's restriction
on custom domains for **managed package repositories**.
