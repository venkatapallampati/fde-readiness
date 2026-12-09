---
table: fde_lab.gold.dim_seller
layer: gold
domain: seller
grain: one row per seller_id
primary_key: seller_id
load_type: full
scd_type: 1
source_tables:
  - olist_sellers_dataset
  - olist_geolocation_dataset
owner: TBD
version: 0.1
status: draft
---

# Purpose

Provides one current, analysis-ready record for each seller, including the seller's registered location and region.

# Mapping

| Target Column | Target Data Type | Source Table.Column | Source Data Type | Transformation Rule | Nullable(Y/N) | Business Definition |
| --- | --- | --- | --- | --- | --- | --- |
| seller_id | STRING | olist_sellers_dataset.seller_id | STRING(32) | Trim whitespace; primary key; do not generate a surrogate key because the source is a static snapshot with one unique row per seller. | N | Unique identifier for a seller. |
| seller_zip_code_prefix | STRING | olist_sellers_dataset.seller_zip_code_prefix | STRING(5) | Keep as a string and trim whitespace; validate against `^\d{5}$` to preserve leading zeroes. | N | First five digits of the seller's registered postal address. |
| seller_city_raw | STRING | olist_sellers_dataset.seller_city | STRING | Trim whitespace; preserve the original source value for audit purposes. | N | Uncleaned seller city as registered in the source. |
| seller_city | STRING | olist_sellers_dataset.seller_city; olist_geolocation_dataset.geolocation_city | STRING; STRING | See Business Rules: city cleaning. | Y | Cleaned seller city for the registered address. |
| seller_state | STRING | olist_sellers_dataset.seller_state | STRING(2) | Trim whitespace and uppercase. Validate against the 27 Brazilian state codes; source values use 23 codes. | N | Brazilian state for the seller's registered address. |
| seller_region | STRING | olist_sellers_dataset.seller_state | STRING(2) | Trim and uppercase the source state, then map to an IBGE macro-region: Norte, Nordeste, Centro-Oeste, Sudeste, or Sul. | N | Brazilian macro-region derived from the seller state. |
| seller_latitude | DOUBLE | olist_geolocation_dataset.geolocation_lat | DECIMAL | Aggregate by geolocation zip prefix after excluding points outside the Brazil rough bounding box: latitude between -34 and 5.5 and longitude between -74 and -34. Take the median latitude. Return null when no qualifying zip-prefix match remains. | Y | Median latitude for the seller zip-prefix area. |
| seller_longitude | DOUBLE | olist_geolocation_dataset.geolocation_lng | DECIMAL | Aggregate by geolocation zip prefix after excluding points outside the Brazil rough bounding box: latitude between -34 and 5.5 and longitude between -74 and -34. Take the median longitude. Return null when no qualifying zip-prefix match remains. | Y | Median longitude for the seller zip-prefix area. |
| etl_load_timestamp | TIMESTAMP | - | - | Set to the transformation run timestamp in UTC. | N | Timestamp when the seller dimension row was loaded or refreshed. |

# Sources and Joins

| Source Table | Alias | Join Type | Join Key | Cardinality | Filter / Pre-aggregation |
|---|---|---|---|---|---|
| olist_sellers_dataset | sellers | Base | seller_id | One row per seller | Keep 3,095 seller rows. |
| olist_geolocation_dataset | geo | Left | sellers.seller_zip_code_prefix = geo.geolocation_zip_code_prefix | Many-to-one after rollup | Filter rough out-of-Brazil coordinate points, aggregate to one row per geolocation zip prefix using median latitude and longitude and the most frequent city and state. |

# Business Rules and Edge Cases

- Seller location means the registered seller address, not the location from which goods ship.
- Seller city cleaning order is: trim whitespace, lowercase, split before the first `/`, `\`, or `,`, replace `´` with `'`, strip accents (Unicode NFKD-normalize, then remove combining marks), apply the abbreviation lookup (`sbc` → `sao bernardo do campo`), test validity, fall back to geolocation, then set null if no fallback city exists.
- A cleaned seller city is invalid when it exactly matches a 2-letter Brazilian state code, contains `@`, or contains a digit.
- Normalize geolocation city values by trimming, lowercasing, replacing `´` with `'`, and stripping accents before counting candidates. Choose the most frequent value per zip prefix; break ties by selecting the alphabetically first normalized city.
- Keep parenthetical text in the city, including values such as `arraial d'ajuda (porto seguro)`.
- Map seller region by state code as follows: Norte = AC, AP, AM, PA, RO, RR, TO; Nordeste = AL, BA, CE, MA, PB, PE, PI, RN, SE; Centro-Oeste = DF, GO, MT, MS; Sudeste = ES, MG, RJ, SP; Sul = PR, RS, SC.
- Do not include seller activity metrics such as order count or first/last sale date in this dimension; those measures change over time and belong in a fact or aggregate table.
- Apply a full-overwrite, Type 1 load because the source is a static seller snapshot and contains no seller history.

  ## City cleaning examples:

  | Raw | Cleaned | Rule step |
  |---|---|---|
  | `sbc/sp`, `sbc` | `sao bernardo do campo` | Split before `/` when present, then apply the `sbc` abbreviation lookup. |
  | `novo hamburgo, rio grande do sul, brasil` | `novo hamburgo` | Split before the first comma. |
  | `sp / sp` | `sao paulo` | Split to `sp`; recognize it as a state code and use the most frequent normalized geolocation city for the zip prefix. |
  | `04482255` | `rio de janeiro` | Detect a digit and use the most frequent normalized geolocation city for the zip prefix. |
  | `vendas@creditparts.com.br` | `maringa` | Detect `@` and use the most frequent normalized geolocation city for the zip prefix. |
  | `santa barbara d´oeste` | `santa barbara d'oeste` | Replace `´` with `'`. |

# Data Quality Checks

- Gold row count must equal the source seller row count of 3,095.
- `seller_id` must be unique and non-null.
- `seller_zip_code_prefix` must match `^\d{5}$`.
- `seller_state` must be in the valid Brazilian state-code set.
- `seller_region` must be non-null.
- Seller coordinates must be within the Brazil rough bounding box or null.
- Exactly 7 rows (zip prefixes 02285, 07412, 37708, 71551, 72580, 82040, 91901) have null coordinates.
- Every `olist_order_items_dataset.seller_id` must resolve to `dim_seller.seller_id`; no orphan sellers are expected.
- After cleaning or geolocation fallback, `seller_city` must contain no `@`, `/`, `\`, or digits; parenthetical text is permitted.
- Any check failure fails the load, except the null-coordinate count, which logs a warning."

# Open Questions

- **Q1:** What is the approved definition of an active seller? | **Impact:** whether an activity metric should be added to dim_seller | **Proposed default:** Do not add activity metrics until the business definition is approved; keep them out of this dimension.
