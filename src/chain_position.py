"""
Which member states MAKE medicines, and which only buy them?

THE IDEA
    Every figure in the paper so far is an import share. An import share cannot
    tell you what a country does with the goods. Italy and Slovenia turned out
    to import chemistry and export medicine; Germany buys comparatively little
    chemistry directly. Those are different positions in the chain and they
    carry different risks, but the share tables rank them on one axis as if they
    were the same kind of thing.

    Adding exports separates them. For each country:

        upstream net   = imports - exports of chemistry      (tiers 1 and 2)
        downstream net = imports - exports of medicines      (tier 3)

        buys chemistry, sells medicine   -> MANUFACTURER
        buys both                        -> CONSUMER
        sells both                       -> SUPPLIER
        sells chemistry, buys medicine   -> CHEMICALS EXPORTER

    The point is what it does to the dependency question. A MANUFACTURER's
    exposure to China is its own. A CONSUMER's exposure runs through whoever
    made its medicines, and its national import statistics cannot see it.

WHAT IT FETCHES
    Imports are already in data/processed/facts.csv, so only exports are pulled:
    one request per reporter-product, cached in data/raw/. Rerunning is free.

Usage:
    python src/chain_position.py
    python src/chain_position.py --year 2015          # compare with the start
    python src/chain_position.py --reporters DE FR IT
    python src/chain_position.py --all                # all 27, slower
"""

import argparse
import io
import time
from pathlib import Path

import pandas as pd
import requests

from fetch_eurostat_trade import AGGREGATES, BASE, DATASET, TIERS

RAW = Path("data/raw")
FACTS = Path("data/processed/facts.csv")

# The economies worth naming, plus the two hubs the paper found.
MAJOR = ["DE", "FR", "IT", "ES", "NL", "BE", "IE", "PL", "AT", "SE", "DK", "SI"]
EU27 = MAJOR + ["BG", "HR", "CY", "CZ", "EE", "FI", "GR", "HU", "LV", "LT",
                "LU", "MT", "PT", "RO", "SK"]

UPSTREAM = {p for p, t in TIERS.items() if t in (1, 2)}
DOWNSTREAM = {p for p, t in TIERS.items() if t == 3}


def fetch_exports(reporter: str, product: str) -> pd.DataFrame:
    """Exports (Comext flow 2) by year. Cached - one request per pair, ever."""
    path = RAW / f"exports_{reporter}_{product}.csv"
    if path.exists():
        return pd.read_csv(path)

    key = f"A.{reporter}..{product}.2."
    r = requests.get(
        f"{BASE}/sdmx/2.1/data/{DATASET}/{key}",
        params={"format": "SDMX-CSV", "startPeriod": 2015, "endPeriod": 2025},
        timeout=180,
    )
    r.raise_for_status()

    df = pd.read_csv(io.StringIO(r.text))
    df.columns = [c.strip().upper() for c in df.columns]
    partner = next(c for c in df.columns if "PARTNER" in c)
    value = next(c for c in df.columns if c in ("OBS_VALUE", "VALUE"))
    tcol = next(c for c in df.columns if c in ("TIME_PERIOD", "TIME", "PERIOD"))

    ind = next((c for c in df.columns if "INDICATOR" in c), None)
    if ind:
        euro = df[df[ind].astype(str).str.upper().str.contains("EUR", na=False)]
        if not euro.empty:
            df = euro

    df = df[~df[partner].astype(str).str.upper().str.match(AGGREGATES)]
    out = df[[tcol, value]].copy()
    out.columns = ["year", "exports_eur"]
    out["year"] = pd.to_numeric(out.year.astype(str).str[:4], errors="coerce")
    out["exports_eur"] = pd.to_numeric(out.exports_eur, errors="coerce")
    out = out.dropna().groupby("year", as_index=False).exports_eur.sum()
    out["reporter"], out["product"] = reporter, product

    RAW.mkdir(parents=True, exist_ok=True)
    out.to_csv(path, index=False)
    time.sleep(0.6)
    return out


