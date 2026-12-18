"""
Fetch EU trade by product and partner from Eurostat Comext. No API key, no signup.

Dataset DS-045409, "EU trade since 1988 by HS2-4-6 and CN8", is served from a
SEPARATE host from the main Eurostat API:

    https://ec.europa.eu/eurostat/api/comext/dissemination

The main dissemination host returns "not available for dissemination" for DS-*
codes, so the base URL below matters.

WHAT THIS GIVES YOU
    Import value by partner, for one EU reporter and one product. That is enough
    for the concentration half of the compute axis (HHI).

WHAT IT DOES NOT GIVE YOU
    Eurostat has only EU reporters. The asymmetry index needs the partner's total
    exports to the world, which means Taiwan, Korea, China as reporters. Eurostat
    cannot answer that. Either drop the asymmetry term, or get it from Comtrade.

NOTE: not tested against the live API from here (no network access in sandbox).
Run with --inspect first: it prints the request URL and the raw first lines so
you can see the real column names before trusting the parsing.

Usage:
    python fetch_eurostat_trade.py --reporter NL --product 854231 --year 2024 --inspect
    python fetch_eurostat_trade.py --reporter NL --product 854231 --year 2024
"""

import argparse
import io
import re
from pathlib import Path

import pandas as pd
import requests

BASE = "https://ec.europa.eu/eurostat/api/comext/dissemination"
DATASET = "DS-045409"
RAW = Path("data/raw")
PROCESSED = Path("data/processed")

# Flow codes in Comext: 1 = imports, 2 = exports
FLOW_IMPORT = "1"

PRODUCTS = {
    # --- pharmaceutical chain, upstream to downstream ---
    # Tier 1: intermediates and key starting materials
    "2933": "nitrogen heterocyclic compounds",
    "2934": "other heterocyclic compounds",
    "2932": "oxygen heterocyclic compounds",
    "2942": "other organic compounds",
    # Tier 2: active pharmaceutical ingredients
    "2941": "antibiotics (bulk)",
    "2937": "hormones",
    "2936": "vitamins",
    "2939": "vegetable alkaloids",
    # Tier 3: finished medicines
    "3003": "medicaments, not in doses",
    "3004": "medicaments, in measured doses",
    "3002": "blood, vaccines, antisera",
    # --- semiconductor chain, kept for comparison ---
    "848620": "semiconductor manufacturing machinery",
    "854231": "processors and controllers",
    "854232": "memories",
    "847150": "processing units",
    "2504": "natural graphite",
    "3801": "artificial graphite",
}

# Where each product sits in the pharmaceutical chain. The hypothesis is that
# concentration rises as you move upstream, so the tier is the thing to group by.
TIERS = {
    "2933": 1, "2934": 1, "2932": 1, "2942": 1,
    "2941": 2, "2937": 2, "2936": 2, "2939": 2,
    "3003": 3, "3004": 3, "3002": 3,
}

TIER_NAMES = {
    1: "intermediates and starting materials",
    2: "active ingredients",
    3: "finished medicines",
}

# Eurostat mixes aggregate codes in with real partners: EXT_EA (extra-euro-area),
# INT_EU (intra-EU) and similar. Each rolls up the rows beneath it, so leaving
# them in double-counts everything — they held 76% of one NL test query.
# Q-codes are "not specified" and ships' stores.
AGGREGATES = re.compile(
    r"^(EXT_|INT_|EU$|EU27|EA$|EA19|EA20|EA21|WORLD|TOTAL|Q[VPSR]$)"
)


def build_key(reporter: str, product: str, flow: str = FLOW_IMPORT,
              freq: str = "A") -> str:
    """
    SDMX series key. Positions, in order:
        freq . reporter . partner . product . flow . indicator

    Empty positions are wildcards. Partner is left open so we get every partner
    back; indicator is left open because the code differs by dataset version.
    """
    return f"{freq}.{reporter}..{product}.{flow}."


