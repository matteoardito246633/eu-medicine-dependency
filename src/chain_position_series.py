"""
Is a country's chain position a standing fact, or a label that flickers?

THE QUESTION
    The paper classifies each member state from two years, 2015 and 2025, and
    reports the ones that moved. Two observations cannot distinguish a country
    that crossed once and stayed from one that oscillates across the boundary
    every year. Both produce the same "was X, is now Y" row.

    This runs the same classification for every year in between and prints the
    whole path, so a move can be dated and a flicker can be caught.

WHY IT COSTS NOTHING
    chain_position.py caches exports per reporter-product with every year in the
    file, and facts.csv already holds imports for 2015-2025. After that script
    has run once, this one needs no network at all.

WHAT TO LOOK FOR
    changes = 0          the label is a standing fact
    changes = 1          a real transition, and the year is named
    changes >= 3         the label is noise; the country sits on its boundary

    The margin column is the narrower of the two net positions as a share of the
    corresponding gross flow. Under about 5% the sign is not reliable, so a
    change in that band is likely to be arithmetic rather than a change in what
    the country does.

Usage:
    python src/chain_position_series.py
    python src/chain_position_series.py --reporters BE NL PT DK
    python src/chain_position_series.py --from-year 2018 --to-year 2025
"""

import argparse
from pathlib import Path

import pandas as pd

from chain_position import (DOWNSTREAM, EU27, FACTS, UPSTREAM, classify,
                            fetch_exports)
from fetch_eurostat_trade import TIERS

OUT = Path("data/processed")

SHORT = {
    "MANUFACTURER": "M",
    "CONSUMER": "C",
    "SUPPLIER": "S",
    "CHEMICALS EXPORTER": "X",
}


def margin(net: float, gross: float) -> float:
    """How far the net sits from zero, as a share of the gross flow it came
    from. Small means the sign could flip on a revision."""
    return 100 * abs(net) / gross if gross > 0 else float("nan")


def one_country(rep: str, facts: pd.DataFrame, years: range) -> list:
    """Position for one reporter in every year, from the cache."""
    imp_all = facts[facts.reporter == rep]
    if imp_all.empty:
        return []

    frames = []
    for prod in sorted(set(imp_all["product"].astype(str)) & set(TIERS)):
        try:
            frames.append(fetch_exports(rep, prod))
        except Exception as exc:
            print(f"    {rep} {prod}: {type(exc).__name__}")
    if not frames:
        return []
    exp_all = pd.concat(frames, ignore_index=True)
    exp_all["product"] = exp_all["product"].astype(str)

    rows = []
    for year in years:
        imp = imp_all[imp_all.year == year]
        exp = exp_all[exp_all.year == year]
        if imp.empty or exp.empty:
            continue

        def side(products):
            i = imp[imp["product"].isin(products)].total_eur.sum()
            e = exp[exp["product"].isin(products)].exports_eur.sum()
            return i, e

        ui, ue = side(UPSTREAM)
        di, de = side(DOWNSTREAM)
        if ui + ue == 0 or di + de == 0:
            continue

        up = imp[imp["product"].isin(UPSTREAM) & imp.above_threshold]
        cn = (100 * up.china_india_eur.sum() / up.extra_eu_eur.sum()
              if up.extra_eu_eur.sum() > 0 else float("nan"))

        rows.append({
            "country": rep,
            "year": year,
            "position": classify(ui - ue, di - de),
            "chem_net": (ui - ue) / 1e6,
            "med_net": (di - de) / 1e6,
            "margin": round(min(margin(ui - ue, ui + ue),
                                margin(di - de, di + de)), 1),
            "cn_in_pct_of_chem": round(cn, 1),
        })
    return rows


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--reporters", nargs="+", default=EU27)
    ap.add_argument("--from-year", type=int, default=2015, dest="y0")
    ap.add_argument("--to-year", type=int, default=2025, dest="y1")
    ap.add_argument("--facts", default=str(FACTS))
    args = ap.parse_args()

    years = range(args.y0, args.y1 + 1)
    facts = pd.read_csv(args.facts)
    facts["product"] = facts["product"].astype(str)

    print(f"\nchain position {args.y0}-{args.y1}, {len(args.reporters)} reporters")
    print("first run fetches exports; later runs read the cache\n")

    rows = []
    for rep in args.reporters:
        print(f"  {rep}...", flush=True)
        rows.extend(one_country(rep, facts, years))

    df = pd.DataFrame(rows)
    if df.empty:
        raise SystemExit("nothing computed - has chain_position.py run yet?")

    # ---- the path, one row per country ------------------------------------
    grid = df.pivot(index="country", columns="year", values="position")
    # .apply(.map) rather than DataFrame.map, which needs pandas >= 2.1
    grid = grid.apply(lambda col: col.map(
        lambda v: SHORT.get(v, "?") if isinstance(v, str) else "-"))

    summary = []
    for c, r in grid.iterrows():
        seq = [v for v in r.tolist() if v != "-"]
        changes = sum(1 for a, b in zip(seq, seq[1:]) if a != b)
        held = seq[-1] if seq else "-"
        since = args.y1
        for y, v in reversed(list(zip(grid.columns, r.tolist()))):
            if v != held:
                break
            since = y
        worst = df[df.country == c].margin.min()
        summary.append({"country": c, "changes": changes, "now": held,
                        "since": since if changes else args.y0,
                        "min margin %": worst})

    s = pd.DataFrame(summary).set_index("country")
    table = grid.join(s).sort_values(["changes", "min margin %"],
                                     ascending=[False, True])

    print("\n=== position by year (M maker, C consumer, S supplier, X chem exporter) ===\n")
    print(table.to_string())

    flick = table[table.changes >= 3]
    moved = table[table.changes.between(1, 2)]
    stable = table[table.changes == 0]

    print("\n=== how to read it ===")
    if not flick.empty:
        print(f"  FLICKERING ({len(flick)}): {', '.join(flick.index)}")
        print("    three or more changes. The label is not describing a stable role;")
        print("    check the margin column before quoting any transition.")
    if not moved.empty:
        print(f"  MOVED ({len(moved)}): " + ", ".join(
            f"{c} to {r['now']} in {r['since']}" for c, r in moved.iterrows()))
        print("    one or two changes, so the year can be named in the text.")
    print(f"  STABLE ({len(stable)}): {', '.join(stable.index)}")

    OUT.mkdir(parents=True, exist_ok=True)
    p1 = OUT / f"chain_position_series_{args.y0}_{args.y1}.csv"
    p2 = OUT / f"chain_position_paths_{args.y0}_{args.y1}.csv"
    df.to_csv(p1, index=False)
    table.to_csv(p2)
    print(f"\nwrote {p1}\nwrote {p2}")


if __name__ == "__main__":
    main()