def classify(up_net: float, down_net: float) -> str:
    if up_net > 0 and down_net < 0:
        return "MANUFACTURER"
    if up_net > 0 and down_net > 0:
        return "CONSUMER"
    if up_net < 0 and down_net < 0:
        return "SUPPLIER"
    return "CHEMICALS EXPORTER"


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--reporters", nargs="+", default=MAJOR)
    ap.add_argument("--all", action="store_true", help="all 27 member states")
    ap.add_argument("--year", type=int, default=2025)
    ap.add_argument("--facts", default=str(FACTS))
    args = ap.parse_args()

    reporters = EU27 if args.all else args.reporters

    facts = pd.read_csv(args.facts)
    facts["product"] = facts["product"].astype(str)
    facts = facts[facts.year == args.year]
    if facts.empty:
        raise SystemExit(f"no rows for {args.year} in {args.facts}")

    rows, failed = [], []
    for rep in reporters:
        imp = facts[facts.reporter == rep]
        if imp.empty:
            failed.append(f"{rep}: no import rows")
            continue

        exp_frames = []
        # only the products actually present in facts.csv, so no wasted requests
        for prod in sorted(set(imp["product"]) & set(TIERS)):
            try:
                exp_frames.append(fetch_exports(rep, prod))
            except Exception as exc:
                failed.append(f"{rep} {prod}: {type(exc).__name__}")
        if not exp_frames:
            continue
        exp = pd.concat(exp_frames, ignore_index=True)
        exp["product"] = exp["product"].astype(str)
        exp = exp[exp.year == args.year]

        def side(products):
            i = imp[imp["product"].isin(products)].total_eur.sum()
            e = exp[exp["product"].isin(products)].exports_eur.sum()
            return i, e

        ui, ue = side(UPSTREAM)
        di, de = side(DOWNSTREAM)

        # who the chemistry comes from, among extra-EU suppliers
        up = imp[imp["product"].isin(UPSTREAM) & imp.above_threshold]
        cn_in = (up.china_india_eur.sum() / up.extra_eu_eur.sum() * 100
                 if up.extra_eu_eur.sum() > 0 else float("nan"))

        rows.append({
            "country": rep,
            "chem_in": ui / 1e6, "chem_out": ue / 1e6,
            "chem_net": (ui - ue) / 1e6,
            "med_in": di / 1e6, "med_out": de / 1e6,
            "med_net": (di - de) / 1e6,
            "cn_in_pct_of_chem": round(cn_in, 1),
            "position": classify(ui - ue, di - de),
        })
        print(f"  {rep} done")

    if failed:
        print("\nproblems:")
        for f in failed:
            print("  ", f)

    df = pd.DataFrame(rows)
    if df.empty:
        raise SystemExit("nothing computed")

    df = df.sort_values("med_net")
    print(f"\n=== chain position, {args.year}, EUR m "
          f"(net = imports - exports; negative = net seller) ===\n")
    show = df.copy()
    for c in ("chem_in", "chem_out", "chem_net", "med_in", "med_out", "med_net"):
        show[c] = show[c].round(0)
    show.columns = ["country", "chem in", "chem out", "chem NET",
                    "med in", "med out", "med NET", "CN+IN % of chem", "position"]
    print(show.to_string(index=False))

    out = Path("data/processed") / f"chain_position_{args.year}.csv"
    out.parent.mkdir(parents=True, exist_ok=True)
    df.to_csv(out, index=False)
    print(f"\nwrote {out}")

    print("\n=== how to read it ===")
    makers = df[df.position == "MANUFACTURER"]
    buyers = df[df.position == "CONSUMER"]
    if not makers.empty:
        print(f"  MANUFACTURERS ({len(makers)}): "
              f"{', '.join(makers.country)} - these buy chemistry and sell")
        print("    medicine. Their China exposure is their own, and it is real.")
        worst = makers.sort_values("cn_in_pct_of_chem", ascending=False).iloc[0]
        print(f"    most China-exposed: {worst.country} at "
              f"{worst.cn_in_pct_of_chem}% of its extra-EU chemistry")
    if not buyers.empty:
        print(f"  CONSUMERS ({len(buyers)}): {', '.join(buyers.country)} - these")
        print("    buy medicine from the manufacturers. Their own import share")
        print("    understates them: the Chinese step happened upstream, in")
        print("    another member state, and their statistics cannot see it.")


if __name__ == "__main__":
    main()
