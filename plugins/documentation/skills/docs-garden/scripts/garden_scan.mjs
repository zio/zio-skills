#!/usr/bin/env node
// garden_scan.mjs — the deterministic half of docs-garden.
//
// Reads a Docusaurus docs tree and its sidebars.js, and prints the candidates that need no judgement
// to find: sidebar/index sync, broken internal links and anchors, missing frontmatter, version pins,
// plus two inventories the agent fact-checks later (diagrams, uncompiled code fences).
// It never writes a file. Node >= 18, no dependencies.
//
// Usage: node garden_scan.mjs [--root DIR] [--docs DIR] [--sidebars FILE] [--format json|md] [SCOPE ...]
//   --root      repo root (default: cwd)
//   --docs      docs folder, relative to root (default: docs)
//   --sidebars  sidebars file (default: first of docs/sidebars.js, website/sidebars.js, sidebars.js)
//   --format    md (default) or json
//   SCOPE       folders or .md files under the docs folder to report on (default: the whole docs folder).
//               The whole tree is always read, so links and sidebars resolve; only findings are scoped.
// Exit: 0 scan done (findings or not), 2 usage error.

import fs from 'node:fs';
import path from 'node:path';
import { createRequire } from 'node:module';

const args = process.argv.slice(2);
const opt = { root: process.cwd(), docs: 'docs', sidebars: null, format: 'md', scope: [] };
for (let i = 0; i < args.length; i++) {
  const a = args[i];
  if (a === '--help' || a === '-h') { usage(0); }
  else if (a === '--root') opt.root = path.resolve(args[++i] ?? usage(2));
  else if (a === '--docs') opt.docs = args[++i] ?? usage(2);
  else if (a === '--sidebars') opt.sidebars = args[++i] ?? usage(2);
  else if (a === '--format') opt.format = args[++i] ?? usage(2);
  else if (a.startsWith('--')) usage(2, `unknown option ${a}`);
  else opt.scope.push(a);
}
if (!['md', 'json'].includes(opt.format)) usage(2, `--format must be md or json`);

function usage(code, msg) {
  if (msg) console.error(`garden_scan: ${msg}`);
  const head = fs.readFileSync(new URL(import.meta.url), 'utf8').split('\n').slice(1, 16);
  (code ? console.error : console.log)(head.map((l) => l.replace(/^\/\/ ?/, '')).join('\n'));
  process.exit(code);
}

const docsAbs = path.resolve(opt.root, opt.docs);
if (!fs.existsSync(docsAbs)) usage(2, `docs folder not found: ${docsAbs}`);
const rel = (p) => path.relative(opt.root, p).split(path.sep).join('/');

// ---------- read every page ----------
const SKIP_DIRS = new Set(['node_modules', '.docusaurus', 'build', 'target']);
function walk(dir, out = []) {
  for (const e of fs.readdirSync(dir, { withFileTypes: true })) {
    if (e.isDirectory()) { if (!SKIP_DIRS.has(e.name) && !e.name.startsWith('.')) walk(path.join(dir, e.name), out); }
    else if (/\.mdx?$/.test(e.name)) out.push(path.join(dir, e.name));
  }
  return out;
}

