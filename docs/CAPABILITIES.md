# Capability manifest

**Generated 2026-09-03 by `tools/gen_capability_manifest.py`. Do not edit.**

Produced by building a canonical product document with every field
populated, running the real `cpd_to_solr_doc` over it, and asking the live
Solr schema what happened. Nothing here is parsed or asserted by hand.

`indexed=no` means the field **cannot be filtered or searched on** — it can
still be sorted and faceted if it has docValues.

## What reaches the index

| Solr field | type | indexed | stored | docValues |
|---|---|---|---|---|
| `accessories` | string | yes | yes | yes |
| `attr_b_boxed` | boolean | yes | yes | no |
| `attr_f_weight` | pfloat | yes | yes | yes |
| `attr_i_size` | pint | yes | yes | yes |
| `attr_s_colour` | string | yes | yes | yes |
| `attributes_projected_by` | string | yes | yes | no |
| `availability_s` | string | yes | yes | yes |
| `badges` | string | yes | yes | yes |
| `brand_exact` | string | yes | yes | yes |
| `brand_text` | text_exact | yes | yes | no |
| `bundle_components` | string | yes | yes | yes |
| `catalog_id` | string | yes | yes | yes |
| `category_paths` | string | yes | yes | yes |
| `channel` | string | yes | yes | yes |
| `channel_visibility` | string | yes | yes | yes |
| `children` | string | yes | yes | yes |
| `content_hash` | string | yes | yes | no |
| `country_of_origin_s` | string | yes | yes | yes |
| `currency` | string | yes | yes | yes |
| `desc_en` | text_en | yes | yes | no |
| `display_min_s` | string | **no** | yes | no |
| `effective_from` | pdate | yes | yes | yes |
| `effective_to` | pdate | yes | yes | yes |
| `entitlement_tokens` | string | yes | yes | yes |
| `exclude_from_search_b` | boolean | yes | no | yes |
| `gtin` | string | yes | yes | yes |
| `id` | string | yes | yes | yes |
| `image_vector` | knn_384 | yes | yes | no |
| `inv_loc_i_avloc` | pint | **no** | no | yes |
| `inv_total_i` | pint | **no** | no | yes |
| `lead_time_days_i` | pint | yes | yes | yes |
| `legacy_id` | string | yes | yes | yes |
| `locations_in_stock` | string | yes | yes | yes |
| `manual_boost_f` | pfloat | **no** | no | yes |
| `manufacturer_exact` | string | yes | yes | yes |
| `manufacturer_text` | text_exact | yes | yes | no |
| `market` | string | yes | yes | yes |
| `mpn` | string | yes | yes | yes |
| `nterms_i` | pint | **no** | no | yes |
| `parent_id` | string | yes | yes | yes |
| `parent_rep_score_f` | pfloat | **no** | no | yes |
| `pos_i_txcat` | pint | yes | yes | yes |
| `price_flt_f_default` | pfloat | yes | no | yes |
| `price_flt_f_trade` | pfloat | yes | no | yes |
| `price_grp_f_default` | pfloat | **no** | no | yes |
| `price_grp_f_trade` | pfloat | **no** | no | yes |
| `primary_category` | string | yes | yes | yes |
| `product_id` | string | yes | yes | yes |
| `rating_bayes_f` | pfloat | yes | no | yes |
| `record_type` | string | yes | yes | yes |
| `replaced_by` | string | yes | yes | yes |
| `rollup_key` | string | yes | yes | yes |
| `site_id` | string | yes | yes | yes |
| `sku` | string | yes | yes | yes |
| `state_restrictions` | string | yes | yes | yes |
| `substitutes` | string | yes | yes | yes |
| `tenant_id` | string | yes | yes | yes |
| `text_vector` | knn_384 | yes | yes | no |
| `title_en` | text_en | yes | yes | no |
| `upc` | string | yes | yes | yes |
| `variant_id` | string | yes | yes | yes |
| `variant_rank_i` | pint | **no** | no | yes |
| `views_30d_i` | pint | **no** | no | yes |

## Model fields that never reach the index

Each of these is in the canonical document and is dropped on the way to
Solr. That is not automatically a bug — plenty of them are display-only —
but every one is a feature that **cannot be searched, filtered or faceted**,
and the code gives no sign of it.

- `attributes[].facetable`
- `attributes[].is_variant_axis`
- `attributes[].searchable`
- `content.features`
- `derived.auto_tags`
- `derived.completeness_score`
- `eligibility.embargo_until`
- `images[].alt_text`
- `images[].role`
- `images[].url`
- `images[].variant_axis_value`
- `merchandising.buried_for_queries`
- `merchandising.pinned_for_queries`
- `meta.enrichment`
- `meta.media_hash`
- `meta.provenance`
- `prices[].list_price`
- `scope.locale`
- `signals.purchases_30d`
- `signals.rating_avg`
- `signals.rating_count`

## What a request can actually ask for

Anything not in this list cannot be reached by a caller, however well
supported it is underneath.

| knob | default |
|---|---|
| `entitlement_tokens` | `*required*` |
| `facet_fields` | `—` |
| `filters` | `*required*` |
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
