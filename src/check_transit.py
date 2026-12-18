"""
Is Italy consuming these imports, or passing them through?

THE QUESTION
    Italy's HS 2933 imports read EUR 8.5bn in 2025 and its HS 2937 imports
    EUR 21.9bn, up twelvefold in four years. Those are too large to be Italian
    pharmaceutical demand. Either the goods are moving on somewhere else, or the
    code is carrying something other than drug intermediates.

THE TEST
    Fetch the same reporter and product on the EXPORT side (Comext flow = 2) and
    put it next to the imports.

        exports close to imports   -> transit or re-export. Italy is a port, not
                                      a consumer, and the dependency figure does
                                      not describe Italian supply risk.
        exports far below imports  -> the goods really do stay in Italy, and the
                                      problem is what sits inside HS 2933
                                      rather than where it ends up.

    Either answer resolves the flag in the paper. Right now it is open, which is
    why those figures carry a warning instead of a conclusion.

Usage:
    python src/check_transit.py
    python src/check_transit.py --reporters IT SI --products 2933 2937
"""

import argparse
import io

import pandas as pd
import requests

from fetch_eurostat_trade import AGGREGATES, BASE, DATASET, PRODUCTS

FLOW = {"imports": "1", "exports": "2"}


def fetch(reporter: str, product: str, flow: str, start: int, end: int) -> pd.DataFrame:
    """One reporter-product-flow across a span of years."""
    key = f"A.{reporter}..{product}.{flow}."
    r = requests.get(
        f"{BASE}/sdmx/2.1/data/{DATASET}/{key}",
        params={"format": "SDMX-CSV", "startPeriod": start, "endPeriod": end},
        timeout=180,
    )
    r.raise_for_status()

    df = pd.read_csv(io.StringIO(r.text))
    df.columns = [c.strip().upper() for c in df.columns]

    partner = next(c for c in df.columns if "PARTNER" in c)
    value = next(c for c in df.columns if c in ("OBS_VALUE", "VALUE"))
    time = next(c for c in df.columns if c in ("TIME_PERIOD", "TIME", "PERIOD"))

    ind = next((c for c in df.columns if "INDICATOR" in c), None)
    if ind:
        euro = df[df[ind].astype(str).str.upper().str.contains("EUR", na=False)]
        if not euro.empty:
            df = euro

    df = df[~df[partner].astype(str).str.upper().str.match(AGGREGATES)]
    out = df[[time, value]].copy()
    out.columns = ["year", "eur"]
    out["year"] = pd.to_numeric(out.year.astype(str).str[:4], errors="coerce")
    out["eur"] = pd.to_numeric(out.eur, errors="coerce")
    return out.dropna().groupby("year", as_index=False).eur.sum()


def compare(reporter: str, product: str, start: int, end: int) -> pd.DataFrame:
    frames = {}
    for label, code in FLOW.items():
        print(f"  fetching {reporter} {product} {label}...")
        frames[label] = fetch(reporter, product, code, start, end).set_index("year").eur

    df = pd.DataFrame(frames)
    df["ratio"] = (df.exports / df.imports).round(2)
    df["retained_eur"] = df.imports - df.exports
    return df


def verdict(df: pd.DataFrame) -> str:
    recent = df.tail(3)
    r = recent.ratio.median()
    if pd.isna(r):
        return "no verdict - one side returned nothing"
    if r >= 0.80:
        return ("TRANSIT. Exports are %.0f%% of imports. The goods are passing "
                "through; the import figure does not measure Italian supply "
                "risk and must not be read as dependency." % (100 * r))
    if r >= 0.45:
        return ("PARTIAL TRANSIT. Exports are %.0f%% of imports. Some is "
                "re-exported, some retained. The dependency figure overstates "
                "by roughly that fraction." % (100 * r))
    return ("RETAINED. Exports are only %.0f%% of imports, so the goods do stay. "
            "The size problem then points at what HS code covers, not at "
            "transit - check the CN8 breakdown next." % (100 * r))


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--reporters", nargs="+", default=["IT", "SI"])
    ap.add_argument("--products", nargs="+", default=["2933", "2937"])
    ap.add_argument("--from", dest="start", type=int, default=2015)
    ap.add_argument("--to", dest="end", type=int, default=2025)
    args = ap.parse_args()

    for reporter in args.reporters:
        for product in args.products:
            name = PRODUCTS.get(product, product)
            print(f"\n=== {reporter} {product} - {name} ===")
            try:
                df = compare(reporter, product, args.start, args.end)
            except Exception as exc:
                print(f"  FAILED - {type(exc).__name__}: {exc}")
                continue

            show = df.copy()
            for c in ("imports", "exports", "retained_eur"):
                show[c] = (show[c] / 1e6).round(0)
            show.columns = ["imports EURm", "exports EURm", "exp/imp", "retained EURm"]
            print(show.to_string())
            print(f"\n  -> {verdict(df)}")


if __name__ == "__main__":
    main()
