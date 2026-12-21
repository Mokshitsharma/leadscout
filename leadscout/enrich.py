"""Read a business's own website with requests + BeautifulSoup to find emails, phones and socials.

At most 3 pages per site (home + one contact page + one about page), one site at a time per
worker, short timeouts. No search engines or directories are scraped.
"""

import re
from concurrent.futures import ThreadPoolExecutor
from urllib.parse import urljoin, urlparse

import requests
from bs4 import BeautifulSoup

HEADERS = {"User-Agent": "Mozilla/5.0 (compatible; leadscout/0.1)"}
EMAIL_RE = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
PHONE_RE = re.compile(r"(?:\+91[\s-]?|0)?[6-9]\d{4}[\s-]?\d{5}\b")
BAD_EMAIL = re.compile(r"(example\.|sentry|wixpress|domain\.com|email\.com|yourname|\.(png|jpe?g|gif|webp|svg)$)", re.I)
CONTACT_HINT = re.compile(r"contact|about|reach|get-in-touch", re.I)


def _get(url: str) -> str:
    try:
        r = requests.get(url, headers=HEADERS, timeout=10, allow_redirects=True)
        if r.ok and "text/html" in r.headers.get("content-type", "text/html"):
            return r.text
    except requests.RequestException:
        pass
    return ""


def extract(html: str, base: str) -> dict:
    soup = BeautifulSoup(html, "html.parser")
    emails, phones, socials, links = set(), set(), set(), []
    for a in soup.find_all("a", href=True):
        href = a["href"].strip()
        low = href.lower()
        if low.startswith("mailto:"):
            emails.add(href[7:].split("?")[0].strip().lower())
        elif low.startswith("tel:"):
            phones.add(re.sub(r"[^\d+]", "", href[4:]))
        elif any(s in low for s in ("instagram.com/", "facebook.com/", "linkedin.com/")):
            socials.add(href.split("?")[0])
        elif CONTACT_HINT.search(low + " " + a.get_text(" ", strip=True)):
            full = urljoin(base, href)
            if urlparse(full).netloc == urlparse(base).netloc:
                links.append(full)
    text = soup.get_text(" ", strip=True)
    emails |= {e.lower() for e in EMAIL_RE.findall(text)}
    phones |= {re.sub(r"[\s-]", "", p) for p in PHONE_RE.findall(text)}
    emails = {e.strip(".") for e in emails if not BAD_EMAIL.search(e)}
    return {"emails": emails, "phones": {p for p in phones if len(re.sub(r"\D", "", p)) >= 10}, "socials": socials, "links": links}


def enrich_site(url: str) -> dict:
    out = {"emails": set(), "phones": set(), "socials": set(), "site_ok": 0}
    html = _get(url)
    if not html:
        return out
    out["site_ok"] = 1
    found = extract(html, url)
    pages = list(dict.fromkeys(found["links"]))[:2]
    for key in ("emails", "phones", "socials"):
        out[key] |= found[key]
    for page in pages:
        if out["emails"]:
            break
        sub = extract(_get(page), page) if page else None
        if sub:
            for key in ("emails", "phones", "socials"):
                out[key] |= sub[key]
    return out


def enrich_leads(leads: list[dict], workers: int = 8, progress=None) -> list[dict]:
    todo = [l for l in leads if l.get("website")]
    done = 0

    def work(lead):
        return lead, enrich_site(lead["website"])

    with ThreadPoolExecutor(max_workers=workers) as pool:
        for lead, res in pool.map(work, todo):
            done += 1
            if progress:
                progress(done, len(todo))
            if res["emails"] and not lead.get("email"):
                lead["email"] = ", ".join(sorted(res["emails"])[:3])
            if res["phones"]:
                have = [p for p in (lead.get("phone") or "").split(", ") if p]
                lead["phone"] = ", ".join(list(dict.fromkeys(have + sorted(res["phones"])))[:4])
            if res["socials"]:
                have = [s for s in (lead.get("socials") or "").split(", ") if s]
                lead["socials"] = ", ".join(list(dict.fromkeys(have + sorted(res["socials"])))[:4])
            lead["site_ok"] = res["site_ok"]
    return leads
