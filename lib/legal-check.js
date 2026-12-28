'use strict';
// Looks for known legal risks in the site's settings and data. A clean result is not legal advice.
const { onDomain, activeProgram } = require('./affiliate');
const CLAIMS = /\b(guaranteed|100% (authentic|genuine)|best price|lowest price|cheapest|official (store|partner|retailer)|fda|hypoallergenic|cures?|clinically)\b/i;

function legalCheck(q, { shell, terms, contact, site, maxAge, blockedNames = ['Scent District'] }) {
  const out = [], add = (level, title, fix, items = []) => out.push({ level, title, fix, items: items.slice(0, 20) });
  const rets = q.all('SELECT * FROM retailers WHERE active=1'), paid = new Set(rets.filter(r => activeProgram(q, r.id)).map(r => r.id));
  const offers = q.all(`SELECT o.*,r.domain,r.name retailer,r.verified,r.data_ok,f.brand||' '||f.name fragrance FROM offers o JOIN retailers r ON r.id=o.retailer_id JOIN fragrances f ON f.id=o.fragrance_id WHERE o.active=1 AND r.active=1 AND f.published=1`);
  const label = o => `${o.fragrance} at ${o.retailer}`, uniq = a => [...new Set(a)], when = (list, ...a) => { if (list.length) add(...a, uniq(list)); };

  for (const n of blockedNames) if (shell.includes(n)) add('stop', `The site still uses the name "${n}"`, 'Another fragrance seller uses a nearly identical name. Choose a new name and have it checked for trademarks.');
  if (!contact) add('stop', 'No public contact email', 'Set CONTACT_EMAIL on the server so people can report a problem.');
  if (!site.startsWith('https://')) add('stop', 'The site address is not secure', 'Set SITE_URL to your https address.');
  for (const [text, what] of [['We earn a commission if you buy through this link', 'commission notice'], ['We never reject one for a low rating', 'review policy'], ["We aren't affiliated with or endorsed by any brand", 'brand ownership notice']])
    if (!terms.includes(text)) add('stop', `The ${what} is missing from the site code`, 'Put it back before you publish changes.');

  when(offers.filter(o => !onDomain(o.url, o.domain)).map(label), 'stop', 'Links that leave the listed store', 'Correct the product page or remove the listing.');
  when(offers.filter(o => !o.verified).map(o => o.retailer), 'review', 'Stores you have not verified', 'Their listings are hidden. Check the store, then mark it verified in Partners.');
  when(rets.filter(r => r.data_ok && !paid.has(r.id)).map(r => r.name), 'review', 'Prices and photos shown without an approved program', 'Keep the written permission from each store. If you do not have it, turn this off in Partners.');
  when(rets.filter(r => /authori[sz]ed/i.test(r.authorization_note) && !/not |unconfirmed/i.test(r.authorization_note)).map(r => `${r.name}: ${r.authorization_note}`), 'review', 'Stores described as authorized', 'Keep proof from the brand for each one, or change the wording.');
  when(offers.filter(o => (o.data_ok || paid.has(o.retailer_id)) && (Date.now() - new Date(o.checked_on)) / 864e5 > maxAge).map(label), 'review', 'Prices that are out of date', 'They are hidden from shoppers. Import a fresh feed.');
  const fr = q.all("SELECT brand||' '||name n,notes,notes_source,brand,name FROM fragrances WHERE published=1");
  when(fr.filter(f => f.notes !== '{}' && !f.notes_source).map(f => f.n), 'review', 'Scent notes with no source', 'Add where the notes came from in Catalog.');
  when(fr.filter(f => CLAIMS.test(f.n + ' ' + f.notes)).map(f => f.n), 'review', 'Product text with a risky claim', 'Remove claims you cannot prove, such as guaranteed or lowest price.');

  const rv = q.all("SELECT v.*,f.brand||' '||f.name fragrance FROM reviews v JOIN fragrances f ON f.id=v.fragrance_id"), name = r => `${r.author} on ${r.fragrance}`;
  const seen = {}, key = r => r.body.toLowerCase().replace(/\W+/g, ' ').trim();
  for (const r of rv) if (key(r).length > 20) (seen[key(r)] ||= []).push(r);
  when(Object.values(seen).filter(a => a.length > 1).flat().map(name), 'review', 'Reviews with identical text', 'These may be fake. Check them and reject any that are.');
  when(rv.filter(r => r.status === 'approved' && (/https?:|www\./i.test(r.body) || /[\w.]+@[\w-]+\.\w|\b\d{3}[-. ]\d{3}[-. ]\d{4}\b/.test(r.body))).map(name), 'review', 'Published reviews with a link, email or phone number', 'Check for spam or private information.');
  when(rv.filter(r => r.status === 'pending' && r.rating <= 2 && (Date.now() - new Date(r.created_at + 'Z')) / 864e5 > 7).map(name), 'review', 'Low ratings waiting more than a week', 'Decide on them. Holding back bad reviews can count as hiding them.');
  const rate = f => { const a = rv.filter(r => r.status !== 'pending' && f(r)); return a.length >= 5 ? a.filter(r => r.status === 'rejected').length / a.length : null; }, low = rate(r => r.rating <= 2), high = rate(r => r.rating >= 4);
  if (low !== null && high !== null && low > high + .2) add('review', 'Low ratings are rejected more often than high ones', `You rejected ${Math.round(low * 100)}% of low ratings and ${Math.round(high * 100)}% of high ones. Look at the rejected ones again.`);
  return { items: out, stops: out.filter(x => x.level === 'stop').length, checked: { listings: offers.length, stores: rets.length, reviews: rv.length } };
}
module.exports = { legalCheck };
