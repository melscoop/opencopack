"""Free tools and data report pages: first-run cash calculator and co-packer minimums report (+CSV).
Built from data/copackers.json only. Informational, not advice."""
import csv, io, re
from collections import Counter, defaultdict
from pathlib import Path
from html import escape
from ppi_chart import render_ppi_section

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


EXAMPLES_HTML = """
    <h2>Real-world examples</h2>
    <p>These are public, citable first or early co-packer runs. Figures are quoted as the source reported them, with the date of that source. All figures are self-reported by the founders (or, for Driftwest, in a case study based on the founder's interview); we have not verified them. We do not endorse these brands or their plants. A "Try it" button fills only the fields listed; anything the source did not publish is left blank for you to enter. Per-unit figures we calculated from a source's totals, and any assumption we added, are labeled as such.</p>

    <div class="case" id="case-bbq-2020">
      <h3>A 336-bottle BBQ sauce run (2020)</h3>
      <p>A founder on Reddit listed buying 336 twelve-ounce glass bottles and lids for a co-packed BBQ sauce batch, with a planned selling price of $6 a bottle. Shipping of about $7 a bottle (which they said they had not planned for; not inbound freight) made online sales lose money; they still had about 50 bottles when they shut the website and planned to try farmers markets instead.</p>
      <ul>
        <li>Run size: 336 bottles. The post lists 336 bottles and 336 lids bought and says a 12 oz bottle; we treat 336 as the run size (our reading).</li>
        <li>Co-packer "to cook and bottle BBQ sauce": $381.</li>
        <li>Produce (ingredients): $890.</li>
        <li>336 glass bottles $103.06, 336 lids $40.32, labels $141.</li>
        <li>Planned selling price: $6 a bottle. They wrote that selling all 336 bottles would bring in $2,016.</li>
        <li>Sell-through and shelf life were not published. Inbound freight for the run was not published.</li>
      </ul>
      <p class="note"><strong>For the calculator (our division, rounded to the cent):</strong> co-packer $381 ÷ 336 = $1.13/unit; ingredients $890 ÷ 336 = $2.65/unit; packaging ($103.06 + $40.32 + $141) ÷ 336 = $0.85/unit. One-time fees and inbound freight were not itemized for the run, so those fields are set to $0 (<strong>our assumption</strong>). Sell-through and shelf life are left blank.</p>
      <p><button type="button" class="btn try-example" data-example='{"units":336,"tolling":1.13,"ingredients":2.65,"packaging":0.85,"fixed":0,"freight":0,"price":6}'>Try it</button></p>
      <p class="note">Source: u/patsee (pseudonymous), "BBQ sauce company," r/passive_income, posted February 10, 2020 (UTC). A self-reported post; we have not verified any figure. Retrieved December 4, 2026. <a href="https://www.reddit.com/r/passive_income/comments/f1ldol/bbq_sauce_company/">reddit.com/r/passive_income/comments/f1ldol/bbq_sauce_company/</a></p>
    </div>

    <div class="case" id="case-sendy-2019">
      <h3>Sendy Sauce: 25 gallons, about 672 bottles, sold in three weeks (2019)</h3>
      <p>Kali and Clay Vansteel of Sendy Sauce (Eagle, Colorado) had their first batch packed with a Denver co-packer on July 17, 2019. They described it as 25 gallons, "roughly 672 bottles," and wrote that they gave themselves a year to sell it. After approaching local businesses as wholesale partners, they were out of sauce in three weeks. The interview does not publish the co-packer fee, ingredients, packaging, or selling price, so those fields stay blank.</p>
      <ul>
        <li>Run size: 25 gallons, roughly 672 bottles, as reported (July 17, 2019).</li>
        <li>Sell-through: sold out in three weeks, as reported.</li>
        <li>They had given themselves a year to sell the batch; that is their plan, not a stated product shelf life, so it is not entered as shelf life.</li>
      </ul>
      <p class="note"><strong>For the calculator (our conversion, not a figure they published):</strong> 672 bottles in three weeks is about 896 bottles in a four-week month (672 × 4 ÷ 3), assuming the three weeks began when the batch was packed; the interview does not say when they started counting. Cost and price fields are left blank.</p>
      <p><button type="button" class="btn try-example" data-example='{"units":672,"sell":896}'>Try it</button></p>
      <p class="note">Source: "Meet Kali and Clay Vansteel of Sendy Sauce Hot Sauce in Eagle," VoyageDenver, March 24, 2020, retrieved December 4, 2026. <a href="https://voyagedenver.com/interview/meet-kali-and-clay-vansteel/">voyagedenver.com/interview/meet-kali-and-clay-vansteel/</a></p>
    </div>

    <div class="case" id="case-driftwest-2017">
      <h3>Driftwest: 1,800 cases on the first run, then a 99-case first order (2017)</h3>
      <p>Julianne Richardson launched Driftwest water kefir in Oregon with a co-packer in 2017. A USDA-supported case study says she prepared to launch with a run of 600 cases of each of three flavors, and an accompanying figure labels that as 1,800 cases in the first production run. Fruit purees for the launch cost $11,000; she also rented a kitchen for $400 a month to house the kefir grains, plus cold-chain transport, storage, packaging, and a tolling fee that are mentioned but not priced. The product had a shorter shelf life than many bottled beverages, and she did not have a retailer lined up before the run. After the first run, a regional grocery chain with 11 Oregon stores bought 99 cases. There is no "Try it" button here because the source does not say how many bottles are in a case, or what the tolling fee or selling price was, and we will not guess.</p>
      <ul>
        <li>First run: 600 cases of each of three flavors, described as 1,800 cases in total.</li>
        <li>Fruit purees: $11,000.</li>
        <li>Kitchen rent: $400 a month (an ongoing cost, not a one-time run fee).</li>
        <li>First grocery order after the run: 99 cases.</li>
        <li>Shelf life is described as shorter than many bottled beverages, but no number of months is given.</li>
      </ul>
      <p class="note">Source: "Driftwest: Transitioning from Cold-Chain to Shelf-Stable with Sparkle," USDA case study hosted by Portland Community College Small Business Development Center, PDF retrieved December 4, 2026. <a href="https://www.pcc.edu/small-business/wp-content/uploads/sites/219/2025/08/Copy-of-Driftwest-USDA-Case-Study-FINAL.pdf">pcc.edu/.../Copy-of-Driftwest-USDA-Case-Study-FINAL.pdf</a></p>
    </div>

    <div class="case" id="case-kpop">
      <h3>KPOP Sauce: about 6,000 bottles, and a 25,000-unit cap minimum (Starter Story, published September 5, 2018)</h3>
      <p>The founders of KPOP Sauce wrote that their first production run was "approximately 6,000 bottles," after a Kickstarter that ended with nearly $40,000 from over 1,200 backers. The cap minimum they faced was 25,000, "yet we only needed 6,000 for our first run"; they negotiated a structure in which they paid only for the bottles and caps delivered to their manufacturer. The interview does not publish the co-packer fee, ingredient or packaging totals, or a selling price, so there is no cost prefill — only the run size.</p>
      <ul>
        <li>First run: approximately 6,000 bottles, as reported.</li>
        <li>Cap minimum order quantity: 25,000. The founders wrote they "only needed 6,000 for our first run" and negotiated to pay only for the bottles and caps delivered to their manufacturer, as reported.</li>
      </ul>
      <p><button type="button" class="btn try-example" data-example='{"units":6000}'>Try it (run size only)</button></p>
      <p class="note">Source: "How Two Students Made $100K Bringing Korean Hot Sauce To America," Starter Story, published September 5, 2018, retrieved December 4, 2026. The page links separate follow-up stories (2019 and 2022); we used no figures from those. <a href="https://www.starterstory.com/stories/kpop-foods">starterstory.com/stories/kpop-foods</a></p>
    </div>
"""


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
      <li>A blank minimum is not the same as a low one. A blank field means we did not copy that detail; check the source page.</li>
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
    <p>Before you agree to a co-packer's minimum, check what the first run costs in cash and how long it takes to sell. If you enter the plant's minimum, it also tells you whether your run is below it. Enter your own numbers. The numbers pre-filled in the form are placeholders for illustration, not typical prices, quotes, or advice. Nothing you type leaves your browser.</p>
    <p class="callout">This page contains affiliate links. OpenCopack may earn a commission if you sign up through them. See our <a href="../../disclosure/">affiliate disclosure</a>.</p>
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
    <h2>Related tools</h2>
    <p>A first-run budget often sits next to a draft nutrition facts panel. One option is <a href="/go/nutritionfactlabel/" rel="sponsored nofollow noopener">NutritionFactLabel</a>, which has a free tier and paid plans from there. OpenCopack may earn a commission if you sign up through this link. Another option is <a href="/go/recipal/" rel="sponsored nofollow noopener">ReciPal</a>, which can draft a panel and cost a recipe. OpenCopack may earn a commission if you sign up through this link. A third option is <a href="/go/nutricalcpro/" rel="sponsored nofollow noopener">NutriCalcPro</a>, nutrition label software that generates a Nutrition Facts panel from a recipe's ingredient list and includes recipe costing. OpenCopack may earn a commission if you sign up through this link. A generated label still has to match the formula the plant will actually run, and we do not claim that any tool's output will pass any given review.</p>
    {examples}
    {ppi}
    <script src="../../static/firstrun.js?v=3" defer></script>
    """
    calc = calc.replace("{examples}", EXAMPLES_HTML).replace("{ppi}", render_ppi_section())
    write(DIST / "tools" / "first-run-calculator" / "index.html", jinja.get_template("simple.html").render(
        title="First-run cash calculator for co-packer minimums — OpenCopack",
        description="Free calculator: cash needed for a co-packer's first run, months to sell through vs shelf life, and break-even units. Informational, runs in your browser.",
        canonical=canon("tools/first-run-calculator/"), nav="tools", root=root_prefix(2), body=calc))
    ppi_csv = Path(__file__).resolve().parents[1] / "data" / "ppi-copack-costs.csv"
    if ppi_csv.exists():
        write(DIST / "data" / "ppi-copack-costs.csv", ppi_csv.read_text())
    return ["tools/first-run-calculator/", "reports/copacker-minimums/"]
