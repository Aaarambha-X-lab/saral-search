# What a real commerce SKU actually carries

Our canonical document emits **37 Solr fields**. A real e-commerce product carries
several hundred. This enumerates them so the data model is designed against the
domain rather than against the test corpus.

Read it as: **~110 universal attributes every vertical needs**, plus **20-45 more
per vertical**. A platform serving five verticals is looking at 250-400
attribute definitions, which is why a registry — not per-document booleans — is
the only workable design.

Marked 🔴 where we have nothing today.

---

## A · UNIVERSAL — every product, every vertical

### A1 Identity (15)
sku · product_id · variant_id · parent_id · rollup_key · style_code ·
gtin/ean/upc · mpn · isbn · asin · supplier_sku · manufacturer_part_number ·
brand · manufacturer · legacy_id

### A2 Scope (9)
tenant · site · catalogue · locale · channel · market/country · currency ·
effective_from · effective_to

### A3 Content (12)
title · subtitle · short_description · long_description · feature bullets ·
keywords · marketing copy · care instructions · warranty text · spec sheet ·
size guide · 🔴 FAQ / Q&A text

### A4 Taxonomy (9)
primary_category · category_paths (multi) · department · collection / line ·
season · 🔴 external taxonomy (Google product category, UNSPSC) · tags ·
merchandising groups · position_in_category

### A5 Pricing (18) — 🔴 our weakest area
list_price · sale_price · was_price *(legal display in EU/UK)* · cost · margin ·
MSRP · price_group / tier · 🔴 contract_price *(per customer)* · currency ·
tax_class · tax_rate · price_valid_from/to · 🔴 unit_price *(per UoM)* ·
🔴 quantity_breaks / bulk tiers · 🔴 MOQ · promotional_flag · 🔴 price_basis
*(per each / per m² / per 100g)*

### A6 Availability (11)
status · quantity_total · 🔴 quantity_by_location · backorderable ·
preorder_date · lead_time_days · restock_date · 🔴 safety_stock ·
🔴 allocation · drop_ship_flag · 🔴 calendar availability *(rental)*

### A7 Logistics & shipping (14) — 🔴 entirely absent
weight · dimensions L×W×H · packed dimensions · shipping_class ·
hazmat_class · oversized_flag · ships_alone · country_of_origin ·
HS / tariff code · packaging_type · units_per_case · pallet_quantity ·
🔴 unit_of_measure · 🔴 UoM conversion factor

### A8 Media (9)
images (multiple) · image_role *(hero / alt / lifestyle / swatch)* ·
🔴 image variant_axis_value *(which colour it shows)* · image order · alt_text ·
video · 360 spin · PDF manual / datasheet · size chart

### A9 Ratings & social (6)
rating_average · rating_count · rating_distribution ·
🔴 review text *(searchable)* · 🔴 Q&A · bayesian rating

### A10 Merchandising (9)
badges · manual_boost · pinned_for_queries · buried_for_queries ·
exclude_from_search · featured · new_arrival · clearance_flag ·
position_in_category

### A11 Compliance & regulatory (12) — 🔴 absent, and these are HARD filters
age_restriction · prescription_required · hazardous / dangerous goods ·
contains_battery · certifications *(CE / UL / FCC)* · warnings *(Prop 65)* ·
WEEE / recycling · region restrictions · export control · 🔴 SDS / MSDS link ·
RoHS · REACH

> Compliance filters are the one class a merchandiser must **never** be able to
> switch off. Our entitlement-token mechanism is the right shape for them and is
> not being used this way today.

### A12 Lifecycle (7)
status *(active / discontinued / EOL)* · launch_date · discontinue_date ·
replaced_by · replacement_for · 🔴 first_available · 🔴 last_ordered

### A13 Relationships (9)
variants · bundle_components · accessories · 🔴 spare_parts · substitutes ·
cross_sell · up_sell · 🔴 frequently_bought_together · 🔴 compatible_with

### A14 Supplier (6) — 🔴 absent
supplier_id · supplier_name · supplier_lead_time · supplier_price ·
drop_ship · country_of_manufacture

### A15 Derived / computed (8)
text_vector · image_vector · popularity · 🔴 conversion_rate · 🔴 margin_rank ·
completeness_score · auto_tags · content_hash

**Universal total: ~154 attributes.** We index a fraction of them.

---

## B · PER VERTICAL

### B1 Apparel & footwear (+22)
size · **size_system** *(US / UK / EU / JP)* · colour · **colour_family**
*(the facet; "Sunset Coral" is not a facet value)* · fit · material composition
% · care symbols · pattern · neckline · sleeve_length · rise · inseam ·
occasion · gender · age_group · season · heel_height · closure_type ·
sustainability certification · model_height / size_worn · fabric_weight ·
country_of_manufacture

*Forces:* two variant axes, swatch imagery, **ordinal size facets** (S,M,L,XL —
never alphabetical), heavy seasonal markdown.

### B2 Consumer electronics (+26)
model_number · series · screen_size · resolution · panel_type · processor ·
RAM · storage · battery_capacity · battery_life · ports · connectivity
*(Wi-Fi / BT versions)* · power_consumption · energy_rating · OS · OS_version ·
**compatibility list** · included_accessories · warranty_period · refresh_rate ·
weight · colour · release_year · certification · voltage · plug_type

