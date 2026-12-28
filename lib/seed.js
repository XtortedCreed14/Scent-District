'use strict';
// Starting data. Every listing was read from the retailer's own page on the date in `checked`.
// No program is marked approved: you have to be accepted by each one first.
const { randomBytes } = require('node:crypto');

const NETWORKS = [
  ['Rakuten Advertising', 'https://click.linksynergy.com/deeplink?id={affiliate_id}&mid={merchant_id}&u1={click_id}&murl={url}', 'https://rakutenadvertising.com/'],
  ['Awin', 'https://www.awin1.com/cread.php?awinmid={merchant_id}&awinaffid={affiliate_id}&clickref={click_id}&ued={url}', 'https://www.awin.com/'],
  ['CJ Affiliate', 'https://www.anrdoezrs.net/links/{affiliate_id}/type/dlg/sid/{click_id}/{url_raw}', 'https://www.cj.com/'],
];
// slug, name, domain, network, program terms, where the terms were read
const RETAILERS = [
  ['luckyscent', 'Luckyscent', 'luckyscent.com', null, '', 'https://www.luckyscent.com/'],
  ['fragrancenet', 'FragranceNet', 'fragrancenet.com', 'Rakuten Advertising', 'Rate not published; shown after you join', 'https://www.fragrancenet.com/help/affiliate_program'],
  ['twisted-lily', 'Twisted Lily', 'twistedlily.com', 'Awin', '10% minimum commission, 30-day cookie', 'https://ui.awin.com/merchant-profile/20067'],
  ['jomashop', 'Jomashop', 'jomashop.com', 'CJ Affiliate', '4% to 10% commission', 'https://help.jomashop.com/hc/en-us/articles/11923106976027-Affiliate-Program'],
  ['sephora', 'Sephora', 'sephora.com', 'Rakuten Advertising', 'Rate not published on its program page', 'https://www.sephora.com/affiliates'],
];
const AWIN_MERCHANTS = { 'twisted-lily': '20067' };
const FN = 'https://www.fragrancenet.com/', LS = 'https://www.luckyscent.com/products/';
const D = '2026-12-28';
const F = [
  { slug: 'dior-sauvage-eau-de-toilette', name: 'Sauvage', brand: 'Dior', conc: 'Eau de Toilette', gender: 'men', seg: 'designer', fam: ['fresh', 'spicy'], featured: 1,
    notes: { top: ['Bergamot', 'Pepper'], heart: ['Lavender', 'Geranium'], base: ['Ambroxan', 'Cedar'] }, r: 'fragrancenet', url: FN + 'cologne/christian-dior/dior-sauvage/edt',
    offers: [['0.27 oz travel', 30.99], ['3.4 oz refillable', 239.99, '$155.99 with coupon when checked'], ['6.8 oz', 299.99]], reviews: 350 },
  { slug: 'armani-acqua-di-gio-eau-de-parfum', name: 'Acqua di Giò', brand: 'Giorgio Armani', conc: 'Eau de Parfum', gender: 'men', seg: 'designer', fam: ['aquatic', 'fresh'], featured: 1,
    notes: { top: ['Lemon', 'Bergamot', 'Lime', 'Neroli'], heart: ['Sea notes', 'Jasmine', 'Rosemary', 'Freesia'], base: ['Cedar', 'White musk', 'Patchouli', 'Amber', 'Oakmoss'] }, r: 'fragrancenet', url: FN + 'cologne/giorgio-armani/acqua-di-gio/eau-de-parfum',
    offers: [['0.5 oz', 49.99], ['2.5 oz refillable', 129.99], ['3.4 oz', 167.99], ['6.7 oz', 218.99, '$142.34 with coupon when checked']], reviews: 17 },
  { slug: 'versace-eros-eau-de-parfum', name: 'Eros', brand: 'Versace', conc: 'Eau de Parfum', gender: 'men', seg: 'designer', fam: ['fresh', 'sweet', 'woody'],
    notes: { top: ['Lemon', 'Green apple', 'Mint'], heart: ['Geranium', 'Tonka bean', 'Ambroxan'], base: ['Cedar', 'Vetiver', 'Oakmoss', 'Vanilla'] }, r: 'fragrancenet', url: FN + 'cologne/gianni-versace/versace-eros/eau-de-parfum',
    offers: [['0.27 oz travel', 22.99], ['1.7 oz', 109.99], ['3.4 oz', 133.99, '$87.09 with coupon when checked'], ['6.7 oz', 189.99]], reviews: 119 },
  { slug: 'versace-eros-pour-femme-eau-de-parfum', name: 'Eros Pour Femme', brand: 'Versace', conc: 'Eau de Parfum', gender: 'women', seg: 'designer', fam: ['floral', 'woody'], featured: 1,
    notes: { top: ['Citrus'], heart: ['Jasmine', 'Freesia', 'Magnolia'], base: ['Woods', 'Musk'] }, r: 'fragrancenet', url: FN + 'perfume/gianni-versace/versace-eros-pour-femme/eau-de-parfum',
    offers: [['0.17 oz mini', 16.99], ['0.27 oz travel', 22.99], ['3.4 oz', 124.99, '$81.24 with coupon when checked']], reviews: 177 },
  { slug: 'comme-des-garcons-wonderwood', name: 'Wonderwood', brand: 'Comme des Garçons', conc: 'Eau de Parfum', gender: 'unisex', seg: 'niche', fam: ['woody', 'spicy', 'oud'], featured: 1,
    notes: { all: ['Madagascan pepper', 'Bergamot', 'Incense', 'Nutmeg', 'Cashmeran', 'Guaiac wood', 'Cedarwood', 'Caraway', 'Sandalwood', 'Vetiver', 'Oud'] }, r: 'luckyscent', url: LS + 'wonderwood-by-comme-des-garcons',
    offers: [['100 ml', 160]], reviews: 44, rating: 4.2 },
  { slug: 'maison-francis-kurkdjian-oud-satin-mood', name: 'Oud Satin Mood', brand: 'Maison Francis Kurkdjian', conc: 'Eau de Parfum', gender: 'unisex', seg: 'niche', fam: ['oud', 'sweet', 'floral'], featured: 1, checked: '2026-12-25',
    notes: { all: ['Oud', 'Bulgarian rose', 'Turkish rose', 'Benzoin', 'Violet', 'Vanilla'] }, r: 'luckyscent', url: LS + 'oud-satin-mood-by-maison-francis-kurkdjian',
    offers: [['70 ml', 340]], reviews: 16, rating: 4.4 },
  { slug: 'profumum-acqua-di-sale', name: 'Acqua di Sale', brand: 'Profumum', conc: 'Eau de Parfum', gender: 'unisex', seg: 'niche', fam: ['aquatic', 'woody'],
    notes: { all: ['Salt', 'Marine algae', 'Myrtle', 'Cedarwood'] }, r: 'luckyscent', url: LS + 'acqua-di-sale-by-profumum',
    offers: [['100 ml', 314]], reviews: 48, rating: 3.7 },
  { slug: 'profumum-acqua-viva', name: 'Acqua Viva', brand: 'Profumum', conc: 'Eau de Parfum', gender: 'unisex', seg: 'niche', fam: ['fresh', 'woody'], featured: 1,
    notes: { all: ['Amalfi lemon', 'Sicilian broom flower', 'Cypress', 'Cedar'] }, r: 'luckyscent', url: LS + 'acqua-viva-by-profumum',
    offers: [['100 ml', 314]], reviews: 30, rating: 4.5 },
  { slug: 'montale-intense-cafe', name: 'Intense Cafe', brand: 'Montale', conc: null, gender: null, seg: 'niche', fam: ['sweet', 'floral'], avail: 'backordered',
    notes: { all: ['Rose', 'Coffee', 'Vanilla', 'Amber', 'White musk'] }, r: 'twisted-lily', url: 'https://twistedlily.com/products/intense-cafe', offers: [['100 ml', 180]] },
];

