'use strict';
const http = require('node:http'), fs = require('node:fs'), path = require('node:path'), crypto = require('node:crypto');
const { open } = require('./lib/db'), A = require('./lib/affiliate'), { legalCheck } = require('./lib/legal-check');

const env = process.env, PORT = +env.PORT || 3000, CURRENCY = env.CURRENCY || 'USD', MAX_AGE = +env.PRICE_MAX_AGE_DAYS || 7;
const SITE = (env.SITE_URL || (env.RAILWAY_PUBLIC_DOMAIN ? 'https://' + env.RAILWAY_PUBLIC_DOMAIN : `http://localhost:${PORT}`)).replace(/\/$/, ''), PASS = env.ADMIN_PASSWORD || '';
const SECRET = crypto.createHash('sha256').update('sd-session:' + PASS + (env.SESSION_SECRET || '')).digest();
const q = open(env.DB_FILE || path.join(env.DATA_DIR || path.join(__dirname, 'data'), 'scent-district.db'));
const PUB = path.join(__dirname, 'public'), TYPES = { '.html': 'text/html', '.js': 'text/javascript', '.css': 'text/css', '.svg': 'image/svg+xml' };
const asset = f => globalThis.SD_FILES?.[f] ?? fs.readFileSync(path.join(PUB, f), 'utf8'); // SD_FILES is set by the one-file build
const today = () => new Date().toISOString().slice(0, 10);
const esc = s => String(s ?? '').replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' })[c]);
const HEAD = { 'X-Content-Type-Options': 'nosniff', 'X-Frame-Options': 'DENY', 'Referrer-Policy': 'strict-origin-when-cross-origin',
  'Content-Security-Policy': "default-src 'self'; img-src 'self' https: data:; style-src 'self' 'unsafe-inline' https://fonts.googleapis.com; font-src https://fonts.gstatic.com; script-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'self'",
  ...(SITE.startsWith('https') ? { 'Strict-Transport-Security': 'max-age=31536000' } : {}) };

class Bad extends Error { constructor(msg, code = 400) { super(msg); this.code = code; } }
const send = (res, code, body, type = 'application/json', extra = {}) => { res.writeHead(code, { ...HEAD, 'Content-Type': type + '; charset=utf-8', ...extra }); res.end(type === 'application/json' ? JSON.stringify(body) : body); };

/* ---------- helpers ---------- */
const ip = req => (env.RAILWAY_ENVIRONMENT_ID && req.headers['x-real-ip']) || (env.TRUST_PROXY === '1' && String(req.headers['x-forwarded-for'] || '').split(',').pop().trim()) || req.socket.remoteAddress || '';
const hits = new Map();
setInterval(() => { const n = Date.now(); for (const [k, v] of hits) if (v.until < n) hits.delete(k); }, 60000).unref();
function limit(key, max, seconds) {
  const n = Date.now(); let h = hits.get(key);
  if (!h || h.until < n) hits.set(key, h = { count: 0, until: n + seconds * 1000 });
  if (++h.count > max) throw new Bad('Too many requests. Wait a few minutes and try again.', 429);
}
async function json(req, max = 100_000) {
  if (!/^application\/json/.test(req.headers['content-type'] || '')) throw new Bad('Expected JSON', 415);
  const parts = []; let n = 0;
  for await (const c of req) { n += c.length; if (n > max) throw new Bad('File is too large', 413); parts.push(c); }
  try { const v = JSON.parse(Buffer.concat(parts)); if (v && typeof v === 'object' && !Array.isArray(v)) return v; } catch {}
  throw new Bad('Unreadable request');
}
const same = (a, b) => { const h = x => crypto.createHash('sha256').update(String(x)).digest(); return crypto.timingSafeEqual(h(a), h(b)); };
const sign = v => v + '.' + crypto.createHmac('sha256', SECRET).update(v).digest('base64url');
function signedIn(req) {
  const c = /(?:^|;\s*)sd=([^;]+)/.exec(req.headers.cookie || '');
  if (!PASS || !c) return false;
  const v = c[1].split('.')[0]; return same(c[1], sign(v)) && +v > Date.now();
}
const BOT = /bot|crawl|spider|slurp|preview|facebookexternal|headless|curl|wget|python|monitor/i;
// Visitor code changes daily and cannot be turned back into an IP address.
let salt = { day: '', v: '' };
function visitor(req) { if (salt.day !== today()) salt = { day: today(), v: crypto.randomBytes(16).toString('hex') }; return crypto.createHash('sha256').update(salt.v + ip(req) + (req.headers['user-agent'] || '')).digest('hex').slice(0, 16); }

