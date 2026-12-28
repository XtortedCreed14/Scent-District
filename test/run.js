'use strict';
// End-to-end test on a throwaway in-memory database: node test/run.js
Object.assign(process.env, { DB_FILE: ':memory:', ADMIN_PASSWORD: 'test-only', PORT: '0' });
const assert = require('node:assert'), { server, q } = require('../server');
const UA = { 'User-Agent': 'Mozilla/5.0 (iPhone) Safari' };
server.listen(0, async () => {
  const B = 'http://127.0.0.1:' + server.address().port; let ck = '', n = 0; const ok = (c, m) => { assert(c, m); n++; console.log('ok ', m); };
  const post = (p, b, h = {}) => fetch(B + p, { method: 'POST', headers: { 'Content-Type': 'application/json', Cookie: ck, ...UA, ...h }, body: JSON.stringify(b) });
  const adm = async p => (await fetch(B + '/api/admin/' + p, { headers: { Cookie: ck } })).json(), go = (id, h = UA) => fetch(B + '/go/' + id, { redirect: 'manual', headers: h });
  try {
    const c = await (await fetch(B + '/api/catalog')).json();
    ok(c.fragrances.length === 9 && c.retailers.every(r => !r.paid), 'catalog loads and no store is shown as paid');
    ok((await fetch(B + '/api/admin/stats')).status === 401, 'dashboard data needs sign-in');
    ok((await post('/api/admin/login', { password: 'nope' })).status === 401, 'wrong password refused');
    ck = (await post('/api/admin/login', { password: 'test-only' })).headers.get('set-cookie').split(';')[0];
    let s = await adm('stats'); ok(s.clicks === 0 && s.sales === 0 && s.approved === 0, 'dashboard starts at zero');
    const tl = c.fragrances.find(f => f.slug === 'montale-intense-cafe').offers[0];
    ok((await go(tl.id)).headers.get('location') === tl.url, 'unapproved store gets a plain link');
    const set = await adm('setup'), aw = set.networks.find(x => x.name === 'Awin'), t = set.retailers.find(x => x.slug === 'twisted-lily');
    await post('/api/admin/programs', { retailer_id: t.id, network_id: aw.id, merchant_id: '20067', status: 'approved', terms: '' });
    ok((await go(tl.id)).headers.get('location') === tl.url, 'approval alone does not track without a publisher ID');
    await post('/api/admin/networks', { ...aw, affiliate_id: '555' });
    const l = new URL((await go(tl.id)).headers.get('location')), click = l.searchParams.get('clickref');
    ok(l.host === 'www.awin1.com' && l.searchParams.get('ued') === tl.url && l.searchParams.get('awinaffid') === '555' && /^[a-f0-9]{24}$/.test(click), 'approved store gets a tracked link with its own click ID');
    await go(tl.id, { 'User-Agent': 'Googlebot' }); s = await adm('stats'); ok(s.clicks === 3 && s.paid === 1 && s.bots === 1, 'clicks counted, bots left out');
    const pb = (o, tk = aw.postback_token) => fetch(`${B}/postback/${aw.id}?` + new URLSearchParams({ token: tk, click_id: click, order_id: 'T1', sale: '180.00', commission: '18.00', status: 'pending', ...o }));
    ok((await pb({}, 'bad')).status === 403, 'sale report with wrong token refused');
    await pb({}); await pb({}); s = await adm('stats'); ok(s.sales === 1 && s.pending === 1800, 'repeated sale report counted once');
    await post('/api/admin/import/conversions', { network_id: aw.id, csv: 'Transaction ID,Clickref,Sale Amount,Commission Amount,Commission Status\nT1,' + click + ',"$180.00",18.00,approved\nT2,unknown,50,5,pending\n,x,1,1,pending' });
    s = await adm('stats'); ok(s.sales === 2 && s.approved === 1800 && s.unmatched === 1 && s.fragrances[0].approved === 1800 && s.retailers[0].name === 'Twisted Lily', 'report import approves the sale and credits store and fragrance');
    await pb({ status: 'declined' }); s = await adm('stats'); ok(s.approved === 0 && s.reversed === 1, 'refund removes the commission');
    const ls = set.retailers.find(x => x.slug === 'luckyscent'), w = c.fragrances.find(f => f.slug === 'comme-des-garcons-wonderwood').offers[0];
    ok(w.price === null, 'price hidden until the store allows it');
    await post('/api/admin/retailers', { ...ls, data_ok: true });
    const imp = await (await post('/api/admin/import/feed', { retailer_id: ls.id, csv: `name,brand,price,product url,image link,availability,size\nWonderwood,Comme des Garcons,165.00,${w.url},https://cdn.example/w.jpg,in stock,100 ml\n"Test ""A"", B",Brand,"1,200.50",https://click.linksynergy.com/deeplink?id=1&murl=${encodeURIComponent('https://www.luckyscent.com/products/x')},,in stock,50 ml\nBad,Brand,10,https://evil.example/x,,,` })).json();
    ok(imp.updated === 1 && imp.drafts === 1 && imp.skipped.length === 1, 'feed updates, drafts new items and rejects off-site links');
    const c2 = await (await fetch(B + '/api/catalog')).json(), w2 = c2.fragrances.find(f => f.slug === 'comme-des-garcons-wonderwood');
    ok(c2.fragrances.length === 9 && w2.offers[0].price === 165 && w2.offers[0].image, 'drafts stay hidden; new price and photo show');
    ok(q.get('SELECT price_cents p,url FROM offers ORDER BY id DESC').p === 120050, 'prices with commas read correctly');
    ok((await post('/api/admin/offers', { fragrance_id: 1, retailer_id: ls.id, price: '9', url: 'https://luckyscent.com.evil.example/' })).status === 400, 'look-alike domain refused');
    ok((await post('/api/reviews', { slug: 'profumum-acqua-viva', author: '<b>A', rating: 1, longevity: 4, used: 'on' })).status === 200, 'review accepted');
    const rv = f => f.fragrances.find(x => x.slug === 'profumum-acqua-viva').reviews.count; ok(rv(await (await fetch(B + '/api/catalog')).json()) === 0, 'review hidden until approved');
    ok((await post('/api/admin/reviews', { id: 1, status: 'rejected' })).status === 400, 'a review cannot be rejected without a rule');
    await post('/api/admin/reviews', { id: 1, status: 'approved' }); ok(rv(await (await fetch(B + '/api/catalog')).json()) === 1, 'review shows after approval');
    ok((await fetch(B + '/f/dior-sauvage-eau-de-toilette')).status === 200 && (await fetch(B + '/f/none')).status === 404 && (await fetch(B + '/../server.js')).status === 404, 'pages, 404s and private files behave');
    console.log(`\n${n} checks passed`);
  } catch (e) { console.error('FAILED:', e.message); process.exitCode = 1; }
  server.closeAllConnections(); server.close();
});
