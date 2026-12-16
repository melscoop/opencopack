#!/usr/bin/env python3
"""Build the OpenCopack static site into dist/."""
from __future__ import annotations

import json
import shutil
from collections import defaultdict
from datetime import date
from pathlib import Path
import os
import re

from markupsafe import escape
from jinja2 import Environment, FileSystemLoader, select_autoescape

ROOT = Path(__file__).resolve().parents[1]
DIST = ROOT / "dist"
TODAY = date.today().isoformat()
# Production canonical / sitemap origin. Override with SITE_URL= for a local-only build.
SITE_URL = os.environ.get("SITE_URL", "https://opencopack.com")
REPO_URL = os.environ.get("REPO_URL", "https://github.com/melscoop/opencopack")
CLAIM_ISSUE_URL = f"{REPO_URL.rstrip('/')}/issues/new?template=claim.yml"
# Claim API (Cloudflare Worker opencopack-claims, source in worker/). Turnstile sitekey is public;
# leave empty until a widget exists and the build omits the widget.
CLAIM_API = os.environ.get("CLAIM_API", "https://api.opencopack.com")
TURNSTILE_SITEKEY = os.environ.get("TURNSTILE_SITEKEY", "")

# Public Cloudflare Web Analytics beacon token (not a password). The build
# omits the script if this is empty. Override with the env var of the same name.
CF_WEB_ANALYTICS_TOKEN = os.environ.get("CF_WEB_ANALYTICS_TOKEN", "a31146b16cb243f381d57d9a0b918d20")

# Internal hop pages so Web Analytics can count affiliate clicks as pageviews.
# Partner destinations live only on these pages; guides link to /go/<slug>/.
AFFILIATE_HOPS = [
    {
        "slug": "recipal",
        "name": "ReciPal",
        "destination": "https://www.recipal.com?via=melanie",
        "description": "Continue to ReciPal. This is an affiliate link; OpenCopack may earn a commission if you sign up.",
    },
    {
        "slug": "shipbob",
        "name": "ShipBob",
        "destination": "https://partnerwith.shipbob.com/z8mh90veiuzz",
        "description": "Continue to ShipBob. This is an affiliate link; OpenCopack may earn a commission if you sign up.",
    },
    {
        "slug": "nutritionfactlabel",
        "name": "NutritionFactLabel",
        "destination": "https://r.freemius.com/37290/10662783/",
        "description": "Continue to NutritionFactLabel. This is an affiliate link; OpenCopack may earn a commission if you sign up.",
    },
    {
        "slug": "nutricalcpro",
        "name": "NutriCalcPro",
        "destination": "https://nutricalcpro.com?via=opencopack155",
        "description": "Continue to NutriCalcPro. This is an affiliate link; OpenCopack may earn a commission if you sign up.",
    },
    {
        "slug": "foodlabelmaker",
        "name": "Food Label Maker",
        "destination": "https://foodlabelmaker.cello.so/Uaysp1md6sp",
        "description": "Continue to Food Label Maker. This is an affiliate link; OpenCopack may earn a commission if you sign up.",
    },
]

CATEGORY_NAMES = {
    "sauces": "Sauces & condiments",
    "beverages": "Beverages",
    "snacks": "Snacks & confections",
    "baked-goods": "Baked goods",
    "dry-mixes": "Dry mixes, spices & grains",
    "supplements": "Supplements",
    "jams-and-spreads": "Jams, honey & spreads",
    "dairy": "Dairy",
    "meat": "Meat",
    "frozen": "Frozen",
    "other": "Other / uncategorized",
}
CATEGORY_LEDES = {
    "sauces": "Plants listed here mention sauces, dressings, salsas, marinades, mustards, or other condiments on their source page.",
    "beverages": "Plants listed here mention beverage bottling, canning, coffee, kombucha, juices, spirits, or drink mixes on their source page.",
    "snacks": "Plants listed here mention snacks, candy, bars, granola, chips, gummies, or similar on their source page.",
    "baked-goods": "Plants listed here mention bakery or baked goods on their source page.",
    "dry-mixes": "Plants listed here mention dry mixes, spices, blends, flours, or grains on their source page.",
    "supplements": "Plants listed here mention dietary supplements or related formats such as capsules, stick packs, or gummies on their source page.",
    "jams-and-spreads": "Plants listed here mention jams, jellies, honey, syrups, or nut butters on their source page.",
    "dairy": "Plants listed here mention dairy, cheese, or similar on their source page.",
    "meat": "Plants listed here mention meat products, sausage, or jerky on their source page. Confirm inspection status with the plant.",
    "frozen": "Plants listed here mention frozen foods on their source page.",
    "other": "Plants whose published text did not fit a tighter category.",
}

# Always publish hubs for Co-Packer Match gap states, even at zero listings.
GAP_STATES = ["OK", "RI", "SD", "WY", "DC"]
STATE_NAMES = {
    "AL": "Alabama", "AK": "Alaska", "AZ": "Arizona", "AR": "Arkansas",
    "CA": "California", "CO": "Colorado", "CT": "Connecticut", "DC": "District of Columbia",
    "DE": "Delaware", "FL": "Florida", "GA": "Georgia", "HI": "Hawaii",
    "ID": "Idaho", "IL": "Illinois", "IN": "Indiana", "IA": "Iowa",
    "KS": "Kansas", "KY": "Kentucky", "LA": "Louisiana", "ME": "Maine",
    "MD": "Maryland", "MA": "Massachusetts", "MI": "Michigan", "MN": "Minnesota",
    "MS": "Mississippi", "MO": "Missouri", "MT": "Montana", "NE": "Nebraska",
    "NV": "Nevada", "NH": "New Hampshire", "NJ": "New Jersey", "NM": "New Mexico",
    "NY": "New York", "NC": "North Carolina", "ND": "North Dakota", "OH": "Ohio",
    "OK": "Oklahoma", "OR": "Oregon", "PA": "Pennsylvania", "RI": "Rhode Island",
    "SC": "South Carolina", "SD": "South Dakota", "TN": "Tennessee", "TX": "Texas",
    "UT": "Utah", "VT": "Vermont", "VA": "Virginia", "WA": "Washington",
    "WV": "West Virginia", "WI": "Wisconsin", "WY": "Wyoming",
}


def load_data():
    raw = json.loads((ROOT / "data" / "copackers.json").read_text())
    guides = []
    gdir = ROOT / "src" / "guides"
    if gdir.exists():
        for path in sorted(gdir.glob("*.json")):
            guides.append(json.loads(path.read_text()))
    guides.sort(key=lambda g: g.get("date", ""), reverse=True)
    return raw, guides


def env():
    jinja = Environment(
        loader=FileSystemLoader(str(ROOT / "templates")),
        autoescape=select_autoescape(["html"]),
    )
    jinja.globals["cf_web_analytics_token"] = CF_WEB_ANALYTICS_TOKEN
    jinja.globals["site_url"] = (SITE_URL or "https://opencopack.com").rstrip("/")
    return jinja


