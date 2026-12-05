"""Free tools and data report pages: first-run cash calculator and co-packer minimums report (+CSV).
Built from data/copackers.json only. Informational, not advice."""
import csv, io, re
from collections import Counter, defaultdict
from html import escape

def unit_class(moq: str) -> str:
    m = (moq or "").strip().lower()
    if not m:
        return "Not published"
    if re.search(r"\bnone\b|no minimum", m):
        return "Says no minimum"
    if re.search(r"negotiab|varies|vary|determined|short runs|depends|case by case|call", m) and not re.search(r"\d", m):
        return "Negotiable / varies (no number)"
    if re.search(r"gal", m):
        return "Volume (gallons)"
    if re.search(r"\blbs?\b|pound", m):
        return "Weight (pounds)"
    if re.search(r"unit|bottle|jar|case|pouch|bag|sku|piece|can|pack|dozen|tray|cup", m):
        return "Units, cases, or containers"
    if re.search(r"negotiab|varies|determined|short runs", m):
        return "Negotiable / varies (no number)"
    return "Other wording"

ORDER = ["Volume (gallons)", "Weight (pounds)", "Units, cases, or containers", "Says no minimum",
         "Negotiable / varies (no number)", "Other wording", "Not published"]

def build_tools(DIST, jinja, canon, root_prefix, write, listings, generated, categories_meta):
    cat_name = {c["slug"]: c.get("name", c["slug"]) for c in categories_meta}
    rows = []
    for p in sorted(listings, key=lambda x: (x["state_abbr"], x["name"].lower())):
        src = (p.get("sources") or [{}])[0]
        rows.append({
            "name": p["name"], "city": p["city"], "state": p["state_abbr"],
            "categories": "; ".join(cat_name.get(c, c) for c in p.get("categories", [])),
            "published_minimum": (p.get("moq") or "").strip(),
            "minimum_wording_type": unit_class(p.get("moq")),
            "startup_friendly_tag": "yes" if p.get("startup_friendly") else "",
            "source": src.get("url", ""), "source_retrieved": src.get("retrieved", ""),
            "opencopack_page": canon(f"plants/{p['slug']}/"),
        })
    # CSV
    buf = io.StringIO()
    w = csv.DictWriter(buf, fieldnames=list(rows[0].keys()))
    w.writeheader(); w.writerows(rows)
    write(DIST / "reports" / "copacker-minimums.csv", buf.getvalue())

    n = len(rows)
    pub = sum(1 for r in rows if r["published_minimum"])
    types = Counter(r["minimum_wording_type"] for r in rows)
    by_state = defaultdict(lambda: [0, 0])
    for r in rows:
        by_state[r["state"]][0] += 1
        by_state[r["state"]][1] += 1 if r["published_minimum"] else 0
    by_cat = defaultdict(lambda: [0, 0])
    for p in listings:
        for c in p.get("categories", []):
            by_cat[c][0] += 1
            by_cat[c][1] += 1 if (p.get("moq") or "").strip() else 0
    startup = sum(1 for r in rows if r["startup_friendly_tag"])
    pct = lambda a, b: f"{round(100*a/b)}%" if b else "—"

    type_rows = "".join(f"<tr><td>{t}</td><td>{types.get(t,0)}</td><td>{pct(types.get(t,0), n)}</td></tr>" for t in ORDER if types.get(t))
    state_rows = "".join(f'<tr><td><a href="../../states/{s.lower()}/">{s}</a></td><td>{a}</td><td>{b}</td><td>{pct(b,a)}</td></tr>'
                         for s, (a, b) in sorted(by_state.items(), key=lambda x: -x[1][0]))
    cat_rows = "".join(f'<tr><td><a href="../../processes/{c}/">{escape(cat_name.get(c,c))}</a></td><td>{a}</td><td>{b}</td><td>{pct(b,a)}</td></tr>'
                       for c, (a, b) in sorted(by_cat.items(), key=lambda x: -x[1][0]))
    examples = [r for r in rows if r["minimum_wording_type"] in ("Volume (gallons)", "Weight (pounds)", "Units, cases, or containers")]
    ex_rows = "".join(
        f'<tr><td><a href="{escape(r["opencopack_page"])}">{escape(r["name"])}</a></td><td>{r["state"]}</td><td>{escape(r["published_minimum"])}</td></tr>'
        for r in examples)

    report = f"""
    <p class="kicker">Data report · {generated}</p>
    <h1>What {n} co-packer listings say about minimums</h1>
    <p>We looked at every plant in the OpenCopack directory and sorted what each public source says about a minimum run. This is a count of published wording, not a survey of what plants will actually accept. <strong>Informational only, not business or legal advice.</strong> Minimums change, and a plant's real answer depends on your product, pack, and timing. Confirm everything with the plant.</p>
    <h2>The short version</h2>
    <ul>
      <li><strong>{pub} of {n}</strong> listings ({pct(pub,n)}) publish some wording about a minimum. <strong>{n-pub}</strong> publish nothing.</li>
      <li>Minimums are quoted in different units (gallons, pounds, units or cases), so two numbers are often not comparable until you convert them to your own pack size.</li>
      <li>"No minimum" and "negotiable" appear too. Those are invitations to ask, not promises of a tiny run.</li>
      <li>A blank minimum is not the same as a low one. It only means the source did not say.</li>
      <li>{startup} listings carry our "startup-friendly" tag, which comes from wording on their public pages.</li>
    </ul>
    <h2>How minimums are worded</h2>
    <table><thead><tr><th>Wording type (our classification)</th><th>Listings</th><th>Share</th></tr></thead><tbody>{type_rows}</tbody></table>
    <h2>By state</h2>
    <table><thead><tr><th>State</th><th>Listings</th><th>Publish a minimum</th><th>Share</th></tr></thead><tbody>{state_rows}</tbody></table>
    <p class="note">Coverage follows the public sources we have compiled so far, so state totals reflect our sources, not the size of each state's industry.</p>
    <h2>By process</h2>
    <table><thead><tr><th>Process</th><th>Listings</th><th>Publish a minimum</th><th>Share</th></tr></thead><tbody>{cat_rows}</tbody></table>
    <p class="note">A plant can appear in more than one process.</p>
    <h2>Published numeric minimums, verbatim</h2>
    <p>Exactly as each source worded it. Units differ. Read each plant's page for the source link.</p>
    <table><thead><tr><th>Plant</th><th>State</th><th>Published minimum</th></tr></thead><tbody>{ex_rows}</tbody></table>
    <h2>Download the data</h2>
    <p><a class="btn" href="../copacker-minimums.csv" download>Download CSV</a></p>
    <p class="note">CSV columns: plant, city, state, processes, published minimum (verbatim), our wording type, startup-friendly tag, source URL and retrieval date, and the OpenCopack page. Free to reuse with a link to this page. If you cite it, please say it reflects public wording as of {generated}.</p>
    <h2>Method</h2>
    <p>Listings come from official state co-packer directories and company websites (see <a href="../../sources/">sources</a>). We copied only the minimum wording each source published and grouped it with simple keyword rules ("gal" means volume, "lb" means weight, and so on). The groupings are ours and can misread unusual wording. Plants can correct a listing free through the <a href="../../claim/">claim form</a>.</p>
    <p>Next step: run your own numbers in the <a href="../../tools/first-run-calculator/">first-run cash calculator</a>, or read <a href="../../guides/what-a-minimum-run-means/">what a minimum run means</a>.</p>
    """
    write(DIST / "reports" / "copacker-minimums" / "index.html", jinja.get_template("simple.html").render(
        title=f"Co-packer minimums: what {n} listings publish — OpenCopack",
        description=f"{pub} of {n} co-packer listings publish a minimum run, in gallons, pounds, or units. A state and process breakdown, the verbatim numbers, and a free CSV.",
        canonical=canon("reports/copacker-minimums/"), nav="tools", root=root_prefix(2), body=report))

    calc = """
    <p class="kicker">Free tool</p>
    <h1>First-run cash calculator</h1>
    <p>Before you agree to a co-packer's minimum, check what the first run costs in cash and how long it takes to sell. If you enter the plant's minimum, it also tells you whether your run is below it. Enter your own numbers. Nothing you type leaves your browser.</p>
    <p class="note"><strong>Informational only, not financial, legal, or business advice.</strong> It is a rough estimate. Real quotes add setup or changeover fees, testing, freight, storage, and yield loss. Ask each plant what their price includes.</p>
    <form id="frc" class="calc" onsubmit="return false">
      <p><label class="fld" for="units">Units in the first run (all SKUs)</label><br><input id="units" type="number" min="1" step="1" value="2000" inputmode="numeric"></p>
      <p><label class="fld" for="minimum">Plant's minimum, in the same units (optional)</label><br><input id="minimum" type="number" min="1" step="1" placeholder="e.g. 2500" inputmode="numeric"></p>
      <p><label class="fld" for="tolling">Co-packer price per unit ($)</label><br><input id="tolling" type="number" min="0" step="0.01" value="1.25"></p>
      <p><label class="fld" for="ingredients">Ingredients you supply, per unit ($, 0 if turnkey)</label><br><input id="ingredients" type="number" min="0" step="0.01" value="0.60"></p>
      <p><label class="fld" for="packaging">Packaging and labels, per unit ($)</label><br><input id="packaging" type="number" min="0" step="0.01" value="0.45"></p>
      <p><label class="fld" for="fixed">One-time costs ($: setup fee, process authority, label design, lab tests)</label><br><input id="fixed" type="number" min="0" step="1" value="750"></p>
      <p><label class="fld" for="freight">Freight and storage for the run ($)</label><br><input id="freight" type="number" min="0" step="1" value="300"></p>
      <p><label class="fld" for="price">Your average selling price per unit ($, wholesale or blended)</label><br><input id="price" type="number" min="0" step="0.01" value="4.50"></p>
      <p><label class="fld" for="sell">Units you realistically sell per month</label><br><input id="sell" type="number" min="1" step="1" value="250"></p>
      <p><label class="fld" for="shelf">Shelf life (months)</label><br><input id="shelf" type="number" min="1" step="1" value="12"></p>
    </form>
    <div id="frc-out" class="calc-out" aria-live="polite"></div>
    <noscript><p class="calc-warn">This calculator needs JavaScript to run in your browser. Without it, you can do the same math by hand: cash out the door = units × (co-packer price + ingredients + packaging) + one-time costs + freight and storage; months to sell through = units ÷ units sold per month.</p></noscript>
    <h2>How to read the result</h2>
    <ul>
      <li><strong>Cash out the door</strong> is what you pay before you sell anything. Compare it with the money you actually have, not with projected sales.</li>
      <li><strong>Months to sell through</strong> vs <strong>shelf life</strong>: if the run takes longer to sell than it lasts, a smaller run at a higher unit price can be the cheaper choice.</li>
      <li><strong>Break-even units</strong> is how many units you must sell to get your cash back at your price.</li>
    </ul>
    <p>See what plants publish in the <a href="../../reports/copacker-minimums/">co-packer minimums report</a>, how to read a minimum in <a href="../../guides/what-a-minimum-run-means/">what a minimum run means</a>, and how to <a href="../../guides/how-to-brief-a-copacker/">brief a co-packer</a>.</p>
    <script src="../../static/firstrun.js" defer></script>
    """
    write(DIST / "tools" / "first-run-calculator" / "index.html", jinja.get_template("simple.html").render(
        title="First-run cash calculator for co-packer minimums — OpenCopack",
        description="Free calculator: cash needed for a co-packer's first run, months to sell through vs shelf life, and break-even units. Informational, runs in your browser.",
        canonical=canon("tools/first-run-calculator/"), nav="tools", root=root_prefix(2), body=calc))
    return ["tools/first-run-calculator/", "reports/copacker-minimums/"]