*Forces:* dense numeric range facets, unit normalisation (`16GB` = `16 GB`),
compatibility as a **relation**, fast obsolescence.

### B3 Grocery & FMCG (+24)
net_weight / volume · **unit_price_basis** *(per 100g / per litre — legally
required in the EU/UK)* · servings · nutrition per 100g *(energy, fat,
saturates, carbohydrate, sugars, fibre, protein, salt)* · ingredients ·
**allergens** · dietary flags *(vegan / vegetarian / halal / kosher /
gluten-free / organic)* · storage_temperature · shelf_life · best_before ·
origin · packaging_recyclability · pack_count · brand_owner

*Forces:* 🔴 **real-time stock**, allergens as a hard filter, unit pricing,
substitutions when out of stock.

### B4 Home & furniture (+21)
assembled_dimensions · packed_dimensions · weight_capacity · material ·
finish · upholstery · frame_material · seating_capacity · room · style ·
assembly_required · assembly_time · care · fire_safety_certification ·
delivery_class · 🔴 lead_time · colour_family · collection · shape ·
mounting_type · warranty

*Forces:* dimension **range** facets with units, delivery cost in price, long
lead times.

### B5 Health & beauty (+18)
shade · **undertone** · skin_type · hair_type · concern · INCI ingredients ·
volume · SPF · fragrance_free · cruelty_free · **PAO** *(period after opening)* ·
application_area · finish · coverage · texture · age_range · certification ·
active_ingredients

### B6 Pharmacy (+15) — regulated
active_ingredient · strength · dosage_form · pack_size · **prescription_class** ·
ATC_code · contraindications · interactions · storage_conditions · expiry ·
batch_number · manufacturer_licence · patient_leaflet · max_quantity ·
controlled_drug_schedule

*Forces:* prescription is a **non-overridable** filter; quantity limits are law.

### B7 Auto parts (+16)
🔴 **fitment: year / make / model / engine / trim / body** · OEM_number ·
interchange_numbers · position *(front/rear/left/right/upper/lower)* ·
warranty · core_charge · emissions_compliance · material · quantity_required ·
side · drive_type · fitment_notes · superseded_by · brand_tier
*(OEM / aftermarket / remanufactured)*

*Forces:* 🔴 fitment is a **compatibility relation**, not an attribute. The whole
search is "will it fit my 2018 Civic?" and it cannot be modelled as a facet.

### B8 Industrial & MRO B2B (+24)
manufacturer_part_number · technical specs *(dozens, category-specific)* ·
material · finish · tolerance · thread_type · thread_size · pressure_rating ·
temperature_rating · certifications *(ISO / ANSI / DIN / ASTM)* ·
**unit_of_measure** · **UoM conversion** · pack_quantity · MOQ ·
**contract_price** · price_break_quantities · hazmat_class · SDS_link ·
RoHS · REACH · lead_time · country_of_origin · alternate_parts ·
obsolescence_status

*Forces:* 🔴 **exact match dominates** semantic search, per-contract pricing,
UoM conversion, and a customer-specific catalogue subset.

### B9 Books & media (+14)
ISBN10 · ISBN13 · authors · contributor roles · publisher · publication_date ·
edition · format · pages · language · series · series_number · BISAC / genre ·
age_range

### B10 Jewellery & luxury (+15)
metal · purity / karat · gemstone · carat_weight · cut · clarity · colour_grade ·
certification *(GIA)* · ring_size · chain_length · setting · hallmark ·
made_to_order · engraving_available · country_of_assay

### B11 Building materials (+13)
**coverage_per_unit** · unit_of_measure · thickness · R_value · fire_rating ·
load_rating · finish · **batch / dye lot** · pallet_quantity · cut_to_size ·
wastage_factor · application · substrate

---

## C · What this means for the design

**The count.** Universal ~154, plus 13-26 per vertical. A platform serving five
verticals needs **250-400 attribute definitions**. That is not a document
schema, it is a **registry**.

**Five mechanisms cover the union.** Building per-vertical is a trap; these axes
are what actually differ:

1. **Variant structure** — 0 axes (books) · 1 (shade) · 2 (apparel size×colour) ·
   N (industrial). The rollup axis must be **configuration**, not a hardcoded
   `colour`.
2. **Pricing model** — single · tiered · **per-contract** · **per unit of
   measure** · calendar (rental). We have tiers only.
3. **Velocity class** — static (books) · daily (apparel) · **real-time**
   (grocery, marketplace). We have one lane: full rebuild.
4. **Identity key** — SKU · GTIN · MPN+brand · ISBN · OEM number ·
   **fitment tuple**. Ingestion must resolve on whichever the vertical uses.
5. **Hard filters** — prescription, age, hazmat, region. Never merchandiser-
   overridable. Entitlement tokens are the right mechanism, unused for this.

**Three things absent from our model that appear in most verticals:**

- 🔴 **Unit of measure** — industrial, building materials and grocery all price
  and sell by UoM. Without it, B2B industrial cannot be sold at all.
- 🔴 **Compliance attributes** — and they are hard filters, not facets.
- 🔴 **Logistics** — weight and dimensions drive shipping cost, which for
  furniture and industrial is part of the price the shopper compares on.

**And one that is not an attribute at all:** 🔴 **fitment**. It is a
many-to-many compatibility relation between a part and a vehicle. Auto parts is
a large vertical and it cannot be served by a facet.
