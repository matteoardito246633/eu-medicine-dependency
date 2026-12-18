"""
Flatten the cached Comext files into one analysis table, 2015-2025.

WHY THIS EXISTS
    analyse_tiers.py scores one year at a time and drops anything under the
    EUR 20m threshold. Findings 3 and 4 need every year side by side in one
    table, and they need the threshold as a FLAG that can be switched rather
    than a deletion nobody can see. So this re-scores the same cached files
    with the same logic and marks rows instead of removing them.

    No network requests. It reads data/raw only, so it cannot change any number
    the paper reports.

OUTPUT  ->  data/processed/
    facts.csv         one row per reporter x product x year, all measures
    dim_country.csv   code, name, is_eu27
    dim_product.csv   code, name, tier, tier_name
    dim_year.csv      year, plus the events used on the paper's timeline

facts.csv is the input to chain_position.py and the source of every figure in
Findings 3 and 4. The three dim_ files are lookups, not results: readable
country names, product and tier labels, and the event annotations used on the
time charts.

Usage:
    python src/build_facts_table.py
    python src/build_facts_table.py --from 2015 --to 2025
"""

import argparse
from pathlib import Path

import pandas as pd

from analyse_tiers import EU_MEMBERS, score
from fetch_eurostat_trade import PRODUCTS, TIER_NAMES, TIERS

RAW = Path("data/raw")
OUT = Path("data/processed")

# Only used for readable labels in tables and charts. Codes stay authoritative.
COUNTRY_NAMES = {
    "AT": "Austria", "BE": "Belgium", "BG": "Bulgaria", "HR": "Croatia",
    "CY": "Cyprus", "CZ": "Czechia", "DK": "Denmark", "EE": "Estonia",
    "FI": "Finland", "FR": "France", "DE": "Germany", "GR": "Greece",
    "HU": "Hungary", "IE": "Ireland", "IT": "Italy", "LV": "Latvia",
    "LT": "Lithuania", "LU": "Luxembourg", "MT": "Malta",
    "NL": "Netherlands", "PL": "Poland", "PT": "Portugal", "RO": "Romania",
    "SK": "Slovakia", "SI": "Slovenia", "ES": "Spain", "SE": "Sweden",
}

# Shown as annotations on the time charts. Timing only, no causal claim.
EVENTS = {
    2020: "Covid-19",
    2022: "Energy crisis / Ukraine",
    2025: "Critical Medicines Act (provisional agreement)",
}

THRESHOLD_EUR = 20e6


def collect(year_from: int, year_to: int) -> pd.DataFrame:
    """Re-score every cached reporter-product-year. Keeps everything."""
    rows, failed = [], []
    pharma = set(TIERS)

    for path in sorted(RAW.glob("eurostat_*_*_*.csv")):
        parts = path.stem.split("_")
        if len(parts) < 4:
            continue
        reporter, product, year = parts[1], parts[2], parts[3]
        if product not in pharma:
            continue
        try:
            year = int(year)
        except ValueError:
            continue
        if not (year_from <= year <= year_to):
            continue

        try:
            row = score(path, reporter, product)
        except Exception as exc:
            failed.append({"file": path.name, "error": f"{type(exc).__name__}: {exc}"})
            continue

        row["year"] = year
        # Absolute euros, so the dashboard can rank by volume as well as share.
        extra_eu_eur = row["total_eur"] * row["extra_eu_pct"] / 100
        row["extra_eu_eur"] = int(extra_eu_eur)
        row["china_india_eur"] = int(extra_eu_eur * row["china_india_share"])
        row["china_eur"] = int(extra_eu_eur * row["china_share"])
        row["india_eur"] = int(extra_eu_eur * row["india_share"])
        # The paper's filter, as a flag rather than a deletion.
        row["above_threshold"] = row["total_eur"] >= THRESHOLD_EUR
        rows.append(row)

    if failed:
        OUT.mkdir(parents=True, exist_ok=True)
        pd.DataFrame(failed).to_csv(OUT / "_skipped.csv", index=False)
        print(f"  {len(failed)} files could not be scored -> {OUT}/_skipped.csv")

    return pd.DataFrame(rows)


def write_dims(df: pd.DataFrame) -> None:
    pd.DataFrame(
        [{"code": c, "country": COUNTRY_NAMES.get(c, c), "is_eu27": c in EU_MEMBERS}
         for c in sorted(df.reporter.unique())]
    ).to_csv(OUT / "dim_country.csv", index=False)

    pd.DataFrame(
        [{"code": p, "product_name": PRODUCTS.get(p, p), "tier": TIERS[p],
          "tier_name": TIER_NAMES[TIERS[p]]}
         for p in sorted(TIERS)]
    ).to_csv(OUT / "dim_product.csv", index=False)

    pd.DataFrame(
        [{"year": y, "event": EVENTS.get(y, "")}
         for y in range(int(df.year.min()), int(df.year.max()) + 1)]
    ).to_csv(OUT / "dim_year.csv", index=False)


def sanity(df: pd.DataFrame) -> None:
    """
    Print the paper's headline numbers from this table. If they do not match
    the paper, the dashboard would have been built on different data.
    """
    kept = df[df.above_threshold]
    print("\n=== check against the paper (median china_india_share, kept rows) ===")
    print("year  tier1  tier2  tier3   rows")
    for year in sorted(kept.year.unique()):
        g = kept[kept.year == year]
        cells = []
        for tier in (1, 2, 3):
            v = g[g.tier == tier].china_india_share.median()
            cells.append("  --  " if pd.isna(v) else f"{100 * v:5.1f} ")
        print(f"  {year} " + " ".join(cells) + f"  {len(g):5}")
    print("\n  The paper reports 39.8 / 48.9 / 3.2 for 2015 and")
    print("  52.9 / 46.8 / 8.7 for 2025. Those two rows must match.")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--from", dest="start", type=int, default=2015)
    ap.add_argument("--to", dest="end", type=int, default=2025)
    args = ap.parse_args()

    OUT.mkdir(parents=True, exist_ok=True)
    df = collect(args.start, args.end)
    if df.empty:
        raise SystemExit(
            "nothing scored. data/raw has no eurostat_*_*_{year}.csv for that "
            "range -- run run_trade_sweep.py for the missing years first."
        )

    cols = ["year", "reporter", "product", "product_name", "tier", "tier_name",
            "total_eur", "extra_eu_eur", "extra_eu_pct",
            "china_share", "india_share", "china_india_share",
            "western_high_income_share", "other_share",
            "china_eur", "india_eur", "china_india_eur",
            "hhi_extra_eu", "top_extra_eu", "top_extra_eu_share",
            "above_threshold"]
    df = df[cols].sort_values(["year", "reporter", "product"])
    df.to_csv(OUT / "facts.csv", index=False)
    write_dims(df)

    print(f"wrote {OUT}/facts.csv  ({len(df)} rows, "
          f"{df.year.min()}-{df.year.max()}, "
          f"{df.reporter.nunique()} reporters, {df['product'].nunique()} products)")
    print(f"wrote {OUT}/dim_country.csv, dim_product.csv, dim_year.csv")
    print(f"  rows above the EUR 20m threshold: {int(df.above_threshold.sum())} "
          f"of {len(df)}")

    sanity(df)


if __name__ == "__main__":
    main()