function parseFrontmatter(text) {
  const m = text.match(/^---\r?\n([\s\S]*?)\r?\n---\r?\n/);
  if (!m) return { fm: {}, bodyStart: 0 };
  const fm = {};
  for (const line of m[1].split(/\r?\n/)) {
    const kv = line.match(/^([A-Za-z_][\w-]*):\s*(.*)$/);
    if (kv) fm[kv[1]] = kv[2].replace(/^['"]|['"]$/g, '').trim();
  }
  return { fm, bodyStart: m[0].split('\n').length - 1 };
}

// github-slugger, close enough for Docusaurus heading anchors.
function slug(s) {
  return s.trim().toLowerCase()
    .replace(/<[^>]+>/g, '').replace(/[`*~]/g, '').replace(/\[([^\]]*)\]\([^)]*\)/g, '$1')
    .replace(/[^\p{L}\p{N}\s_-]/gu, '').replace(/\s/g, '-');
}

const pages = new Map(); // abs path -> page
for (const file of walk(docsAbs)) {
  const text = fs.readFileSync(file, 'utf8');
  const lines = text.split(/\r?\n/);
  const { fm, bodyStart } = parseFrontmatter(text);
  // Docusaurus strips number prefixes ("01-intro") from every path segment of a doc id.
  const unprefix = (seg) => seg.replace(/^\d+\s*[-_.]+\s*(?=[^-_.\s])/, '');
  const dirRel = path.relative(docsAbs, path.dirname(file)).split(path.sep).filter(Boolean).map(unprefix).join('/');
  const base = fm.id || unprefix(path.basename(file).replace(/\.mdx?$/, ''));
  const id = (dirRel ? `${dirRel}/` : '') + base;
  // walk lines once, tracking fences
  const anchors = new Set();
  const links = []; const fences = [];
  let fence = null; const counts = {}; const fenced = new Set();
  lines.forEach((line, i) => {
    const f = line.match(/^\s*(```+|~~~+)\s*([^\s`]*)(.*)$/);
    if (f && !fence) { fence = { marker: f[1], lang: f[2], info: f[3].trim(), start: i + 1, body: [] }; fenced.add(i); return; }
    if (fence) {
      fenced.add(i);
      if (line.trim().startsWith(fence.marker) && line.trim().replace(/[`~]/g, '') === '') { fences.push({ ...fence, end: i + 1 }); fence = null; }
      else fence.body.push(line);
      return;
    }
    if (i < bodyStart) return;
    const h = line.match(/^#{1,6}\s+(.*?)\s*(\{#([\w-]+)\})?\s*$/);
    if (h) {
      const s = h[3] || slug(h[1]);
      counts[s] = (counts[s] ?? -1) + 1;
      anchors.add(counts[s] ? `${s}-${counts[s]}` : s);
    }
    for (const m of line.matchAll(/<[^>]*\bid=["']([\w-]+)["']/g)) anchors.add(m[1]);
    const noCode = line.replace(/`[^`]*`/g, '');
    for (const m of noCode.matchAll(/!?\[[^\]]*\]\(\s*<?((?:[^()\s>]|\([^()\s]*\))+)>?(?:\s+"[^"]*")?\s*\)/g)) links.push({ line: i + 1, target: m[1] });
    for (const m of noCode.matchAll(/\b(?:src|href)=["']([^"'{}]+)["']/g)) links.push({ line: i + 1, target: m[1] });
    for (const m of noCode.matchAll(/require\(\s*['"](\.[^'"]+)['"]\s*\)/g)) links.push({ line: i + 1, target: m[1] });
  });
  pages.set(file, { file, rel: rel(file), id, fm, lines, links, fences, anchors, fenced });
}
const byId = new Map([...pages.values()].map((p) => [p.id, p]));

// ---------- scope ----------
const scopeAbs = opt.scope.length ? opt.scope.map((s) => path.resolve(opt.root, s)) : [docsAbs];
for (const s of scopeAbs) {
  if (!fs.existsSync(s)) usage(2, `scope not found: ${rel(s)}`);
  if (s !== docsAbs && !s.startsWith(docsAbs + path.sep)) usage(2, `scope is outside the docs folder ${rel(docsAbs)}: ${rel(s)}`);
}
const inScope = (file) => scopeAbs.some((s) => file === s || file.startsWith(s + path.sep));
const scoped = [...pages.values()].filter((p) => inScope(p.file));

const findings = [];
const add = (check, page, line, detail, extra = {}) => findings.push({ check, file: page ? page.rel : null, line, detail, ...extra });

// ---------- sidebars ----------
const sidebarCandidates = opt.sidebars ? [opt.sidebars] : [`${opt.docs}/sidebars.js`, 'website/sidebars.js', 'sidebars.js'];
const sidebarFile = sidebarCandidates.map((s) => path.resolve(opt.root, s)).find((s) => fs.existsSync(s));
const membership = new Map(); // id -> Set(sidebar names), explicit entries only
const autoMembership = new Map(); // id -> Set(sidebar names) via autogenerated
const refMembership = new Map(); // id -> Set(sidebar names) via { type: 'ref' }: a link only, no association
const sidebarMissing = []; const sidebarHrefs = [];
if (sidebarFile) {
  let sidebars;
  // A sidebars file may require modules the site generates at build time (zio/zio's
  // ./ecosystem-sidebar, ./per-project-sidebars). Stand in an empty array for a missing relative
  // require of the sidebars file itself (it spreads into an array or an object alike) and say so.
  const req = createRequire(import.meta.url);
  const Module = req('node:module');
  const origLoad = Module._load; const stubbed = [];
  Module._load = function (request, parent, isMain) {
    try { return origLoad.call(this, request, parent, isMain); }
    catch (e) {
      if (e.code === 'MODULE_NOT_FOUND' && request.startsWith('.') && parent?.filename === sidebarFile) { stubbed.push(request); return []; }
      throw e;
    }
  };
  try { sidebars = req(sidebarFile); sidebars = sidebars.default ?? sidebars; }
  catch (e) { add('sidebar-unreadable', null, null, `${rel(sidebarFile)} could not be loaded: ${e.message.split('\n')[0]}`); }
  finally { Module._load = origLoad; }
  if (stubbed.length) add('sidebar-partial', null, null, `${rel(sidebarFile)} requires ${stubbed.join(', ')}, missing from the checkout (generated at build time?); read as empty, so a page listed only there shows as not-in-sidebar`, { sidebarFile: rel(sidebarFile) });
  const note = (map, id, sb) => { if (!map.has(id)) map.set(id, new Set()); map.get(id).add(sb); };
  const visit = (item, sb) => {
    if (typeof item === 'string') { note(membership, item, sb); if (!byId.has(item)) sidebarMissing.push({ id: item, sb }); return; }
    if (!item || typeof item !== 'object') return;
    if (Array.isArray(item)) { item.forEach((x) => visit(x, sb)); return; }
    if ((item.type === 'doc' || item.type === 'ref') && item.id) {
      note(item.type === 'doc' ? membership : refMembership, item.id, sb);
      if (!byId.has(item.id)) sidebarMissing.push({ id: item.id, sb });
    }
    if (item.type === 'link' && item.href && !/^[a-z]+:/i.test(item.href)) sidebarHrefs.push({ href: item.href, label: item.label, sb });
    if (item.type === 'autogenerated') {
      const dir = (item.dirName || '.').replace(/^\.\/?/, '');
      for (const p of pages.values()) if (!dir || p.id.startsWith(dir + '/')) note(autoMembership, p.id, sb);
    }
    if (item.link?.type === 'doc' && item.link.id) { note(membership, item.link.id, sb); if (!byId.has(item.link.id)) sidebarMissing.push({ id: item.link.id, sb }); }
    if (item.items) visit(item.items, sb);
    if (!item.type && !item.items) for (const [label, sub] of Object.entries(item)) visit(sub, sb); // { "Label": [...] } shorthand
  };
  if (sidebars) for (const [sb, items] of Object.entries(sidebars)) visit(items, sb);
  for (const { id, sb } of sidebarMissing) add('sidebar-missing-file', null, null, `sidebar "${sb}" lists doc id "${id}", but no page has that id`, { sidebarFile: rel(sidebarFile) });
  for (const { href, label, sb } of sidebarHrefs) add('sidebar-internal-href', null, null, `sidebar "${sb}" item "${label}" is a link to "${href}" inside the site; a doc item keeps the reader in this sidebar`, { sidebarFile: rel(sidebarFile) });
  if (sidebars) for (const p of scoped) {
    if (p.fm.draft === 'true' || p.fm.unlisted === 'true') continue;
    const ex = membership.get(p.id); const auto = autoMembership.get(p.id); const ref = refMembership.get(p.id);
    if (!ex && !auto && ref) add('only-ref', p, 1, `doc id "${p.id}" is linked from sidebars ${[...ref].join(', ')} only as type 'ref', so it belongs to no sidebar and opens without one`);
    else if (!ex && !auto) add('not-in-sidebar', p, 1, `doc id "${p.id}" is in no sidebar`);
    else if (!ex && auto) add('only-autogenerated', p, 1, `doc id "${p.id}" appears only through an autogenerated sidebar (${[...auto].join(', ')}), not in a curated one`);
    if (ex && ex.size > 1) add('in-several-sidebars', p, 1, `doc id "${p.id}" is listed in sidebars ${[...ex].join(', ')}; Docusaurus shows a doc with one sidebar, so the entry in the other one jumps the reader into it`);
  }
} else {
  add('no-sidebar', null, null, `no sidebars file found (tried ${sidebarCandidates.join(', ')})`);
}

// ---------- links and anchors ----------
const staticDirs = ['website/static', 'static', `${opt.docs}/static`].map((d) => path.resolve(opt.root, d));
function resolveTarget(page, target) {
  const [p, hash] = target.split('#');
  if (!p) return { page, hash, ok: true };
  const cands = [];
  if (p.startsWith('/')) {
    const q = p.replace(/^\/+/, '');
    for (const s of staticDirs) cands.push(path.join(s, q));
    cands.push(path.join(docsAbs, q), path.join(docsAbs, q + '.md'), path.join(docsAbs, q + '.mdx'), path.join(docsAbs, q, 'index.md'));
  } else {
    let decoded = p;
    try { decoded = decodeURI(p); } catch { /* a lone % is a literal character */ }
    const a = path.resolve(path.dirname(page.file), decoded);
    cands.push(a, a + '.md', a + '.mdx', path.join(a, 'index.md'));
  }
  // a URL path may name a doc id rather than a file (id from frontmatter)
  const viaId = p.startsWith('/') ? byId.get(p.replace(/^\/+|\/+$/g, '')) : byId.get(path.relative(docsAbs, path.resolve(path.dirname(page.file), p)).split(path.sep).join('/').replace(/\.mdx?$/, ''));
  const hit = cands.find((c) => fs.existsSync(c) && fs.statSync(c).isFile());
  return { page: viaId || (hit && pages.get(hit)) || null, file: hit, hash, ok: !!(hit || viaId), absolute: p.startsWith('/') };
}
const external = [];
for (const p of scoped) {
  for (const { line, target } of p.links) {
    if (/^(mailto:|tel:|data:)/i.test(target)) continue;
    if (/^(https?:)?\/\//i.test(target)) { external.push({ file: p.rel, line, url: target }); continue; }
    if (/^[a-z]+:/i.test(target)) continue;
    const r = resolveTarget(p, target);
    if (!r.ok) add(r.absolute ? 'unresolved-absolute-link' : 'broken-link', p, line, `link target "${target}" does not resolve${r.absolute ? ' (absolute path: check the site\'s routeBasePath before fixing)' : ''}`);
    else if (r.hash && r.page && !r.page.anchors.has(r.hash)) add('broken-anchor', p, line, `"#${r.hash}" is not a heading anchor of ${r.page.rel} (slug computed like github-slugger; confirm before fixing)`);
  }
}

// ---------- category index pages ----------
for (const p of scoped) {
  if (!/(^|\/)index$/.test(p.id) && path.basename(p.file) !== 'index.md') continue;
  const dir = path.dirname(p.file);
  const siblings = [...pages.values()].filter((q) => q !== p && (path.dirname(q.file) === dir || (path.dirname(path.dirname(q.file)) === dir && path.basename(q.file) === 'index.md')));
  if (!siblings.length) continue;
  const linked = new Set(p.links.map(({ target }) => resolveTarget(p, target).page).filter(Boolean));
  const listed = siblings.filter((q) => linked.has(q));
  if (!listed.length) continue; // not a listing page
  const missing = siblings.filter((q) => !linked.has(q));
  if (missing.length) add('index-missing-child', p, 1, `index links ${listed.length} of ${siblings.length} pages in its folder; not linked: ${missing.map((q) => q.rel).join(', ')}`);
}

// ---------- frontmatter ----------
for (const p of scoped) {
  const miss = ['title', 'description', 'keywords'].filter((k) => !p.fm[k] && !(k === 'keywords' && p.lines.some((l) => /^keywords:\s*$/.test(l))));
  if (miss.length) add('frontmatter-missing', p, 1, `frontmatter has no ${miss.join(', ')}`);
}

// ---------- version pins ----------
const PIN_RE = /%%?%?\s*"(\d+\.\d+[^"]*)"/g;
const DEP_RE = /(?:using\s+(?:dep|lib)\s+["']?|ivy["']|\$ivy\.`)[\w.-]+::?[\w.-]+::?(\d+\.\d+[^\s"'`]*)/g;
const PRE_RE = /\b\d+\.\d+\.\d+-(?:RC|M|alpha|beta)[\w.]*\b/gi;
for (const p of scoped) {
  p.lines.forEach((line, i) => {
    const seen = new Set();
    for (const m of [...line.matchAll(PIN_RE), ...line.matchAll(DEP_RE)]) {
      if (!seen.has(m[1])) add('version-pin', p, i + 1, `literal version "${m[1]}" in: ${line.trim()}`);
      seen.add(m[1]);
    }
    for (const m of line.matchAll(PRE_RE)) {
      if (!seen.has(m[0])) add('version-pin', p, i + 1, `pre-release version "${m[0]}" in: ${line.trim()}`);
      seen.add(m[0]);
    }
    const g8 = line.match(/sbt new ([\w.-]+\/[\w.-]+\.g8)/);
    if (g8) add('template-pin', p, i + 1, `the page sends readers to the template ${g8[1]}; its pinned versions live in that template repo`);
  });
}

// ---------- inventories for the fact-check step ----------
const BOX = /[─│┌┐└┘├┤┬┴┼═║╔╗╚╝▶◀►◄→←↑↓]|\+--|-->|<--|\|\s+\|/;
const inventory = [];
for (const p of scoped) {
  for (const f of p.fences) {
    const lang = f.lang.toLowerCase();
    if (lang === 'mermaid') inventory.push({ kind: 'diagram', file: p.rel, line: f.start, detail: 'mermaid diagram' });
    else if ((!lang || lang === 'text' || lang === 'txt' || lang === 'ascii') && f.body.filter((l) => BOX.test(l)).length >= 2) inventory.push({ kind: 'diagram', file: p.rel, line: f.start, detail: `ASCII diagram, lines ${f.start}-${f.end}` });
    else if (lang === 'scala' && !/mdoc/.test(f.info)) inventory.push({ kind: 'uncompiled-code', file: p.rel, line: f.start, detail: `plain \`\`\`scala fence (not compiled by mdoc), lines ${f.start}-${f.end}` });
  }
  p.lines.forEach((raw, i) => {
    if (p.fenced.has(i)) return;
    const l = raw.replace(/`[^`]*`/g, '');
    const m = l.match(/(?:!\[[^\]]*\]\(([^)]+\.(?:svg|png|jpe?g|gif))\)|(?:src|light|dark)\s*[:=]\s*\{?\s*(?:useBaseUrl\()?["']([^"']+\.(?:svg|png|jpe?g|gif))["'])/i);
    if (m) {
      const img = m[1] || m[2];
      inventory.push({ kind: 'diagram', file: p.rel, line: i + 1, detail: `image ${img}` });
      const seen = findings.some((f) => f.file === p.rel && f.line === i + 1);
      if (!seen && !/^https?:/i.test(img) && !resolveTarget(p, img).ok) add('missing-image', p, i + 1, `image "${img}" does not resolve to a file`);
    }
    if (/^import\s+\w+\s+from\s+['"].*\.(jsx|tsx|js)['"]/.test(l)) inventory.push({ kind: 'diagram', file: p.rel, line: i + 1, detail: `component ${l.trim()}` });
  });
}

// ---------- output ----------
const summary = { root: opt.root, docs: rel(docsAbs), sidebars: sidebarFile ? rel(sidebarFile) : null, scope: scopeAbs.map(rel), pages: scoped.length, findings: findings.length, external: external.length, inventory: inventory.length };
if (opt.format === 'json') {
  console.log(JSON.stringify({ summary, findings, external, inventory }, null, 2));
} else {
  const out = [];
  out.push(`# garden_scan: ${summary.scope.join(', ')}`, '');
  out.push(`Pages in scope: ${summary.pages}. Sidebars: ${summary.sidebars ?? 'none found'}. Candidates: ${findings.length}. External links: ${external.length}. Inventory items: ${inventory.length}.`, '');
  out.push('These are candidates, not findings: confirm each one before it goes into the report.', '');
  const groups = {};
  for (const f of findings) (groups[f.check] ??= []).push(f);
  for (const [check, fs_] of Object.entries(groups)) {
    out.push(`## ${check} (${fs_.length})`, '');
    for (const f of fs_) out.push(`- ${f.file ? `${f.file}${f.line ? ':' + f.line : ''}` : f.sidebarFile ?? ''} — ${f.detail}`);
    out.push('');
  }
  if (inventory.length) {
    out.push(`## inventory for the fact-check step (${inventory.length})`, '');
    for (const v of inventory) out.push(`- [${v.kind}] ${v.file}:${v.line} — ${v.detail}`);
    out.push('');
  }
  if (external.length) {
    out.push(`## external links (${external.length}), not checked`, '');
    for (const e of external) out.push(`- ${e.file}:${e.line} — ${e.url}`);
    out.push('');
  }
  console.log(out.join('\n'));
}
