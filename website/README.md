# caur website

Astro marketing site at `/`, Starlight task guides at `/docs/`. This documents
**caur itself**; it is not a generated managed-repository package catalog.

Requires Node.js **22.23.4+** and npm.

```sh
npm ci
npm run dev
```

Validate and build:

```sh
npm run check
npm run build
npm test
npm run preview
```

Content: `src/content/docs/docs/`. Navigation: `astro.config.mjs`.
Marketing page: `src/pages/index.astro`. Styles: `src/styles/`.

Production hosting is `https://caur.merlos.org/`, from `merlos/caur`.
Build and test the production configuration locally:

```sh
CAUR_WEBSITE_URL=https://caur.merlos.org \
CAUR_WEBSITE_BASE=/ npm run build
CAUR_WEBSITE_BASE=/ npm test
```

## Automatic publication

`../.github/workflows/website.yml` runs on website/workflow changes pushed to
`main`, or **Actions → Publish website → Run workflow** on `main`. It installs
locked npm dependencies, checks Astro/TypeScript, builds, tests links/assets,
then uploads only `website/dist/` and deploys through GitHub Pages.
Deployment is serialized; superseded commits are skipped. Forks and pull
requests cannot deploy. Test CI still checks root and project-subpath hosting.

One-time GitHub setup:

1. In `merlos/caur`, open **Settings → Pages** and set the build source to
   **GitHub Actions**.
2. Under **Settings → Environments → github-pages**, restrict deployment
   branches to `main` and configure any required approvals.
3. In **Settings → Pages**, configure the custom domain as `caur.merlos.org`,
   verify its DNS points to GitHub Pages, and enable **Enforce HTTPS** once
   available. GitHub Actions deployments use this setting, not a `CNAME` file.
   Leave the account-level `merlos.org` site unchanged.
4. Merge the workflow and website changes to `main`, or run the workflow
   manually. Confirm the deployment and visit `https://caur.merlos.org/`
   and `https://caur.merlos.org/docs/`.

No PAT or package-signing credentials are needed. Deployment alone receives
Pages write and OIDC permissions through `GITHUB_TOKEN`. Local builds/tests
neither configure GitHub nor deploy; live configuration/publication remains
unverified until the workflow is run successfully.
