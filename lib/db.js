'use strict';
// Database schema and access. Uses SQLite built into Node, so there is nothing to install.
const DatabaseSync = process.versions.bun ? require('bun:sqlite').Database : require('node:sqlite').DatabaseSync;
const fs = require('node:fs');
const path = require('node:path');

const SCHEMA = `
PRAGMA journal_mode=WAL; PRAGMA foreign_keys=ON;
CREATE TABLE IF NOT EXISTS networks(
  id INTEGER PRIMARY KEY, name TEXT NOT NULL UNIQUE,
  affiliate_id TEXT NOT NULL DEFAULT '',          -- your publisher ID on this network
  link_template TEXT NOT NULL,                    -- {affiliate_id} {merchant_id} {click_id} {url} {url_raw}
  postback_token TEXT NOT NULL,                   -- secret for server-to-server conversion pings
  signup_url TEXT NOT NULL DEFAULT '');
CREATE TABLE IF NOT EXISTS retailers(
  id INTEGER PRIMARY KEY, slug TEXT NOT NULL UNIQUE, name TEXT NOT NULL,
  domain TEXT NOT NULL,                           -- outbound links must stay on this domain
  verified INTEGER NOT NULL DEFAULT 0, verified_on TEXT, verified_source TEXT,
  authorization_note TEXT NOT NULL DEFAULT 'Brand authorization not confirmed',
  data_ok INTEGER NOT NULL DEFAULT 0,             -- store allows its prices and photos to be shown here
  active INTEGER NOT NULL DEFAULT 1);
CREATE TABLE IF NOT EXISTS programs(
  id INTEGER PRIMARY KEY, retailer_id INTEGER NOT NULL REFERENCES retailers(id),
  network_id INTEGER NOT NULL REFERENCES networks(id), merchant_id TEXT NOT NULL DEFAULT '',
  status TEXT NOT NULL DEFAULT 'not_applied' CHECK(status IN('not_applied','applied','approved','rejected','paused')),
  terms TEXT NOT NULL DEFAULT '', source_url TEXT NOT NULL DEFAULT '', UNIQUE(retailer_id,network_id));
CREATE TABLE IF NOT EXISTS fragrances(
  id INTEGER PRIMARY KEY, slug TEXT NOT NULL UNIQUE, name TEXT NOT NULL, brand TEXT NOT NULL,
  concentration TEXT, gender TEXT CHECK(gender IN('men','women','unisex')),
  segment TEXT CHECK(segment IN('designer','niche')),
  families TEXT NOT NULL DEFAULT '[]', notes TEXT NOT NULL DEFAULT '{}', notes_source TEXT,
  featured INTEGER NOT NULL DEFAULT 0, published INTEGER NOT NULL DEFAULT 0,
  created_at TEXT NOT NULL DEFAULT (datetime('now')));
CREATE TABLE IF NOT EXISTS offers(
  id INTEGER PRIMARY KEY, fragrance_id INTEGER NOT NULL REFERENCES fragrances(id),
  retailer_id INTEGER NOT NULL REFERENCES retailers(id), size TEXT NOT NULL DEFAULT '',
  price_cents INTEGER, currency TEXT NOT NULL DEFAULT 'USD', price_note TEXT,
  availability TEXT NOT NULL DEFAULT 'unknown' CHECK(availability IN('listed','in_stock','backordered','out_of_stock','unknown')),
  url TEXT NOT NULL, image_url TEXT, gtin TEXT, checked_on TEXT NOT NULL,
  active INTEGER NOT NULL DEFAULT 1,
  UNIQUE(retailer_id,url,size));
CREATE TABLE IF NOT EXISTS clicks(
  id TEXT PRIMARY KEY, offer_id INTEGER NOT NULL REFERENCES offers(id),
  retailer_id INTEGER NOT NULL, fragrance_id INTEGER NOT NULL, network_id INTEGER,
  paid INTEGER NOT NULL, bot INTEGER NOT NULL, visitor TEXT, page TEXT,
  created_at TEXT NOT NULL DEFAULT (datetime('now')));
CREATE INDEX IF NOT EXISTS clicks_time ON clicks(created_at);
CREATE TABLE IF NOT EXISTS conversions(
  id INTEGER PRIMARY KEY, network_id INTEGER NOT NULL REFERENCES networks(id), order_id TEXT NOT NULL,
  click_id TEXT REFERENCES clicks(id),            -- NULL when the network sent an ID we do not know
  sale_cents INTEGER NOT NULL, commission_cents INTEGER NOT NULL,
  status TEXT NOT NULL CHECK(status IN('pending','approved','reversed')),
  occurred_at TEXT NOT NULL, source TEXT NOT NULL, updated_at TEXT NOT NULL DEFAULT (datetime('now')),
  UNIQUE(network_id,order_id));
CREATE TABLE IF NOT EXISTS reviews(
  id INTEGER PRIMARY KEY, fragrance_id INTEGER NOT NULL REFERENCES fragrances(id), author TEXT NOT NULL,
  rating INTEGER NOT NULL CHECK(rating BETWEEN 1 AND 5),
  longevity INTEGER CHECK(longevity BETWEEN 1 AND 5), projection INTEGER CHECK(projection BETWEEN 1 AND 5),
  body TEXT NOT NULL DEFAULT '', connection TEXT NOT NULL DEFAULT '', reject_reason TEXT, status TEXT NOT NULL DEFAULT 'pending' CHECK(status IN('pending','approved','rejected')),
  created_at TEXT NOT NULL DEFAULT (datetime('now')));
`;

function open(file) {
  if (file !== ':memory:') fs.mkdirSync(path.dirname(file), { recursive: true });
  const db = new DatabaseSync(file);
  db.exec(SCHEMA);
  const q = {
    raw: db,
    all: (s, ...a) => db.prepare(s).all(...a),
    get: (s, ...a) => db.prepare(s).get(...a),
    run: (s, ...a) => db.prepare(s).run(...a),
    tx(fn) { db.exec('BEGIN IMMEDIATE'); try { const r = fn(); db.exec('COMMIT'); return r; } catch (e) { db.exec('ROLLBACK'); throw e; } },
  };
  if (!q.get('SELECT 1 x FROM networks')) require('./seed').seed(q);
  return q;
}
module.exports = { open };
