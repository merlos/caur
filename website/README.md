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

Production hosting is `https://merlos.org/caur/`, from `merlos/caur`.
Build and test the production configuration locally:

```sh
CAUR_WEBSITE_URL=https://merlos.org \
CAUR_WEBSITE_BASE=/caur/ npm run build
CAUR_WEBSITE_BASE=/caur/ npm test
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
3. Ensure the existing account-level Pages site owns and serves `merlos.org`.
   The project inherits that domain at `/caur/`; do not add a `CNAME` here or
   configure this project to take over the domain root.
4. Merge the workflow and website changes to `main`, or run the workflow
   manually. Confirm the deployment and visit `https://merlos.org/caur/`
   and `https://merlos.org/caur/docs/`.

No PAT or package-signing credentials are needed. Deployment alone receives
Pages write and OIDC permissions through `GITHUB_TOKEN`. Local builds/tests
neither configure GitHub nor deploy; live configuration/publication remains
unverified until the workflow is run successfully.
