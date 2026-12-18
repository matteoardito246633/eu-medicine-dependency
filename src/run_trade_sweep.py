"""
Loop fetch_eurostat_trade over every EU reporter and the chosen products.

Safe to interrupt and rerun: it skips combinations already in data/raw, so you
never pay for the same request twice. Failures are logged and the sweep carries
on rather than dying on one bad country.

Usage:
    python run_trade_sweep.py                      # one product, all 27
    python run_trade_sweep.py --products 854231 854232
    python run_trade_sweep.py --year 2023
    python run_trade_sweep.py --rank-only          # just read what you have
"""

import argparse
import time
import traceback
from pathlib import Path

import pandas as pd

from fetch_eurostat_trade import (
    PRODUCTS,
    fetch,
    hhi,
    parse,
    partner_shares,
)

RAW = Path("data/raw")
PROCESSED = Path("data/processed")

EU27 = [
    "AT", "BE", "BG", "HR", "CY", "CZ", "DK", "EE", "FI", "FR", "DE", "GR",
    "HU", "IE", "IT", "LV", "LT", "LU", "MT", "NL", "PL", "PT", "RO", "SK",
    "SI", "ES", "SE",
]


def raw_path(reporter: str, product: str, year: int) -> Path:
    return RAW / f"eurostat_{reporter}_{product}_{year}.csv"


def one(reporter: str, product: str, year: int) -> dict:
    """Fetch and score a single reporter-product-year. Caches to data/raw."""
    path = raw_path(reporter, product, year)

    if path.exists():
        shares = pd.read_csv(path)
    else:
        shares = partner_shares(parse(fetch(reporter, product, year)))
        shares.to_csv(path, index=False)

    if shares.empty:
        raise ValueError("no partner rows")

    top = shares.iloc[0]
    return {
        "reporter": reporter,
        "product": product,
        "product_name": PRODUCTS.get(product, product),
        "year": year,
        "hhi": round(hhi(shares.share), 4),
        "top_partner": top.partner,
        "top_share": round(float(top.share), 4),
        "top3_share": round(float(shares.share.head(3).sum()), 4),
        "n_partners": len(shares),
        "total_eur": int(shares.value_eur.sum()),
    }


def sweep(reporters: list, products: list, year: int, pause: float) -> pd.DataFrame:
    rows, failures = [], []

    for product in products:
        print(f"\n=== {product} — {PRODUCTS.get(product, product)} ===")
        for reporter in reporters:
            cached = raw_path(reporter, product, year).exists()
            tag = "cached" if cached else "fetch "
            try:
                row = one(reporter, product, year)
                rows.append(row)
                print(f"  {tag} {reporter}  HHI {row['hhi']:.3f}  "
                      f"top {row['top_partner']} {row['top_share']:.1%}  "
                      f"EUR {row['total_eur'] / 1e9:.2f}bn")
            except Exception as exc:
                failures.append({"reporter": reporter, "product": product,
                                 "error": f"{type(exc).__name__}: {exc}"})
                print(f"  {tag} {reporter}  FAILED — {type(exc).__name__}: {exc}")
                traceback.print_exc(limit=1)
            if not cached:
                time.sleep(pause)

    if failures:
        fp = PROCESSED / "sweep_failures.csv"
        pd.DataFrame(failures).to_csv(fp, index=False)
        print(f"\n{len(failures)} failures written to {fp}")

    return pd.DataFrame(rows)


def rank(df: pd.DataFrame) -> None:
    """The check that matters: does this axis actually separate countries?"""
    for product, grp in df.groupby("product"):
        grp = grp.sort_values("hhi", ascending=False)
        print(f"\n--- {product} ({PRODUCTS.get(product, product)}), "
              f"{len(grp)} countries ---")
        print(grp[["reporter", "hhi", "top_partner", "top_share", "n_partners"]]
              .to_string(index=False))

        lo, hi = grp.hhi.min(), grp.hhi.max()
        print(f"\n  HHI range {lo:.3f} to {hi:.3f}  (spread {hi - lo:.3f})")
        print(f"  median {grp.hhi.median():.3f}  std {grp.hhi.std():.3f}")
        if hi - lo < 0.10:
            print("  WARNING: countries barely differ on this measure. The axis "
                  "will not discriminate — consider top-partner share, or a "
                  "different product.")
        else:
            print("  Spread looks usable.")

        print("\n  who the top partner is, by country count:")
        print(grp.top_partner.value_counts().to_string())


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--products", nargs="+", default=["854231"])
    ap.add_argument("--year", type=int, default=2024)
    ap.add_argument("--reporters", nargs="+", default=EU27)
    ap.add_argument("--pause", type=float, default=1.0)
    ap.add_argument("--rank-only", action="store_true",
                    help="score from cached files only, no requests")
    args = ap.parse_args()

    RAW.mkdir(parents=True, exist_ok=True)
    PROCESSED.mkdir(parents=True, exist_ok=True)

    if args.rank_only:
        rows = []
        for product in args.products:
            for reporter in args.reporters:
                if raw_path(reporter, product, args.year).exists():
                    try:
                        rows.append(one(reporter, product, args.year))
                    except Exception as exc:
                        print(f"  {reporter} {product}: {exc}")
        df = pd.DataFrame(rows)
    else:
        df = sweep(args.reporters, args.products, args.year, args.pause)

    if df.empty:
        raise SystemExit("nothing collected")

    out = PROCESSED / f"trade_concentration_{args.year}.csv"
    df.to_csv(out, index=False)
    print(f"\nwrote {out}  ({len(df)} rows)")

    rank(df)


if __name__ == "__main__":
    main()
