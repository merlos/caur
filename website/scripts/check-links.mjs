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
for (const route of ['', 'docs/', 'docs/start/create/', 'docs/development/package/']) {
  if (!existsSync(resolve(root, route, 'index.html'))) failures.push(`Missing required page: ${route}`);
}
if (failures.length) {
  console.error(failures.join('\n'));
  process.exitCode = 1;
} else {
  console.log(`Checked ${checked} internal links/assets across ${pages.length} pages (base ${base}).`);
}
