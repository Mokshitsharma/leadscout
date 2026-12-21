"""Search -> OSM places -> website crawl -> area/pincode fill -> score -> save."""

from . import ai, db, osm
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


def fill_area(con, leads: list[dict], limit: int = 300, progress=None) -> None:
    todo = [l for l in leads if (not l.get("area") or not l.get("pincode")) and l.get("lat")][:limit]
    for i, lead in enumerate(todo, 1):
        key = f"{round(lead['lat'], 3)},{round(lead['lon'], 3)}"  # ~100 m cell, shared by neighbours
        hit = db.geo_get(con, key)
        if not hit:
            try:
                r = osm.reverse(lead["lat"], lead["lon"])
                hit = {"area": r["area"], "pincode": r["pincode"]}
                db.geo_put(con, key, hit["area"], hit["pincode"])
            except Exception:
                hit = {"area": "", "pincode": ""}
        lead["area"] = lead.get("area") or hit["area"]
        lead["pincode"] = lead.get("pincode") or hit["pincode"]
        if lead["area"] and lead["area"] not in (lead.get("address") or ""):
            lead["address"] = ", ".join(x for x in (lead.get("address"), lead["area"]) if x)
        if progress:
            progress(i, len(todo))


def run_search(con, plan: dict, search_label: str, crawl: bool = True, fill: bool = True, log=print) -> list[dict]:
    log(f"Finding {', '.join(plan['categories'] or plan['name_words'])} within {plan['radius_km']:.0f} km of {plan['place']}...")
    leads, display = osm.find_businesses(plan["categories"], plan["place"], plan["radius_km"], plan["name_words"])
    log(f"Found {len(leads)} businesses around {display}.")
    if crawl:
        n = sum(1 for l in leads if l.get("website"))
        log(f"Reading {n} business websites for email/phone...")
        enrich_leads(leads)
    if fill:
        log("Filling missing area and pincode (1 lookup per second, cached)...")
        fill_area(con, leads)
    for lead in leads:
        lead["score"], lead["temperature"], lead["score_reasons"] = score_lead(lead)
        lead["software"] = default_software(lead)
    db.upsert_leads(con, leads, search_label)
    log(f"Saved {len(leads)} leads.")
    return leads
