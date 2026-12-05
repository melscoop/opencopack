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
    prelim = any("Preliminary" in (by_id[sid][-1].get("footnote") or "") for sid in by_id)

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
        f'<desc id="ppi-desc">U.S. Bureau of Labor Statistics producer price indexes, not seasonally adjusted, rebased to a 2015 annual average of 100. Data through {through_label}{" (latest month preliminary)" if prelim else ""}.</desc>',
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
        last = float(pts[-1]["rebased_2015"])
        chg = last - 100
        sign = f"{chg:+.1f}%"
        href = f"https://data.bls.gov/timeseries/{sid}"
        legend_items.append(
            f'<li><span class="ppi-swatch" style="background:{COLORS[sid]}"></span> '
            f'<a href="{href}">{escape(names[sid])}</a> '
            f'<span class="mono">{escape(sid)}</span> — {sign} since 2015</li>'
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

    prelim_note = " The latest month is preliminary and can be revised for up to four months." if prelim else ""
    return f"""
    <h2>How input costs have moved since 2015</h2>
    <p>There is no public price index for co-packer quotes themselves. The chart below tracks U.S. Bureau of Labor Statistics <a href="https://www.bls.gov/ppi/">Producer Price Indexes</a> for costs that sit behind those quotes: food manufacturing, metal cans, glass containers, plastic bottles, and sugar and confectionery. Each series is rebased so its 2015 annual average equals 100. <strong>This tracks costs behind co-packer quotes, not quotes themselves.</strong></p>
    <div class="ppi-wrap">{svg}</div>
    <ul class="ppi-legend">{''.join(legend_items)}</ul>
    <p class="note">Monthly indexes, not seasonally adjusted, retrieved from the BLS public API on December 4, 2026 (America/New_York). Data through {through_label}.{prelim_note} A value of 135 means that series is 35% above its 2015 average. Open the series ID to see the BLS page. A machine-readable copy is in <a href="../../data/ppi-copack-costs.csv">ppi-copack-costs.csv</a>.</p>
    <h3>Annual averages (2015 = 100)</h3>
    <table class="ppi-table"><thead><tr><th>Series</th>{head}</tr></thead><tbody>{''.join(body)}</tbody></table>
    <p class="note">{ytd_note.strip() if ytd_note else ""} These are calendar-year averages of the monthly rebased index, not December-to-December changes.</p>
    """
