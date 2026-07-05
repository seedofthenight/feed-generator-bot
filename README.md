# Feed Generator Bot

A Telegram bot that turns a store's product catalog into ready-to-use e-commerce feeds — Kaspi XML, Yandex YML, Google Merchant XML, Meta Catalog CSV — without the merchant touching a spreadsheet formula or a line of XML.

Built as a real SaaS product: multi-tenant (each user gets isolated stores/catalogs), subscription tiers with manual payment approval, background job queue for imports/exports, and a public landing page.

## Why this exists

Small online stores in the CIS region (Kazakhstan/Russia) usually have their product data in a messy Excel file and need to publish it to multiple marketplaces/ad platforms, each with its own feed format and field requirements. Doing this by hand is repetitive and error-prone. This bot automates the whole pipeline: import once, validate, export to any platform.

## Core features

- **Product management** — add manually or bulk-import from Excel/CSV
- **Feed import** — parse an existing XML/YML feed and pull in store name, currency, categories, products
- **Feed generation** — Kaspi XML, Yandex YML, Google Merchant XML, Meta Catalog CSV, generic CSV
- **Multi-store** — one user can run several independent stores, each with its own products, categories, currency, and target platform
- **Catalog validation** — per-platform checks (Kaspi/Yandex/Google/Meta have different required fields), separates hard errors from soft warnings
- **Background job queue** — imports and feed generation run as async workers, not blocking the bot
- **Subscription tiers** (Free/Pro/Business) with manual payment review — admin approves/rejects payment screenshots sent in-chat
- **Referral program** — invite users, earn temporary Pro access once the invitee actually imports products or generates a feed (not just on `/start`, to prevent abuse)
- **Edit history** — every store/product change is logged and viewable via `/history`
- **Backup/export** — XLSX, CSV, current feed, or full SQLite dump as a ZIP
- **Landing page** — a simple static page in `landing/` for the product itself

## Tech stack

- Python 3.11, [aiogram 3](https://docs.aiogram.dev/) (async Telegram Bot framework)
- SQLite (swappable for PostgreSQL — see note below)
- `openpyxl` / `pandas` for Excel/CSV handling
- `defusedxml` for safe XML parsing (hardened against entity-expansion / "billion laughs" attacks)
- Custom async task queue for background imports/generation

## Some engineering details worth mentioning

This started as an MVP and went through several correctness/security passes:

- **Multi-tenant isolation** — every Telegram user gets their own default store; catalogs never leak between users, including inside background jobs (a queued job keeps the `store_id` it was created with, even if the user switches stores before the job runs).
- **XML parsed with `defusedxml`**, not the stdlib parser, specifically to avoid entity-expansion DoS attacks from untrusted feed uploads.
- **User-supplied text is HTML-escaped** before being rendered in Telegram messages, so a product name containing `<`, `>` or `&` can't break message formatting.
- **Idempotent payment approval** — `/approve` and `/reject` can't double-process the same payment request.
- **Price/URL normalization** — handles messy real-world input like `"1 234,50 ₽"` or stray whitespace instead of trusting the source data blindly.
- **Bulk inserts use `executemany`** instead of row-by-row writes for large imports.

## Running it

```bash
pip install -r requirements.txt
cp .env.example .env   # fill in your own bot token
python bot.py
```

See `.env.example` for all configuration options (rate limits, import size limits, subscription defaults, payment instructions text, etc).

## Note on scale

This is the SQLite version, built for an MVP and moderate load. For a larger public-facing service, the natural next step is PostgreSQL + Redis + dedicated worker processes instead of the in-process async queue.

## Status

Actively used in production for a real client (a Russian/Kazakh online store network). Screenshots/demo available on request.

---

*Note: the original commit history and product database aren't included here since they contain real user/business data. This repo is a cleaned snapshot of the codebase for portfolio purposes.*
