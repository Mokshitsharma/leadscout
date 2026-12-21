"""Find businesses with OpenStreetMap: Nominatim (geocoding) + Overpass (places).

Both are free public APIs. Fair-use rules respected: one Nominatim request per second,
an identifying User-Agent, and a mirror fallback for Overpass when one server is busy.
"""

import re
import time

import requests

from .categories import CATEGORIES, match_category

UA = {"User-Agent": "leadscout/0.1 (local lead research tool)"}
NOMINATIM = "https://nominatim.openstreetmap.org"
OVERPASS = [
    "https://overpass-api.de/api/interpreter",
    "https://overpass.private.coffee/api/interpreter",
    "https://overpass.kumi.systems/api/interpreter",
    "https://maps.mail.ru/osm/tools/overpass/api/interpreter",
]

_last_nominatim = 0.0


def _nominatim(path: str, params: dict) -> dict | list:
    global _last_nominatim
    wait = 1.1 - (time.time() - _last_nominatim)
    if wait > 0:
        time.sleep(wait)
    _last_nominatim = time.time()
    r = requests.get(f"{NOMINATIM}/{path}", params={**params, "format": "json"}, headers=UA, timeout=30)
    r.raise_for_status()
    return r.json()


def geocode(place: str) -> tuple[float, float, str]:
    res = _nominatim("search", {"q": place, "limit": 8, "countrycodes": "in"}) or _nominatim("search", {"q": place, "limit": 8})
    if not res:
        raise ValueError(f"Place not found: {place}")
    # "Vijay Nagar, Indore" first returns a park named "Vijay Nagar Udhyaan" elsewhere: prefer real places
    rank = {"place": 0, "boundary": 1, "highway": 2}
    best = min(enumerate(res), key=lambda ix: (rank.get(ix[1].get("class"), 3), ix[0]))[1]
    return float(best["lat"]), float(best["lon"]), best["display_name"]


def reverse(lat: float, lon: float) -> dict:
    """Area + pincode for a point."""
    data = _nominatim("reverse", {"lat": lat, "lon": lon, "zoom": 17, "addressdetails": 1})
    a = data.get("address", {}) if isinstance(data, dict) else {}
    area = next((a[k] for k in ("suburb", "neighbourhood", "residential", "quarter", "city_district", "village") if a.get(k)), "")
    return {"area": area, "pincode": a.get("postcode", ""), "city": a.get("city") or a.get("town") or a.get("state_district", "")}


def build_query(categories: list[str], lat: float, lon: float, radius_m: int, name_words: list[str] | None = None) -> str:
    parts = []
    for cat in categories:
        for k, v in CATEGORIES[cat]["tags"]:
            parts.append(f'nwr["{k}"="{v}"](around:{radius_m},{lat},{lon});')
        # many places are mis-tagged: also match category words in the name, on business-type objects only
        words = "|".join(re.escape(w) for w in CATEGORIES[cat]["words"] if len(w) > 3 or w == "gym")
        if words:
            for key in ("amenity", "shop", "leisure", "office", "healthcare"):
                parts.append(f'nwr["{key}"]["name"~"{words}",i](around:{radius_m},{lat},{lon});')
    for w in name_words or []:
        w = re.sub(r'[^\w\s-]', "", w).strip()
        if w:
            parts.append(f'nwr["name"~"{w}",i](around:{radius_m},{lat},{lon});')
    return f"[out:json][timeout:90];({''.join(parts)});out center tags;"