function seed(q) {
  q.tx(() => {
    const net = {}, ret = {};
    for (const [n, t, u] of NETWORKS) net[n] = q.run('INSERT INTO networks(name,link_template,signup_url,postback_token) VALUES(?,?,?,?)', n, t, u, randomBytes(24).toString('hex')).lastInsertRowid;
    for (const [slug, name, domain, n, terms, src] of RETAILERS) {
      ret[slug] = q.run('INSERT INTO retailers(slug,name,domain,verified,verified_on,verified_source) VALUES(?,?,?,1,?,?)', slug, name, domain, D, src).lastInsertRowid;
      if (n) q.run('INSERT INTO programs(retailer_id,network_id,merchant_id,terms,source_url) VALUES(?,?,?,?,?)', ret[slug], net[n], AWIN_MERCHANTS[slug] || '', terms, src);
    }
    for (const f of F) {
      const id = q.run('INSERT INTO fragrances(slug,name,brand,concentration,gender,segment,families,notes,notes_source,featured,published) VALUES(?,?,?,?,?,?,?,?,?,?,1)',
        f.slug, f.name, f.brand, f.conc, f.gender, f.seg, JSON.stringify(f.fam), JSON.stringify(f.notes), RETAILERS.find(r => r[0] === f.r)[1], f.featured || 0).lastInsertRowid;
      for (const [size, price, note] of f.offers)
        q.run('INSERT INTO offers(fragrance_id,retailer_id,size,price_cents,price_note,availability,url,checked_on,retailer_rating,retailer_reviews) VALUES(?,?,?,?,?,?,?,?,?,?)',
          id, ret[f.r], size, Math.round(price * 100), note || null, f.avail || 'listed', f.url, f.checked || D, f.rating || null, f.reviews || null);
    }
  });
}
module.exports = { seed };
