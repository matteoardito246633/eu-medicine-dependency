"""
Monthly series, to date the 2022 peak and the turn that followed precisely.

The annual data shows 48.0 -> 65.0 -> 61.6 -> 57.2 -> 52.9. That locates the peak
in calendar 2022 but says nothing about when inside it, or whether the decline
began immediately or months later.

Comext publishes monthly on the same dataset. Only the frequency flag changes.

CAUTION
    Monthly shares are noisy. A single large shipment moves a small country's
    share by tens of points. This is why the script reports a 12-month rolling
    mean alongside the raw series — read the rolling line for the turning point,
    not the monthly spikes.

Usage:
    python fetch_monthly.py --products 2933 2934 --from 2021-01 --to 2025-12
    python fetch_monthly.py --products 2933 --reporters DE IT FR NL --rolling 6
"""

import argparse
import time
from pathlib import Path

import pandas as pd

from fetch_eurostat_trade import AGGREGATES, BASE, DATASET, parse
import requests

RAW = Path("data/raw/monthly")
PROCESSED = Path("data/processed")

EU_MEMBERS = {
    "AT", "BE", "BG", "HR", "CY", "CZ", "DK", "EE", "FI", "FR", "DE", "GR",
    "HU", "IE", "IT", "LV", "LT", "LU", "MT", "NL", "PL", "PT", "RO", "SK",
    "SI", "ES", "SE",
}
NON_COUNTRIES = {"QV", "QP", "QS", "QR", "QU", "QW", "QN", "QZ", "QY", "QQ", "QH",
                 "XK", "XS", "WF"}
CHINA_INDIA = {"CN", "HK", "MO", "IN"}

EU27 = sorted(EU_MEMBERS)


def fetch_monthly(reporter: str, product: str, start: str, end: str) -> str:
    """start/end are 'YYYY-MM'. Frequency M instead of A — that is the only change."""
    key = f"M.{reporter}..{product}.1."
    r = requests.get(
        f"{BASE}/sdmx/2.1/data/{DATASET}/{key}",
        params={"format": "SDMX-CSV", "startPeriod": start, "endPeriod": end},
        timeout=180,
    )
    if r.status_code == 413:
        raise SystemExit("HTTP 413 — narrow the period or do one product at a time.")
    r.raise_for_status()
    return r.text


def monthly_shares(df: pd.DataFrame) -> pd.DataFrame:
    """One row per month: extra-EU total, China+India total, and the share."""
    partner = next(c for c in df.columns if "PARTNER" in c)
    value = next(c for c in df.columns if c in ("OBS_VALUE", "VALUE"))
    period = next(c for c in df.columns if "TIME" in c or "PERIOD" in c)

    d = df.copy()
    d[partner] = d[partner].astype(str).str.upper()
    d = d[~d[partner].str.match(AGGREGATES)]
    d = d[~d[partner].isin(NON_COUNTRIES)]
    d = d[~d[partner].isin(EU_MEMBERS)]          # extra-EU only
    d[value] = pd.to_numeric(d[value], errors="coerce")
    d = d.dropna(subset=[value])
    if d.empty:
        return pd.DataFrame()

    grp = d.groupby(period)
    out = pd.DataFrame({
        "extra_eu_eur": grp[value].sum(),
        "cn_in_eur": d[d[partner].isin(CHINA_INDIA)].groupby(period)[value].sum(),
    }).fillna({"cn_in_eur": 0})
    out["cn_in_share"] = 100 * out.cn_in_eur / out.extra_eu_eur
    return out.reset_index().rename(columns={period: "month"})


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--products", nargs="+", default=["2933", "2934"])
    ap.add_argument("--reporters", nargs="+", default=EU27)
    ap.add_argument("--from", dest="start", default="2021-01")
    ap.add_argument("--to", dest="end", default="2025-12")
    ap.add_argument("--rolling", type=int, default=12)
    ap.add_argument("--pause", type=float, default=1.0)
    args = ap.parse_args()

    RAW.mkdir(parents=True, exist_ok=True)
    PROCESSED.mkdir(parents=True, exist_ok=True)

    frames = []
    for product in args.products:
        print(f"\n=== {product} ===")
        for rep in args.reporters:
            path = RAW / f"m_{rep}_{product}_{args.start}_{args.end}.csv"
            try:
                if path.exists():
                    m = pd.read_csv(path)
                else:
                    m = monthly_shares(parse(fetch_monthly(rep, product, args.start, args.end)))
                    if m.empty:
                        print(f"  {rep}: no rows")
                        continue
                    m.to_csv(path, index=False)
                    time.sleep(args.pause)
                m["reporter"], m["product"] = rep, product
                frames.append(m)
                print(f"  {rep}: {len(m)} months")
            except Exception as exc:
                print(f"  {rep}: FAILED {type(exc).__name__}: {exc}")

    if not frames:
        raise SystemExit("nothing collected")

    df = pd.concat(frames, ignore_index=True)
    df.to_csv(PROCESSED / "monthly_raw.csv", index=False)

    # EU-wide: pool the euros, then take the share. Not a median of countries —
    # at monthly resolution a median is dominated by small, noisy reporters.
    pooled = df.groupby("month", as_index=False)[["extra_eu_eur", "cn_in_eur"]].sum()
    pooled["cn_in_share"] = 100 * pooled.cn_in_eur / pooled.extra_eu_eur
    pooled = pooled.sort_values("month").reset_index(drop=True)
    pooled["rolling"] = pooled.cn_in_share.rolling(args.rolling, min_periods=3).mean()
    pooled.to_csv(PROCESSED / "monthly_pooled.csv", index=False)

    print(f"\n=== EU-wide pooled, China+India share of extra-EU imports ===")
    print(pooled[["month", "cn_in_share", "rolling"]].round(1).to_string(index=False))

    peak = pooled.loc[pooled.cn_in_share.idxmax()]
    print(f"\n  raw monthly peak: {peak.month} at {peak.cn_in_share:.1f}%")
    roll = pooled.dropna(subset=["rolling"])
    if not roll.empty:
        rp = roll.loc[roll.rolling.idxmax()]
        print(f"  {args.rolling}-month rolling peak: {rp.month} at {rp.rolling:.1f}%")
        after = roll[roll.month > rp.month]
        if not after.empty:
            print(f"  rolling mean has fallen {rp.rolling - after.rolling.iloc[-1]:.1f}pp since")
    print("\n  Read the rolling column for the turn. Single months swing on one shipment.")


if __name__ == "__main__":
    main()
