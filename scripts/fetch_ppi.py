#!/usr/bin/env python3
"""Refresh BLS Producer Price Index series used on the first-run calculator.

No API key. The public BLS API limits a request to 10 years, so this script
makes two calls and merges them. Run from the site root:

    ../.venv/bin/python scripts/fetch_ppi.py

Writes data/ppi-copack-costs.csv. The site build reads that file; it does not
call the API.
"""
from __future__ import annotations

import csv
import json
import urllib.request
from collections import defaultdict
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "data" / "ppi-copack-costs.csv"
API = "https://api.bls.gov/publicAPI/v2/timeseries/data/"
RETRIEVED = "2026-12-04"
SERIES_URL = "https://data.bls.gov/timeseries/{sid}"

# Official BLS titles, verified on data.bls.gov on 2026-12-04.
# PCU311311 (suggested as "food manufacturing") is not a valid series;
# food manufacturing is PCU311---311---. PCU3261603261606 is not a valid
# series; plastics bottle manufacturing is PCU326160326160.
# Official titles and base periods were read from data.bls.gov on 2026-12-04.
# short_name is our label on the page; official_title is BLS's wording.
SERIES = [
    {
        "id": "PCU311---311---",
        "short_name": "Food manufacturing",
        "official_title": "PPI industry sub-sector data for Food mfg, not seasonally adjusted",
        "bls_base": "December 1984",
        "kind": "industry",
    },
    {
        "id": "PCU332431332431",
        "short_name": "Metal can manufacturing",
        "official_title": "PPI industry data for Metal can mfg, not seasonally adjusted",
        "bls_base": "June 1981",
        "kind": "industry",
    },
    {
        "id": "PCU327213327213",
        "short_name": "Glass container manufacturing",
        "official_title": "PPI industry data for Glass container manufacturing, not seasonally adjusted",
        "bls_base": "June 1982",
        "kind": "industry",
    },
    {
        "id": "PCU326160326160",
        "short_name": "Plastics bottle manufacturing",
        "official_title": "PPI industry data for Plastics bottle manufacturing, not seasonally adjusted",
        "bls_base": "June 1993",
        "kind": "industry",
    },
    {
        "id": "WPU025",
        "short_name": "Sugar and confectionery (processed foods and feeds commodity index)",
        "official_title": "PPI Commodity data for Processed foods and feeds-Sugar and confectionery, not seasonally adjusted",
        "bls_base": "1982=100",
        "kind": "commodity",
    },
]
SERIES_BY_ID = {s["id"]: s for s in SERIES}


def pull(ids: list[str], start: int, end: int) -> dict[str, list[dict]]:
    payload = json.dumps({"seriesid": ids, "startyear": str(start), "endyear": str(end)}).encode()
    req = urllib.request.Request(API, data=payload, headers={"Content-Type": "application/json"}, method="POST")
    with urllib.request.urlopen(req, timeout=30) as resp:
        data = json.loads(resp.read())
    if data.get("status") != "REQUEST_SUCCEEDED":
        raise SystemExit(f"BLS API error: {data}")
    out: dict[str, list[dict]] = {}
    for s in (data.get("Results") or {}).get("series") or []:
        out[s["seriesID"]] = s.get("data") or []
    return out


def footnote(p: dict) -> str:
    bits = []
    for f in p.get("footnotes") or []:
        if isinstance(f, dict) and (f.get("code") or f.get("text")):
            bits.append((f.get("code") or "") + ((":" + f["text"]) if f.get("text") else ""))
    if p.get("latest") in (True, "true"):
        bits.append("latest")
    return " ".join(bits)


def main() -> None:
    ids = [s["id"] for s in SERIES]
    # Two windows so we cover ~2015 through the current year despite the 10-year cap.
    year = date.today().year
    merged: dict[str, dict[tuple[str, str], dict]] = {i: {} for i in ids}
    for start, end in ((2015, min(2024, year)), (max(2016, year - 9), year)):
        chunk = pull(ids, start, end)
        for sid, pts in chunk.items():
            for p in pts:
                if p.get("period", "").startswith("M") and p.get("value") not in ("", "-", None):
                    merged[sid][(p["year"], p["period"])] = p

    # 2015 annual average for rebase (calendar year, not a single month).
    avg2015: dict[str, float] = {}
    for sid, by in merged.items():
        vals = [float(p["value"]) for (y, _), p in by.items() if y == "2015"]
        if len(vals) < 12:
            raise SystemExit(f"{sid} is missing a full 2015 year ({len(vals)} months)")
        avg2015[sid] = sum(vals) / len(vals)

    meta = SERIES_BY_ID
    rows = []
    for sid, by in merged.items():
        for (y, per), p in sorted(by.items()):
            month = int(per[1:])
            value = float(p["value"])
            rows.append({
                "series_id": sid,
                "series_name": meta[sid]["short_name"],
                "official_title": meta[sid]["official_title"],
                "bls_base": meta[sid]["bls_base"],
                "source_url": SERIES_URL.format(sid=sid),
                "retrieved": RETRIEVED,
                "date": f"{y}-{month:02d}",
                "year": y,
                "period": per,
                "value": f"{value:.3f}",
                "rebased_2015": f"{(value / avg2015[sid]) * 100:.2f}",
                "footnote": footnote(p),
            })
            # keep a consistent 3-decimal raw value
            rows[-1]["value"] = f"{value:.3f}"

    OUT.parent.mkdir(parents=True, exist_ok=True)
    with OUT.open("w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=["series_id", "series_name", "official_title", "bls_base", "source_url", "retrieved", "date", "year", "period", "value", "rebased_2015", "footnote"])
        w.writeheader()
        w.writerows(rows)

    print(f"Wrote {len(rows)} rows to {OUT.relative_to(ROOT)}")
    for spec in SERIES:
        sid, name = spec["id"], spec["short_name"]
        pts = [r for r in rows if r["series_id"] == sid]
        first, last = pts[0], pts[-1]
        chg = (float(last["rebased_2015"]) - 100)
        print(f"  {sid} {name}: {first['date']} -> {last['date']}  2015=100 latest={last['rebased_2015']} ({chg:+.1f}%) {last['footnote']}")


if __name__ == "__main__":
    main()
