"""
Which 8-digit sub-code carries Italy's and Slovenia's missing billions?

WHERE THIS SITS
    check_transit.py ruled out the obvious explanation. Italian exports of HS
    2933 and 2937 stayed flat while imports tripled and rose twentyfold, so the
    goods are recorded as staying rather than passing through. Processing cannot
    explain a twentyfold rise with flat downstream exports either.

    What is left is the code itself. HS 2933 and 2937 are four-digit headings;
    underneath each sit dozens of eight-digit CN lines covering very different
    substances. If the growth is real pharmaceutical trade it will be spread
    across several lines. If it is a classification or reporting event, it will
    sit in one line that appears suddenly.

THE QUERY
    Instead of asking for one product across all partners, this asks for ONE
    PARTNER across all products:

        A.{reporter}.CN..1.        reporter, partner China, every product code

    That is a small response, and it contains every CN8 line Italy bought from
    China in that year. Filtering to codes beginning 2933 or 2937 shows exactly
    where the value sits.

    Comext mixes levels in one dataset: 2933 (heading), 293321 (subheading) and
    29332100 (CN8) all appear. Only 8-character codes are kept, so nothing is
    counted twice.

READING THE RESULT
    one line dominating, appearing abruptly   -> classification or reporting
                                                 event; the dependency figure is
                                                 an artefact of that line
    value spread across many lines, growing
    together                                  -> the trade is real and the
                                                 problem is that HS 2933 mixes
                                                 pharmaceutical and industrial
                                                 chemistry

Usage:
    python src/check_cn8.py
    python src/check_cn8.py --reporters IT --headings 2937 --years 2015 2021 2025
    python src/check_cn8.py --partner IN
"""

import argparse
import io
import time

import pandas as pd
import requests

from fetch_eurostat_trade import BASE, DATASET, FLOW_IMPORT


def fetch_partner_year(reporter: str, partner: str, year: int) -> pd.DataFrame:
    """Every product code for one reporter, one partner, one year."""
    key = f"A.{reporter}.{partner}..{FLOW_IMPORT}."
    r = requests.get(
        f"{BASE}/sdmx/2.1/data/{DATASET}/{key}",
        params={"format": "SDMX-CSV", "startPeriod": year, "endPeriod": year},
        timeout=300,
    )
    if r.status_code == 413:
        raise SystemExit("HTTP 413 - response too large. Narrow --years.")
    r.raise_for_status()

    df = pd.read_csv(io.StringIO(r.text))
    df.columns = [c.strip().upper() for c in df.columns]

    prod = next((c for c in df.columns if "PRODUCT" in c), None)
    val = next((c for c in df.columns if c in ("OBS_VALUE", "VALUE")), None)
    if not prod or not val:
        raise KeyError(f"no product/value column in: {list(df.columns)}")

    ind = next((c for c in df.columns if "INDICATOR" in c), None)
    if ind:
        euro = df[df[ind].astype(str).str.upper().str.contains("EUR", na=False)]
        if not euro.empty:
            df = euro

    out = df[[prod, val]].copy()
    out.columns = ["code", "eur"]
    out["code"] = out.code.astype(str).str.strip()
    out["eur"] = pd.to_numeric(out.eur, errors="coerce")
    out = out.dropna()
    # keep CN8 only, so headings and subheadings are not added on top
    out = out[out.code.str.len() == 8]
    return out.groupby("code", as_index=False).eur.sum()


def report(reporter: str, partner: str, heading: str, years: list) -> None:
    print(f"\n=== {reporter} imports from {partner}, CN8 lines under {heading} ===")
    frames = {}
    for year in years:
        print(f"  fetching {year}...")
        try:
            df = fetch_partner_year(reporter, partner, year)
        except Exception as exc:
            print(f"    FAILED - {type(exc).__name__}: {exc}")
            continue
        frames[year] = df[df.code.str.startswith(heading)].set_index("code").eur
        time.sleep(1.0)

    if not frames:
        print("  nothing returned")
        return

    table = pd.DataFrame(frames).fillna(0) / 1e6
    if table.empty:
        print(f"  no CN8 lines under {heading} for this partner")
        return

    last = table.columns[-1]
    table = table.sort_values(last, ascending=False)
    total = table[last].sum()

    show = table.head(12).round(1)
    show.columns = [f"{c} EURm" for c in show.columns]
    print()
    print(show.to_string())

    top = table.iloc[0]
    first, final = table.columns[0], last
    print(f"\n  total under {heading} in {final}: EUR {total:,.0f}m "
          f"across {len(table[table[final] > 0])} CN8 lines")
    print(f"  largest line {table.index[0]}: EUR {top[final]:,.0f}m "
          f"= {100 * top[final] / total:.0f}% of the heading")
    if top[first] > 0:
        print(f"    it was EUR {top[first]:,.0f}m in {first} "
              f"(x{top[final] / top[first]:,.0f})")
    else:
        print(f"    it did not exist in {first} - appeared inside the window")

    share = 100 * top[final] / total
    if share > 60:
        print("\n  -> ONE LINE DOMINATES. Look up this CN8 code in the CN "
              "nomenclature. If it is not a pharmaceutical substance, the "
              "dependency figure for this heading is an artefact.")
    else:
        print("\n  -> value is spread across lines. The growth looks like real "
              "trade, and the issue is that the heading mixes pharmaceutical "
              "with industrial chemistry.")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--reporters", nargs="+", default=["IT", "SI"])
    ap.add_argument("--headings", nargs="+", default=["2933", "2937"])
    ap.add_argument("--partner", default="CN", help="two-letter partner code")
    ap.add_argument("--years", nargs="+", type=int, default=[2015, 2021, 2025])
    args = ap.parse_args()

    for reporter in args.reporters:
        for heading in args.headings:
            report(reporter, args.partner, heading, args.years)

    print("\n--- what to do with this ---")
    print("  Look the dominant CN8 code up in the EU Combined Nomenclature")
    print("  (Access2Markets, or the CN annex). The description tells you")
    print("  whether the paper is measuring medicine inputs or something else.")


if __name__ == "__main__":
    main()
