"""
Direction of travel: the same tier and bloc measures, across years.

The single-year paper can say Europe is exposed. This says whether that exposure
is deepening or easing, which is the stronger claim and the one the policy
literature cannot make precisely.

Run the sweep for every year first (see README), then this reads the cache.
No network requests.

Usage:
    python analyse_trend.py                       # 2015-2025, all pharma products
    python analyse_trend.py --from 2018 --to 2024
    python analyse_trend.py --countries DE BG IT  # per-country detail
"""

import argparse
from pathlib import Path

import pandas as pd

from fetch_eurostat_trade import PRODUCTS, TIER_NAMES, TIERS

RAW = Path("data/raw")
PROCESSED = Path("data/processed")

EU_MEMBERS = {
    "AT", "BE", "BG", "HR", "CY", "CZ", "DK", "EE", "FI", "FR", "DE", "GR",
    "HU", "IE", "IT", "LV", "LT", "LU", "MT", "NL", "PL", "PT", "RO", "SK",
    "SI", "ES", "SE",
}
NON_COUNTRIES = {
    "QV", "QP", "QS", "QR", "QU", "QW", "QN", "QZ", "QY", "QQ", "QH",
    "XK", "XS", "WF",
}
BLOCS = {
    "china": {"CN", "HK", "MO"},
    "india": {"IN"},
    "western_high_income": {"CH", "US", "GB", "JP", "KR", "CA", "AU", "NO", "IL",
                            "NZ", "SG", "TW"},
}


def hhi(shares: pd.Series) -> float:
    return float((shares ** 2).sum())


def score(path: Path, reporter: str, product: str, year: int) -> dict:
    df = pd.read_csv(path)
    df["partner"] = df.partner.astype(str).str.upper()
    df = df[~df.partner.isin(NON_COUNTRIES)]
    total = df.value_eur.sum()
    if df.empty or total <= 0:
        raise ValueError("no usable rows")

    ext = df[~df.partner.isin(EU_MEMBERS)].copy()
    if ext.empty or ext.value_eur.sum() <= 0:
        raise ValueError("no extra-EU suppliers")
    ext["share"] = ext.value_eur / ext.value_eur.sum()

    row = {
        "year": year,
        "reporter": reporter,
        "product": product,
        "tier": TIERS.get(product),
        "total_eur": int(total),
        "hhi_extra_eu": round(hhi(ext.share), 4),
    }
    for name, members in BLOCS.items():
        row[f"{name}_share"] = round(
            float(ext[ext.partner.isin(members)].share.sum()), 4
        )
    row["china_india_share"] = round(row["china_share"] + row["india_share"], 4)
    return row


def collect(y_from: int, y_to: int, min_eur: float) -> pd.DataFrame:
    rows, skipped, years_found = [], 0, set()
    pharma = set(TIERS)

    for path in sorted(RAW.glob("eurostat_*.csv")):
        parts = path.stem.split("_")
        if len(parts) < 4:
            continue
        reporter, product, year_s = parts[1], parts[2], parts[3]
        if product not in pharma:
            continue
        try:
            year = int(year_s)
        except ValueError:
            continue
        if not (y_from <= year <= y_to):
            continue
        try:
            row = score(path, reporter, product, year)
        except Exception:
            skipped += 1
            continue
        if row["total_eur"] < min_eur:
            skipped += 1
            continue
        rows.append(row)
        years_found.add(year)

    df = pd.DataFrame(rows)
    print(f"scored {len(df)} observations, skipped {skipped}")
    if years_found:
        missing = sorted(set(range(y_from, y_to + 1)) - years_found)
        print(f"years present: {sorted(years_found)}")
        if missing:
            print(f"years MISSING from cache: {missing} — run the sweep for these")
    return df


def tier_trend(df: pd.DataFrame) -> pd.DataFrame:
    """Median China+India share per tier per year — the headline series."""
    out = df.pivot_table(index="year", columns="tier",
                         values="china_india_share", aggfunc="median") * 100
    out.columns = [f"tier{int(c)}_{TIER_NAMES[int(c)].split()[0]}" for c in out.columns]
    return out.round(1)


def hhi_trend(df: pd.DataFrame) -> pd.DataFrame:
    out = df.pivot_table(index="year", columns="tier",
                         values="hhi_extra_eu", aggfunc="median")
    out.columns = [f"tier{int(c)}" for c in out.columns]
    return out.round(3)


def change_table(trend: pd.DataFrame) -> pd.DataFrame:
    """First year, last year, and the change in percentage points."""
    first, last = trend.index.min(), trend.index.max()
    out = pd.DataFrame({
        f"{first}": trend.loc[first],
        f"{last}": trend.loc[last],
    })
    out["change_pp"] = (out[f"{last}"] - out[f"{first}"]).round(1)
    return out


def report(df: pd.DataFrame, countries: list) -> None:
    print("\n=== median share from China and India, by tier and year (%) ===")
    trend = tier_trend(df)
    print(trend.to_string())

    print("\n=== change over the period ===")
    print(change_table(trend).to_string())
    print("\n  Positive change means exposure DEEPENED over the period.")

    print("\n=== median extra-EU HHI, by tier and year ===")
    print(hhi_trend(df).to_string())
    print("\n  Falling HHI with rising China+India share is the paper's core finding,")
    print("  repeated here across years rather than at one point in time.")

    if countries:
        for c in countries:
            sub = df[df.reporter == c]
            if sub.empty:
                print(f"\n{c}: no observations in range")
                continue
            print(f"\n=== {c}: share from China and India, by tier and year (%) ===")
            piv = sub.pivot_table(index="year", columns="tier",
                                  values="china_india_share", aggfunc="median") * 100
            piv.columns = [f"tier{int(x)}" for x in piv.columns]
            print(piv.round(1).to_string())


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--from", dest="y_from", type=int, default=2015)
    ap.add_argument("--to", dest="y_to", type=int, default=2025)
    ap.add_argument("--min-eur", type=float, default=20e6)
    ap.add_argument("--countries", nargs="*", default=[])
    args = ap.parse_args()

    if args.y_to >= 2026:
        print("NOTE: annual Comext data for 2026 is not published yet. Capping at 2025.")
        args.y_to = 2025

    PROCESSED.mkdir(parents=True, exist_ok=True)
    df = collect(args.y_from, args.y_to, args.min_eur)
    if df.empty:
        raise SystemExit("nothing scored — run the sweep for these years first")

    out = PROCESSED / f"trend_{args.y_from}_{args.y_to}.csv"
    df.to_csv(out, index=False)
    print(f"wrote {out}")

    tier_trend(df).to_csv(PROCESSED / "trend_tier_shares.csv")
    hhi_trend(df).to_csv(PROCESSED / "trend_tier_hhi.csv")

    report(df, [c.upper() for c in args.countries])

    print("\nNOTE: trade values are nominal. Comparing shares rather than values")
    print("avoids inflation and exchange-rate effects. The most recent year may")
    print("still be provisional and subject to revision by Eurostat.")


if __name__ == "__main__":
    main()
