{
const $ = s => document.querySelector(s), STATIC = window.SD_STATIC; // SD_STATIC is only set in the one-file preview
const esc = s => String(s ?? '').replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' })[c]);
const FAM = { fresh: ['Fresh', '#9db98a'], woody: ['Woody', '#a8743f'], sweet: ['Sweet', '#d99a6c'], spicy: ['Spicy', '#b5482e'], oud: ['Oud', '#6b3b2a'], aquatic: ['Aquatic', '#5f9ea8'], floral: ['Floral', '#c98a94'] };
const cap = s => s ? s[0].toUpperCase() + s.slice(1) : '';
const AV = { in_stock: 'In stock', listed: 'Listed for sale; confirm stock at the store', backordered: 'Backordered at the store', out_of_stock: 'Out of stock', unknown: 'Stock not confirmed' };
let D, R = {}, S = {}, cmp = [];
const blank = () => ({ q: '', fam: '', gender: '', seg: '', max: '', sort: 'featured' });
let F = blank(), P = { like: [], avoid: '', gender: '', seg: '', max: '' };
try { cmp = JSON.parse(localStorage.getItem('sd-compare')) || []; P = { ...P, ...JSON.parse(localStorage.getItem('sd-prefs')) }; } catch {}
const save = (k, v) => { try { localStorage.setItem(k, JSON.stringify(v)); } catch {} };

/* ---- facts about a listing ---- */
const day = d => new Date(d + 'T12:00:00').toLocaleDateString('en-US', { month: 'short', day: 'numeric' });
const stale = o => (Date.now() - new Date(o.checked + 'T00:00:00')) / 864e5 > D.price_max_age_days + 1;
const live = f => f.offers.filter(o => o.price !== null && !stale(o));
const cash = (n, c) => new Intl.NumberFormat('en-US', { style: 'currency', currency: c }).format(n);
const from = f => { const l = live(f); if (!l.length) return null; return l.reduce((a, b) => b.price < a.price ? b : a); };
const priceLine = f => { const o = from(f); return o ? `${f.offers.length > 1 ? 'From ' : ''}${cash(o.price, o.currency)}` : 'See price at store'; };
const allNotes = f => Object.values(f.notes).flat();
const href = p => STATIC ? '#' + (p === '/' ? 'home' : p.slice(1).replace('/', '-')) : p;
const A = (p, t, c = '') => `<a ${c && `class="${c}"`} data-go="${esc(p)}" href="${esc(href(p))}">${t}</a>`;
const buy = o => STATIC ? o.url : `/go/${o.id}?from=${encodeURIComponent(location.pathname)}`;
const ratingLine = f => f.reviews.avg ? `${f.reviews.avg} of 5 from ${f.reviews.count} shopper ${f.reviews.count === 1 ? 'review' : 'reviews'}` : 'No shopper ratings yet';
const anyPrice = () => D.fragrances.some(f => from(f));

/* ---- drawings ---- */
function flacon(f) {
  const c = (FAM[f.families[0]] || FAM.woody)[1], t = f.families.length > 1 ? FAM[f.families[1]][1] : c, h = [...f.slug].reduce((a, x) => a * 31 + x.charCodeAt(0) >>> 0, 7) % 3, id = 'g' + f.slug;
  const body = ['M112 150h76q12 0 12 12v96q0 12-12 12h-76q-12 0-12-12v-96q0-12 12-12z', 'M150 138c52 0 62 38 62 72s-22 60-62 60-62-26-62-60 10-72 62-72z', 'M124 146h52l22 26v88q0 10-10 10h-76q-10 0-10-10v-88z'][h];
  return `<svg viewBox="0 0 300 300" aria-hidden="true"><defs><linearGradient id="${id}" x1="0" y1="0" x2=".6" y2="1"><stop stop-color="${t}"/><stop offset="1" stop-color="${c}"/></linearGradient><clipPath id="c${id}"><path d="${body}"/></clipPath></defs><rect width="300" height="300" fill="#17130d"/><circle cx="150" cy="190" r="104" fill="#3a2d16"/><path d="M0 262h300v38H0z" fill="#2a2112"/><ellipse cx="164" cy="273" rx="84" ry="8" fill="#0b0906"/><path d="${body}" fill="url(#${id})"/><g clip-path="url(#c${id})"><path d="M168 130h60v150h-84z" fill="#0f0d0a" opacity=".25"/><path d="M106 130h9v150h-9z" fill="#fff6e0" opacity=".55"/></g><path d="${body}" fill="none" stroke="#f6eedd" stroke-opacity=".5" stroke-width="2"/><path d="M136 126h28v22h-28z" fill="#8a6a26"/><path d="M126 82h48v46h-48z" fill="#c9a24b"/><path d="M156 82h18v46h-18z" fill="#8a6a26"/><path d="M131 86h4v38h-4z" fill="#f3dfa6"/></svg>`;
}
const pic = f => { const i = f.offers.find(o => o.image); return A('/f/' + f.slug, i ? `<img src="${esc(i.image)}" alt="${esc(f.brand + ' ' + f.name)}" loading="lazy">` : `${flacon(f)}<small>Illustration, not the product</small>`, 'pic'); };
function sky() { // a district of buildings shaped like perfume bottles
  let r = 11; const rnd = () => (r = r * 16807 % 2147483647) / 2147483647;
  const b = (x, w, h, fill, edge, win) => {
    const y = 430 - h, m = x + w / 2, cw = w * .34, ch = 26 + w * .16, k = Math.floor(rnd() * 3); let s = '';
    s += `<rect x="${m - cw / 2}" y="${y - ch - 10}" width="${cw}" height="${ch}" rx="2" fill="${edge}"/><rect x="${m - cw * .3}" y="${y - 11}" width="${cw * .6}" height="12" fill="${fill}"/>`;
    s += `<path d="${[`M${x + 10} ${y}h${w - 20}q10 0 10 10v${h}h-${w}v-${h}q0-10 10-10z`, `M${x + w * .3} ${y}h${w * .4}q${w * .3} 0 ${w * .3} ${w * .22}V430H${x}V${y + w * .22}q0-${w * .22} ${w * .3}-${w * .22}z`, `M${x + w * .24} ${y}h${w * .52}l${w * .24} ${w * .26}V430H${x}V${y + w * .26}z`][k]}" fill="${fill}"/>`;
    if (win) { s += `<rect x="${x + 5}" y="${y + w * .5}" width="3" height="${h}" fill="#f3dfa6" opacity=".5"/>`; for (let wy = y + w * .55; wy < 415; wy += 21) for (let wx = x + 16; wx < x + w - 14; wx += 17) if (rnd() > .42) s += `<rect ${rnd() > .8 ? `class="lit" style="animation-delay:-${(rnd() * 5).toFixed(1)}s"` : ''} x="${wx}" y="${wy}" width="8" height="12" fill="${rnd() > .3 ? '#e9c46a' : '#f6eedd'}"/>`; }
    return s;
  };
  let o = '<circle cx="860" cy="190" r="118" fill="#f0dfb4"/><circle cx="860" cy="190" r="150" fill="#f0dfb4" opacity=".1"/>';
  for (let x = -20; x < 1220; x += 92) o += b(x, 74, 110 + rnd() * 150, '#4a3717', '#6d5222');
  for (let x = -50; x < 1220; x += 132) o += b(x, 112, 90 + rnd() * 165, '#15110b', '#c9a24b', 1);
  return `<svg class="sky" viewBox="0 0 1200 430" preserveAspectRatio="xMidYMax slice" role="img" aria-label="A night skyline whose buildings are perfume bottles with lit windows">${o}</svg>`;
}

/* ---- pages ---- */
const card = f => `<article class="card">${pic(f)}<span class="mut">${esc(f.brand)}</span><h3>${A('/f/' + f.slug, esc(f.name))}</h3><span class="mut">${[f.concentration, cap(f.gender), f.families.map(x => FAM[x][0]).join(', ')].filter(Boolean).map(esc).join(' · ')}</span><span class="price">${priceLine(f)}</span><span class="mut">${ratingLine(f)}</span><div class="row">${A('/f/' + f.slug, 'View listings', 'btn gold')}<button data-cmp="${f.slug}" aria-pressed="${cmp.includes(f.slug)}">${cmp.includes(f.slug) ? 'Comparing' : 'Compare'}</button></div></article>`;
const grid = l => `<div class="grid">${l.map(card).join('')}</div>`;
const opts = (v, a) => a.map(([k, t]) => `<option value="${k}" ${k === v ? 'selected' : ''}>${t}</option>`).join('');
const famChips = (on, attr) => Object.entries(FAM).map(([k, [t]]) => `<button type="button" data-${attr}="${k}" aria-pressed="${on(k)}">${t}</button>`).join('');
const G = [['', 'Everyone'], ['men', 'Men'], ['women', 'Women'], ['unisex', 'Unisex']], SG = [['', 'Designer and niche'], ['designer', 'Designer'], ['niche', 'Niche']], MX = [['', 'Any price'], ['50', 'Under $50'], ['100', 'Under $100'], ['200', 'Under $200']];

function home() {
  const tr = D.fragrances.filter(f => f.clicks7).sort((a, b) => b.clicks7 - a.clicks7).slice(0, 4), n = g => D.fragrances.filter(f => f.gender === g).length;
  return `<section class="hero"><div class="in"><div class="t"><h1>Find your scent, then buy it from a real store</h1><p>Compare notes and sizes from fragrance retailers. You check out on the store's own site.</p><form class="search" data-form="search"><input id="hq" name="q" type="search" aria-label="Search fragrances, brands or notes" placeholder="Brand, name or note"><button class="gold">Search</button></form></div></div>${sky()}</section>
<nav class="cats" aria-label="Shop by">${['men', 'women', 'unisex'].map(g => `<a data-go="/shop" data-gender="${g}" href="${href('/shop')}">${cap(g)}<small>${n(g)} listed</small></a>`).join('')}</nav>
<section class="band"><div class="in"><div class="hd"><h2>Featured fragrances</h2>${A('/shop', 'See all')}</div>${grid(D.fragrances.filter(f => f.featured).slice(0, 6))}</div></section>
<section class="band dark"><div class="in"><h2>Shop by scent family</h2><div class="chips" style="margin:22px 0 40px">${famChips(() => false, 'shopfam')}</div><h2>Trending this week</h2>${tr.length ? `<div style="margin-top:22px">${grid(tr)}</div>` : '<p class="mut" style="margin-top:10px">This ranks by real shopper clicks. It fills in once people start visiting stores from here.</p>'}</div></section>
<section class="band"><div class="in two"><div class="stack"><h2>Not sure where to start?</h2><p>Pick the scents you like and we'll rank every listing by how closely its notes match.</p>${A('/find', 'Find my scent', 'btn gold')}</div><div class="stack"><h2>Stores listed now</h2>${D.retailers.map(r => `<p><b>${esc(r.name)}</b><br><span class="mut">${esc(r.domain)}, site checked ${day(r.verified_on)}. ${esc(r.authorization_note)}.</span></p>`).join('')}</div></div></section>`;
}
function results() {
  const words = F.q.toLowerCase().normalize('NFKD').replace(/[\u0300-\u036f]/g, '').split(/\s+/).filter(Boolean);
  const l = D.fragrances.filter(f => { const hay = [f.name, f.brand, f.concentration, ...allNotes(f), ...f.families].join(' ').toLowerCase().normalize('NFKD').replace(/[\u0300-\u036f]/g, ''), o = from(f);
    return words.every(w => hay.includes(w)) && (!F.fam || f.families.includes(F.fam)) && (!F.gender || f.gender === F.gender) && (!F.seg || f.segment === F.seg) && (!F.max || o && o.price < +F.max); });
  const p = f => from(f)?.price ?? Infinity;
  if (F.sort === 'low') l.sort((a, b) => p(a) - p(b)); if (F.sort === 'high') l.sort((a, b) => (p(b) === Infinity ? -1 : p(b)) - (p(a) === Infinity ? -1 : p(a))); if (F.sort === 'name') l.sort((a, b) => a.name.localeCompare(b.name)); if (F.sort === 'clicks') l.sort((a, b) => b.clicks7 - a.clicks7);
  return `<p class="mut" style="margin-bottom:18px" role="status">${l.length} ${l.length === 1 ? 'fragrance' : 'fragrances'}</p>${l.length ? grid(l) : '<p>No match. Try fewer filters or a different note.</p><br><button data-clear>Clear filters</button>'}`;
}
const shop = () => `<section class="band"><div class="in"><h1>All fragrances</h1><div class="fil"><label>Search<input id="q" type="search" value="${esc(F.q)}" placeholder="Brand, name or note"></label><label>For<select id="gender">${opts(F.gender, G)}</select></label><label>Type<select id="seg">${opts(F.seg, SG)}</select></label>${anyPrice() ? `<label>Price<select id="max">${opts(F.max, MX)}</select></label>` : ''}<label>Sort by<select id="sort">${opts(F.sort, [['featured', 'Featured'], ...(anyPrice() ? [['low', 'Price, low to high'], ['high', 'Price, high to low']] : []), ['clicks', 'Trending'], ['name', 'Name']])}</select></label></div><div class="chips" style="margin-bottom:22px" id="fams">${famChips(k => F.fam === k, 'fam')}</div><div id="res">${results()}</div></div></section>`;

function product(slug) {
  const f = D.fragrances.find(x => x.slug === slug); if (!f) return missing();
  const order = { in_stock: 0, listed: 0, unknown: 1, backordered: 2, out_of_stock: 3 }, os = [...f.offers].sort((a, b) => order[a.availability] - order[b.availability] || a.price - b.price);
  const like = D.fragrances.filter(x => x !== f).map(x => [x, x.families.filter(k => f.families.includes(k)).length * 2 + allNotes(x).filter(n => allNotes(f).includes(n)).length]).filter(x => x[1]).sort((a, b) => b[1] - a[1]).slice(0, 4).map(x => x[0]);
  const offer = o => { const r = R[o.retailer], old = stale(o); return `<div class="offer"><div><b>${esc(r.name)}</b>${o.size ? ', ' + esc(o.size) : ''}<br><span class="price">${old || o.price === null ? 'See current price at store' : cash(o.price, o.currency)}</span><br><span class="mut">${old || o.price === null ? '' : `Price checked ${day(o.checked)}. `}${AV[o.availability]}.</span>${r.paid ? '<br><b>We earn a commission if you buy through this link.</b>' : ''}</div><div><a class="btn gold" href="${esc(buy(o))}" target="_blank" rel="${r.paid ? 'sponsored ' : ''}nofollow noopener">BUY NOW</a></div></div>`; };
  const nt = f.notes.all ? `<div style="grid-column:1/-1"><b>Listed notes</b>${f.notes.all.map(esc).join(', ')}</div>` : [['top', 'Top'], ['heart', 'Heart'], ['base', 'Base']].filter(([k]) => f.notes[k]).map(([k, t]) => `<div><b>${t}</b>${f.notes[k].map(esc).join(', ')}</div>`).join('');
  const v = f.reviews, m = (x, w) => x ? `<span class="big">${x}</span> of 5` : `<span class="mut">No ${w} reports yet</span>`;
  const five = (id, t, a, req) => `<label>${t}<select name="${id}" id="r-${id}" ${req ? 'required' : ''}><option value="">${req ? 'Choose' : 'Not sure'}</option>${a.map((x, i) => `<option value="${i + 1}">${x}</option>`).join('')}</select></label>`;
  return `<section class="band"><div class="in prod"><div>${pic(f)}</div><div class="stack"><div><span class="mut">${esc(f.brand)}</span><h1>${esc(f.name)}</h1></div><p>${[f.concentration, f.gender && 'For ' + (f.gender === 'unisex' ? 'everyone' : f.gender), cap(f.segment)].filter(Boolean).map(esc).join(' · ')}</p><p class="mut">${ratingLine(f)}</p><div>${os.map(offer).join('')}</div><p class="mut">The store's checkout page has the final price, stock and shipping cost.</p><button data-cmp="${f.slug}" aria-pressed="${cmp.includes(f.slug)}">${cmp.includes(f.slug) ? 'Comparing' : 'Compare'}</button></div></div></section>
<section class="band dark"><div class="in"><h2>What it smells like</h2><div class="notes">${nt}</div><p class="mut" style="margin-top:22px">${f.notes_source ? `Notes as listed by ${esc(f.notes_source)}. ` : ''}We assign the scent families: ${f.families.map(k => FAM[k][0].toLowerCase()).join(', ') || 'not assigned yet'}.</p></div></section>
<section class="band"><div class="in two"><div class="stack"><h2>How it wears</h2><p><b>Longevity</b><br>${m(v.longevity, 'longevity')}</p><p><b>Projection</b><br>${m(v.projection, 'projection')}</p><p><b>Shopper rating</b><br>${m(v.avg, 'rating')}</p><p class="mut">These come only from reviews left on Scent District (${v.count} so far). We publish low ratings as well as high ones.</p>${v.items.map(r => `<p><b>${esc(r.author)}</b>, ${r.rating} of 5${r.connection ? `<br><i>Connection: ${esc(r.connection)}</i>` : ''}<br>${esc(r.body)}</p>`).join('')}</div>
<div class="stack"><h2>Worn it? Rate it</h2>${STATIC ? '<p>Reviews open when the site is running on its server. Each one is checked before it appears.</p>' : `<form class="f" data-form="review" data-slug="${f.slug}"><label>Display name<input name="author" id="r-author" maxlength="40" required></label>${five('rating', 'Overall', ['1, poor', '2', '3', '4', '5, excellent'], 1)}${five('longevity', 'How long it lasted', ['Under 2 hours', '2 to 4 hours', '4 to 6 hours', '6 to 8 hours', 'Over 8 hours'])}${five('projection', 'How far it carried', ['Skin only', 'Close', 'Arm\'s length', 'Strong', 'Fills a room'])}<label>Your review<textarea name="body" id="r-body" rows="4" maxlength="1500"></textarea></label><label>Do you have a connection to this brand or a store? Did you get it free?<input name="connection" id="r-connection" maxlength="120" placeholder="Leave empty if none"></label><label style="display:flex;gap:10px;align-items:center"><input type="checkbox" name="used" id="r-used" required style="width:24px;min-height:24px;margin:0;flex:none">I have used this fragrance and this is my honest opinion.</label><input name="website" tabindex="-1" autocomplete="off" aria-hidden="true" style="position:absolute;left:-9999px"><button class="gold">Send review</button><p role="status"></p></form>`}</div></div></section>${like.length ? `<section class="band" style="background:var(--c2)"><div class="in"><h2 style="margin-bottom:22px">Similar scents</h2>${grid(like)}</div></section>` : ''}`;
}
function matches() {
  if (!P.like.length) return '<p>Choose at least one scent family to see your matches.</p>';
  const avoid = P.avoid.toLowerCase().split(',').map(x => x.trim()).filter(Boolean);
  const l = D.fragrances.filter(f => (!P.gender || f.gender === P.gender || f.gender === 'unisex') && (!P.seg || f.segment === P.seg) && (!P.max || !anyPrice() || from(f)?.price < +P.max) && !avoid.some(a => allNotes(f).some(n => n.toLowerCase().includes(a))))
    .map(f => { const hit = f.families.filter(k => P.like.includes(k)); return { f, hit, s: hit.length / P.like.length + hit.length / (f.families.length || 1) }; }).filter(x => x.hit.length).sort((a, b) => b.s - a.s);
  return l.length ? `<div class="grid">${l.map(x => card(x.f).replace('<div class="row">', `<span>Matches ${x.hit.map(k => FAM[k][0].toLowerCase()).join(' and ')}</span><div class="row">`)).join('')}</div>` : '<p>Nothing listed fits all of that yet. Try removing a limit.</p>';
}
const find = () => `<section class="band dark"><div class="in"><h1>Find my scent</h1><p style="margin:14px 0 18px">What do you like to smell?</p><div class="chips" id="likes">${famChips(k => P.like.includes(k), 'like')}</div><div class="fil" style="margin-bottom:0"><label>For<select id="p-gender">${opts(P.gender, G)}</select></label><label>Type<select id="p-seg">${opts(P.seg, SG)}</select></label>${anyPrice() ? `<label>Budget<select id="p-max">${opts(P.max, MX)}</select></label>` : ''}<label>Notes to avoid<input id="p-avoid" value="${esc(P.avoid)}" placeholder="oud, rose"></label></div></div></section><section class="band"><div class="in"><h2 style="margin-bottom:22px">Your matches</h2><div id="match">${matches()}</div></div></section>`;
function compare() {
  const l = cmp.map(s => D.fragrances.find(f => f.slug === s)).filter(Boolean);
  if (!l.length) return `<section class="band"><div class="in stack"><h1>Compare</h1><p>Tap Compare on up to three fragrances to see them side by side.</p>${A('/shop', 'Browse fragrances', 'btn gold')}</div></section>`;
  const row = (t, fn) => `<tr><th scope="row">${t}</th>${l.map(f => `<td>${fn(f)}</td>`).join('')}</tr>`;
  return `<section class="band"><div class="in"><h1 style="margin-bottom:22px">Compare</h1><div class="scroll"><table style="min-width:${160 + l.length * 190}px"><tr><td></td>${l.map(f => `<td style="width:${Math.floor(84 / l.length)}%">${pic(f)}<h3 style="margin-top:10px">${A('/f/' + f.slug, esc(f.name))}</h3><span class="mut">${esc(f.brand)}</span></td>`).join('')}</tr>${row('Lowest listed price', f => { const o = from(f); return o ? `<span class="price">${cash(o.price, o.currency)}</span><br>${esc(o.size)} at ${esc(R[o.retailer].name)}` : 'See store'; })}${row('Type', f => [f.concentration, cap(f.gender), cap(f.segment)].filter(Boolean).map(esc).join(', '))}${row('Scent family', f => f.families.map(k => FAM[k][0]).join(', '))}${row('Notes', f => allNotes(f).map(esc).join(', '))}${row('Longevity', f => f.reviews.longevity ? f.reviews.longevity + ' of 5' : 'No reports yet')}${row('Projection', f => f.reviews.projection ? f.reviews.projection + ' of 5' : 'No reports yet')}${row('Ratings', ratingLine)}${row('', f => `<button data-cmp="${f.slug}">Remove</button>`)}</table></div></div></section>`;
}
const about = () => { const p = D.retailers.filter(r => r.paid); return `<section class="band"><div class="in stack"><h1>How we make money</h1><p>Scent District doesn't sell fragrance. When a store has accepted us into its affiliate program, its Buy Now button carries a tracking code. If you then buy, the store pays us a commission. You pay the store's normal price.</p><p><b>${p.length ? 'Stores that pay us now: ' + p.map(r => esc(r.name)).join(', ') + '.' : 'No store pays us right now. Every current link is a plain link.'}</b></p><p>Commission doesn't change search order, matches or trending. Featured items are our own picks.</p><h2>What we check</h2><p>We confirm each store's website and show its prices and photos only once it allows us to. Prices older than ${D.price_max_age_days} days are hidden. We don't claim a store is authorized by a brand unless we have confirmed it, and each store's status is shown on the home page.</p></div></section>`; };
const privacy = () => `<section class="band"><div class="in stack"><h1>Privacy</h1><p>When you tap Buy Now we record the listing, the time and the page you came from. We also store a visitor code made from your connection details. The code changes every day. Our database doesn't hold your IP address, though the server uses it briefly to block abuse and our host, Railway, may log it.</p><p>Your comparison list and scent choices stay in your browser. Reviews show the display name you enter.</p><p>Fonts load from Google, so Google receives your IP address when a page opens. We don't run ads or sell your information.</p><p>This site is meant for adults and we don't knowingly collect information from children under 13.</p>${contact('To ask what we hold or have a review deleted, write to')}<p>After you leave for a store, that store and its affiliate network may set their own cookies under their own policies.</p></div></section>`;
const contact = t => D.contact ? `<p>${t} <a href="mailto:${esc(D.contact)}">${esc(D.contact)}</a>.</p>` : '';
const terms = () => `<section class="band"><div class="in stack"><h1>Terms and reviews policy</h1><p>We list and compare fragrance. We don't sell, ship or stock it. Your purchase is with the store you choose, under its terms, and it handles refunds and product problems.</p><p>We try to keep listings right, but prices, stock and formulas change. Check the store's page before you buy, and check the ingredients there if you have allergies.</p><h2>Brands and photos</h2><p>Brand and product names belong to their owners. We use them only to say which product a listing is for. We aren't affiliated with or endorsed by any brand. We show a store's photos only with its permission.</p><h2>Reviews</h2><p>You must have used the fragrance, and you must say if you have a connection to a brand or store. We check each review before it appears. We reject one only if it is spam, fake, abusive, off topic or shares private information. We never reject one for a low rating, and we don't write or buy reviews.</p><p>You keep ownership of your review and let us show it on this site. Don't post anything you don't have the right to share.</p><h2>Report a problem</h2><p>If you own a brand, photo or text shown here and want it corrected or removed, tell us which page and what the problem is.</p>${contact('Write to')}</div></section>`;
const missing = () => `<section class="band"><div class="in stack"><h1>Page not found</h1><p>That fragrance or page isn't listed.</p>${A('/shop', 'Browse fragrances', 'btn gold')}</div></section>`;

/* ---- app ---- */
const where = () => { if (!STATIC) return location.pathname; const h = location.hash.slice(1); return !h || h === 'home' ? '/' : h.startsWith('f-') ? '/f/' + h.slice(2) : '/' + h; };
function tray() { const t = $('#tray'); t.hidden = !cmp.length || where() === '/compare'; t.innerHTML = `<span>${cmp.length} of 3 to compare</span>${A('/compare', 'Compare now', 'btn gold')}`; }
function draw(top) {
  const p = where(), pg = { '/': home, '/shop': shop, '/find': find, '/compare': compare, '/about': about, '/privacy': privacy, '/terms': terms }[p];
  $('#app').innerHTML = pg ? pg() : p.startsWith('/f/') ? product(p.slice(3)) : missing();
  document.querySelectorAll('header [data-go]').forEach(a => { a.dataset.go === p && p !== '/' ? a.setAttribute('aria-current', 'page') : a.removeAttribute('aria-current'); if (STATIC) a.href = href(a.dataset.go); });
  tray(); if (top) scrollTo(0, 0);
}
function go(p) { if (STATIC) { if (where() === p) draw(1); else location.hash = href(p).slice(1); } else { if (p !== location.pathname) history.pushState(null, '', p); draw(1); } }
addEventListener('popstate', () => { if (!STATIC && D) draw(); }); addEventListener('hashchange', () => { if (STATIC) draw(1); });
document.addEventListener('click', e => {
  const t = e.target.closest('[data-go],[data-cmp],[data-fam],[data-like],[data-shopfam],[data-clear]'); if (!t || !D) return; const d = t.dataset;
  if (d.go) { if (e.metaKey || e.ctrlKey || e.shiftKey) return; e.preventDefault(); if (d.go === '/shop') F = { ...blank(), gender: d.gender || '' }; go(d.go); }
  else if (d.cmp) { if (cmp.includes(d.cmp)) cmp = cmp.filter(x => x !== d.cmp); else cmp = [...cmp, d.cmp].slice(-3); save('sd-compare', cmp); if (where() === '/compare') draw(); else { document.querySelectorAll('[data-cmp]').forEach(b => { const on = cmp.includes(b.dataset.cmp); b.setAttribute('aria-pressed', on); b.textContent = on ? 'Comparing' : 'Compare'; }); tray(); } }
  else if (d.shopfam) { F = { ...blank(), fam: d.shopfam }; go('/shop'); }
  else if (d.fam) { F.fam = F.fam === d.fam ? '' : d.fam; document.querySelectorAll('[data-fam]').forEach(b => b.setAttribute('aria-pressed', b.dataset.fam === F.fam)); $('#res').innerHTML = results(); }
  else if (d.like) { P.like = P.like.includes(d.like) ? P.like.filter(x => x !== d.like) : [...P.like, d.like]; t.setAttribute('aria-pressed', P.like.includes(d.like)); save('sd-prefs', P); $('#match').innerHTML = matches(); }
  else { F = blank(); draw(); }
});
document.addEventListener('input', e => { const i = e.target.id; if (['q', 'gender', 'seg', 'max', 'sort'].includes(i)) { F[i] = e.target.value; $('#res').innerHTML = results(); } else if (/^p-/.test(i)) { P[i.slice(2)] = e.target.value; save('sd-prefs', P); $('#match').innerHTML = matches(); } });
document.addEventListener('submit', async e => {
  const f = e.target; if (!f.dataset.form) return; e.preventDefault(); const v = Object.fromEntries(new FormData(f));
  if (f.dataset.form === 'search') { F = { ...blank(), q: v.q }; return go('/shop'); }
  const s = f.querySelector('[role=status]'); s.textContent = 'Sending…';
  try { const r = await fetch('/api/reviews', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ ...v, slug: f.dataset.slug }) }), j = await r.json(); if (!r.ok) throw Error(j.error); f.reset(); s.textContent = 'Thanks. It will appear once it has been checked.'; } catch (x) { s.textContent = x.message || 'It did not send. Try again.'; }
});
(async () => {
  try { D = STATIC || await fetch('/api/catalog').then(r => { if (!r.ok) throw 0; return r.json(); }); } catch { $('#disc').textContent = ''; $('#app').innerHTML = '<section class="band"><div class="in"><h1>Listings didn\'t load</h1><p>Refresh the page to try again.</p></div></section>'; return; }
  R = Object.fromEntries(D.retailers.map(r => [r.slug, r]));
  $('#disc').innerHTML = (D.retailers.some(r => r.paid) ? 'We earn a commission when you buy through links to these stores: ' + D.retailers.filter(r => r.paid).map(r => esc(r.name)).join(', ') + '. ' : 'No store pays us yet. When one does, we will say so beside its links. ') + A('/about', 'How we make money');
  document.querySelectorAll('footer [data-go]').forEach(a => a.href = href(a.dataset.go));
  draw();
})();
}
