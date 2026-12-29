import { existsSync, readFileSync, readdirSync, statSync } from 'node:fs';
import { resolve, relative } from 'node:path';

const root = resolve('dist');
const base = (process.env.CAUR_WEBSITE_BASE || '/').replace(/\/?$/, '/');
if (!existsSync(root)) throw new Error('Run npm run build before npm test.');

function walk(dir) {
  return readdirSync(dir).flatMap((name) => {
    const path = resolve(dir, name);
    return statSync(path).isDirectory() ? walk(path) : [path];
  });
}
const pages = walk(root).filter((path) => path.endsWith('.html'));
const failures = [];
let checked = 0;
for (const page of pages) {
  const html = readFileSync(page, 'utf8');
  const pagePath = relative(root, page).replaceAll('\\', '/').replace(/index\.html$/, '');
  const current = new URL(`${base}${pagePath}`, 'https://local.invalid');
  for (const match of html.matchAll(/\b(?:href|src)="([^"]+)"/g)) {
    const value = match[1].replaceAll('&amp;', '&');
    const target = new URL(value, current);
    if (target.origin !== current.origin) continue;
    if (!target.pathname.startsWith(base)) {
      failures.push(`${pagePath}: link escapes configured base: ${value}`);
      continue;
    }
    let file = resolve(root, decodeURIComponent(target.pathname.slice(base.length)));
    if (file !== root && !file.startsWith(`${root}/`)) {
      failures.push(`${pagePath}: unsafe path: ${value}`);
      continue;
    }
    if (existsSync(file) && statSync(file).isDirectory()) file = resolve(file, 'index.html');
    checked++;
    if (!existsSync(file)) {
      failures.push(`${pagePath}: missing target: ${value}`);
    } else if (target.hash && file.endsWith('.html')) {
      const content = readFileSync(file, 'utf8');
      const ids = [...content.matchAll(/\bid="([^"]+)"/g)].map((entry) => entry[1]);
      if (!ids.includes(decodeURIComponent(target.hash.slice(1)))) {
        failures.push(`${pagePath}: missing fragment: ${value}`);
      }
    }
  }
}
for (const route of ['', 'docs/', 'docs/start/get-started/', 'docs/start/install/', 'docs/start/source/', 'docs/start/create/', 'docs/packages/create/', 'docs/packages/ai/', 'docs/packages/check/', 'docs/packages/releases/', 'docs/development/package/']) {
  if (!existsSync(resolve(root, route, 'index.html'))) failures.push(`Missing required page: ${route}`);
}
const home = readFileSync(resolve(root, 'index.html'), 'utf8');
for (const text of [
  'Build Arch Linux packages.',
  'Publish your own pacman repository.',
  'caur is a command-line tool',
  'caur init',
  'caur package add github-user/project',
  'stable GitHub Releases',
  'then merge to publish',
  'pacman configuration once',
  'sudo pacman -S your-package',
]) {
  if (!home.includes(text)) failures.push(`Homepage missing explanation: ${text}`);
}
if (!/href="https:\/\/caur-repo\.merlos\.org">See it live\b/.test(home)) {
  failures.push('Homepage missing See it live link to the example repository.');
}
for (const text of ['Your rules.', 'caur add ', 'caur validate --build', '[hidden input]']) {
  if (home.includes(text)) failures.push(`Homepage contains outdated copy or example: ${text}`);
}
if (!home.includes(`href="${base}docs/start/get-started/">Get started`)) {
  failures.push('Homepage Get started CTA must link to the first-run walkthrough.');
}
const documentationContracts = [
  {
    route: 'docs/start/get-started/',
    texts: ['curl -fsSL https://caur-repo.merlos.org/setup.sh | bash', 'downloads and immediately executes code', 'less caur-setup.sh', 'bash caur-setup.sh', 'separate maintainer-controlled channel', 'stop on a mismatch', 'sudo pacman -Syu caur-repo/caur', 'caur doctor', 'caur init', 'caur package add github-user/project', 'publication workflow to succeed'],
    links: ['https://caur-repo.merlos.org/setup.sh', 'https://caur-repo.merlos.org/#manual-setup', `${base}docs/start/install/`, `${base}docs/start/source/`, `${base}docs/start/secure/`],
  },
  {
    route: 'docs/start/install/',
    texts: ['repository built with caur itself', 'curl -fsSL https://caur-repo.merlos.org/setup.sh | bash', 'downloads and immediately executes code', '--fail', '--silent', '--show-error', '--location', 'less caur-setup.sh', 'bash caur-setup.sh', 'RemoteFileSigLevel = Required TrustedOnly', 'Runtime tools', 'sudo pacman -Syu', 'templates, not the CLI'],
    links: ['https://caur-repo.merlos.org/setup.sh', 'https://caur-repo.merlos.org/#manual-setup', `${base}docs/start/source/#install-from-a-source-checkout`, `${base}docs/start/source/#build-from-a-release-archive`],
  },
  {
    route: 'docs/start/source/',
    texts: ['git clone https://github.com/merlos/caur.git', 'cargo install --path . --locked', 'Arch source bundle', 'not a binary package', 'sha256sum --check SHA256SUMS', 'makepkg -si', 'Do not run makepkg as root'],
    links: ['https://github.com/merlos/caur/releases/latest'],
  },
  {
    route: 'docs/packages/create/',
    texts: ['One output package', 'incomplete example', 'REPLACE_WITH_VERIFIED_SHA256', 'Each remote entry must directly reference', 'never handwritten', 'It is not a read-only lint command', 'Do not call a recipe “verified” based on static review alone'],
    links: [`${base}docs/packages/ai/`, `${base}docs/packages/add/`, `${base}docs/packages/publish/`],
  },
  {
    route: 'docs/packages/ai/',
    texts: ['Copy this prompt', 'Do not provide signing keys', 'Never fabricate checksums', 'Do not execute the recipe', 'No SKIP checksums', 'Use it as a reusable skill', 'Resolve every placeholder before import'],
    links: [`${base}skills/caur-package/SKILL.md`, `${base}docs/packages/create/`, `${base}docs/packages/releases/`],
  },
  {
    route: 'docs/packages/check/',
    texts: ['caur package check github-user/project --build', 'caur package check --directory packaging', 'Without it, success does not mean the package builds', 'The input remains unchanged', 'Nonzero exit'],
    links: [`${base}docs/packages/releases/`],
  },
  {
    route: 'docs/packages/releases/',
    texts: ['read-only repository permissions', 'future release download URL does not exist', 'separate publication job', 'not signed pacman binaries'],
    links: [`${base}examples/arch-release.yml`, `${base}examples/arch-release.py`, `${base}docs/packages/check/`],
  },
];
for (const { route, texts, links } of documentationContracts) {
  const path = resolve(root, route, 'index.html');
  if (!existsSync(path)) continue; // Missing routes are reported above.
  const html = readFileSync(path, 'utf8');
  const text = html.replace(/<[^>]*>/g, '').replace(/\s+/g, ' ');
  const current = new URL(`${base}${route}`, 'https://local.invalid');
  const targets = [...html.matchAll(/\bhref="([^"]+)"/g)].map((match) =>
    new URL(match[1].replaceAll('&amp;', '&'), current).href);
  for (const expected of texts) {
    if (!text.includes(expected)) failures.push(`${route}: missing documentation guidance: ${expected}`);
  }
  for (const href of links) {
    if (!targets.includes(new URL(href, current).href)) failures.push(`${route}: missing detailed guide link: ${href}`);
  }
}
const skillPath = resolve(root, 'skills/caur-package/SKILL.md');
if (!existsSync(skillPath)) {
  failures.push('Missing downloadable caur-package/SKILL.md.');
} else {
  const skill = readFileSync(skillPath, 'utf8');
  for (const expected of [
    'name: caur-package',
    'https://caur.merlos.org/docs/packages/create/',
    'one literal pkgname',
    'one literal pkgver',
    'Every remote entry directly uses',
    'Never use SKIP',
    'Do not source the recipe',
    'without explicit permission',
    'not ready for import',
    'passed, failed, skipped, or pending',
    '.github/workflows/arch-release.yml',
    'packaging/arch-release.py',
    'caur package check --directory PATH --build',
    'publish in a separate job',
  ]) {
    if (!skill.includes(expected)) failures.push(`Downloadable skill missing requirement: ${expected}`);
  }
}
if (failures.length) {
  console.error(failures.join('\n'));
  process.exitCode = 1;
} else {
  console.log(`Checked ${checked} internal links/assets across ${pages.length} pages (base ${base}).`);
}