def fetch(reporter: str, product: str, year: int, verbose: bool = False) -> str:
    key = build_key(reporter, product)
    url = f"{BASE}/sdmx/2.1/data/{DATASET}/{key}"
    params = {"format": "SDMX-CSV", "startPeriod": year, "endPeriod": year}
    if verbose:
        print("GET", url)
        print("params", params)
    r = requests.get(url, params=params, timeout=120)
    if r.status_code == 413:
        raise SystemExit(
            "HTTP 413 — the query is too large. Narrow it: one reporter, one "
            "product, one year at a time. Unfiltered DS-045409 is tens of MB."
        )
    r.raise_for_status()
    return r.text


def parse(csv_text: str) -> pd.DataFrame:
    df = pd.read_csv(io.StringIO(csv_text))
    df.columns = [c.strip().upper() for c in df.columns]
    return df


def partner_shares(df: pd.DataFrame) -> pd.DataFrame:
    """
    Collapse to partner + value + share. Column names vary between SDMX-CSV
    versions, so find them rather than assuming.
    """
    partner_col = next((c for c in df.columns if "PARTNER" in c), None)
    value_col = next((c for c in df.columns if c in ("OBS_VALUE", "VALUE")), None)
    if not partner_col or not value_col:
        raise KeyError(f"could not find partner/value columns in: {list(df.columns)}")

    # Keep only euro values if an indicator column is present
    ind_col = next((c for c in df.columns if "INDICATOR" in c), None)
    if ind_col:
        euro = df[df[ind_col].astype(str).str.upper().str.contains("EUR", na=False)]
        if not euro.empty:
            df = euro

    out = df[~df[partner_col].astype(str).str.upper().str.match(AGGREGATES)]
    out = out.groupby(partner_col, as_index=False)[value_col].sum()
    out.columns = ["partner", "value_eur"]
    total = out.value_eur.sum()
    out["share"] = out.value_eur / total if total else 0.0
    return out.sort_values("share", ascending=False).reset_index(drop=True)


def hhi(shares: pd.Series) -> float:
    """Herfindahl index. Near 1 = one supplier, near 0 = many."""
    return float((shares ** 2).sum())


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--reporter", default="NL", help="two-letter EU country code")
    ap.add_argument("--product", default="854231")
    ap.add_argument("--year", type=int, default=2024)
    ap.add_argument("--inspect", action="store_true",
                    help="print the URL and raw first lines, then stop")
    args = ap.parse_args()

    RAW.mkdir(parents=True, exist_ok=True)
    PROCESSED.mkdir(parents=True, exist_ok=True)

    text = fetch(args.reporter, args.product, args.year, verbose=True)

    if args.inspect:
        print("\n--- first 15 lines ---")
        for line in text.splitlines()[:15]:
            print(line)
        print(f"\n({len(text.splitlines())} lines total)")
        return

    shares = partner_shares(parse(text))
    if shares.empty:
        raise SystemExit("no partner rows — check the reporter, product and year")

    name = PRODUCTS.get(args.product, args.product)
    concentration = hhi(shares.share)
    top = shares.iloc[0]

    print(f"\n{name} — {args.reporter} imports, {args.year}")
    print(shares.head(8).to_string(index=False))
    print(f"\nHHI: {concentration:.3f}")
    print(f"largest supplier: {top.partner} at {top.share:.1%}")
    print(f"partners: {len(shares)}")

    shares.to_csv(
        RAW / f"eurostat_{args.reporter}_{args.product}_{args.year}.csv", index=False
    )

    row = pd.DataFrame([{
        "reporter": args.reporter,
        "product": args.product,
        "product_name": name,
        "year": args.year,
        "hhi": round(concentration, 4),
        "top_partner": top.partner,
        "top_share": round(float(top.share), 4),
        "n_partners": len(shares),
        "total_eur": int(shares.value_eur.sum()),
    }])
    out = PROCESSED / "trade_concentration.csv"
    if out.exists():
        prev = pd.read_csv(out)
        prev = prev[~((prev.reporter == args.reporter)
                      & (prev["product"].astype(str) == args.product)
                      & (prev.year == args.year))]
        row = pd.concat([prev, row], ignore_index=True)
    row.to_csv(out, index=False)
    print(f"appended to {out}")


if __name__ == "__main__":
    main()
