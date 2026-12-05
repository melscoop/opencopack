"""Build a static SVG + a compact annual table from data/ppi-copack-costs.csv."""
from __future__ import annotations

import csv
from collections import defaultdict
from html import escape
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CSV = ROOT / "data" / "ppi-copack-costs.csv"

# Distinct colors that hold up on the kraft page background.
COLORS = {
    "PCU311---311---": "#1B1A17",
    "PCU332431332431": "#A4321C",
    "PCU327213327213": "#2F4A3A",
    "PCU326160326160": "#3D5A80",
    "WPU025": "#8A6A1B",
}
ORDER = list(COLORS)
MONTH_NAMES = {
    1: "January", 2: "February", 3: "March", 4: "April",
    5: "May", 6: "June", 7: "July", 8: "August",
    9: "September", 10: "October", 11: "November", 12: "December",
}


def is_preliminary(row: dict) -> bool:
    """True when the BLS footnote starts with P (preliminary)."""
    fn = (row.get("footnote") or "").lstrip()
    return fn.startswith("P:") or fn.startswith("P ")


def month_phrase(dates: list[str]) -> str:
    """'July through October 2026' for consecutive months in one year."""
    if not dates:
        return ""
    ds = sorted(dates)
    years = {d[:4] for d in ds}
    months = [MONTH_NAMES[int(d[5:7])] for d in ds]
    if len(ds) == 1:
        return f"{months[0]} {ds[0][:4]}"
    if len(years) == 1 and len(ds) > 1:
        return f"{months[0]} through {months[-1]} {ds[0][:4]}"
    return ", ".join(f"{m} {d[:4]}" for m, d in zip(months, ds))


def load_rows():
    if not CSV.exists():
        return []
    with CSV.open() as f:
        return list(csv.DictReader(f))


