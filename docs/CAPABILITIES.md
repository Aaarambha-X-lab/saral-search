# Capability manifest

**Generated 2026-08-15 by `tools/gen_capability_manifest.py`. Do not edit.**

Produced by building a canonical product document with every field
populated, running the real `cpd_to_solr_doc` over it, and asking the live
Solr schema what happened. Nothing here is parsed or asserted by hand.

`indexed=no` means the field **cannot be filtered or searched on** — it can
still be sorted and faceted if it has docValues.

## What reaches the index

| Solr field | type | indexed | stored | docValues |
|---|---|---|---|---|
| `attr_b_boxed` | boolean | yes | yes | no |
| `attr_f_weight` | pfloat | yes | yes | no |
| `attr_i_size` | pint | yes | yes | no |
| `attr_s_colour` | string | yes | yes | no |
| `availability_s` | string | yes | yes | no |
| `badges` | string | yes | yes | no |
| `brand_exact` | string | yes | yes | no |
| `brand_text` | text_exact | yes | no | no |
| `catalog_id` | string | yes | yes | no |
| `category_paths` | string | yes | yes | no |
| `channel` | string | yes | yes | no |
| `content_hash` | string | yes | yes | no |
| `display_min_s` | string | **no** | yes | no |
| `entitlement_tokens` | string | yes | yes | no |
| `exclude_from_search_b` | boolean | yes | no | no |
| `gtin` | string | yes | yes | no |
| `id` | string | yes | yes | no |
| `image_vector` | knn_384 | yes | yes | no |
| `inv_total_i` | pint | **no** | no | yes |
| `manual_boost_f` | pfloat | **no** | no | yes |
| `market` | string | yes | yes | no |
| `nterms_i` | pint | **no** | no | yes |
| `pos_i_c1` | pint | yes | yes | no |
| `price_grp_f_default` | pfloat | **no** | no | yes |
| `price_grp_f_trade` | pfloat | **no** | no | yes |
| `primary_category` | string | yes | yes | no |
| `product_id` | string | yes | yes | no |
| `rating_bayes_f` | pfloat | **no** | no | yes |
| `record_type` | string | yes | yes | no |
| `rollup_key` | string | yes | yes | no |
| `site_id` | string | yes | yes | no |
| `sku` | string | yes | yes | no |
| `tenant_id` | string | yes | yes | no |
| `text_vector` | knn_384 | yes | yes | no |
| `title_en` | text_en | yes | yes | no |
| `variant_id` | string | yes | yes | no |
| `views_30d_i` | pint | **no** | no | yes |

## Model fields that never reach the index

Each of these is in the canonical document and is dropped on the way to
Solr. That is not automatically a bug — plenty of them are display-only —
but every one is a feature that **cannot be searched, filtered or faceted**,
and the code gives no sign of it.

- `attributes[].key`
- `availability.lead_time_days`
- `content.features`
- `content.long_desc`
- `content.manufacturer`
- `content.short_desc`
- `derived.auto_tags`
- `derived.completeness_score`
- `eligibility.state_restrictions`
- `identity.legacy_id`
- `identity.mpn`
- `identity.upc`
- `images[].alt_text`
- `images[].role`
- `images[].url`
- `merchandising.buried_for_queries`
- `merchandising.pinned_for_queries`
- `meta.media_hash`
- `prices[].currency`
- `prices[].list_price`
- `prices[].price_group`
- `relationships.accessories`
- `relationships.bundle_components`
- `relationships.children`
- `relationships.parent_id`
- `relationships.replaced_by`
- `relationships.substitutes`
- `scope.locale`
- `signals.purchases_30d`
- `signals.rating_avg`

## What a request can actually ask for

Anything not in this list cannot be reached by a caller, however well
supported it is underneath.

| knob | default |
|---|---|
| `entitlement_tokens` | `*required*` |
| `facet_fields` | `—` |
| `locale` | `en-US` |
| `match_mode` | `all_partial` |
| `nav_state` | `*required*` |
| `page_type` | `search` |
| `profile` | `—` |
| `q` | `*required*` |
| `rerank` | `False` |
| `rows` | `24` |
| `semantic` | `False` |
| `site_id` | `US` |
| `sort_stack` | `*required*` |
| `start` | `0` |