def run_overpass(query: str, rounds: int = 4, log=None) -> list[dict]:
    """Public servers get busy: try every mirror, then back off (5, 10, 20 s...) and try again."""
    last = None
    for rnd in range(rounds):
        for url in OVERPASS:
            try:
                r = requests.post(url, data={"data": query}, headers=UA, timeout=150)
                if r.status_code == 200 and "json" in r.headers.get("content-type", ""):
                    data = r.json()
                    remark = data.get("remark") or ""
                    if "error" not in remark.lower():  # a timed-out query returns 200 + an error remark
                        return data["elements"]
                    last = f"{url.split('/')[2]}: {remark[:100]}"
                    continue
                last = f"{url.split('/')[2]}: HTTP {r.status_code} {r.text[:80]!r}"
            except (requests.RequestException, ValueError, KeyError) as e:
                last = f"{url.split('/')[2]}: {e}"
        if rnd < rounds - 1:
            wait = 5 * 2 ** rnd
            if log:
                log(f"OSM servers busy, retrying in {wait} s...")
            time.sleep(wait)
    raise RuntimeError(f"OpenStreetMap servers are busy right now, try again in a few minutes. Last error: {last}")


def _first(tags: dict, *keys: str) -> str:
    for k in keys:
        if tags.get(k):
            return tags[k].strip()
    return ""


def _phones(tags: dict) -> str:
    raw = ";".join(tags[k] for k in ("phone", "contact:phone", "mobile", "contact:mobile", "phone:mobile") if tags.get(k))
    seen = []
    for p in re.split(r"[;,/]", raw):
        p = re.sub(r"[^\d+]", "", p)
        digits = re.sub(r"\D", "", p)
        # 10+ digits (mobile or STD+landline); drop junk like 100000000 / 9999999999
        if len(digits) >= 10 and len(set(digits[-10:])) > 2 and p not in seen:
            seen.append(p)
    return ", ".join(seen)


def category_of(tags: dict, wanted: list[str]) -> str:
    for cat in wanted:
        if any(tags.get(k) == v for k, v in CATEGORIES[cat]["tags"]):
            return cat
    for cat, c in CATEGORIES.items():
        if any(tags.get(k) == v for k, v in c["tags"]):
            return cat
    by_name = match_category(tags.get("name", ""))
    return by_name[0] if by_name else "other"


def to_lead(el: dict, wanted: list[str], city: str) -> dict | None:
    tags = el.get("tags", {})
    name = _first(tags, "name", "name:en", "brand")
    if not name:
        return None
    lat = el.get("lat") or el.get("center", {}).get("lat")
    lon = el.get("lon") or el.get("center", {}).get("lon")
    street = ", ".join(x for x in (_first(tags, "addr:housenumber"), _first(tags, "addr:housename"), _first(tags, "addr:street")) if x)
    area = _first(tags, "addr:suburb", "addr:neighbourhood", "addr:district", "addr:place")
    city_t = _first(tags, "addr:city") or city
    address = _first(tags, "addr:full") or ", ".join(x for x in (street, area, city_t) if x)
    website = _first(tags, "website", "contact:website", "url")
    if website and not website.startswith("http"):
        website = "http://" + website
    return {
        "osm_id": f"{el['type']}/{el['id']}",
        "name": name,
        "category": category_of(tags, wanted),
        "phone": _phones(tags),
        "email": _first(tags, "email", "contact:email").lower(),
        "website": website,
        "address": address,
        "area": area,
        "pincode": _first(tags, "addr:postcode"),
        "city": city_t,
        "lat": lat,
        "lon": lon,
        "opening_hours": _first(tags, "opening_hours"),
        "socials": ", ".join(x for x in (_first(tags, "contact:instagram"), _first(tags, "contact:facebook")) if x),
        "street": _first(tags, "addr:street"),
        "is_chain": int(bool(tags.get("brand") or tags.get("brand:wikidata"))),
        "maps_link": f"https://www.google.com/maps/search/?api=1&query={lat},{lon}" if lat else "",
    }


def find_businesses(categories: list[str], place: str, radius_km: float, name_words: list[str] | None = None, log=None) -> tuple[list[dict], str]:
    lat, lon, display = geocode(place)
    city = place.split(",")[0].strip().title()
    els = run_overpass(build_query(categories, lat, lon, int(radius_km * 1000), name_words), log=log)
    leads, seen = [], set()
    for el in els:
        lead = to_lead(el, categories, city)
        if lead and lead["osm_id"] not in seen:
            seen.add(lead["osm_id"])
            leads.append(lead)
    return leads, display