def write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)
    if not text.endswith("\n"):
        path.write_text(text + "\n")


def canon(path: str) -> str:
    if SITE_URL:
        return SITE_URL.rstrip("/") + "/" + path.lstrip("/")
    return "/" + path.lstrip("/")


def root_prefix(depth: int) -> str:
    return "" if depth == 0 else "../" * depth


def page_title(base: str, limit: int = 65) -> str:
    """Append the site name only when the whole title stays under ~65 characters."""
    full = f"{base} — OpenCopack"
    return full if len(full) <= limit else base


def breadcrumb_ld(trail: list[tuple[str, str]]) -> dict:
    """schema.org BreadcrumbList; trail is [(name, path), ...] from Directory down."""
    return {
        "@type": "BreadcrumbList",
        "itemListElement": [
            {"@type": "ListItem", "position": i + 1, "name": n, "item": canon(path)}
            for i, (n, path) in enumerate(trail)
        ],
    }


def fit_meta(text: str, limit: int = 155) -> str:
    """Shorten to limit at a clause or word boundary. Never mid-word, never ellipsis."""
    text = " ".join((text or "").split())
    if len(text) <= limit:
        return text
    weak = {
        "a", "an", "the", "and", "or", "to", "for", "so", "can", "of", "in", "on",
        "at", "by", "with", "from", "actually", "what", "if", "than", "but", "as",
        "this", "these", "those", "their", "its",
    }

    def awkward(cut: str) -> bool:
        words = cut.rstrip(".!?").split()
        if not words:
            return True
        last = words[-1].lower().rstrip(".,;:")
        if last in weak:
            return True
        if len(words) >= 2 and words[-2].lower().rstrip(".,;:") in {"so", "and", "or", "if", "than", "but"}:
            return True
        if (
            len(words) >= 3
            and words[-2].lower().rstrip(".,;:") in {"a", "an", "the"}
            and words[-3].lower().rstrip(".,;:") in {"so", "and", "or", "to", "for", "with", "from"}
        ):
            return True
        return False

    best = ""
    for sep in ("; ", ", and ", ", ", ": "):
        idx = text.rfind(sep, 0, limit + 1)
        if idx >= 80:
            cut = text[:idx].rstrip(" ,;:.-")
            if not cut.endswith((".", "!", "?")):
                cut += "."
            if 120 <= len(cut) <= limit and not awkward(cut) and len(cut) > len(best):
                best = cut
    words = text.split()
    for i in range(len(words), 0, -1):
        cand = " ".join(words[:i]).rstrip(" ,;:.-")
        if not cand.endswith((".", "!", "?")):
            cand += "."
        if len(cand) <= limit and not awkward(cand):
            if len(cand) > len(best):
                best = cand
            break
    if best:
        return best
    cut = text[:limit].rsplit(" ", 1)[0].rstrip(" ,;:.-") + "."
    while len(cut) > limit:
        parts = cut[:-1].rsplit(" ", 1)
        if len(parts) < 2:
            return cut[: limit - 1].rstrip() + "."
        cut = parts[0].rstrip(" ,;:.-") + "."
    return cut



def contact_fields(p: dict) -> list[str]:
    """Fields the plant page actually renders (non-empty website, phone, or email)."""
    fields: list[str] = []
    if (p.get("website") or "").strip():
        fields.append("website")
    if (p.get("phone") or "").strip():
        fields.append("phone")
    if (p.get("email") or "").strip():
        fields.append("email")
    return fields


def contact_clause(fields: list[str]) -> str:
    if not fields:
        return ""
    if fields == ["website"]:
        return " A website is listed."
    if fields == ["phone"]:
        return " A phone number is listed."
    if fields == ["email"]:
        return " An email address is listed."
    if fields == ["website", "phone"]:
        return " Website and phone are listed."
    if fields == ["website", "email"]:
        return " Website and email are listed."
    if fields == ["phone", "email"]:
        return " Phone and email are listed."
    return " Website, phone, and email are listed."


def category_parts(p: dict) -> list[str]:
    raw = (p.get("product_types") or "").strip()
    if raw:
        # Semicolon groups are whole clauses (e.g. products vs. private-label notes).
        joiner = "; " if ";" in raw else ", "
        sep = ";" if ";" in raw else ","
        return [x.strip().rstrip(".") for x in raw.split(sep) if x.strip()], joiner
    parts = []
    for c in p.get("categories") or []:
        parts.append(CATEGORY_NAMES.get(c, c))
    return parts, ", "


def listed_for(parts: list[str], joiner: str = ", ") -> str:
    if not parts:
        return "."
    return " listed for " + joiner.join(parts) + "."


def source_clause(p: dict) -> str:
    sources = p.get("sources") or []
    if not sources:
        return ""
    name = (sources[0].get("name") or "").strip()
    if not name:
        return ""
    plant = (p.get("name") or "").strip().lower()
    src_l = name.lower()
    src_tokens = set(re.findall(r"[a-z0-9]+", re.sub(r"\bwebsite\b", "", src_l)))
    plant_tokens = set(re.findall(r"[a-z0-9]+", plant))
    # Skip sources that are just the plant's own name ("Listed from the Palate Pack").
    if src_tokens and plant_tokens and (src_tokens <= plant_tokens or src_l in plant or plant in src_l):
        return ""
    if src_l.startswith("the "):
        return f" Listed from {name}."
    return f" Listed from the {name}."


def moq_clause(p: dict) -> str:
    if not p.get("moq_published"):
        return ""
    moq = (p.get("moq") or "").strip()
    if not moq:
        return ""
    if moq.endswith("."):
        return f" Published minimum: {moq}"
    return f" Published minimum: {moq}."


def _balanced(text: str) -> bool:
    """Reject cuts that leave a parenthesis or bracket open."""
    return (
        text.count("(") == text.count(")")
        and text.count("[") == text.count("]")
        and text.count("{") == text.count("}")
    )


def shorten_part(part: str, budget: int) -> str:
    """Longest prefix of one category clause that fits budget, at a clean boundary."""
    part = (part or "").strip()
    if budget < 12:
        return ""
    if len(part) <= budget:
        return part if _balanced(part) else ""
    weak_end = {"and", "or", "including", "with", "for", "to", "of", "the", "a", "an", "as", "plus", "other"}
    candidates: list[str] = []
    # Only strong clause boundaries — never a generic space, which cuts mid-phrase
    # ("Acidic and acidified canned foods" must not become "Acidic and acidified").
    # " (" lets a long parenthetical drop as a unit instead of cutting inside it.
    for sep in ("; ", ", and ", ", ", " including ", " and other ", " ("):
        start = 0
        while True:
            found = part.find(sep, start)
            if found == -1:
                break
            cand = part[:found].strip().rstrip(" ,;:.-")
            while cand.split() and cand.split()[-1].lower().rstrip(".,;:") in weak_end:
                cand = " ".join(cand.split()[:-1]).rstrip(" ,;:.-")
            if cand and len(cand) <= budget and _balanced(cand):
                candidates.append(cand)
            start = found + len(sep)
    if not candidates:
        return ""
    return max(candidates, key=len)



