import { defineConfig } from 'astro/config';
import starlight from '@astrojs/starlight';

// Hosting is configured explicitly by local env or the publication workflow.
export default defineConfig({
  site: process.env.CAUR_WEBSITE_URL || undefined,
  base: process.env.CAUR_WEBSITE_BASE || '/',
  trailingSlash: 'always',
  integrations: [
    starlight({
      title: 'caur docs',
      favicon: '/favicon.svg',
      description: 'Task-oriented guides for maintaining signed Arch Linux repositories.',
      logo: { src: './src/assets/logo.svg', replacesTitle: false },
      social: [
        { icon: 'github', label: 'GitHub', href: 'https://github.com/merlos/caur' },
      ],
      customCss: ['./src/styles/docs.css'],
      components: { SiteTitle: './src/components/DocsTitle.astro' },
      sidebar: [
        { label: 'Start here', items: [
          { label: 'Get started', slug: 'docs/start/get-started' },
          { label: 'All guides', slug: 'docs' },
          { label: 'Install caur', slug: 'docs/start/install' },
          { label: 'Install from source or a release archive', slug: 'docs/start/source' },
          { label: 'Create a repository', slug: 'docs/start/create' },
          { label: 'Secure GitHub settings', slug: 'docs/start/secure' },
        ] },
        { label: 'Prepare packages', items: [
          { label: 'Create a caur-compatible package', slug: 'docs/packages/create' },
          { label: 'Check package compatibility', slug: 'docs/packages/check' },
          { label: 'Publish a compatible release', slug: 'docs/packages/releases' },
          { label: 'Package-writing prompt & skill', slug: 'docs/packages/ai' },
        ] },
        { label: 'Manage packages', items: [
          { label: 'Add your first package', slug: 'docs/packages/add' },
          { label: 'Check for updates', slug: 'docs/packages/update' },
          { label: 'Validate & publish changes', slug: 'docs/packages/publish' },
          { label: 'Disable or purge a package', slug: 'docs/packages/remove' },
        ] },
        { label: 'Operate your repository', items: [
          { label: 'Help users install packages', slug: 'docs/operations/consumers' },
          { label: 'Change settings & appearance', slug: 'docs/operations/configure' },
          { label: 'Rotate keys & credentials', slug: 'docs/operations/credentials' },
          { label: 'Recover from failures', slug: 'docs/operations/recover' },
          { label: 'Upgrade repository templates', slug: 'docs/operations/upgrade' },
          { label: 'Run without prompts', slug: 'docs/operations/unattended' },
        ] },
        { label: 'Reference', items: [
          { label: 'Commands', slug: 'docs/reference/commands' },
          { label: 'Security & current limitations', slug: 'docs/reference/status' },
        ] },
        { label: 'Develop caur itself', items: [
          { label: 'Build & test the CLI', slug: 'docs/development/build' },
          { label: 'Template change history', slug: 'docs/development/template-history' },
          { label: 'Package & release caur', slug: 'docs/development/package' },
          { label: 'Work on this website', slug: 'docs/development/website' },
        ] },
      ],
    }),
  ],
});