/* ---------- storefront ---------- */
function catalog() {
  const rets = q.all('SELECT id,slug,name,domain,verified_on,verified_source,authorization_note,data_ok FROM retailers WHERE verified=1 AND active=1').map(({ data_ok, ...r }) => { const paid = !!A.activeProgram(q, r.id); return { ...r, paid, prices: paid || !!data_ok }; });
  const by = Object.fromEntries(rets.map(r => [r.id, r]));
  const group = (rows, k) => rows.reduce((m, r) => ((m[r[k]] ||= []).push(r), m), {});
  const offers = group(q.all('SELECT * FROM offers WHERE active=1 ORDER BY price_cents').filter(o => by[o.retailer_id]), 'fragrance_id');
  const clicks = Object.fromEntries(q.all("SELECT fragrance_id f, COUNT(*) n FROM clicks WHERE bot=0 AND created_at>=datetime('now','-7 days') GROUP BY 1").map(r => [r.f, r.n]));
  const reviews = group(q.all("SELECT fragrance_id,author,rating,longevity,projection,body,connection,date(created_at) date FROM reviews WHERE status='approved' ORDER BY id DESC"), 'fragrance_id');
  const avg = (a, k) => { const v = a.map(x => x[k]).filter(Boolean); return v.length ? +(v.reduce((s, x) => s + x, 0) / v.length).toFixed(1) : null; };
  const fragrances = q.all('SELECT * FROM fragrances WHERE published=1 ORDER BY featured DESC,id').filter(f => offers[f.id]).map(f => {
    const rv = reviews[f.id] || [];
    return { slug: f.slug, name: f.name, brand: f.brand, concentration: f.concentration, gender: f.gender, segment: f.segment, families: JSON.parse(f.families), notes: JSON.parse(f.notes), notes_source: f.notes_source,
      featured: !!f.featured, clicks7: clicks[f.id] || 0, reviews: { count: rv.length, avg: avg(rv, 'rating'), longevity: avg(rv, 'longevity'), projection: avg(rv, 'projection'), items: rv.slice(0, 20).map(({ fragrance_id, ...r }) => r) },
      offers: offers[f.id].map(o => ({ id: o.id, retailer: by[o.retailer_id].slug, size: o.size, price: o.price_cents === null || !by[o.retailer_id].prices ? null : o.price_cents / 100, currency: o.currency, availability: by[o.retailer_id].prices ? o.availability : 'unknown', url: o.url, image: by[o.retailer_id].prices ? o.image_url : null, checked: o.checked_on })) };
  });
  const used = new Set(fragrances.flatMap(f => f.offers.map(o => o.retailer)));
  return { fragrances, retailers: rets.filter(r => used.has(r.slug)).map(({ id, ...r }) => r), price_max_age_days: MAX_AGE, contact: env.CONTACT_EMAIL || '' };
}
function go(req, res, id, u) {
  const o = q.get('SELECT o.*, r.domain FROM offers o JOIN retailers r ON r.id=o.retailer_id JOIN fragrances f ON f.id=o.fragrance_id WHERE o.id=? AND o.active=1 AND r.active=1 AND r.verified=1 AND f.published=1', id);
  if (!o || !A.onDomain(o.url, o.domain)) throw new Bad('This listing is no longer available', 404);
  const p = A.activeProgram(q, o.retailer_id), click = crypto.randomBytes(12).toString('hex'), ua = req.headers['user-agent'] || '';
  const bot = !ua || BOT.test(ua) || req.headers['sec-purpose'] || req.method === 'HEAD' ? 1 : 0;
  q.run('INSERT INTO clicks(id,offer_id,retailer_id,fragrance_id,network_id,paid,bot,visitor,page) VALUES(?,?,?,?,?,?,?,?,?)', click, o.id, o.retailer_id, o.fragrance_id, p ? p.nid : null, p ? 1 : 0, bot, visitor(req), (u.searchParams.get('from') || '').slice(0, 100));
  res.writeHead(302, { ...HEAD, Location: p ? A.trackedLink(p, o.url, click) : o.url, 'Cache-Control': 'no-store', 'X-Robots-Tag': 'noindex, nofollow' }); res.end();
}
const shell = asset('index.html');
function page(res, url) {
  let title = 'Scent District | Compare real fragrance retailers', desc = 'Discover colognes and perfumes, compare verified retailer listings and buy from the store itself.', code = 200;
  const m = /^\/f\/([a-z0-9-]+)$/.exec(url);
  if (m) {
    const f = q.get('SELECT name,brand,concentration FROM fragrances WHERE slug=? AND published=1', m[1]);
    if (f) { title = `${f.brand} ${f.name}${f.concentration ? ' ' + f.concentration : ''} | Scent District`; desc = `Notes, sizes and retailer prices for ${f.brand} ${f.name}.`; } else code = 404;
  } else if (!['/', '/shop', '/find', '/compare', '/about', '/privacy', '/terms'].includes(url)) code = 404;
  send(res, code, shell.replace(/<title>.*?<\/title>/, () => `<title>${esc(title)}</title><meta name="description" content="${esc(desc)}"><link rel="canonical" href="${esc(SITE + url)}">`), 'text/html');
}
async function addReview(req) {
  limit('review:' + ip(req), 5, 3600);
  const b = await json(req), f = q.get('SELECT id FROM fragrances WHERE slug=? AND published=1', String(b.slug || ''));
  if (b.website) return { ok: true }; // hidden field that only bots fill in
  if (!f) throw new Bad('Fragrance not found', 404);
  const n = (v, need) => { if ((v === '' || v == null) && !need) return null; v = +v; if (!Number.isInteger(v) || v < 1 || v > 5) throw new Bad('Choose a rating from 1 to 5'); return v; };
  const author = String(b.author || '').trim().slice(0, 40); if (!author) throw new Bad('Add a display name');
  if (b.used !== 'on') throw new Bad('Confirm that you have used this fragrance');
  q.run('INSERT INTO reviews(fragrance_id,author,rating,longevity,projection,body,connection) VALUES(?,?,?,?,?,?,?)', f.id, author, n(b.rating, true), n(b.longevity), n(b.projection), String(b.body || '').trim().slice(0, 1500), String(b.connection || '').trim().slice(0, 120));
  return { ok: true };
}