def plant_description(p: dict) -> str:
    """Natural meta description from facts the plant page itself shows."""
    name = (p.get("name") or "").strip()
    city = (p.get("city") or "").strip()
    st = (p.get("state_abbr") or "").strip()
    where = ", ".join(x for x in (city, st) if x)
    core = f"{name} is a co-packer in {where}" if where else f"{name} is a co-packer"
    cats, joiner = category_parts(p)
    moq = moq_clause(p)
    contact = contact_clause(contact_fields(p))
    source = source_clause(p)
    max_len, min_len = 155, 120

    def assemble(parts: list[str], inc_moq: bool, inc_contact: bool, inc_source: bool) -> str:
        text = core + listed_for(parts, joiner)
        if inc_moq:
            text += moq
        if inc_contact:
            text += contact
        if inc_source:
            text += source
        return text

    options: list[str] = []
    for n in range(len(cats), -1, -1):
        parts = cats[:n] if n else []
        for inc_moq in (True, False):
            if inc_moq and not moq:
                continue
            for inc_source in (True, False):
                if inc_source and not source:
                    continue
                for inc_contact in (True, False):
                    if inc_contact and not contact:
                        continue
                    text = assemble(parts, inc_moq, inc_contact, inc_source)
                    if len(text) <= max_len:
                        options.append(text)
                    elif parts:
                        # Shorten the last category clause so this combo can fit.
                        extras_len = len(assemble(parts[:-1] + ["*"], inc_moq, inc_contact, inc_source)) - len(core + listed_for(parts[:-1] + ["*"], joiner))
                        # budget for last part: max_len - (core + joiner prefix + earlier parts + extras)
                        prefix = core + listed_for(parts[:-1] + ["__MARK__"], joiner)
                        # listed_for adds period at end; extras follow that period
                        # Safer: compute room from a concrete replacement
                        room_text = assemble(parts[:-1] + ["@"], inc_moq, inc_contact, inc_source)
                        room = max_len - (len(room_text) - 1)  # 1 for '@'
                        shortened = shorten_part(parts[-1], room)
                        if shortened and (len(shortened) >= 20 or len(shortened) >= len(parts[-1]) * 0.5):
                            text = assemble(parts[:-1] + [shortened], inc_moq, inc_contact, inc_source)
                            if len(text) <= max_len:
                                options.append(text)

    if not options:
        return fit_meta(assemble([], False, False, False), max_len)

    def score(text: str) -> tuple:
        n = len(text)
        cat_len = 0
        if " listed for " in text:
            cat_len = len(text.split(" listed for ", 1)[1].split(".", 1)[0])
        has_moq = 1 if moq and moq in text else 0
        has_source = 1 if source and source in text else 0
        has_contact = 1 if contact and contact in text else 0
        near_band = 1 if 110 <= n <= max_len else 0
        in_band = 1 if min_len <= n <= max_len else 0
        return (1 if cat_len else 0, cat_len, near_band, has_moq, in_band, has_source, has_contact, n)

    return max(options, key=score)



def has_copack_word(name: str) -> bool:
    return re.search(r"(?i)co-?pack", name) is not None


def plant_title(p: dict, used: set[str]) -> str:
    name = (p.get("name") or "").strip()
    city = (p.get("city") or "").strip()
    st = (p.get("state_abbr") or "").strip()
    loc = ", ".join(x for x in (city, st) if x)
    has = has_copack_word(name)
    candidates: list[str] = []

    def add(s: str) -> None:
        if s and s not in candidates:
            candidates.append(s)

    if loc:
        if has:
            add(f"{name} in {loc} — OpenCopack")
            add(f"{name} in {loc}")
            add(f"{name} — OpenCopack")
            add(name)
        else:
            add(f"{name} Co-Packer in {loc} — OpenCopack")
            add(f"{name} Co-Packer in {loc}")
            add(f"{name} Co-Packer — OpenCopack")
            add(f"{name} Co-Packer")
            add(f"{name} in {loc} — OpenCopack")
            add(f"{name} in {loc}")
            add(f"{name} — OpenCopack")
            add(name)
    elif has:
        add(f"{name} — OpenCopack")
        add(name)
    else:
        add(f"{name} Co-Packer — OpenCopack")
        add(f"{name} Co-Packer")
        add(f"{name} — OpenCopack")
        add(name)

    def pick(s: str) -> str:
        used.add(s)
        return s

    for c in candidates:
        if len(c) <= 60 and c not in used:
            return pick(c)
    for c in candidates:
        if c not in used:
            return pick(c)
    # Unique fallback that still uses only on-page facts
    if loc:
        fallback = f"{name} in {loc}"
        if fallback not in used:
            return pick(fallback)
    return pick(name)


def process_description(lede: str, count: int) -> str:
    """Meta description for a process hub, using the on-page lede and listing count."""
    lede = (lede or "").strip()
    if lede.endswith("."):
        body = lede
    elif lede:
        body = lede + "."
    else:
        body = ""
    limit = 160
    if count:
        suffixes = [f" {count} listed in this directory.", f" {count} listed."]
        for suf in suffixes:
            text_opt = (body + suf) if body else suf.lstrip()
            if len(text_opt) <= limit:
                return text_opt
        # Prefer a complete lede over a broken count sentence.
        if body and len(body) <= limit:
            return body
        return fit_meta(body or f"{count} listed in this directory.", limit)
    return fit_meta(body, limit)

def dumps(obj) -> str:
    return json.dumps(obj, ensure_ascii=False, indent=2)


