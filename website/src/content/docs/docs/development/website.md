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

The product website is published from `merlos/caur` at
`https://caur.merlos.org/`. Build and test its production configuration:

```sh
CAUR_WEBSITE_URL=https://caur.merlos.org \
CAUR_WEBSITE_BASE=/ npm run build
CAUR_WEBSITE_BASE=/ npm test
```

## Publish through GitHub Actions

`.github/workflows/website.yml` builds and publishes website/workflow changes
pushed to `main`. You can also select **Actions → Publish website → Run
workflow** on `main`. It runs `npm ci`, `npm run check`, `npm run build`, and
`npm test` before uploading `website/dist/` and deploying it with GitHub Pages.
Pull requests only run test CI, including root and project-path checks.

Before the first deployment:

1. In `merlos/caur`'s **Settings → Pages**, set the build source to
   **GitHub Actions**.
2. In **Settings → Environments → github-pages**, restrict deployments to
   `main` and set any required approvals.
3. In **Settings → Pages**, set the custom domain to `caur.merlos.org`,
   verify its DNS points to GitHub Pages, and enable **Enforce HTTPS** once
   available. GitHub Actions deployments use this setting, not a `CNAME` file.
   Leave the account-level `merlos.org` site unchanged.

Only the deployment job gets Pages write and OIDC permissions; no PAT or
package-signing credentials are required. Publication is serialized and skips
superseded commits. A failed build/check does not deploy. Inspect the Actions
logs and environment approvals if publication is blocked, then rerun on the
current `main` commit.

After deployment, visit `https://caur.merlos.org/` and
`https://caur.merlos.org/docs/` and check navigation and search. Live Pages
configuration and publication are not verified by local builds/tests.

This website's hosting configuration is independent of the verified HTTPS
custom-domain settings for **managed package repositories**.
