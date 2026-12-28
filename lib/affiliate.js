'use strict';
// Links, CSV imports and conversions. Networks are database rows, so adding one needs no code.
const STATUS = { pending: 'pending', new: 'pending', open: 'pending', extended: 'pending', locked: 'approved', approved: 'approved', confirmed: 'approved', closed: 'approved', paid: 'approved',
  declined: 'reversed', reversed: 'reversed', deleted: 'reversed', rejected: 'reversed', cancelled: 'reversed', canceled: 'reversed', corrected: 'reversed' };

const onDomain = (url, domain) => {
  try { const u = new URL(url), h = u.hostname.toLowerCase(), d = domain.toLowerCase(); return u.protocol === 'https:' && !u.username && !u.port && (h === d || h.endsWith('.' + d)); } catch { return false; }
};

// The approved, fully configured program for a retailer, or undefined.
function activeProgram(q, retailerId) {
  return q.all(`SELECT p.*, n.affiliate_id, n.link_template, n.id nid FROM programs p JOIN networks n ON n.id=p.network_id
    WHERE p.retailer_id=? AND p.status='approved' ORDER BY p.id`, retailerId)
    .find(p => (p.affiliate_id || !p.link_template.includes('{affiliate_id}')) && (p.merchant_id || !p.link_template.includes('{merchant_id}')));
}
function trackedLink(p, url, clickId) {
  const v = { affiliate_id: encodeURIComponent(p.affiliate_id), merchant_id: encodeURIComponent(p.merchant_id), click_id: clickId, url: encodeURIComponent(url), url_raw: url };
  return p.link_template.replace(/\{(\w+)\}/g, (m, k) => v[k] ?? m);
}
// Feeds often hold already-tracked links. Recover the retailer's own page from them.
function unwrap(url, domain) {
  if (onDomain(url, domain)) return url;
  try { const p = new URL(url).searchParams; for (const k of ['murl', 'ued', 'url', 'u', 'p']) { const x = p.get(k); if (x && onDomain(x, domain)) return x; } } catch {}
  const m = /https:\/\/.*(https:\/\/.+)$/.exec(url);
  return m && onDomain(m[1], domain) ? m[1] : null;
}

function parseCSV(text) {
  text = text.replace(/^\uFEFF/, '');
  const head = text.slice(0, text.indexOf('\n') < 0 ? text.length : text.indexOf('\n'));
  const sep = ['\t', '|', ';', ','].sort((a, b) => head.split(b).length - head.split(a).length)[0];
  const rows = []; let row = [], cell = '', quoted = false;
  for (let i = 0; i < text.length; i++) {
    const c = text[i];
    if (quoted) { if (c === '"') { if (text[i + 1] === '"') { cell += '"'; i++; } else quoted = false; } else cell += c; }
    else if (c === '"' && cell === '') quoted = true;
    else if (c === sep) { row.push(cell); cell = ''; }
    else if (c === '\n') { row.push(cell.replace(/\r$/, '')); rows.push(row); row = []; cell = ''; }
    else cell += c;
  }
  if (cell || row.length) { row.push(cell.replace(/\r$/, '')); rows.push(row); }
  const keys = (rows.shift() || []).map(k => k.trim().toLowerCase().replace(/[^a-z0-9]+/g, '_').replace(/^_|_$/g, ''));
  return rows.filter(r => r.some(c => c.trim())).map(r => Object.fromEntries(keys.map((k, i) => [k, (r[i] || '').trim()])));
}
const pick = (row, ...names) => { for (const n of names) if (row[n]) return row[n]; return ''; };
function cents(s) {
  s = String(s ?? '').replace(/[A-Z$£€\s]/gi, '');
  if (/^-?\d{1,3}(,\d{3})+(\.\d+)?$/.test(s)) s = s.replace(/,/g, '');
  return /^-?\d+(\.\d+)?$/.test(s) ? Math.round(Number(s) * 100) : null;
}
const slugify = s => s.normalize('NFKD').replace(/[\u0300-\u036f]/g, '').toLowerCase().replace(/[^a-z0-9]+/g, '-').replace(/^-|-$/g, '').slice(0, 90);
const httpsImage = u => { try { return new URL(u).protocol === 'https:' ? u : null; } catch { return null; } };

