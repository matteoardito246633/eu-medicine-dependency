"""
Per-country, per-tier analysis of the pharmaceutical chain, with supplier blocs.

WHAT THE FIRST RUN FOUND
    The original hypothesis — that concentration rises upstream — was NOT
    supported. Median extra-EU HHI fell from 0.440 for finished medicines to
    0.345 for intermediates.

    But the identity of the top supplier flipped: Switzerland and the US dominate
    downstream, China and India upstream. Same magnitude, different strategic
    meaning. Treating Switzerland as equivalent to China in a coercion-risk
    measure is the flaw, not the concentration number.

WHAT THIS SCRIPT DOES INSTEAD
    Reports, per country and per tier, how much of each country's extra-EU
    imports come from named supplier groups. The groups are descriptive, not
    moral: the reader judges what dependence on each implies.

Reads data/raw. No network requests.

Usage:
    python analyse_tiers.py
    python analyse_tiers.py --year 2024 --min-eur 20e6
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

# Descriptive groupings. Named by what they are, so the reader draws the
# conclusion rather than inheriting one from a label like "hostile".
BLOCS = {
    "china": {"CN", "HK", "MO"},
    "india": {"IN"},
    "western_high_income": {"CH", "US", "GB", "JP", "KR", "CA", "AU", "NO", "IL",
                            "NZ", "SG", "TW"},
}


def hhi(shares: pd.Series) -> float:
    return float((shares ** 2).sum())


def score(path: Path, reporter: str, product: str) -> dict:
    df = pd.read_csv(path)
    df["partner"] = df.partner.astype(str).str.upper()
    df = df[~df.partner.isin(NON_COUNTRIES)]
    total_all = df.value_eur.sum()
    if df.empty or total_all <= 0:
        raise ValueError("no usable rows")

    ext = df[~df.partner.isin(EU_MEMBERS)].copy()
    if ext.empty or ext.value_eur.sum() <= 0:
        raise ValueError("no extra-EU suppliers")
    ext_total = ext.value_eur.sum()
    ext["share"] = ext.value_eur / ext_total
    ext = ext.sort_values("share", ascending=False)

    row = {
        "reporter": reporter,
        "product": product,
        "product_name": PRODUCTS.get(product, product),
        "tier": TIERS.get(product),
        "tier_name": TIER_NAMES.get(TIERS.get(product), ""),
        "total_eur": int(total_all),
        "extra_eu_pct": round(100 * ext_total / total_all, 1),
        "hhi_extra_eu": round(hhi(ext.share), 4),
        "top_extra_eu": ext.iloc[0].partner,
        "top_extra_eu_share": round(float(ext.iloc[0].share), 4),
    }

    # share of extra-EU imports from each bloc
    for name, members in BLOCS.items():
        row[f"{name}_share"] = round(
            float(ext[ext.partner.isin(members)].share.sum()), 4
        )
    row["china_india_share"] = round(row["china_share"] + row["india_share"], 4)
    row["other_share"] = round(
        max(0.0, 1 - row["china_india_share"] - row["western_high_income_share"]), 4
    )
    return row


def collect(year: int, min_eur: float) -> pd.DataFrame:
    rows, skipped = [], 0
    pharma = [p for p in TIERS]

    for path in sorted(RAW.glob(f"eurostat_*_{year}.csv")):
        parts = path.stem.split("_")
        if len(parts) < 4:
            continue
        reporter, product = parts[1], parts[2]
        if product not in pharma:
            continue
        try:
            row = score(path, reporter, product)
        except Exception:
            skipped += 1
            continue
        if row["total_eur"] < min_eur:
            skipped += 1
            continue
        rows.append(row)

    print(f"scored {len(rows)} country-product rows, skipped {skipped}")
    return pd.DataFrame(rows)


def tier_summary(df: pd.DataFrame) -> pd.DataFrame:
    out = []
    for tier in sorted(df.tier.dropna().unique(), reverse=True):
        g = df[df.tier == tier]
        out.append({
            "tier": int(tier),
            "stage": TIER_NAMES[int(tier)],
            "rows": len(g),
            "median_hhi": round(g.hhi_extra_eu.median(), 3),
            "china_pct": round(100 * g.china_share.median(), 1),
            "india_pct": round(100 * g.india_share.median(), 1),
            "china_india_pct": round(100 * g.china_india_share.median(), 1),
            "western_pct": round(100 * g.western_high_income_share.median(), 1),
        })
    return pd.DataFrame(out)


def report(df: pd.DataFrame) -> None:
    print("\n=== by tier: concentration and where it points ===")
    summary = tier_summary(df)
    print(summary.to_string(index=False))

    t3 = summary[summary.tier == 3]
    t1 = summary[summary.tier == 1]
    if not t3.empty and not t1.empty:
        a = float(t3.china_india_pct.iat[0])
        b = float(t1.china_india_pct.iat[0])
        print(f"\n  median share from China and India:")
        print(f"    finished medicines  {a:.1f}%")
        print(f"    intermediates       {b:.1f}%")
        if b > a:
            print("  -> exposure to China and India RISES upstream, even though "
                  "total concentration does not.")
        else:
            print("  -> exposure to China and India does not rise upstream either. "
                  "Report that plainly.")

    print("\n=== per country x tier: median extra-EU HHI ===")
    pivot = df.pivot_table(index="reporter", columns="tier",
                           values="hhi_extra_eu", aggfunc="median")
    pivot.columns = [f"tier{int(c)}" for c in pivot.columns]
    print(pivot.round(3).sort_values(pivot.columns[-1], ascending=False).to_string())

    print("\n=== per country x tier: % from China and India ===")
    pivot2 = df.pivot_table(index="reporter", columns="tier",
                            values="china_india_share", aggfunc="median") * 100
    pivot2.columns = [f"tier{int(c)}" for c in pivot2.columns]
    print(pivot2.round(1).sort_values(pivot2.columns[0], ascending=False).to_string())

    print("\n=== most exposed country-product rows, by China+India share ===")
    worst = df.sort_values("china_india_share", ascending=False).head(15)
    print(worst[["reporter", "product_name", "tier", "china_india_share",
                 "top_extra_eu", "total_eur"]].to_string(index=False))


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--year", type=int, default=2024)
    ap.add_argument("--min-eur", type=float, default=20e6)
    args = ap.parse_args()

    PROCESSED.mkdir(parents=True, exist_ok=True)

    df = collect(args.year, args.min_eur)
    if df.empty:
        raise SystemExit("nothing scored — run run_trade_sweep.py first")

    out = PROCESSED / f"tiers_{args.year}.csv"
    df.to_csv(out, index=False)
    print(f"wrote {out}")

    pyramid = tier_summary(df)
    pyr_path = PROCESSED / f"pyramid_{args.year}.csv"
    pyramid.to_csv(pyr_path, index=False)
    print(f"wrote {pyr_path}  (feeds the pyramid chart)")

    report(df)


if __name__ == "__main__":
    main()
