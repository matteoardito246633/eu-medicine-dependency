"""
Long-run series for the six founding member states, 1988-2025.

WHY A SEPARATE SCRIPT
    The main analysis runs 2015-2025 across EU-27. That window has one shock in
    it: Covid. To see whether upstream dependency moves with economic crises at
    all, the series has to be long enough to contain several of them, and the
    only reporters with continuous Comext coverage back to 1988 are the founding
    six. Everyone else joined later and their series start when they joined.

THE DEFINITION PROBLEM, AND THE FIX
    "Extra-EU" is not a fixed category. Spain and Portugal joined in 1986,
    Austria, Finland and Sweden in 1995, ten more in 2004, Croatia in 2013, and
    the UK left in 2020. If you exclude "EU members" year by year, the
    denominator changes shape underneath the series and a jump in 2004 is an
    accounting artefact, not a trade shift.

    So this script reports TWO bases for every observation:

      share_total   China + India as a share of ALL imports, no exclusions.
                    Fully consistent across the whole window. Diluted by
                    intra-EU trade, so the levels are lower than the main paper.

      share_fixed   China + India as a share of imports from everyone outside
                    TODAY'S EU-27, applied identically in every year. The 2004
                    entrants are excluded in 1988 too, so the denominator keeps
                    the same shape throughout. Comparable to the main paper's
                    numbers; not comparable to what a contemporary 1988
                    statistician would have called extra-EU.

    Read the two together. Where they move the same way, the movement is real.
    Where they diverge, the cause is intra-EU substitution, not China or India.

OTHER THINGS THE LONG WINDOW BREAKS
    - Germany before 1990 is West Germany. The 1990-91 step in German series is
      reunification, not trade.
    - Values before 1999 are in ECU, converted. Read SHARES throughout. Never
      quote a euro value before 1999.
    - The HS nomenclature was revised in 1992, 1996, 2002, 2007, 2012, 2017 and
      2022. Four-digit headings are the most stable level available but are not
      immune: content moves between headings at each revision. A discontinuity
      at one of those years is suspect until checked against the correlation
      tables.
    - Partner codes change. Soviet Union (SU), Czechoslovakia (CS), Yugoslavia
      (YU) and East Germany (DD) appear in the early years and disappear. They
      are kept as ordinary partners: they were real suppliers at the time.

Usage:
    python src/fetch_longrun.py                          # all six, all tiers
    python src/fetch_longrun.py --from 1988 --to 2025
    python src/fetch_longrun.py --reporters DE FR --products 2933 2934
    python src/fetch_longrun.py --offline                # analyse cache only
"""

import argparse
import io
import re
import time
from pathlib import Path

import pandas as pd
import requests

from fetch_eurostat_trade import (
    BASE,
    DATASET,
    FLOW_IMPORT,
    PRODUCTS,
    TIERS,
    TIER_NAMES,
)

RAW = Path("data/raw")
PROCESSED = Path("data/processed")

# The six who were in from the start. Everyone else's series begins when they
# joined, so a 1988 baseline only exists for these.
FOUNDERS = ["DE", "FR", "IT", "NL", "BE", "LU"]

# Today's EU-27, used as a FIXED exclusion set in every year. Deliberately
# anachronistic before 2004 — that is the point, see the header.
EU27_TODAY = {
    "AT", "BE", "BG", "HR", "CY", "CZ", "DK", "EE", "FI", "FR", "DE", "GR",
    "HU", "IE", "IT", "LV", "LT", "LU", "MT", "NL", "PL", "PT", "RO", "SK",
    "SI", "ES", "SE",
}

CHINA = {"CN", "HK", "MO"}
INDIA = {"IN"}

