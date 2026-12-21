"""Search -> OSM places -> website crawl -> area/pincode fill -> score -> save."""

from . import ai, db, geo, osm
from .categories import match_category
from .enrich import enrich_leads
from .scoring import default_software, score_lead


def plan_search(text: str, default_place: str = "Indore, Madhya Pradesh, India", radius_km: float = 10) -> dict:
    """Use Gemini to read the search; fall back to keyword matching when AI is off or fails."""
    if ai.available():
        try:
            p = ai.parse_search(text)
            if p["categories"] or p["name_words"]:
                p["place"] = p["place"] or default_place
                return p
        except Exception:
            pass
    low = text.lower()
    place = default_place
    for sep in (" near ", " in ", " around "):
        if sep in f" {low} ":
            place = low.split(sep.strip(), 1)[1].strip(" ,.") or default_place
    cats = match_category(text)
    return {"categories": cats, "place": place, "radius_km": radius_km, "name_words": [] if cats else [text.split(" near ")[0].strip()]}


def _reverse_cached(con, lead) -> dict:
    key = f"{round(lead['lat'], 3)},{round(lead['lon'], 3)}"  # ~100 m cell, shared by neighbours
    hit = db.geo_get(con, key)
    if not hit:
        try:
            r = osm.reverse(lead["lat"], lead["lon"])
            hit = {"area": r["area"], "pincode": r["pincode"]}
            db.geo_put(con, key, hit["area"], hit["pincode"])
        except Exception:
            hit = {"area": "", "pincode": ""}
    return hit


def _pin_cached(con, area: str, city: str) -> str:
    key = f"pin:{area.lower()}|{city.lower()}"
    hit = db.geo_get(con, key)
    if hit is None:
        pin = geo.pincode_for_area(area, city)
        db.geo_put(con, key, area, pin)
        return pin
    return hit["pincode"]


def fill_area(con, leads: list[dict], limit: int = 400, progress=None) -> None:
    """1) locality from the address text, 2) pincode from India Post by locality,
    3) Nominatim reverse lookup only for what is still missing (1 request/second)."""
    for lead in leads:
        if (lead.get("area") or "").strip().lower() in ((lead.get("city") or "").lower(), "india"):
            lead["area"] = ""  # "Indore" is not an area
        if not lead.get("area"):
            lead["area"] = geo.locality_from(lead.get("street") or lead.get("address", ""), lead.get("city", ""))
    todo = [l for l in leads if (not l.get("area") or not l.get("pincode")) and l.get("lat")][:limit]
    for i, lead in enumerate(todo, 1):
        if lead.get("area") and not lead.get("pincode"):
            lead["pincode"] = _pin_cached(con, lead["area"], lead.get("city", ""))
        if not lead.get("area") or not lead.get("pincode"):
            hit = _reverse_cached(con, lead)
            generic = not hit["area"] or hit["area"].lower().endswith(" city") or hit["area"].lower() == (lead.get("city") or "").lower()
            if not lead.get("area") and not generic:
                lead["area"] = hit["area"]
            if not lead.get("pincode") and lead.get("area") and lead["area"] != hit["area"]:
                lead["pincode"] = _pin_cached(con, lead["area"], lead.get("city", ""))
            if not lead.get("pincode") and not generic:
                lead["pincode"] = hit["pincode"]  # Nominatim postcode, only when it resolved a real locality
        if lead.get("area") and lead["area"].lower() not in (lead.get("address") or "").lower():
            lead["address"] = ", ".join(x for x in (lead.get("address"), lead["area"]) if x)
        if progress:
            progress(i, len(todo))


def run_search(con, plan: dict, search_label: str, crawl: bool = True, fill: bool = True, log=print,
               top: int | None = None) -> list[dict]:
    """top: only fill area/pincode for the best `top` leads (faster when you need e.g. 20)."""
    log(f"Finding {', '.join(plan['categories'] or plan['name_words'])} within {plan['radius_km']:.0f} km of {plan['place']}...")
    leads, display = osm.find_businesses(plan["categories"], plan["place"], plan["radius_km"], plan["name_words"], log=log)
    log(f"Found {len(leads)} businesses around {display}.")
    if crawl:
        n = sum(1 for l in leads if l.get("website"))
        log(f"Reading {n} business websites for email/phone...")
        enrich_leads(leads)
    for lead in leads:
        lead["score"], lead["temperature"], lead["score_reasons"] = score_lead(lead)
        lead["software"] = default_software(lead)
    leads.sort(key=lambda l: (-l["score"], l["name"]))
    if fill:
        log("Filling missing area and pincode (1 lookup per second, cached)...")
        fill_area(con, leads[:top] if top else leads)
    db.upsert_leads(con, leads, search_label)
    log(f"Saved {len(leads)} leads.")
    return leads
