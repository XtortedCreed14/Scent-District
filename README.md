# Notevane

Fragrance comparison site with tracked affiliate links and a business dashboard. Needs Node 22.13 or newer and nothing else.

## Run it

    ADMIN_PASSWORD=choose-a-long-one node --no-warnings server.js

The site is at http://localhost:3000 and the dashboard at http://localhost:3000/dashboard. Run the tests with `npm test`.

## Put it online

Use any host that runs a Dockerfile and offers a persistent disk. Mount the disk at `/data`; without it, clicks and sales are lost on every deploy. Run one instance only, because the database is a single file. Back up `/data` daily.

| Setting | What it does |
|---|---|
| `ADMIN_PASSWORD` | Required for the dashboard |
| `SITE_URL` | Your address, such as https://example.com. Needed for secure cookies and the sitemap |
| `TRUST_PROXY=1` | Set this when the host puts a proxy in front, as most do |
| `DATA_DIR` | Database folder. The Dockerfile sets `/data` |
| `PRICE_MAX_AGE_DAYS` | Prices older than this are hidden. Default 7 |
| `CONTACT_EMAIL` | Shown on the Terms and Privacy pages. Set this before launch |
| `CURRENCY` | Default USD. Imports in other currencies are refused |

## Start earning

1. Put the site online. Networks review a live site before accepting it.
2. Apply to the programs listed under Dashboard > Partners.
3. When accepted, enter your publisher ID on the network and the store ID on the program, then set it to Approved.
4. Tap one Buy Now link and compare it with a link made in the network's own link builder. The built-in templates for Rakuten, Awin and CJ were not tested against live accounts. Edit the template if the format differs.
5. Import the store's product feed under Catalog. This brings licensed photos and fresh prices. Repeat at least weekly.
6. Import the network's transaction report under Sales reports, or give the network your automatic reporting URL.

New networks and stores are added in the dashboard, without code.

## What the starting data is

- Nine fragrances from Luckyscent, FragranceNet and Twisted Lily, read from their own pages on Dec 25 to 28, 2026. No price updates by itself.
- Jomashop and Sephora are set up as programs to apply to, with no listings.
- No program is approved, so no link is paid yet. No affiliate program was found for Luckyscent; ask them.
- Brand authorization is not confirmed for any store. FragranceNet is a discounter, so check before calling it authorized.
- Prices and photos stay hidden until a store's program is approved or you tick "Allows us to show its prices and photos". Read each program's terms first.
- Longevity and projection come only from reviews on your site, so they start empty.

## Before launch

Have the About and Privacy pages checked by a lawyer, and have the name Notevane cleared by a trademark lawyer. The old name, Scent District, conflicted with thescentdistrict.com.

## Files

`server.js` routes and dashboard API. `lib/db.js` tables. `lib/affiliate.js` tracked links and imports. `lib/seed.js` starting data. `public/` the site and dashboard.

The catalog is sent to the browser in one piece. Past a few thousand live fragrances, move search to the server.
