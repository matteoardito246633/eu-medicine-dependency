"""
Which eight-digit lines carry each country's exposure, and how concentrated is it?

THE QUESTION
    The paper reports exposure at the level of HS headings: Italy takes 94.5% of its
    non-EU nitrogen heterocyclics from China and India. But a heading is a category
    holding many unrelated chemicals, so that figure could be a thousand substances
    moving together or a single one.

    This answers which, for every member state. For each one it finds the CN8 lines
    that carry the money, then reports how few of them hold half of it.

WHY CONCENTRATION IS ITSELF A FINDING
    Spread across many lines, a high share means a broad sourcing pattern: unwelcome,
    but diffuse. Concentrated in one or two, the same share means a specific substance,
    plant or contract — a sharper exposure, failing in a different way, and needing a
    different response. Two countries can both read 90% and face unlike problems.

    Expect residual "other" lines near the top. Those are the catch-all at the foot of
    a subheading, and they are where the nomenclature stops: the money is visible, the
    substance is not. That boundary is a result, not a failure.

Usage:
    python src/exposure_lines.py                       # all 27, summary table
    python src/exposure_lines.py --detail              # plus each country's lines
    python src/exposure_lines.py --reporters IT SI DE --detail
    python src/exposure_lines.py --year 2015
    python src/exposure_lines.py --headings 3003 3004  # finished medicines instead
    python src/exposure_lines.py --csv                 # write data/processed/
"""

import argparse
import io
import time
from pathlib import Path

import pandas as pd
import requests

from fetch_eurostat_trade import BASE, DATASET, FLOW_IMPORT

RAW = Path("data/raw")
OUT = Path("data/processed")

EU27 = ["AT", "BE", "BG", "HR", "CY", "CZ", "DK", "EE", "FI", "FR", "DE", "GR", "HU",
        "IE", "IT", "LV", "LT", "LU", "MT", "NL", "PL", "PT", "RO", "SK", "SI", "ES", "SE"]
# Tiers 1 and 2: what the paper calls chemistry.
HEADINGS = ["2933", "2934", "2937", "2941"]
# China as the paper defines it, plus India.
PARTNERS = ["CN", "HK", "MO", "IN"]
# The paper's own floor, so a country with trivial flows is not ranked as "concentrated".
MIN_EUR_M = 20

NAME = {
    "AT": "Austria", "BE": "Belgium", "BG": "Bulgaria", "HR": "Croatia", "CY": "Cyprus",
    "CZ": "Czechia", "DK": "Denmark", "EE": "Estonia", "FI": "Finland", "FR": "France",
    "DE": "Germany", "GR": "Greece", "HU": "Hungary", "IE": "Ireland", "IT": "Italy",
    "LV": "Latvia", "LT": "Lithuania", "LU": "Luxembourg", "MT": "Malta",
    "NL": "Netherlands", "PL": "Poland", "PT": "Portugal", "RO": "Romania",
    "SK": "Slovakia", "SI": "Slovenia", "ES": "Spain", "SE": "Sweden",
}
HEADING_NAME = {
    "2932": "oxygen heterocyclics", "2933": "nitrogen heterocyclics",
    "2934": "other heterocyclics", "2936": "vitamins", "2937": "hormones",
    "2939": "alkaloids", "2941": "antibiotics (bulk)", "2942": "other organic",
    "3002": "blood, vaccines", "3003": "medicaments, not in doses",
    "3004": "medicaments, in doses",
}


def fetch(reporter: str, partner: str, year: int) -> pd.DataFrame:
    """Every product code one reporter bought from one partner in one year. Cached."""
    path = RAW / f"cn8_{reporter}_{partner}_{year}.csv"
    if path.exists():
        return pd.read_csv(path, dtype={"code": str})

    key = f"A.{reporter}.{partner}..{FLOW_IMPORT}."
    r = requests.get(
        f"{BASE}/sdmx/2.1/data/{DATASET}/{key}",
        params={"format": "SDMX-CSV", "startPeriod": year, "endPeriod": year},
        timeout=300,
    )
    if r.status_code == 413:
        raise SystemExit("HTTP 413 — response too large. Run one year at a time.")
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
    # Comext returns the heading, the subheading and the line in one response, and they
    # contain each other. Keeping only CN8 means nothing is counted three times.
    out = out[out.code.str.len() == 8]
    out = out.groupby("code", as_index=False).eur.sum()

    RAW.mkdir(parents=True, exist_ok=True)
    out.to_csv(path, index=False)
    time.sleep(0.8)
    return out