# The library's AGGREGATES regex is tuned to the recent files. Older years carry
# aggregate codes the recent ones do not: EUR12, EUR15, EU15, EU25, EU28 and the
# spelled-out INTRA/EXTRA forms. Leaving any of them in double-counts the whole
# series, so the long-run filter is wider.
AGGREGATES_LONG = re.compile(
    r"^("
    r"EXT_|INT_|INTRA|EXTRA|"
    r"EU$|EU\d{2}|EUR\d{2}|EA$|EA\d{2}|"
    r"WORLD|TOTAL|WRL|AFR|AMER|ASIA|OCE|EUROPE|"
    # Eurostat's "not specified" / stores / free-zone codes, listed explicitly.
    # NOT a Q[A-Z] wildcard: QA is Qatar and must survive.
    r"QN$|QP$|QR$|QS$|QU$|QV$|QW$|QX$|QY$|QZ$|"
    r"ZZ$|XX$"
    r")"
)

# Marks on the timeline. Keys are years, values are what to print beside them.
EVENTS = {
    1992: "ERM crisis",
    1997: "Asian financial crisis",
    2001: "China joins the WTO",
    2008: "Global financial crisis",
    2011: "Euro area debt crisis",
    2020: "Covid-19",
    2022: "Energy crisis / Ukraine",
}

PHARMA_PRODUCTS = [p for p in TIERS]


# ---------------------------------------------------------------- fetching

def build_key(reporter: str, product: str) -> str:
    """freq . reporter . partner . product . flow . indicator — wildcards empty."""
    return f"A.{reporter}..{product}.{FLOW_IMPORT}."


def fetch_range(reporter: str, product: str, start: int, end: int,
                verbose: bool = False) -> str:
    """One reporter-product across a span of years in a single request."""
    url = f"{BASE}/sdmx/2.1/data/{DATASET}/{build_key(reporter, product)}"
    params = {"format": "SDMX-CSV", "startPeriod": start, "endPeriod": end}
    if verbose:
        print(f"    GET {url}  {start}-{end}")
    r = requests.get(url, params=params, timeout=300)
    if r.status_code == 413:
        raise MemoryError("413")
    r.raise_for_status()
    return r.text


def fetch_chunked(reporter: str, product: str, start: int, end: int,
                  verbose: bool = False) -> pd.DataFrame:
    """
    Try the whole span in one call. If the server refuses on size, split into
    decades and stitch. Thirty-eight years of every partner is occasionally too
    much for one response.
    """
    spans = [(start, end)]
    frames = []
    while spans:
        a, b = spans.pop(0)
        try:
            frames.append(tidy(fetch_range(reporter, product, a, b, verbose)))
        except MemoryError:
            if b - a < 2:
                raise
            mid = (a + b) // 2
            print(f"    too large, splitting {a}-{b}")
            spans = [(a, mid), (mid + 1, b)] + spans
        time.sleep(0.5)
    return pd.concat(frames, ignore_index=True) if frames else pd.DataFrame()


def tidy(csv_text: str) -> pd.DataFrame:
    """SDMX-CSV -> year, partner, value_eur. Column names move between versions."""
    df = pd.read_csv(io.StringIO(csv_text))
    df.columns = [c.strip().upper() for c in df.columns]

    partner_col = next((c for c in df.columns if "PARTNER" in c), None)
    value_col = next((c for c in df.columns if c in ("OBS_VALUE", "VALUE")), None)
    time_col = next((c for c in df.columns
                     if c in ("TIME_PERIOD", "TIME", "PERIOD")), None)
    if not (partner_col and value_col and time_col):
        raise KeyError(f"missing columns, got: {list(df.columns)}")

    # Comext carries both euro value and supplementary quantity. Keep euros.
    ind_col = next((c for c in df.columns if "INDICATOR" in c), None)
    if ind_col:
        euro = df[df[ind_col].astype(str).str.upper().str.contains("EUR", na=False)]
        if not euro.empty:
            df = euro

    out = df[[time_col, partner_col, value_col]].copy()
    out.columns = ["year", "partner", "value_eur"]
    out["year"] = pd.to_numeric(out.year.astype(str).str[:4], errors="coerce")
    out["partner"] = out.partner.astype(str).str.upper().str.strip()
    out["value_eur"] = pd.to_numeric(out.value_eur, errors="coerce")
    out = out.dropna(subset=["year", "value_eur"])
    out = out[~out.partner.str.match(AGGREGATES_LONG)]
    out["year"] = out.year.astype(int)
    return out.groupby(["year", "partner"], as_index=False).value_eur.sum()


