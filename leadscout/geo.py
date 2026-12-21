"""Area and pincode: locality from the address text, pincode from the India Post API by area name."""

import re

import requests

AREA_WORDS = ["nagar", "colony", "vihar", "puri", "pura", "ganj", "bagh", "enclave", "township", "layout", "extension",
              "bazaar", "bazar", "market", "sector", "scheme", "chowk", "square", "road", "marg"]
SKIP_PREFIX = re.compile(r"^(opp\.?|opposite|near|behind|bh\.?|in front|beside|next to|above|below)\b", re.I)


def locality_from(text: str, city: str = "") -> str:
    """'Scheme No. 54, Vijay Nagar, Indore' -> 'Vijay Nagar'. Prefers nagar/colony words over roads."""
    if not text:
        return ""
    best, best_rank = "", len(AREA_WORDS)
    for part in re.split(r"[,;/]", text):
        p = re.sub(r"\s+", " ", part).strip(" .-")
        low = p.lower()
        if not p or SKIP_PREFIX.match(p) or low in (city.lower(), "india", "madhya pradesh") or re.fullmatch(r"\d{6}", p):
            continue
        for rank, w in enumerate(AREA_WORDS):
            if re.search(rf"\b{w}\b", low) and rank < best_rank:
                best, best_rank = p, rank
                break
    if not best:
        return ""
    best = re.sub(rf"\b{re.escape(city)}\b", "", best, flags=re.I).strip(" ,") if city else best
    return " ".join(w if w.isupper() and len(w) <= 3 else w.capitalize() for w in best.split())


_session = requests.Session()
_session.headers["User-Agent"] = "Mozilla/5.0 (compatible; leadscout/0.1)"


def pincode_for_area(area: str, city: str) -> str:
    """Look up post offices named like the area; keep only ones in the same district."""
    name = re.sub(r"\b(extension|ext|main|road|scheme no\.?\s*\d+)\b", "", area, flags=re.I).strip()
    if len(name) < 3:
        return ""
    try:
        data = _session.get(f"https://api.postalpincode.in/postoffice/{name}", timeout=15).json()[0]
    except (requests.RequestException, ValueError, IndexError, KeyError):
        return ""
    city_l = city.lower().split(",")[0].strip()
    pins = [p["Pincode"] for p in (data.get("PostOffice") or []) if city_l and city_l in (p.get("District", "") + " " + p.get("Block", "")).lower()]
    return max(set(pins), key=pins.count) if pins else ""
