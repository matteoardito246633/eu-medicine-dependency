# Europe's upstream medicine dependency: a decade of divergence

Exposure to China and India across three tiers of the pharmaceutical supply chain,
EU-27, 2015–2025, from Eurostat Comext.

**[Findings dashboard](https://matteoardito246633.github.io/eu-medicine-dependency/)**
— the results read visually: the decade, the map, the eight-digit codes and the full
27-country table. Fixed data, not a live feed.

**[Research report (PDF)](docs/europe-upstream-medicine-dependency-2026.pdf)** —
context, method, findings, limitations.

This file covers how the numbers were produced and how to reproduce them.

## What this measures

For every EU member state, every year from 2015 to 2025: who supplies the chemicals
its medicines are made from, how concentrated that supply is, and, by adding the
export side, whether the country manufactures medicine or only buys it.

1,782 country-product-year observations. Six HS headings across three production
tiers. Every figure is recomputable from the cache the download step builds, with no
further network requests.

## Findings

**1. Two measures of supply security have moved in opposite directions for a decade.**

| | 2015 | 2025 | Change |
| --- | --- | --- | --- |
| Finished-medicine concentration (HHI) | 0.361 | 0.485 | rising |
| Intermediate concentration (HHI) | 0.335 | 0.359 | flat |
| Finished medicines from China + India | 3.2% | 8.7% | +5.5pp |
| Intermediates from China + India | 39.8% | 52.9% | +13.1pp |


**2. The upstream gradient is recent, and 2022 is a break.** In 2015 active
ingredients were *more* exposed (48.9%) than intermediates (39.8%). The ordering now
treated as structural emerged around 2021. Upstream exposure then jumped 48.0% → 65.0%
in a single year and has fallen since: 61.6, 57.2, 52.9. The European energy crisis is the obvious
candidate, but this analysis does not test it.

**3. The single market is not a single exposure.** Adding exports separates countries
that manufacture from countries that only buy. In 2025: 7 manufacturers, 4 suppliers,
3 chemicals exporters, 13 consumers. Eight member states changed position between
2015 and 2025, though classifying all eleven years shows that only some are real
transitions: eleven countries hold one position throughout, five cross the boundary
three or more times. The China-plus-India share rose in 16 of the 22 that can be
scored in both years, and the spread runs from Denmark at 3.3% to Finland at 99.3%.

A consumer country's own import statistics understate it: the Chinese step happened
upstream, in whichever member state made its medicine. Every share here is therefore a
lower bound — intra-EU trade can conceal non-EU origin, but cannot invent it.

**4. Where the money actually sits.** Europe spent €32.2bn on
chemistry from China and India in 2025, spread across 115 distinct CN8 codes. CN
2933.99.80 — "other" nitrogen heterocyclics — takes €14.5bn of that alone, 45.0%;
with CN 2933.59.95 ("other" pyrimidine or piperazine ring compounds) and CN
2937.19.00 ("other" polypeptide and protein hormones) the top three reach 82.2%, and
half the total
sits in two codes out of 115. All three are residual "other" categories, the catch-all
at the foot of a subheading, so the data fixes the chemical family but not the
compound.

## Run it

```bash
pip install -r requirements.txt

# 1. download: 6 products x 27 reporters x 11 years. ~1 hour, cached after first run
for y in $(seq 2015 2025); do
  python src/run_trade_sweep.py --products 2933 2934 2937 2941 3003 3004 --year $y
done

# 2. flatten the cache into one table (no network)
python src/build_facts_table.py

# 3. the time series and the latest cross-section (no network)
python src/analyse_trend.py --from 2015 --to 2025
python src/analyse_tiers.py --year 2025

# 4. chain position: who makes medicine and who only buys it
python src/chain_position.py --all --year 2025
python src/chain_position.py --all --year 2015

# 5. are those labels standing roles, or do they oscillate? (no network)
python src/chain_position_series.py
```


Step 2 prints a sanity check. The tier medians must read **39.8 / 48.9 / 3.2** for 2015
and **52.9 / 46.8 / 8.7** for 2025. If they don't, the cache is incomplete and nothing
downstream should be trusted.

`src/fetch_eurostat_trade.py` is a library, not a script — the others import it.

## Scripts

| Script | Does |
| --- | --- |
| `src/fetch_eurostat_trade.py` | One reporter-product-year from Eurostat; strips aggregate partner codes, computes the HHI. Holds the product list and tier mapping |
| `src/run_trade_sweep.py` | Loops all reporters and products for one year; caches, survives failures |
| `src/analyse_tiers.py` | Single-year cross-section: per-country and per-tier supplier shares |
| `src/analyse_trend.py` | The time series: the same measures across years |
| `src/check_transit.py` | Puts exports beside imports for one reporter and heading. Separates goods that pass through from goods that stay |
| `src/exposure_lines.py` | Splits each heading into its eight-digit lines and ranks them by value, for any set of reporters and partners. Run across all 27 member states it produces Finding 4 |
| `src/build_facts_table.py` | Re-scores the whole cache into one table, `facts.csv`, with the €20m threshold as a flag rather than a deletion. No network |
| `src/chain_position.py` | Nets exports against imports, upstream and downstream, to place each member state in the chain. Produces Finding 3 |
| `src/chain_position_series.py` | Runs that classification for every year 2015–2025 and reports which labels are standing roles and which oscillate. Reads the cache; no network |

Outputs land in `data/processed/`: `facts.csv`, the three `dim_` lookup tables,
`chain_position_{year}.csv`, `chain_position_series_2015_2025.csv` and
`chain_position_paths_2015_2025.csv`, plus `exposure_lines_{year}.csv` and
`exposure_rank_{year}.csv`.

## Data

**[Eurostat Comext, DS-045409](https://ec.europa.eu/eurostat/web/international-trade-in-goods/database)**
— "EU trade since 1988 by HS2-4-6 and CN8". For every EU member state, the euro value
of everything it imported, by partner country and product code, by year. Free, open,
no registration. 

Requests go to the Comext dissemination host,
`https://ec.europa.eu/eurostat/api/comext/dissemination`, which serves data rather than
pages — it is an API root, not a URL to open in a browser. The SDMX series key is:

```
{freq}.{reporter}.{partner}.{product}.{flow}.
```

Flow `1` is imports, `2` is exports. Empty positions are wildcards, so
`A.IT..2933.1.` is Italy's annual imports of HS 2933 (nitrogen heterocyclics) from
every partner, and
`A.IT.CN..1.` is everything Italy imported from China — a small response that contains
every CN8 line, which is how `exposure_lines.py` works.

Raw responses are cached unedited in `data/raw/`, one file per reporter-product-year.
Reruns are free. Neither `data/raw/` nor `data/processed/` is committed — both are built
by the steps under **Run it**, and the scripts create the folders themselves. A span too large for one request returns HTTP 413; the fetchers split
it and retry.

## Tiers

| Tier | Stage | HS headings | Covered by this run |
| --- | --- | --- | --- |
| 3 | Finished medicines | 3002, 3003, 3004 | 3003, 3004 |
| 2 | Active ingredients | 2936, 2937, 2939, 2941 | 2937, 2941 |
| 1 | Intermediates | 2932, 2933, 2934, 2942 | 2933, 2934 |

**The tier mapping is the author's own.** Eurostat publishes the codes and their
descriptions but no mapping from HS heading to production stage, and no standard
crosswalk exists. The three-tier framework comes from the policy literature, which
describes the chain as starting materials → active ingredients → finished dosage
forms; the assignment of codes to tiers was made by reading the official nomenclature.
It has not been tested against alternative groupings.

**The rule.** HS is the Harmonised System, the world customs classification; its first
two digits are the chapter — 29 organic chemicals, 30 pharmaceutical products — and the
EU's Combined Nomenclature extends each four-digit heading to eight digits. Chapter 30
takes no judgement: it is titled pharmaceutical products, so all of it is tier 3. Inside
chapter 29 the split follows what each heading classifies by. Headings that classify by **therapeutic function** — 2936 vitamins, 2937 hormones,
2939 alkaloids, 2941 antibiotics — say what a substance does, and anything filed under
them already acts as a medicine, so they are tier 2. Headings that classify by
**molecular structure** — 2932, 2933 and 2934 heterocyclics, 2942 other organic
compounds — say what a substance is shaped like, which is a building block rather than
a therapy, so they are tier 1.

Structure and stage are correlated, not identical. Most modern small-molecule drug
substances are themselves nitrogen heterocyclics and are traded under 2933, so tier 1
holds some of what tier 2 describes. The comparison the paper rests on is chapter 29
against chapter 30 — chemistry against finished dosage forms — which is the
nomenclature's own boundary and not this one.


## Filters and computations

Three filters apply to the share measures.

**Aggregate codes removed.** Eurostat returns summary rows alongside real partners —
`EXT_EU`, `INT_EU`, `EXT_EA` and similar, each a total of countries already listed
individually. Left in, the same euros count twice.

**EU member states removed as suppliers.** Over all partners, Germany came out as
largest supplier for 16 of 27 countries — an artefact of routing, since goods from
outside the EU enter through a few ports and then move on under the last dispatching
country's name. Shares are therefore of extra-EU imports.

**Small flows removed.** Below €20m annual import value. Across the decade this drops
553 of 1,782 observations, 31%.

Finding 3 uses a different basis. Asking whether a country sells more medicine than it
buys requires counting intra-EU trade on both sides, so neither the EU exclusion nor
the €20m threshold applies to the net positions. Both still apply to the per-country
percentage columns, which are euro-weighted shares of extra-EU imports rather than the
medians used in Findings 1 and 2.

**Herfindahl index** — the sum of each supplier's squared share of extra-EU imports.

**Supplier blocs**, named descriptively rather than by any judgement about intent:
China (CN, HK, MO), India (IN), other high-income economies (CH, US, GB, JP, KR, CA,
AU, NO, IL, NZ, SG, TW). The three blocs do not cover every supplier, so shares across
them do not sum to 100%.

**Aggregation** — medians across country-product observations, computed independently
per tier, per bloc and per year. Medians rather than means, so one extreme country
does not drive the result. Computed independently, so rows do not sum.

**Chain position** — for each country, upstream net = chemistry imports minus exports
(tiers 1 and 2); downstream net = medicine imports minus exports (tier 3). Buys
chemistry and sells medicine → manufacturer. Buys both → consumer. Sells both →
supplier. Sells chemistry and buys medicine → chemicals exporter.

## Two figures that looked wrong, and what they turned out to be

Italy's €8.5bn of nitrogen heterocyclics and Slovenia's €16.6bn were too large to be
domestic pharmaceutical demand. Rather than exclude them, four checks were run.

1. **Transit?** No. Italian exports of the same heading stayed between €1.07bn and
   €1.64bn while imports tripled — 17% of imports by 2025. The goods stay.
2. **Where inside the heading?** Italy's sits 98% in CN 2933.99.80 ("other" nitrogen
   heterocyclics) and 2937.19.00 ("other" polypeptide and protein hormones),
   Slovenia's 84% in 2933.59.95 ("other" pyrimidine or piperazine ring compounds) —
   each the unnamed residual line of its subheading.
3. **Is that normal?** No. Germany and France, used as controls, spread across 29 and
   24 lines with the largest holding 19% and 27%. The concentration belongs to those
   two countries, not to the heading.
4. **So where does it go?** Italian finished-medicine exports rose €14.8bn → €48.4bn
   and Slovenian €2.2bn → €28.2bn, accelerating in the same years.

Both import chemistry and ship medicine. The figures are not artefacts: they are where
European pharmaceutical manufacturing physically happens. Together the two countries
take €13.4bn of Chinese chemistry in that heading against €726m for Germany and France
combined, and export €76.6bn of medicine.


## Limitations

- **Exposure is not replaceability.** The central limitation. A 99% supplier share says
  nothing about how fast that supplier could be replaced, and replaceability is what
  determines the cost of a disruption.
- **HS headings cover industrial chemicals too.** Chapter 29 is organic chemicals
  generally, not only pharmaceuticals. Tier 1 is approximate.
- **Origin is country of last dispatch**, not where the chemistry happened. Combined
  with the extra-EU basis, this means every figure understates and none overstates.
- **Thresholds.** Observations below €20m are dropped — 553 of 1,782, 31%. This removes
  small member states systematically, and four (Estonia, Latvia, Lithuania, Luxembourg)
  import too little chemistry to be scored at all.
- **Medians, not volume weights.** A €35m flow counts the same as an €8bn one. The
  figures describe the typical country, not the typical euro.
- **2025 may be revised.** Eurostat revises recent years; the final data point is the
  least settled, and the largest single-year jumps in the series land there.

The paper carries the rest — within-tier uniformity, the countries whose chain position
turns on a thin net, price against volume, and what customs data cannot see at all.

## Next

1. Turn the dashboard from a fixed report into a standing indicator. Comext publishes
   monthly, so the pipeline can run on a schedule instead of once. Beyond the fetch it needs a baseline and a rule
   for what counts as a change worth flagging, handling for Eurostat's revisions to
   recent months, and year-on-year rather than month-on-month comparison, since
   pharmaceutical trade is seasonal. It would not be real time — the data lags two to
   three months — so it would detect structural drift while that is still a policy
   question, not an acute shortage after the fact.

2. Test whether TARIC-level trade data can be obtained for the codes that carry the
   chemistry spend. The EU already subdivides two of the top three for tariff purposes
   — 2933.99.80 into 69 named substances and 2933.59.95 into 39 — and does not publish
   trade at that level, so for those the resolution of Europe's own dependency estimate
   is a publication decision rather than a measurement limit. CN 2937.19.00, the third,
   has no subdivisions at all: there the limit is real.

## Validation

The 2024 intermediate tier returns a China-plus-India share of 57.2% against the
Critical Medicines Alliance figure of 55% for global API production, derived from
different data by a different method. That agreement is the basis for trusting the
per-country results, which have no published comparator.

