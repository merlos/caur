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

No upstream domain or GitHub identity is assumed. Optional hosting configuration:

```sh
CAUR_WEBSITE_URL=https://YOUR_ACCOUNT.github.io \
CAUR_WEBSITE_BASE=/caur/ npm run build
CAUR_WEBSITE_BASE=/caur/ npm test
```

Deploy `dist/` only after selecting and authorizing an actual host. This project
does not create resources or deploy automatically.