// Product feed: refreshes known offers; unknown products arrive as unpublished drafts to review.
function importFeed(q, retailer, csv, currency, today) {
  const out = { updated: 0, added: 0, drafts: 0, skipped: [] };
  const rows = parseCSV(csv);
  q.tx(() => rows.forEach((r, i) => {
    const skip = why => out.skipped.push({ row: i + 2, why });
    const name = pick(r, 'product_name', 'name', 'title'), brand = pick(r, 'brand_name', 'brand', 'manufacturer', 'manufacturer_name');
    const rawUrl = pick(r, 'merchant_deep_link', 'product_url', 'link', 'url', 'buy_url', 'aw_deep_link');
    const price = cents(pick(r, 'sale_price', 'search_price', 'store_price', 'price')), cur = pick(r, 'currency').toUpperCase() || currency;
    if (!name || !brand) return skip('Missing name or brand');
    const url = unwrap(rawUrl, retailer.domain);
    if (!url) return skip(`Link is not on ${retailer.domain}`);
    if (price === null || price <= 0) return skip('Missing or unreadable price');
    if (cur !== currency) return skip(`Price is in ${cur}, site uses ${currency}`);
    const gtin = pick(r, 'gtin', 'upc', 'ean', 'product_gtin').replace(/\D/g, '') || null, size = pick(r, 'size');
    const image = httpsImage(pick(r, 'image_link', 'image_url', 'merchant_image_url', 'large_image', 'aw_image_url'));
    const st = pick(r, 'availability', 'in_stock', 'stock_status').toLowerCase().replace(/[\s-]+/g, '_');
    const avail = /^(in_stock|1|yes|true|y)$/.test(st) ? 'in_stock' : /^(out_of_stock|0|no|false|n)$/.test(st) ? 'out_of_stock' : /back|pre/.test(st) ? 'backordered' : 'listed';
    const known = q.get('SELECT id FROM offers WHERE retailer_id=? AND url=? AND size=?', retailer.id, url, size) || (gtin && q.get('SELECT id FROM offers WHERE retailer_id=? AND gtin=?', retailer.id, gtin));
    if (known) {
      q.run('UPDATE offers SET price_cents=?,price_note=NULL,availability=?,image_url=COALESCE(?,image_url),gtin=COALESCE(?,gtin),checked_on=?,active=1 WHERE id=?', price, avail, image, gtin, today, known.id);
      out.updated++; return;
    }
    // Same barcode at another store means the same bottle, so prices can be compared.
    let f = gtin && q.get('SELECT fragrance_id id FROM offers WHERE gtin=?', gtin);
    const slug = slugify(brand + ' ' + name);
    f ||= q.get('SELECT id FROM fragrances WHERE slug=?', slug);
    if (!f) {
      const g = pick(r, 'gender').toLowerCase(), gender = /^(unisex|men|women)$/.test(g) ? g : g === 'male' ? 'men' : g === 'female' ? 'women' : null;
      f = { id: q.run('INSERT INTO fragrances(slug,name,brand,gender) VALUES(?,?,?,?)', slug, name, brand, gender).lastInsertRowid };
      out.drafts++;
    }
    q.run('INSERT INTO offers(fragrance_id,retailer_id,size,price_cents,availability,url,image_url,gtin,checked_on) VALUES(?,?,?,?,?,?,?,?,?)', f.id, retailer.id, size, price, avail, url, image, gtin, today);
    out.added++;
  }));
  return { rows: rows.length, ...out };
}

// One sale reported by a network. Safe to send twice: the order ID decides.
function recordConversion(q, networkId, c, source, currency) {
  const sale = cents(c.sale), com = cents(c.commission), status = STATUS[String(c.status || 'pending').toLowerCase()];
  if (!c.order_id) return 'Missing order ID';
  if (sale === null || com === null) return 'Missing or unreadable amount';
  if (!status) return `Unknown status "${c.status}"`;
  if (c.currency && c.currency.toUpperCase() !== currency) return `Amount is in ${c.currency}, site uses ${currency}`;
  const when = c.date ? new Date(c.date) : new Date();
  if (isNaN(when)) return 'Unreadable date';
  const click = c.click_id && q.get('SELECT id FROM clicks WHERE id=? AND network_id=?', c.click_id, networkId);
  q.run(`INSERT INTO conversions(network_id,order_id,click_id,sale_cents,commission_cents,status,occurred_at,source) VALUES(?,?,?,?,?,?,?,?)
    ON CONFLICT(network_id,order_id) DO UPDATE SET sale_cents=excluded.sale_cents,commission_cents=excluded.commission_cents,status=excluded.status,
    click_id=COALESCE(excluded.click_id,click_id),updated_at=datetime('now')`,
    networkId, String(c.order_id), click ? click.id : null, sale, com, status, when.toISOString().slice(0, 19).replace('T', ' '), source);
  return null;
}
function importConversions(q, networkId, csv, currency) {
  const rows = parseCSV(csv), out = { rows: rows.length, saved: 0, skipped: [] };
  q.tx(() => rows.forEach((r, i) => {
    const why = recordConversion(q, networkId, {
      order_id: pick(r, 'order_id', 'transaction_id', 'id', 'action_id', 'order_number'), click_id: pick(r, 'click_id', 'clickref', 'click_ref', 'u1', 'member_id', 'sid', 'shopper_id', 'subid1', 'sub_id_1'),
      sale: pick(r, 'sale_amount', 'sale', 'sales', 'amount', 'gross_sales'), commission: pick(r, 'commission_amount', 'commission', 'total_commission', 'publisher_commission', 'payout'),
      status: pick(r, 'status', 'commission_status', 'transaction_status', 'action_status'), date: pick(r, 'transaction_date', 'date', 'event_date', 'order_date'), currency: pick(r, 'currency', 'commission_currency'),
    }, 'csv', currency);
    if (why) out.skipped.push({ row: i + 2, why }); else out.saved++;
  }));
  return out;
}
module.exports = { onDomain, activeProgram, trackedLink, unwrap, parseCSV, cents, slugify, importFeed, recordConversion, importConversions };
