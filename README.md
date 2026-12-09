# FDE Readiness

Olist e-commerce data warehouse work: bronze-to-gold transformations in Databricks (`fde_lab.gold.*`), plus the module work built on top of it (Genie, RAG, vector search, apps, agents).

## Project structure

```
.
├── CLAUDE.md                  Project instructions and conventions for Claude Code
├── data/olist/                Raw Olist CSVs (gitignored, do not edit)
├── docs/
│   ├── data_profile.md        Source of truth for data facts and join rules
│   ├── gold_model.md          Source of truth for gold table grain, columns, business definitions
│   ├── sttm/                  Source-to-target mappings (_template.md, dim_seller.md)
│   └── policies/              Return and shipping policies (to be added)
├── .claude/
│   ├── commands/              Slash commands (/generate-sttm)
│   └── skills/                Skills (validate-sttm)
├── m1-coding-assistants/      M1 learnings and assignment notes
├── m2-genie/                  M2 Genie work (SQL, instructions)
├── m3-rag/                    M3 RAG
├── m4-vector-search/          M4 vector search
├── m5-apps/                   M5 apps
└── m6-agents/                 M6 agents
```

## Data

Source: the 9 Olist CSV files in `data/olist/` (not committed; add them locally). Full detail is in [docs/data_profile.md](docs/data_profile.md).

| File | Rows | Grain (one row per) | Key |
|---|---:|---|---|
| `olist_orders_dataset.csv` | 99,441 | order | `order_id` |
| `olist_order_items_dataset.csv` | 112,650 | item line in an order | `order_id`, `order_item_id` |
| `olist_order_payments_dataset.csv` | 103,886 | payment entry in an order | `order_id`, `payment_sequential` |
| `olist_order_reviews_dataset.csv` | 99,224 | review and order pair | `review_id`, `order_id` |
| `olist_customers_dataset.csv` | 99,441 | customer record per order | `customer_id` |
| `olist_products_dataset.csv` | 32,951 | product | `product_id` |
| `olist_sellers_dataset.csv` | 3,095 | seller | `seller_id` |
| `olist_geolocation_dataset.csv` | 1,000,163 | coordinate sample for a zip prefix | none |
| `product_category_name_translation.csv` | 71 | category | `product_category_name` |

Key points:

- Count people with `customer_unique_id` (96,096), not `customer_id` (99,441).
- Items, payments and reviews are one-to-many from orders. Aggregate each to `order_id` before combining.
- Aggregate geolocation to one row per zip prefix before joining.
- Usable window for trends: 2017-01-01 to 2018-08-31. Data as-of date: 2018-10-17.

## Gold model

Target schema `fde_lab.gold`: `dim_customer`, `dim_seller`, `dim_product`, `dim_date`, `fact_orders`, `fact_order_items`, `fact_reviews`. Definitions are in [docs/gold_model.md](docs/gold_model.md); mappings are in `docs/sttm/`.