/* ---------- dashboard ---------- */
function stats(days) {
  const since = `-${days} days`, C = "created_at>=datetime('now',?) AND bot=0", V = "v.occurred_at>=datetime('now',?)";
  const money = "SUM(v.status!='reversed') sales, SUM(CASE WHEN v.status='approved' THEN v.commission_cents ELSE 0 END) approved, SUM(CASE WHEN v.status='pending' THEN v.commission_cents ELSE 0 END) pending, SUM(CASE WHEN v.status!='reversed' THEN v.sale_cents ELSE 0 END) revenue";
  const merge = (list, conv) => { const m = Object.fromEntries(conv.map(c => [c.id, c])); return list.map(x => ({ ...x, sales: 0, approved: 0, pending: 0, revenue: 0, ...m[x.id] })); };
  const t = q.get(`SELECT COUNT(*) clicks, COUNT(DISTINCT visitor) visitors, COALESCE(SUM(paid),0) paid FROM clicks WHERE ${C}`, since);
  const m = q.get(`SELECT ${money}, SUM(v.status='reversed') reversed, SUM(v.click_id IS NULL) unmatched FROM conversions v WHERE ${V}`, since);
  return { days, currency: CURRENCY, ...t, ...Object.fromEntries(Object.entries(m).map(([k, v]) => [k, v || 0])),
    bots: q.get("SELECT COUNT(*) n FROM clicks WHERE created_at>=datetime('now',?) AND bot=1", since).n,
    daily: q.all(`SELECT date(created_at) d, COUNT(*) n FROM clicks WHERE ${C} GROUP BY 1`, since),
    retailers: merge(q.all(`SELECT r.id,r.name,(SELECT COUNT(*) FROM clicks c WHERE c.retailer_id=r.id AND ${C}) clicks FROM retailers r WHERE r.active=1`, since),
      q.all(`SELECT c.retailer_id id, ${money} FROM conversions v JOIN clicks c ON c.id=v.click_id WHERE ${V} GROUP BY 1`, since)).sort((a, b) => b.sales - a.sales || b.clicks - a.clicks),
    fragrances: merge(q.all(`SELECT f.id,f.brand||' '||f.name name,COUNT(c.id) clicks FROM fragrances f JOIN clicks c ON c.fragrance_id=f.id WHERE c.created_at>=datetime('now',?) AND c.bot=0 GROUP BY 1`, since),
      q.all(`SELECT c.fragrance_id id, ${money} FROM conversions v JOIN clicks c ON c.id=v.click_id WHERE ${V} GROUP BY 1`, since)).sort((a, b) => b.sales - a.sales || b.clicks - a.clicks).slice(0, 10) };
}
const str = (v, max = 300) => String(v ?? '').trim().slice(0, max);
const list = v => (Array.isArray(v) ? v : String(v || '').split(',')).map(x => str(x, 60)).filter(Boolean);
const FAMILIES = ['fresh', 'woody', 'sweet', 'spicy', 'oud', 'aquatic', 'floral'];
const oneOf = (v, a) => (a.includes(v) ? v : null);
const need = (row, what) => { if (!row) throw new Bad(what + ' not found', 404); return row; };

