'use strict';
// Builds preview.html: the storefront in one file, with plain store links and no tracking.
process.env.DB_FILE = ':memory:';
const fs = require('node:fs'), { catalog } = require('./server');
const r = f => fs.readFileSync(__dirname + '/public/' + f, 'utf8'), data = JSON.stringify(catalog()).replace(/</g, '\\u003c');
fs.writeFileSync(__dirname + '/preview.html', r('index.html')
  .replace('<title>Scent District</title>', '<title>Scent District</title>\n<meta name="claude:search" content="Storefront preview for a fragrance comparison marketplace. Visitors search and filter colognes and perfumes by scent family, compare up to three, get matches from their preferences, and follow links to the retailer. Black, cream and gold with a night skyline of perfume bottles. Also: cologne shop, perfume finder, affiliate store.">')
  .replace('<link rel="stylesheet" href="/style.css">', () => `<style>${r('style.css')}</style>`)
  .replace('<script src="/app.js"></script>', () => `<script>window.SD_STATIC=${data}</script><script>${r('app.js')}</script>`));