def for_reporter(reporter: str, partners: list, headings: list, year: int) -> pd.DataFrame:
    """One reporter's CN8 lines under the given headings, summed over the partners."""
    frames = []
    for p in partners:
        try:
            frames.append(fetch(reporter, p, year))
        except Exception as exc:
            print(f"    could not fetch {reporter}/{p}: {type(exc).__name__}")
    if not frames:
        return pd.DataFrame(columns=["code", "eur"])

    df = pd.concat(frames, ignore_index=True)
    df = df[df.code.str[:4].isin(headings)]
    df = df[df.eur > 0]
    return df.groupby("code", as_index=False).eur.sum().sort_values("eur", ascending=False)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--reporters", nargs="+", default=EU27)
    ap.add_argument("--headings", nargs="+", default=HEADINGS)
    ap.add_argument("--partners", nargs="+", default=PARTNERS)
    ap.add_argument("--year", type=int, default=2025)
    ap.add_argument("--top", type=int, default=8)
    ap.add_argument("--min-eur", type=float, default=MIN_EUR_M, dest="min_eur",
                    help="EUR millions below which a country is listed but not ranked")
    ap.add_argument("--detail", action="store_true", help="print each country's lines")
    ap.add_argument("--csv", action="store_true", help="write data/processed/")
    args = ap.parse_args()

    print(f"\nCN8 lines carrying chemistry imports from {'+'.join(args.partners)}, {args.year}")
    print(f"headings: {', '.join(args.headings)}")
    print(f"{len(args.reporters)} reporters — first run fetches, later runs read the cache\n")

    rows, frames = [], []
    for rep in args.reporters:
        print(f"  {NAME.get(rep, rep)}...", flush=True)
        df = for_reporter(rep, args.partners, args.headings, args.year)
        if df.empty:
            rows.append({"code": rep, "country": NAME.get(rep, rep), "eur_m": 0.0,
                         "lines": 0, "top_code": "—", "top_share": None, "half_in": None})
            continue

        total = df.eur.sum()
        df["share"] = 100 * df.eur / total
        df["heading"] = df.code.str[:4]
        df["reporter"] = rep
        frames.append(df)

        top = df.iloc[0]
        half_in = int((df.share.cumsum() <= 50).sum()) + 1
        rows.append({"code": rep, "country": NAME.get(rep, rep), "eur_m": total / 1e6,
                     "lines": len(df), "top_code": top.code,
                     "top_share": round(top.share, 1), "half_in": half_in})

        if args.detail:
            print(f"\n    EUR {total / 1e6:,.0f}m across {len(df)} lines")
            show = df.head(args.top).copy()
            show["EURm"] = (show.eur / 1e6).round(1)
            show["%"] = show.share.round(1)
            show["heading"] = show.heading.map(
                lambda h: f"{h} {HEADING_NAME.get(h, '')}".strip())
            print(show[["code", "heading", "EURm", "%"]].to_string(index=False))
            print()

    s = pd.DataFrame(rows)
    ranked = s[(s.eur_m >= args.min_eur) & s.top_share.notna()].copy()
    ranked = ranked.sort_values("top_share", ascending=False)

    print(f"\n=== how concentrated is each country's exposure, {args.year} ===")
    print(f"    ranked by the share held by a single CN8 line; "
          f"countries under EUR {args.min_eur:.0f}m listed separately\n")
    show = ranked.copy()
    show["EURm"] = show.eur_m.round(0)
    show["top line %"] = show.top_share
    show["half of it in"] = show.half_in
    print(show[["country", "EURm", "lines", "top_code", "top line %", "half of it in"]]
          .to_string(index=False))

    small = s[(s.eur_m < args.min_eur)]
    if not small.empty:
        print(f"\n  below EUR {args.min_eur:.0f}m, not ranked: "
              f"{', '.join(small.country)}")

    if frames and args.csv:
        OUT.mkdir(parents=True, exist_ok=True)
        allrows = pd.concat(frames, ignore_index=True)
        p1 = OUT / f"exposure_lines_{args.year}.csv"
        p2 = OUT / f"exposure_rank_{args.year}.csv"
        allrows[["reporter", "code", "heading", "eur", "share"]].to_csv(p1, index=False)
        s.to_csv(p2, index=False)
        print(f"\nwrote {p1}\nwrote {p2}")

    print("""
--- reading the table ---
  "top line %" is how much of a country's chemistry spend in these partners sits in its
  single largest CN8 line. "half of it in" is how few lines hold half the money.

  High share on few lines  -> a specific substance, plant or contract.
  High share on many lines -> a broad sourcing pattern.
  Both can show the same headline percentage in the paper, and they are different
  problems. That difference is what this table adds.

  Look the leading codes up in the EU Combined Nomenclature (Access2Markets). Where one
  is a residual "other" category, the euros are real and the substance is unnamed — say
  that rather than inferring what is inside it.
""")


if __name__ == "__main__":
    main()