const admin = {
  'GET stats': (b, u) => stats(Math.min(Math.max(+u.searchParams.get('days') || 30, 1), 365)),
  'GET legal': () => legalCheck(q, { shell, terms: asset('app.js'), contact: env.CONTACT_EMAIL || '', site: SITE, maxAge: MAX_AGE }),
  'GET setup': () => ({ site: SITE, currency: CURRENCY, networks: q.all('SELECT * FROM networks ORDER BY name'), retailers: q.all('SELECT * FROM retailers ORDER BY name').map(r => ({ ...r, live: !!A.activeProgram(q, r.id) })),
    programs: q.all('SELECT p.*,r.name retailer,n.name network FROM programs p JOIN retailers r ON r.id=p.retailer_id JOIN networks n ON n.id=p.network_id ORDER BY r.name') }),
  'GET fragrances': () => q.all('SELECT f.*,(SELECT COUNT(*) FROM offers o WHERE o.fragrance_id=f.id AND o.active=1) offers,(SELECT MIN(checked_on) FROM offers o WHERE o.fragrance_id=f.id AND o.active=1) checked FROM fragrances f ORDER BY published,id DESC LIMIT 500').map(f => ({ ...f, families: JSON.parse(f.families), notes: JSON.parse(f.notes) })),
  'GET offers': () => q.all('SELECT o.*,f.brand||\' \'||f.name fragrance,r.name retailer FROM offers o JOIN fragrances f ON f.id=o.fragrance_id JOIN retailers r ON r.id=o.retailer_id ORDER BY o.checked_on,f.brand LIMIT 1000'),
  'GET reviews': () => q.all("SELECT v.*,f.brand||' '||f.name fragrance FROM reviews v JOIN fragrances f ON f.id=v.fragrance_id ORDER BY v.status='pending' DESC,v.id DESC LIMIT 200"),
  'POST networks': b => {
    const t = str(b.link_template, 600); if (!/^https:\/\//.test(t) || !/\{url(_raw)?\}/.test(t) || !t.includes('{click_id}')) throw new Bad('The link template must start with https:// and contain {click_id} and {url}');
    const name = str(b.name, 80); if (!name) throw new Bad('Add a network name');
    if (b.id) q.run('UPDATE networks SET name=?,affiliate_id=?,link_template=? WHERE id=?', name, str(b.affiliate_id, 100), t, +b.id);
    else q.run('INSERT INTO networks(name,affiliate_id,link_template,postback_token) VALUES(?,?,?,?)', name, str(b.affiliate_id, 100), t, crypto.randomBytes(24).toString('hex'));
  },
  'POST retailers': b => {
    const name = str(b.name, 80), domain = str(b.domain, 120).toLowerCase().replace(/^https?:\/\//, '').replace(/^www\./, '').replace(/\/.*$/, '');
    if (!name || !/^[a-z0-9-]+(\.[a-z0-9-]+)+$/.test(domain)) throw new Bad('Add a store name and its web address');
    const v = b.verified ? 1 : 0, src = str(b.verified_source); if (v && !/^https:\/\//.test(src)) throw new Bad('To mark a store verified, add the https page you checked');
    const args = [name, domain, v, v ? today() : null, src || null, str(b.authorization_note) || 'Brand authorization not confirmed', b.active === false ? 0 : 1, b.data_ok ? 1 : 0];
    if (b.id) q.run('UPDATE retailers SET name=?,domain=?,verified=?,verified_on=?,verified_source=?,authorization_note=?,active=?,data_ok=? WHERE id=?', ...args, +b.id);
    else q.run('INSERT INTO retailers(name,domain,verified,verified_on,verified_source,authorization_note,active,data_ok,slug) VALUES(?,?,?,?,?,?,?,?,?)', ...args, A.slugify(name));
  },
  'POST programs': b => {
    const s = oneOf(b.status, ['not_applied', 'applied', 'approved', 'rejected', 'paused']); if (!s) throw new Bad('Choose a status');
    q.run(`INSERT INTO programs(retailer_id,network_id,merchant_id,status,terms) VALUES(?,?,?,?,?) ON CONFLICT(retailer_id,network_id) DO UPDATE SET merchant_id=excluded.merchant_id,status=excluded.status,terms=excluded.terms`,
      need(q.get('SELECT id FROM retailers WHERE id=?', +b.retailer_id), 'Store').id, need(q.get('SELECT id FROM networks WHERE id=?', +b.network_id), 'Network').id, str(b.merchant_id, 100), s, str(b.terms));
  },
  'POST fragrances': b => {
    const name = str(b.name, 120), brand = str(b.brand, 120); if (!name || !brand) throw new Bad('Add a name and brand');
    const n = b.notes || {}, notes = Object.fromEntries(['top', 'heart', 'base', 'all'].map(k => [k, list(n[k])]).filter(([, v]) => v.length));
    const args = [name, brand, str(b.concentration, 60) || null, oneOf(b.gender, ['men', 'women', 'unisex']), oneOf(b.segment, ['designer', 'niche']), JSON.stringify(list(b.families).filter(f => FAMILIES.includes(f))), JSON.stringify(notes), str(b.notes_source, 200) || null, b.featured ? 1 : 0, b.published ? 1 : 0];
    if (b.id) q.run('UPDATE fragrances SET name=?,brand=?,concentration=?,gender=?,segment=?,families=?,notes=?,notes_source=?,featured=?,published=? WHERE id=?', ...args, +b.id);
    else q.run('INSERT INTO fragrances(name,brand,concentration,gender,segment,families,notes,notes_source,featured,published,slug) VALUES(?,?,?,?,?,?,?,?,?,?,?)', ...args, A.slugify([brand, name, b.concentration].filter(Boolean).join(' ')));
  },
  'POST offers': b => {
    const r = need(q.get('SELECT * FROM retailers WHERE id=?', +b.retailer_id), 'Store'), f = need(q.get('SELECT id FROM fragrances WHERE id=?', +b.fragrance_id), 'Fragrance');
    const url = str(b.url, 1000), price = A.cents(b.price); if (!A.onDomain(url, r.domain)) throw new Bad(`The link must be an https page on ${r.domain}`);
    if (price === null || price <= 0) throw new Bad('Add the price shown on the store page');
    const av = oneOf(b.availability, ['listed', 'in_stock', 'backordered', 'out_of_stock']) || 'listed';
    q.run(`INSERT INTO offers(fragrance_id,retailer_id,size,price_cents,currency,availability,url,checked_on) VALUES(?,?,?,?,?,?,?,?)
      ON CONFLICT(retailer_id,url,size) DO UPDATE SET price_cents=excluded.price_cents,price_note=NULL,availability=excluded.availability,checked_on=excluded.checked_on,active=1`, f.id, r.id, str(b.size, 60), price, CURRENCY, av, url, today());
  },
  'POST offers/remove': b => { q.run('UPDATE offers SET active=0 WHERE id=?', +b.id); },
  'POST reviews': b => { // a low rating is never a valid reason to reject
    const why = oneOf(b.reason, ['spam', 'fake', 'abusive', 'private information', 'off topic']); if (b.status === 'rejected' && !why) throw new Bad('Choose why this review breaks the rules');
    q.run('UPDATE reviews SET status=?,reject_reason=? WHERE id=?', oneOf(b.status, ['approved', 'rejected']) || 'pending', b.status === 'rejected' ? why : null, +b.id); },
  'POST import/feed': b => A.importFeed(q, need(q.get('SELECT * FROM retailers WHERE id=?', +b.retailer_id), 'Store'), String(b.csv || ''), CURRENCY, today()),
  'POST import/conversions': b => A.importConversions(q, need(q.get('SELECT id FROM networks WHERE id=?', +b.network_id), 'Network').id, String(b.csv || ''), CURRENCY),
};

/* ---------- router ---------- */
async function route(req, res) {
  const u = new URL(req.url, 'http://x'), p = u.pathname, get = req.method === 'GET' || req.method === 'HEAD'; let m;
  if (p === '/healthz') return send(res, 200, { ok: !!q.get('SELECT 1 x') });
  if (get && p === '/api/catalog') return send(res, 200, catalog(), undefined, { 'Cache-Control': 'public, max-age=30' });
  if (req.method === 'POST' && p === '/api/reviews') return send(res, 200, await addReview(req));
  if (get && (m = /^\/go\/(\d{1,12})$/.exec(p))) { limit('go:' + ip(req), 60, 60); return go(req, res, +m[1], u); }
  if (m = /^\/postback\/(\d+)$/.exec(p)) {
    const n = q.get('SELECT * FROM networks WHERE id=?', +m[1]), s = Object.fromEntries(u.searchParams);
    if (!n || !same(s.token || '', n.postback_token)) throw new Bad('Not allowed', 403);
    const why = A.recordConversion(q, n.id, s, 'postback', CURRENCY); if (why) throw new Bad(why); return send(res, 200, { ok: true });
  }
  if (p === '/api/admin/login' && req.method === 'POST') {
    if (!PASS) throw new Bad('Set ADMIN_PASSWORD on the server first', 503);
    limit('login:' + ip(req), 8, 900); const b = await json(req);
    if (!same(b.password || '', PASS)) throw new Bad('Wrong password', 401);
    return send(res, 200, { ok: true }, undefined, { 'Set-Cookie': `sd=${sign(String(Date.now() + 12 * 3600e3))}; Path=/; HttpOnly; SameSite=Strict; Max-Age=43200${SITE.startsWith('https') ? '; Secure' : ''}` });
  }
  if (p === '/api/admin/logout') return send(res, 200, { ok: true }, undefined, { 'Set-Cookie': 'sd=; Path=/; HttpOnly; SameSite=Strict; Max-Age=0' });
  if (p.startsWith('/api/admin/')) {
    if (!signedIn(req)) throw new Bad('Sign in first', 401);
    const h = admin[req.method + ' ' + p.slice(11)]; if (!h) throw new Bad('Not found', 404);
    return send(res, 200, (await h(req.method === 'POST' ? await json(req, 40e6) : null, u)) ?? { ok: true }, undefined, { 'Cache-Control': 'no-store' });
  }
  if (p.startsWith('/api/')) throw new Bad('Not found', 404);
  if (!get) throw new Bad('Not allowed', 405);
  if (p === '/robots.txt') return send(res, 200, `User-agent: *\nDisallow: /go/\nDisallow: /dashboard\nDisallow: /api/admin/\nSitemap: ${SITE}/sitemap.xml\n`, 'text/plain');
  if (p === '/sitemap.xml') return send(res, 200, `<?xml version="1.0" encoding="UTF-8"?><urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">${['/', '/shop', '/find', '/about', ...q.all('SELECT slug FROM fragrances WHERE published=1').map(f => '/f/' + f.slug)].map(x => `<url><loc>${esc(SITE + x)}</loc></url>`).join('')}</urlset>`, 'application/xml');
  const file = p === '/dashboard' ? 'admin.html' : (m = /^\/(app\.js|admin\.js|style\.css)$/.exec(p)) && m[1];
  if (file) return send(res, 200, asset(file), TYPES[path.extname(file)], { 'Cache-Control': 'no-cache' });
  page(res, p);
}
const server = http.createServer((req, res) => route(req, res).catch(e => {
  if (!e.code || typeof e.code !== 'number') { if (/UNIQUE/.test(e.message)) e = new Bad('That already exists', 409); else { console.error(e); e = new Bad('Something went wrong on the server', 500); } }
  if (!res.headersSent) send(res, e.code, { error: e.message }); else res.end();
}));
if (require.main === module || globalThis.SD_FILES) server.listen(PORT, () => console.log(`Scent District on ${SITE}${PASS ? '' : '  (dashboard locked: set ADMIN_PASSWORD)'}`));
module.exports = { server, q, catalog };