def cache_path(reporter: str, product: str) -> Path:
    return RAW / f"longrun_{reporter}_{product}.csv"


def load_or_fetch(reporter: str, product: str, start: int, end: int,
                  offline: bool) -> pd.DataFrame:
    path = cache_path(reporter, product)
    if path.exists():
        return pd.read_csv(path)
    if offline:
        raise FileNotFoundError(f"no cache at {path}")
    df = fetch_chunked(reporter, product, start, end, verbose=True)
    if df.empty:
        raise ValueError("empty response")
    df.to_csv(path, index=False)
    return df


# ---------------------------------------------------------------- measuring

def yearly(df: pd.DataFrame, reporter: str, product: str) -> pd.DataFrame:
    """
    Both bases, one row per year.

    share_total   China+India / all imports
    share_fixed   China+India / imports from outside today's EU-27
    """
    rows = []
    for year, grp in df.groupby("year"):
        total = grp.value_eur.sum()
        if total <= 0:
            continue
        cn = grp.loc[grp.partner.isin(CHINA), "value_eur"].sum()
        inn = grp.loc[grp.partner.isin(INDIA), "value_eur"].sum()

        ext = grp[~grp.partner.isin(EU27_TODAY)]
        ext_total = ext.value_eur.sum()
        cn_e = ext.loc[ext.partner.isin(CHINA), "value_eur"].sum()
        in_e = ext.loc[ext.partner.isin(INDIA), "value_eur"].sum()

        rows.append({
            "reporter": reporter,
            "product": product,
            "product_name": PRODUCTS.get(product, product),
            "tier": TIERS.get(product),
            "tier_name": TIER_NAMES.get(TIERS.get(product), ""),
            "year": int(year),
            "total_eur": int(total),
            "extra_eu_eur": int(ext_total),
            "extra_eu_pct": round(100 * ext_total / total, 1),
            "china_total_pct": round(100 * cn / total, 2),
            "india_total_pct": round(100 * inn / total, 2),
            "share_total": round(100 * (cn + inn) / total, 2),
            "share_fixed": round(100 * (cn_e + in_e) / ext_total, 2)
            if ext_total > 0 else None,
            "china_fixed_pct": round(100 * cn_e / ext_total, 2)
            if ext_total > 0 else None,
            "india_fixed_pct": round(100 * in_e / ext_total, 2)
            if ext_total > 0 else None,
            "n_partners": int(grp.partner.nunique()),
        })
    return pd.DataFrame(rows)


def pooled(df: pd.DataFrame, field: str) -> pd.DataFrame:
    """Median across the six founders' country-product pairs, by tier and year."""
    out = df.pivot_table(index="year", columns="tier", values=field,
                         aggfunc="median")
    out.columns = [f"tier{int(c)}_{TIER_NAMES[int(c)].split()[0]}"
                   for c in out.columns]
    return out.round(1)


def mark(table: pd.DataFrame) -> pd.DataFrame:
    """Attach the event label to the years that have one."""
    out = table.copy()
    out.insert(0, "event", [EVENTS.get(y, "") for y in out.index])
    return out


def deltas(table: pd.DataFrame, window: int = 2) -> None:
    """
    What each crisis did. Compares the `window` years before an event with the
    `window` years after, per tier. A crisis that moves upstream dependency
    should show up here; one that does not, should not be claimed.
    """
    print(f"\n=== change around each event ({window}y before vs {window}y after) ===")
    rows = []
    for year, label in EVENTS.items():
        before = table.loc[(table.index >= year - window) & (table.index < year)]
        after = table.loc[(table.index > year) & (table.index <= year + window)]
        if before.empty or after.empty:
            continue
        row = {"year": year, "event": label}
        for col in table.columns:
            if col == "event":
                continue
            b, a = before[col].mean(), after[col].mean()
            row[col] = round(a - b, 1) if pd.notna(b) and pd.notna(a) else None
        rows.append(row)
    if rows:
        print(pd.DataFrame(rows).to_string(index=False))
    else:
        print("  no event has data on both sides — widen the year range")


