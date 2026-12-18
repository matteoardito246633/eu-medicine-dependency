"""
Where Europe's dependency actually sits, in euros rather than percentages.

WHY THIS EXISTS
    Every other figure in this project is a share: Croatia at 99.9% of its non-EU
    antibiotic imports. That answers "how vulnerable is this country", which is
    the national question.

    It does not answer "where is Europe's dependency concentrated", which is the
    EU question. Croatia's 99.9% is EUR 35m. Italy's 94.5% is EUR 8bn. An EU
    instrument that follows the percentages would aim at the wrong countries.

    Both rankings are legitimate and they disagree. The disagreement is the point.

Reads data/raw. No network requests.

Usage:
    python analyse_volume.py --year 2025
    python analyse_volume.py --year 2025 --tier 1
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
NON_COUNTRIES = {"QV", "QP", "QS", "QR", "QU", "QW", "QN", "QZ", "QY", "QQ", "QH",
                 "XK", "XS", "WF"}
CHINA = {"CN", "HK", "MO"}
INDIA = {"IN"}


def score(path: Path, reporter: str, product: str) -> dict:
    """Euros, not shares. No threshold applied here — small flows are small,
    which is exactly what this view is meant to show."""
    df = pd.read_csv(path)
    df["partner"] = df.partner.astype(str).str.upper()
    df = df[~df.partner.isin(NON_COUNTRIES)]
    if df.empty:
        raise ValueError("no rows")

    ext = df[~df.partner.isin(EU_MEMBERS)]
    cn = ext[ext.partner.isin(CHINA)].value_eur.sum()
    inn = ext[ext.partner.isin(INDIA)].value_eur.sum()

    return {
        "reporter": reporter,
        "product": product,
        "tier": TIERS.get(product),
        "total_eur": float(df.value_eur.sum()),
        "extra_eu_eur": float(ext.value_eur.sum()),
        "china_eur": float(cn),
        "india_eur": float(inn),
        "cn_in_eur": float(cn + inn),
    }


def collect(year: int) -> pd.DataFrame:
    rows = []
    for path in sorted(RAW.glob(f"eurostat_*_{year}.csv")):
        parts = path.stem.split("_")
        if len(parts) < 4 or parts[2] not in TIERS:
            continue
        try:
            rows.append(score(path, parts[1], parts[2]))
        except Exception:
            continue
    return pd.DataFrame(rows)


def report(df: pd.DataFrame, tier: int | None) -> None:
    if tier:
        df = df[df.tier == tier]
        label = TIER_NAMES[tier]
    else:
        label = "all tiers"

    by_country = df.groupby("reporter", as_index=False).agg(
        cn_in_eur=("cn_in_eur", "sum"),
        china_eur=("china_eur", "sum"),
        india_eur=("india_eur", "sum"),
        extra_eu_eur=("extra_eu_eur", "sum"),
    )
    total = by_country.cn_in_eur.sum()
    by_country["share_of_eu_total"] = 100 * by_country.cn_in_eur / total
    by_country["own_pct"] = 100 * by_country.cn_in_eur / by_country.extra_eu_eur
    by_country = by_country.sort_values("cn_in_eur", ascending=False)
    by_country["cumulative"] = by_country.share_of_eu_total.cumsum()

    print(f"\n=== {label}: euros going to China and India, {len(by_country)} countries ===")
    out = by_country.copy()
    out["EUR m"] = (out.cn_in_eur / 1e6).round(0)
    out["% of EU total"] = out.share_of_eu_total.round(1)
    out["cumulative %"] = out.cumulative.round(1)
    out["own exposure %"] = out.own_pct.round(1)
    print(out[["reporter", "EUR m", "% of EU total", "cumulative %",
               "own exposure %"]].to_string(index=False))

    print(f"\n  EU total to China and India: EUR {total/1e9:.2f}bn")
    top5 = by_country.head(5)
    print(f"  top 5 countries account for {top5.share_of_eu_total.sum():.1f}%")
    n_half = int((by_country.cumulative <= 50).sum()) + 1
    print(f"  {n_half} countries account for the first half of it")

    print("\n  where share and volume disagree:")
    by_share = by_country.sort_values("own_pct", ascending=False).reporter.tolist()
    by_vol = by_country.reporter.tolist()
    for c in by_vol[:5]:
        print(f"    {c}: #{by_vol.index(c)+1} by euros, #{by_share.index(c)+1} by own exposure")
    for c in by_share[:5]:
        if c not in by_vol[:5]:
            print(f"    {c}: #{by_share.index(c)+1} by own exposure, #{by_vol.index(c)+1} by euros")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--year", type=int, default=2025)
    ap.add_argument("--tier", type=int, choices=[1, 2, 3])
    args = ap.parse_args()

    PROCESSED.mkdir(parents=True, exist_ok=True)
    df = collect(args.year)
    if df.empty:
        raise SystemExit("nothing scored — run the sweep first")

    out = PROCESSED / f"volume_{args.year}.csv"
    df.to_csv(out, index=False)
    print(f"wrote {out}  ({len(df)} country-product rows)")

    report(df, args.tier)
    if not args.tier:
        for t in (1, 2, 3):
            report(df, t)


if __name__ == "__main__":
    main()