def render_ppi_section() -> str:
    rows = load_rows()
    if not rows:
        return ""
    by_id: dict[str, list[dict]] = defaultdict(list)
    names = {}
    for r in rows:
        by_id[r["series_id"]].append(r)
        names[r["series_id"]] = r["series_name"]
    for sid in by_id:
        by_id[sid].sort(key=lambda r: r["date"])

    last_dates = {sid: by_id[sid][-1]["date"] for sid in by_id}
    through = max(last_dates.values())
    through_label = f"{through[:4]}-{through[5:]}"
    prelim_dates = sorted({r["date"] for r in rows if is_preliminary(r)})
    prelim = bool(prelim_dates)
    # Official titles / bases (same on every row of a series)
    official = {}
    for sid, pts in by_id.items():
        official[sid] = {
            "title": pts[0].get("official_title") or "",
            "base": pts[0].get("bls_base") or "",
        }

    # Chart geometry
    W, H, L, R, T, B = 720, 340, 48, 16, 16, 44
    plot_w, plot_h = W - L - R, H - T - B
    # x from first to last month
    all_dates = sorted({r["date"] for r in rows})
    xmin, xmax = 0, max(len(all_dates) - 1, 1)
    date_index = {d: i for i, d in enumerate(all_dates)}
    ys = [float(r["rebased_2015"]) for r in rows]
    ymin, ymax = 80, max(ys) * 1.05
    if ymax <= ymin:
        ymax = ymin + 10

    def x_at(d):
        return L + (date_index[d] - xmin) / (xmax - xmin) * plot_w

    def y_at(v):
        return T + (1 - (v - ymin) / (ymax - ymin)) * plot_h

    # year ticks at January
    januaries = [d for d in all_dates if d.endswith("-01")]
    if all_dates[-1] not in januaries:
        # still tick the last year if we ended mid-year
        pass
    ticks_y = []
    step = 20
    start = int(ymin // 10 * 10)
    v = start
    while v <= ymax + 0.01:
        ticks_y.append(v)
        v += step

    parts = [
        f'<svg class="ppi-chart" viewBox="0 0 {W} {H}" width="720" height="340" role="img" '
        f'aria-labelledby="ppi-title ppi-desc">',
        '<title id="ppi-title">Producer Price Indexes for food manufacturing, metal cans, glass containers, plastic bottles, and sugar, 2015 to 2026, rebased so 2015 equals 100</title>',
        f'<desc id="ppi-desc">U.S. Bureau of Labor Statistics producer price indexes, not seasonally adjusted, rebased to a 2015 annual average of 100. Data through {through_label}{" (" + month_phrase(prelim_dates) + " preliminary)" if prelim else ""}.</desc>',
        f'<rect x="{L}" y="{T}" width="{plot_w}" height="{plot_h}" fill="#FBF8F2" stroke="#C9BCA3"/>',
    ]
    for tv in ticks_y:
        y = y_at(tv)
        parts.append(f'<line x1="{L}" y1="{y:.1f}" x2="{L+plot_w}" y2="{y:.1f}" stroke="#C9BCA3" stroke-dasharray="3 4"/>')
        parts.append(f'<text x="{L-8}" y="{y+4:.1f}" text-anchor="end" font-size="11" fill="#4D473D">{int(tv)}</text>')
    for d in januaries:
        x = x_at(d)
        parts.append(f'<line x1="{x:.1f}" y1="{T}" x2="{x:.1f}" y2="{T+plot_h}" stroke="#E2D6BF"/>')
        parts.append(f'<text x="{x:.1f}" y="{T+plot_h+16}" text-anchor="middle" font-size="11" fill="#4D473D">{d[:4]}</text>')
    # last date label if not January
    if not all_dates[-1].endswith("-01"):
        x = x_at(all_dates[-1])
        parts.append(f'<text x="{x:.1f}" y="{T+plot_h+30}" text-anchor="end" font-size="11" fill="#4D473D">{through_label}</text>')

    for sid in ORDER:
        pts = by_id.get(sid) or []
        if len(pts) < 2:
            continue
        datt = " ".join(f"{x_at(r['date']):.1f},{y_at(float(r['rebased_2015'])):.1f}" for r in pts)
        parts.append(f'<polyline fill="none" stroke="{COLORS[sid]}" stroke-width="2" points="{datt}"/>')
    parts.append("</svg>")
    svg = "\n".join(parts)

    # Legend with latest % change vs 2015 average
    legend_items = []
    for sid in ORDER:
        pts = by_id.get(sid) or []
        if not pts:
            continue
        last_row = pts[-1]
        last = float(last_row["rebased_2015"])
        chg = last - 100
        sign = f"{chg:+.1f}%"
        last_month = month_phrase([last_row["date"]])
        last_prelim = " (preliminary)" if is_preliminary(last_row) else ""
        href = f"https://data.bls.gov/timeseries/{sid}"
        legend_items.append(
            f'<li><span class="ppi-swatch" style="background:{COLORS[sid]}"></span> '
            f'<a href="{href}">{escape(names[sid])}</a> '
            f'<span class="mono">{escape(sid)}</span> — {sign} in {escape(last_month)}{last_prelim} vs. the 2015 average</li>'
        )

    # Annual average table (2026 is year-to-date through the latest month)
    years = sorted({r["year"] for r in rows})
    annual: dict[str, dict[str, float]] = {sid: {} for sid in ORDER}
    counts: dict[str, dict[str, int]] = {sid: {} for sid in ORDER}
    for r in rows:
        sid, y = r["series_id"], r["year"]
        annual[sid][y] = annual[sid].get(y, 0) + float(r["rebased_2015"])
        counts[sid][y] = counts[sid].get(y, 0) + 1
    for sid in ORDER:
        for y in list(annual[sid]):
            annual[sid][y] = annual[sid][y] / counts[sid][y]
    last_year = years[-1]
    ytd_note = ""
    months_last = counts[ORDER[0]].get(last_year, 0)
    if months_last < 12:
        ytd_note = f" {last_year} is the average of the first {months_last} months, not a full year."

    head = "".join(f"<th>{y}{'*' if y==last_year and months_last<12 else ''}</th>" for y in years)
    body = []
    for sid in ORDER:
        tds = "".join(f"<td>{annual[sid][y]:.0f}</td>" if y in annual[sid] else "<td></td>" for y in years)
        body.append(f"<tr><th scope='row'>{escape(names[sid])}</th>{tds}</tr>")

    if prelim:
        n = len(prelim_dates)
        n_word = {1: "one most recent month", 2: "two most recent months", 3: "three most recent months", 4: "four most recent months"}.get(n, f"{n} most recent months")
        prelim_note = (
            f" BLS marks the {n_word} ({month_phrase(prelim_dates)}) as preliminary; "
            "they can be revised for up to four months after original publication."
        )
        ytd_note += f" The {last_year} average includes preliminary months ({month_phrase(prelim_dates)})."
    else:
        prelim_note = ""

    title_rows = []
    for sid in ORDER:
        o = official.get(sid) or {}
        kind = "commodity index" if sid == "WPU025" else "industry index"
        title_rows.append(
            f"<tr><td><span class='mono'>{escape(sid)}</span></td>"
            f"<td>{escape(o.get('title') or names[sid])} ({kind})</td>"
            f"<td>{escape(o.get('base') or '')}</td></tr>"
        )
    title_table = (
        "<h3>Official BLS series titles and base periods</h3>"
        "<div class='ppi-wrap' role='region' aria-label='Official BLS series titles and base periods. Scroll horizontally on a small screen.' tabindex='0'><table class='ppi-table'><thead><tr><th>Series ID</th><th>Official title</th><th>BLS base</th></tr></thead>"
        f"<tbody>{''.join(title_rows)}</tbody></table></div>"
    )

    return f"""
    <h2>How input costs have moved since 2015</h2>
    <p>We did not find a public price index for co-packer quotes themselves. The chart below tracks U.S. Bureau of Labor Statistics <a href="https://www.bls.gov/ppi/">Producer Price Indexes</a> for costs that sit behind those quotes: food manufacturing, metal cans, glass containers, plastic bottles, and sugar and confectionery. Series names here are our short labels; the official BLS titles are in the table below and in the CSV. BLS publishes these series on different base periods (for example WPU025 is 1982=100). The first four series are industry indexes; WPU025 is a commodity index. We (OpenCopack) rebased each series by dividing each month by that series' 2015 average of the twelve monthly values and multiplying by 100; BLS does not publish the rebased numbers. The CSV "value" column is BLS's native index, so those raw values are not comparable across series; only the rebased_2015 column is. <strong>This tracks costs behind co-packer quotes, not quotes themselves.</strong></p>
    <div class="ppi-wrap" role="region" aria-label="Producer price index chart, 2015 to 2026. Scroll horizontally on a small screen." tabindex="0">{svg}</div>
    <ul class="ppi-legend">{''.join(legend_items)}</ul>
    <p class="note">Monthly indexes, not seasonally adjusted, retrieved from the BLS public API on December 4, 2026 (America/New_York). Data through {through_label}.{prelim_note} A value of 135 means that series is 35% above its 2015 average. Open the series ID to see the BLS page. A machine-readable copy is in <a href="../../data/ppi-copack-costs.csv">ppi-copack-costs.csv</a>.</p>
    {title_table}
    <h3>Annual averages (2015 = 100)</h3>
    <div class="ppi-wrap" role="region" aria-label="Annual average producer price indexes, 2015 to 2026. Scroll horizontally on a small screen." tabindex="0"><table class="ppi-table"><thead><tr><th>Series</th>{head}</tr></thead><tbody>{''.join(body)}</tbody></table></div>
    <p class="note">{ytd_note.strip() if ytd_note else ""} These are calendar-year averages of the monthly rebased index, not December-to-December changes.</p>
    """