def coverage(df: pd.DataFrame) -> None:
    """Which reporter-product series actually reach back, and how far."""
    print("\n=== coverage: first year with data, by reporter and product ===")
    first = df.pivot_table(index="reporter", columns="product", values="year",
                           aggfunc="min")
    print(first.to_string())
    print("\n  A start year later than the --from value means Comext has no rows,")
    print("  not that trade was zero. Do not read a gap as a decline.")


# ---------------------------------------------------------------- main

def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--reporters", nargs="+", default=FOUNDERS)
    ap.add_argument("--products", nargs="+", default=PHARMA_PRODUCTS)
    ap.add_argument("--from", dest="start", type=int, default=1988)
    ap.add_argument("--to", dest="end", type=int, default=2025)
    ap.add_argument("--offline", action="store_true",
                    help="read data/raw only, make no requests")
    args = ap.parse_args()

    RAW.mkdir(parents=True, exist_ok=True)
    PROCESSED.mkdir(parents=True, exist_ok=True)

    frames, failures = [], []
    for product in args.products:
        print(f"\n=== {product} — {PRODUCTS.get(product, product)} ===")
        for reporter in args.reporters:
            cached = cache_path(reporter, product).exists()
            try:
                raw = load_or_fetch(reporter, product, args.start, args.end,
                                    args.offline)
                series = yearly(raw, reporter, product)
                series = series[(series.year >= args.start)
                                & (series.year <= args.end)]
                frames.append(series)
                lo, hi = series.year.min(), series.year.max()
                print(f"  {'cached' if cached else 'fetch '} {reporter}  "
                      f"{lo}-{hi}  {len(series)} years")
            except Exception as exc:
                failures.append({"reporter": reporter, "product": product,
                                 "error": f"{type(exc).__name__}: {exc}"})
                print(f"  {'cached' if cached else 'fetch '} {reporter}  "
                      f"FAILED — {type(exc).__name__}: {exc}")

    if failures:
        fp = PROCESSED / "longrun_failures.csv"
        pd.DataFrame(failures).to_csv(fp, index=False)
        print(f"\n{len(failures)} failures written to {fp}")

    if not frames:
        raise SystemExit("nothing collected")

    df = pd.concat(frames, ignore_index=True)
    out = PROCESSED / "longrun_country.csv"
    df.to_csv(out, index=False)
    print(f"\nwrote {out}  ({len(df)} reporter-product-year rows)")

    coverage(df)

    for field, label, note in [
        ("share_fixed", "share of imports from outside today's EU-27",
         "comparable to the main paper; fixed denominator in every year"),
        ("share_total", "share of ALL imports",
         "no exclusions; diluted by intra-EU trade, so levels run lower"),
    ]:
        table = pooled(df, field)
        print(f"\n=== China + India, {label} ===")
        print(f"    {note}")
        print(f"    median across the {len(args.reporters)} founders' "
              f"country-product pairs, %\n")
        print(mark(table).to_string())
        table.to_csv(PROCESSED / f"longrun_pooled_{field}.csv")
        deltas(table)

    print("\n--- read this before quoting anything ---")
    print("  Pre-1990 Germany is West Germany.")
    print("  Pre-1999 values are converted ECU. Quote shares, never values.")
    print("  HS revisions in 1992, 1996, 2002, 2007, 2012, 2017, 2022 can move")
    print("  content between headings. Check any step change at those years.")
    print("  share_fixed excludes the 2004 entrants in 1988 too — on purpose.")


if __name__ == "__main__":
    main()