def build() -> None:
    data, guides = load_data()
    listings = data["listings"]
    generated = data.get("generated", TODAY)
    jinja = env()
    checks_path = ROOT / "data" / "link_checks.json"
    link_checks = json.loads(checks_path.read_text()) if checks_path.exists() else {"checked": "", "plants": {}}
    jinja.globals["link_checks_date"] = link_checks.get("checked", "")

    # Paid "Verified + Featured" placements (data/featured.json; empty by default).
    featured_path = ROOT / "data" / "featured.json"
    featured_cfg = json.loads(featured_path.read_text()) if featured_path.exists() else {"featured": []}
    _by_slug = {p["slug"]: p for p in listings}
    featured_active = []
    for f in featured_cfg.get("featured", []):
        if f.get("slug") not in _by_slug:
            raise SystemExit(f"data/featured.json: unknown plant slug {f.get('slug')!r}")
        since, until = f.get("since") or "0000-00-00", f.get("until") or "9999-99-99"
        if since <= TODAY <= until:
            p = _by_slug[f["slug"]]
            featured_active.append({**f, "name": p["name"], "city": p["city"], "state_abbr": p["state_abbr"], "categories": p["categories"]})
    featured_by_slug = {f["slug"]: f for f in featured_active}

    def featured_for_state(abbr: str) -> list[dict]:
        return [f for f in featured_active if f["state_abbr"] == abbr]

    def featured_for_cat(slug: str) -> list[dict]:
        return [f for f in featured_active if slug in f["categories"]]

    if DIST.exists():
        shutil.rmtree(DIST)
    DIST.mkdir()
    shutil.copytree(ROOT / "static", DIST / "static")

    by_state = defaultdict(list)
    by_cat = defaultdict(list)
    certs = set()
    for p in listings:
        by_state[p["state_abbr"]].append(p)
        for c in p["categories"]:
            by_cat[c].append(p)
        certs.update(p["certifications"])

    # Include empty gap-state hubs
    state_abbrs = sorted(set(by_state) | set(GAP_STATES), key=lambda a: STATE_NAMES.get(a, a))
    states_meta = [
        {"abbr": a, "name": STATE_NAMES.get(a, a), "count": len(by_state.get(a, []))}
        for a in state_abbrs
    ]
    categories_meta = [
        {"slug": slug, "name": CATEGORY_NAMES[slug], "count": len(by_cat.get(slug, []))}
        for slug in CATEGORY_NAMES
        if slug in by_cat or slug != "other"
    ]
    # only include cats that exist or are core
    categories_meta = [c for c in categories_meta if c["count"] or c["slug"] in ("sauces", "beverages", "snacks", "dry-mixes")]

    def _retrieved_range(plants, default=generated):
        dates = [src["retrieved"] for p in plants for src in p.get("sources") or [] if src.get("retrieved")]
        if not dates:
            return default
        lo, hi = min(dates), max(dates)
        return lo if lo == hi else f"{lo} to {hi}"

    source_date_range = _retrieved_range(listings)
    company_site_date_range = _retrieved_range(
        [p for p in listings if p.get("state_abbr") in ("OK", "RI", "SD")]
    )

    # HOME
    item_list = {
        "@context": "https://schema.org",
        "@type": "ItemList",
        "name": "OpenCopack food and beverage co-packer directory",
        "description": "U.S. food and beverage co-packer listings, compiled from official directories and company websites.",
        "numberOfItems": len(listings),
        "itemListElement": [
            {
                "@type": "ListItem",
                "position": i + 1,
                "url": canon(f"plants/{p['slug']}/"),
                "name": p["name"],
            }
            for i, p in enumerate(listings[:50])
        ],
    }
    html = jinja.get_template("home.html").render(
        title="OpenCopack — an open directory of food and beverage co-packers",
        description="Find U.S. food and beverage co-packers by state, process, and published minimums, plus short guides on what to ask a plant.",
        canonical=canon(""),
        nav="home",
        root=root_prefix(0),
        listings=listings,
        states=states_meta,
        categories=categories_meta,
        certifications=sorted(certs),
        category_names=CATEGORY_NAMES,
        state_count=len(by_state),
        moq_count=sum(1 for p in listings if p["moq_published"]),
        generated=generated,
        source_date_range=source_date_range,
        jsonld=dumps({"@context": "https://schema.org", "@graph": [
            {"@type": "Organization", "@id": canon("#organization"), "name": "OpenCopack", "url": canon(""),
             "logo": canon("static/brand/logo-mark.svg"), "email": "partners@opencopack.com"},
            {"@type": "WebSite", "@id": canon("#website"), "name": "OpenCopack", "url": canon(""),
             "description": "Open directory of U.S. food and beverage co-packers.", "publisher": {"@id": canon("#organization")}},
            item_list,
        ]}),
    )
    write(DIST / "index.html", html)

    # PLANTS
    link_status = link_checks.get("plants", {})
    used_titles: set[str] = set()
    for p in listings:
        address = None
        if p["city"] or p["address"]:
            address = {
                "@type": "PostalAddress",
                "streetAddress": p["address"] or None,
                "addressLocality": p["city"] or None,
                "addressRegion": p["state_abbr"],
                "postalCode": p["zip"] or None,
                "addressCountry": "US",
            }
            address = {k: v for k, v in address.items() if v}
        ld = {
            "@context": "https://schema.org",
            "@type": "LocalBusiness",
            "name": p["name"],
            "url": (p["website"] if link_status.get(p["slug"], {}).get("status") != "dead" else None) or canon(f"plants/{p['slug']}/"),
            "address": address,
            "telephone": p["phone"] or None,
            "email": p["email"] or None,
            "description": p["product_types"] or p["notes"] or None,
        }
        ld = {k: v for k, v in ld.items() if v}
        crumbs = [("Directory", ""), (p["state"], f"states/{p['state_abbr'].lower()}/"), (p["name"], f"plants/{p['slug']}/")]
        ld = {"@context": "https://schema.org", "@graph": [{k: v for k, v in ld.items() if k != "@context"}, breadcrumb_ld(crumbs)]}
        page = jinja.get_template("plant.html").render(
            title=plant_title(p, used_titles),
            description=plant_description(p),
            site_check=link_status.get(p["slug"]),
            canonical=canon(f"plants/{p['slug']}/"),
            nav="home",
            root=root_prefix(2),
            p=p,
            category_names=CATEGORY_NAMES,
            featured_entry=featured_by_slug.get(p["slug"]),
            jsonld=dumps(ld),
        )
        write(DIST / "plants" / p["slug"] / "index.html", page)

    # STATE HUBS
    for abbr in state_abbrs:
        plants = by_state.get(abbr, [])
        name = STATE_NAMES.get(abbr, abbr)
        in_name = "the District of Columbia" if abbr == "DC" else name
        lede = (
            f"Co-packers in {in_name}. Each listing links to the directory or company page it came from."
            if plants else
            f"No co-packer listings in {in_name} yet. If you run a plant here that offers contract manufacturing or private-label packing, you can ask to be listed and point us to the page on your site that says so."
        )
        if abbr in GAP_STATES and plants:
            lede += " We prioritized this state because we found few public co-packer listings here."
        related = None
        if abbr == "UT":
            related = {
                "href": f"{root_prefix(2)}guides/supplements-versus-food-on-this-site/",
                "before": "Utah’s official directory also includes plants that pack supplements. See ",
                "anchor": "supplements versus food on this site",
                "after": ".",
            }
        ld = {
            "@context": "https://schema.org",
            "@type": "ItemList",
            "name": f"Food co-packers in {in_name}",
            "numberOfItems": len(plants),
            "itemListElement": [
                {"@type": "ListItem", "position": i + 1, "url": canon(f"plants/{p['slug']}/"), "name": p["name"]}
                for i, p in enumerate(plants)
            ],
        }
        ld = {"@context": "https://schema.org", "@graph": [
            {k: v for k, v in ld.items() if k != "@context"},
            breadcrumb_ld([("Directory", ""), ("States", "states/"), (name, f"states/{abbr.lower()}/")]),
        ]}
        page = jinja.get_template("hub.html").render(
            title=f"Food co-packers in {in_name} — OpenCopack",
            description=f"Food and beverage co-packers in {in_name}. {len(plants)} listed in this release." if plants else f"Food and beverage co-packers in {in_name}. No listings yet.",
            canonical=canon(f"states/{abbr.lower()}/"),
            nav="states",
            root=root_prefix(2),
            kind="states",
            kind_label="States",
            heading=f"Co-packers in {in_name}",
            lede=lede,
            related=related,
            listings=plants,
            category_names=CATEGORY_NAMES,
            featured=featured_for_state(abbr),
            jsonld=dumps(ld),
        )
        write(DIST / "states" / abbr.lower() / "index.html", page)

    state_index = jinja.get_template("collection.html").render(
        title="Co-packers by state — OpenCopack",
        description="Browse food and beverage co-packer listings by U.S. state, including states with no listings yet.",
        canonical=canon("states/"),
        nav="states",
        root=root_prefix(1),
        kicker="Browse",
        heading="Co-packers by state",
        lede="Most listings are in Colorado, Minnesota, and Utah, where official agriculture departments publish co-packer directories. Oklahoma, Rhode Island, and South Dakota are included too. Wyoming and Washington, D.C. have no listings yet.",
        items=[
            {"name": s["name"], "count": s["count"], "href": f"{root_prefix(1)}states/{s['abbr'].lower()}/",
             "note": "Limited coverage elsewhere" if s["abbr"] in GAP_STATES else ""}
            for s in states_meta
        ],
        jsonld=dumps({"@context": "https://schema.org", "@type": "ItemList", "name": "Co-packers by state",
                      "itemListElement": [{"@type": "ListItem", "position": i+1, "name": s["name"], "url": canon(f"states/{s['abbr'].lower()}/")} for i, s in enumerate(states_meta)]}),
    )
    write(DIST / "states" / "index.html", state_index)

    # PROCESS HUBS
    for cat in categories_meta:
        plants = by_cat.get(cat["slug"], [])
        ld = {
            "@context": "https://schema.org",
            "@type": "ItemList",
            "name": f"{cat['name']} co-packers",
            "numberOfItems": len(plants),
            "itemListElement": [
                {"@type": "ListItem", "position": i + 1, "url": canon(f"plants/{p['slug']}/"), "name": p["name"]}
                for i, p in enumerate(plants)
            ],
        }
        ld = {"@context": "https://schema.org", "@graph": [
            {k: v for k, v in ld.items() if k != "@context"},
            breadcrumb_ld([("Directory", ""), ("Processes", "processes/"), (f"{cat['name']} co-packers", f"processes/{cat['slug']}/")]),
        ]}
        related = None
        if cat["slug"] == "supplements":
            related = {
                "href": f"{root_prefix(2)}guides/supplements-versus-food-on-this-site/",
                "before": "If you are comparing a supplement line to a food line, see ",
                "anchor": "supplements versus food on this site",
                "after": ".",
            }
        page = jinja.get_template("hub.html").render(
            title=f"{cat['name']} co-packers — OpenCopack",
            description=process_description(CATEGORY_LEDES.get(cat["slug"], ""), cat["count"]),
            canonical=canon(f"processes/{cat['slug']}/"),
            nav="processes",
            root=root_prefix(2),
            kind="processes",
            kind_label="Processes",
            heading=f"{cat['name']} co-packers",
            lede=CATEGORY_LEDES.get(cat["slug"], ""),
            related=related,
            listings=plants,
            featured=featured_for_cat(cat["slug"]),
            category_names=CATEGORY_NAMES,
            jsonld=dumps(ld),
        )
        write(DIST / "processes" / cat["slug"] / "index.html", page)

    proc_index = jinja.get_template("collection.html").render(
        title="Co-packers by process — OpenCopack",
        description="Browse co-packers by sauces, beverages, snacks, dry mixes, and other process categories.",
        canonical=canon("processes/"),
        nav="processes",
        root=root_prefix(1),
        kicker="Browse",
        heading="Co-packers by process",
        lede="Categories come from words on the source page (for example, “salsa” or “beverage bottling”). Use them as a starting filter, then confirm capabilities with the plant.",
        items=[{"name": c["name"], "count": c["count"], "href": f"{root_prefix(1)}processes/{c['slug']}/"} for c in categories_meta],
        jsonld=dumps({"@context": "https://schema.org", "@type": "ItemList", "name": "Co-packers by process",
                      "itemListElement": [{"@type": "ListItem", "position": i+1, "name": c["name"], "url": canon(f"processes/{c['slug']}/")} for i, c in enumerate(categories_meta)]}),
    )
    write(DIST / "processes" / "index.html", proc_index)

    # GUIDES
    for gi, g in enumerate(guides):
        art = {
            "@type": "Article",
            "headline": g["title"],
            "dateModified": g.get("updated") or g.get("date"),
            "datePublished": g.get("date"),
            "author": {"@type": "Organization", "name": "OpenCopack", "url": canon("")},
            "publisher": {"@type": "Organization", "name": "OpenCopack", "url": canon(""),
                          "logo": {"@type": "ImageObject", "url": canon("static/brand/favicon-512.png")}},
            "image": [canon("static/brand/og-image.png")],
            "mainEntityOfPage": canon(f"guides/{g['slug']}/"),
            "description": g.get("description"),
        }
        ld = {"@context": "https://schema.org", "@graph": [
            art,
            breadcrumb_ld([("Directory", ""), ("Guides", "guides/"), (g["title"], f"guides/{g['slug']}/")]),
        ]}
        # "More guides": the next three guides in date order, wrapping around.
        others = [guides[(gi + k) % len(guides)] for k in range(1, min(4, len(guides)))]
        page = jinja.get_template("guide.html").render(
            more_guides=others,
            title=page_title(g["title"]),
            description=fit_meta(g.get("description") or g["title"], 160),
            canonical=canon(f"guides/{g['slug']}/"),
            nav="guides",
            root=root_prefix(2),
            guide=g,
            og_type="article",
            jsonld=dumps(ld),
        )
        write(DIST / "guides" / g["slug"] / "index.html", page)

    guides_index = jinja.get_template("collection.html").render(
        title="Guides — OpenCopack",
        description="Practical, sourced notes on finding a co-packer, reading minimums, and briefing a plant.",
        canonical=canon("guides/"),
        nav="guides",
        root=root_prefix(1),
        kicker="Before you call",
        heading="Guides",
        lede="Plain guides on finding a co-packer, reading a stated minimum on the source page, and briefing a plant before you call.",
        list_style="articles",
        extra_html=f'<p class="note">Free tools: <a href="{root_prefix(1)}tools/first-run-calculator/">first-run cash calculator</a> · <a href="{root_prefix(1)}reports/copacker-minimums/">co-packer minimums report (+CSV)</a></p>',
        items=[{"name": g["title"], "count": 1, "href": f"{root_prefix(1)}guides/{g['slug']}/", "note": g.get("kicker", "Guide"),
                "date": g.get("updated") or g.get("date"), "published": g.get("date"), "updated": g.get("updated"), "description": g.get("description", "")} for g in guides],
    )
    write(DIST / "guides" / "index.html", guides_index)

    # ABOUT, CLAIM, SOURCES
    about_body = f"""
    <p class="kicker">About</p>
    <h1>About OpenCopack</h1>
    <p>OpenCopack is a directory of U.S. food and beverage co-packers — plants that manufacture and package a recipe for another brand. Use it to find a plant by state, process, or stated minimum, then read short guides on what to ask before you call.</p>
    <p>Every listing links to the official directory or company page it came from. We only publish what that page already said: we do not invent companies, minimums, certifications, or contact details. A blank field means we did not copy that detail; check the source page.</p>
    <h2>What a listing means</h2>
    <p>A listing means we found a public page — usually an official state agriculture directory or the company’s own site — and copied only what that page stated. It is not an inspection, a certification audit, or an endorsement. It does not mean we toured the plant, confirmed open capacity, or tasted the product. Confirm those details directly with the company. OpenCopack is not legal, regulatory, or business advice.</p>
    <h2>What’s in the directory so far</h2>
    <p>We put the directory together on {generated} from the Colorado Department of Agriculture Co-Pack Directory, the Utah Department of Agriculture and Food Co-Packer Directory, and a selected subset of the Minnesota Department of Agriculture Co-Packer Directory. Company websites for plants in Oklahoma, Rhode Island, and South Dakota were copied {company_site_date_range}. That Colorado directory is also the source for one New Mexico plant, and that Minnesota directory is also the source for three Wisconsin plants. Wyoming and Washington, D.C. have no listings yet; we have not found a public co-packing offer there.</p>
    <p>OpenCopack is not affiliated with Co-Packer Match, PartnerSlate, Specialty Food Co-Packers, or any listed company.</p>
    <p>Some guides include affiliate links to tools that can help with nutrition labels, recipe costing, or ecommerce fulfillment. OpenCopack may earn a commission if you sign up through those links. Those relationships are described on our <a href="../disclosure/">affiliate disclosure</a> page. Free co-packer listings are not paid placements; any paid placement is labeled.</p>
    <p>Questions, corrections, removals, and privacy requests: <a href="mailto:partners@opencopack.com">partners@opencopack.com</a>.</p>
    """
    write(DIST / "about" / "index.html", jinja.get_template("simple.html").render(
        title="About OpenCopack",
        description="What OpenCopack is, how listings are compiled, and what a listing does and does not mean.",
        canonical=canon("about/"),
        nav="about",
        root=root_prefix(1),
        body=about_body,
    ))

    contact_body = """
    <p class="kicker">Contact</p>
    <h1>Contact OpenCopack</h1>
    <p>For partner and affiliate questions, listing corrections or removals, privacy requests, and other mail about this directory, email <a href="mailto:partners@opencopack.com">partners@opencopack.com</a>.</p>
    <p>If you run a listed plant and want a fact corrected or a listing taken down, the <a href="../claim/">claim form</a> is usually the fastest path. You can also use the same email.</p>
    <p>We have not published a mailing address or phone number on this site. Partner and affiliate discussions stay on email.</p>
    """
    write(DIST / "contact" / "index.html", jinja.get_template("simple.html").render(
        title="Contact OpenCopack",
        description="Email partners@opencopack.com for partner and affiliate questions, listing corrections, and other mail about this directory.",
        canonical=canon("contact/"),
        nav="about",
        root=root_prefix(1),
        body=contact_body,
    ))

    plant_options = "\n".join(
        f'<option value="{p["slug"]}">{escape(p["name"])} ({p["state_abbr"]})</option>'
        for p in sorted(listings, key=lambda x: x["name"].lower())
    )
    turnstile_div = (f'<div class="cf-turnstile" data-sitekey="{TURNSTILE_SITEKEY}" data-action="claim"></div>'
                     if TURNSTILE_SITEKEY else "")
    claim_body = f"""
    <p class="kicker">Listings</p>
    <h1>Claim, correct, or remove a listing</h1>
    <p>If you run a plant listed here, use this form to correct a fact, add published details, or ask us to take the listing down. There is no account to create and nothing is billed.</p>
    <h2>How it works</h2>
    <ol>
      <li>Fill in the form. Use your work email if you can.</li>
      <li>If your email address is on the same domain as the website on the listing, we try to email you a confirmation link from noreply@opencopack.com. It works for 24 hours. If we can't send it right away, the page tells you, and a person confirms your request by email instead.</li>
      <li>Once you confirm, we make the change, usually within two business days. Removal requests are handled first, usually within one business day.</li>
      <li>If you use a personal address (Gmail, Yahoo, Outlook and similar) or a different domain, a person checks the request against the listing first and may ask you to confirm by phone or from a company address.</li>
    </ol>
    <form id="claim-form" class="claim-form" method="post" action="{CLAIM_API}/claim" novalidate>
      <label class="fld" for="cf-plant">Listing
        <select id="cf-plant" name="plant" required>
          <option value="">Choose a plant</option>
          {plant_options}
        </select>
      </label>
      <label class="fld" for="cf-name">Your name
        <input id="cf-name" name="name" type="text" maxlength="120" autocomplete="name" required>
      </label>
      <label class="fld" for="cf-role">Your role at the company
        <input id="cf-role" name="role" type="text" maxlength="120" autocomplete="organization-title" placeholder="Owner, plant manager, sales">
      </label>
      <label class="fld" for="cf-email">Business email
        <input id="cf-email" name="email" type="email" maxlength="254" autocomplete="email" required>
      </label>
      <label class="fld" for="cf-phone">Phone (optional)
        <input id="cf-phone" name="phone" type="tel" maxlength="40" autocomplete="tel">
      </label>
      <fieldset class="fld-set">
        <legend>What do you want to do?</legend>
        <label><input type="radio" name="change_type" value="corrections" checked> Correct details</label>
        <label><input type="radio" name="change_type" value="add-details"> Add details (minimums, processes, certifications)</label>
        <label><input type="radio" name="change_type" value="remove"> Remove the listing</label>
      </fieldset>
      <label class="fld" for="cf-details">What should change? Link to a page on your site if it says so.
        <textarea id="cf-details" name="details" rows="6" maxlength="4000"></textarea>
      </label>
      <div class="hp" aria-hidden="true"><label>Leave this empty <input name="website_url" type="text" tabindex="-1" autocomplete="off"></label></div>
      {turnstile_div}
      <p><button class="btn" type="submit">Send request</button></p>
      <p id="claim-status" class="claim-status" role="status" aria-live="polite" hidden></p>
      <p class="note">We collect only what this form asks for, to handle your request and keep a record of changes. We keep it for about 12 months. Don't send passwords, payment details, or tax IDs. See the <a href="../privacy/">privacy policy</a>.</p>
    </form>
    <h2>Adding a new plant</h2>
    <p>To be listed, email <a href="mailto:partners@opencopack.com">partners@opencopack.com</a> with the plant name, city and state, a website page that says you offer co-packing or private-label packing, and your name and role. We only publish capabilities, minimums, certifications, and contacts that already appear on a public page or that you send us in writing to post.</p>
    <h2>Other ways to reach us</h2>
    <p>If the form doesn't work for you, email <a href="mailto:partners@opencopack.com">partners@opencopack.com</a> with the plant name, what should change, and a public page if you have one. If you use GitHub, you can also <a href="{CLAIM_ISSUE_URL}">open an issue</a>; issues are public. We do not charge for corrections or removals.</p>
    """
    claim_head = '<script src="../static/claim.js?v=1" defer></script>'
    if TURNSTILE_SITEKEY:
        claim_head += '<script src="https://challenges.cloudflare.com/turnstile/v0/api.js" async defer></script>'
    write(DIST / "claim" / "index.html", jinja.get_template("simple.html").render(
        title="Claim, correct, or remove a listing — OpenCopack",
        description="Plant owners can correct, add to, or remove an OpenCopack listing. Confirm with your work email; no account and no fees.",
        canonical=canon("claim/"),
        nav="claim",
        root=root_prefix(1),
        body=claim_body,
        extra_head=claim_head,
    ))

    # Public slug -> website domain map used by the claim Worker to match email domains.
    from urllib.parse import urlparse
    def _domain(url):
        if not url:
            return ""
        host = urlparse(url if "://" in url else "https://" + url).hostname or ""
        return host.lower().removeprefix("www.")
    _free = {"gmail.com", "yahoo.com", "outlook.com", "hotmail.com", "aol.com", "icloud.com", "live.com", "msn.com",
             "comcast.net", "att.net", "sbcglobal.net", "verizon.net", "bellsouth.net", "ymail.com", "me.com", "protonmail.com"}
    def _plant_entry(p):
        site = _domain(p.get("website"))
        doms = [site] if site else []
        em = (p.get("email") or "").strip().lower()
        if "@" in em:
            ed = em.rsplit("@", 1)[1].removeprefix("www.")
            if ed and ed not in _free and ed not in doms:
                doms.append(ed)
        return {"name": p["name"], "state": p["state_abbr"], "domain": site, "domains": doms}
    write(DIST / "plants.json", json.dumps({
        "generated": TODAY,
        "plants": {p["slug"]: _plant_entry(p) for p in listings},
    }, separators=(",", ":")))

    sources_body = f"""
    <p class="kicker">Where listings come from</p>
    <h1>Sources and disclaimer</h1>
    <p>Every plant page names the public page we used and the date we copied it. The {len(listings)} listings here come from:</p>
    <ul>
      <li><a href="https://ag.colorado.gov/colorado-co-pack-directory">Colorado Department of Agriculture Co-Pack Directory</a> (Google Sheet linked from that page), copied {generated}. We included rows marked “Co Packer” that had a city plus listed product types or a minimum. Shared kitchens were left out. One New Mexico plant is sourced from that list.</li>
      <li><a href="https://ag.utah.gov/marketing-and-economic-development/supply-chain-support/co-packing-resources/">Utah Department of Agriculture and Food Co-Packer Directory</a>, copied {generated}. The official table did not include business names; we added names only after reading them on the company’s own website. Two official rows were omitted because the website did not load or listed fulfillment only.</li>
      <li><a href="https://www.mda.state.mn.us/minnesota-co-packer-directory">Minnesota Department of Agriculture Co-Packer Directory</a>, copied {generated}. This is a selected subset (sauces, beverages, snacks, dry mixes, and plants that stated a minimum on the source page), not the entire MDA list. Three Wisconsin plants are sourced from that list.</li>
      <li>Company websites for plants in Oklahoma, Rhode Island, and South Dakota, each cited on the plant page, copied {company_site_date_range}.</li>
    </ul>
    <p>A blank field means we did not copy that detail; check the source page. We do not invent contacts, minimums, or certifications, but we also do not copy every fact a source publishes.</p>
    <p>Tools and reports: the first-run calculator cites four public accounts of first production runs and U.S. Bureau of Labor Statistics Producer Price Index data; each is cited with its date on that page. See the <a href="../tools/first-run-calculator/">first-run cash calculator</a>.</p>
    <h2>Link checks</h2>
    <p>We re-check company website links from time to time. On {link_checks.get("checked", generated)} we found {len(link_checks.get("plants", {}))} listed websites that did not load or showed no company content, and those listings say so on the page. A listing stays because the source still names the company, but treat its contact details as unconfirmed.</p>
    <h2>What we will not do</h2>
    <ul>
      <li>Invent a company, address, phone number, email, minimum, certification, or process.</li>
      <li>Treat “organic handler” or a USDA inspection listing alone as proof the company offers co-packing.</li>
      <li>Endorse a plant or guarantee open capacity.</li>
    </ul>
    <h2>Disclaimer</h2>
    <p>OpenCopack is an informational directory. Listings can go stale the day after we copy them, and they can be incomplete or wrong. Food safety, labeling, cottage-food rules, and inspection requirements vary by product and state. Talk to the plant and, where required, a process authority before you produce anything. Guides that mention FDA, USDA, or organic rules are general information, not legal advice. Links to plant and official-directory sites are provided for verification and are not paid placements. Some guides include affiliate links to tools; those are disclosed on the page and in our <a href="../disclosure/">affiliate disclosure</a>, and OpenCopack may earn a commission if you sign up through them.</p>
    <h2>No endorsement; trademarks</h2>
    <p>A listing is not an endorsement of the plant, and it does not mean the listed company endorses OpenCopack. Company names and marks appear only to identify those businesses and their publicly described services.</p>
    <h2>Corrections and removals</h2>
    <p>If you want a listing corrected or removed, use the <a href="../claim/">claim form</a> or email <a href="mailto:partners@opencopack.com">partners@opencopack.com</a>.</p>
    <p>See also our <a href="../terms/">terms of use</a> and <a href="../privacy/">privacy policy</a>.</p>
    """
    write(DIST / "sources" / "index.html", jinja.get_template("simple.html").render(
        title="Sources and disclaimer — OpenCopack",
        description="How OpenCopack listings are compiled, which official directories were used, and what we will not invent.",
        canonical=canon("sources/"),
        nav="about",
        root=root_prefix(1),
        body=sources_body,
    ))

    # Privacy, terms, and affiliate disclosure (legal pages).
    # last-updated dates follow the last content change on that page, not the build date.
    for page in (
        {
            "slug": "privacy",
            "template": "privacy.html",
            "title": "Privacy policy — OpenCopack",
            "description": "How OpenCopack handles information, including Cloudflare Web Analytics, email, and listing requests.",
            "legal_updated": "November 28, 2026",
        },
        {
            "slug": "terms",
            "template": "terms.html",
            "title": "Terms of use — OpenCopack",
            "description": "Terms for using the OpenCopack directory, including listing accuracy, trademarks, and affiliate links.",
            "legal_updated": "December 16, 2026",
        },
        {
            "slug": "disclosure",
            "template": "disclosure.html",
            "title": "Affiliate disclosure — OpenCopack",
            "description": "OpenCopack may earn a commission from affiliate links to ReciPal, ShipBob, NutritionFactLabel, NutriCalcPro, and Food Label Maker. Free co-packer listings are not paid placements; any paid placement is labeled.",
            "legal_updated": "December 16, 2026",
        },
    ):
        write(
            DIST / page["slug"] / "index.html",
            jinja.get_template(page["template"]).render(
                title=page["title"],
                description=page["description"],
                canonical=canon(f"{page['slug']}/"),
                nav="about",
                root=root_prefix(1),
                legal_updated=page["legal_updated"],
            ),
        )

    # Affiliate hop pages (not in the sitemap; noindex). A 4s meta-refresh
    # gives the Web Analytics beacon time to record the pageview as a click,
    # and gives the visitor time to read the affiliate disclosure.
    for hop in AFFILIATE_HOPS:
        write(
            DIST / "go" / hop["slug"] / "index.html",
            jinja.get_template("go.html").render(
                title=f"Continue to {hop['name']} — OpenCopack",
                description=hop["description"],
                canonical=canon(f"go/{hop['slug']}/"),
                nav="",
                root=root_prefix(2),
                partner_name=hop["name"],
                destination=hop["destination"],
            ),
        )

    # 404 page (GitHub Pages serves /404.html for unknown paths). Absolute root so it works at any depth.
    write(DIST / "404.html", jinja.get_template("simple.html").render(
        title="Page not found — OpenCopack",
        description="That page does not exist on OpenCopack.",
        canonical=canon("404.html"),
        nav="",
        root="/",
        extra_head='<meta name="robots" content="noindex">',
        body="""
        <p class="kicker">404</p>
        <h1>Page not found</h1>
        <p>There is no page at this address. Go to the <a href="/">directory</a>, browse by <a href="/states/">state</a> or <a href="/processes/">process</a>, or read the <a href="/guides/">guides</a>.</p>
        """,
    ))

    # Free tools and data report (informational).
    from tools_pages import build_tools
    tool_urls = build_tools(DIST, jinja, canon, root_prefix, write, listings, generated, categories_meta)

    # Advertise page (Verified + Featured). Payment buttons render only when
    # data/advertise.json has payments_enabled true AND real (non-TODO) links.
    adv_path = ROOT / "data" / "advertise.json"
    adv = json.loads(adv_path.read_text()) if adv_path.exists() else {}
    adv_links = [adv.get("payment_link_verified_featured", ""), adv.get("payment_link_category_state_sponsor", "")]
    payments_enabled = bool(adv.get("payments_enabled"))
    if payments_enabled and any((not u) or "TODO" in u or not u.startswith("https://") for u in adv_links):
        raise SystemExit("data/advertise.json: payments_enabled is true but a payment link is missing or still a TODO placeholder")
    write(DIST / "advertise" / "index.html", jinja.get_template("advertise.html").render(
        title="Featured listings for co-packers — OpenCopack",
        description="Optional, clearly labeled featured placement for co-packers listed on OpenCopack. Founding price $99 for 12 months. Free listings stay free.",
        canonical=canon("advertise/"),
        nav="",
        root=root_prefix(1),
        payments_enabled=payments_enabled,
        payment_link_verified_featured=adv_links[0],
        payment_link_category_state_sponsor=adv_links[1],
        gsc_impressions="2,654",
        gsc_clicks="19",
    ))

    # robots + sitemap
    write(DIST / "robots.txt", f"User-agent: *\nAllow: /\nDisallow: /go/\nDisallow: /admin/\nSitemap: {canon('sitemap.xml')}\n")
    # /admin/ only forwards to the password-protected admin on the claims Worker. No data here; not linked or in the sitemap.
    write(DIST / "admin" / "index.html", '<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="robots" content="noindex,nofollow">'
          '<meta http-equiv="refresh" content="0;url=https://api.opencopack.com/admin/correspondence"><title>OpenCopack admin</title></head>'
          '<body><p><a href="https://api.opencopack.com/admin/correspondence" rel="nofollow">Continue to the admin sign-in</a></p></body></html>\n')
    (DIST / ".nojekyll").write_text("")
    write(DIST / "CNAME", "opencopack.com")
    # lastmod is the date the page's content last changed, not the build date.
    newest_guide = max((g.get("updated") or g.get("date") or generated for g in guides), default=generated)
    checked = link_checks.get("checked") or generated
    urls = [("", max(checked, newest_guide))]
    urls += [(f"plants/{p['slug']}/", checked if p["slug"] in link_status else generated) for p in listings]
    urls += [("states/", generated), ("processes/", generated), ("guides/", newest_guide),
             ("about/", "2026-11-28"), ("claim/", "2026-11-28"), ("contact/", "2026-12-05"),
             ("sources/", checked), ("advertise/", "2026-12-16"),
             ("privacy/", "2026-11-28"), ("terms/", "2026-11-28"), ("disclosure/", "2026-12-05")]
    urls += [(u, generated) for u in tool_urls]
    urls += [(f"states/{a.lower()}/", generated) for a in state_abbrs]
    urls += [(f"processes/{c['slug']}/", generated) for c in categories_meta]
    urls += [(f"guides/{g['slug']}/", g.get("updated") or g.get("date") or generated) for g in guides]
    sm = ['<?xml version="1.0" encoding="UTF-8"?>', '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">']
    for u, lm in urls:
        sm.append(f"  <url><loc>{canon(u)}</loc><lastmod>{lm}</lastmod></url>")
    sm.append("</urlset>")
    write(DIST / "sitemap.xml", "\n".join(sm) + "\n")

    # copy data for transparency
    shutil.copy(ROOT / "data" / "copackers.json", DIST / "copackers.json")

    # Affiliate-link guard: every /go/ link must be rel="sponsored nofollow" or the build fails.
    import re as _re
    bad = []
    for f in DIST.rglob("*.html"):
        for tag in _re.findall(r'<a\b[^>]*href="[^"]*go/[^"]*"[^>]*>', f.read_text()):
            m = _re.search(r'rel="([^"]*)"', tag)
            rels = set((m.group(1) if m else "").split())
            if not {"sponsored", "nofollow"} <= rels:
                bad.append(f"{f.relative_to(DIST)}: {tag}")
    if bad:
        raise SystemExit("Affiliate links missing rel=sponsored nofollow:\n" + "\n".join(bad))

    published_guides = [g["slug"] for g in guides]
    (ROOT / "logs").mkdir(exist_ok=True)
    print(f"Built {len(list(DIST.rglob('index.html')))} HTML pages into {DIST}")
    print(f"Listings: {len(listings)}; guides: {published_guides}; states: {len(state_abbrs)}")


if __name__ == "__main__":
    build()
