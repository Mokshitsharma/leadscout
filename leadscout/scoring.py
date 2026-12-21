"""Rule-based lead score (0-100): how reachable the lead is and how big its digital gap is.

Signals come only from the data we have (OSM + the business's own website). There is no
search-volume data; category demand is an estimate (see categories.py).
"""

from .categories import CATEGORIES


def score_lead(lead: dict) -> tuple[int, str, str]:
    s, why = 0, []
    if lead.get("phone"):
        s += 25
        why.append("phone listed (+25)")
    if lead.get("email"):
        s += 15
        why.append("email found (+15)")
    if not lead.get("website"):
        s += 20
        why.append("no website: easy first pitch (+20)")
        if lead.get("socials"):
            s += 5
            why.append("on social media but no site (+5)")
    elif lead.get("site_ok") == 0:
        s += 15
        why.append("website not loading (+15)")
    else:
        s += 5
        why.append("has website: pitch automation (+5)")
    w = CATEGORIES.get(lead.get("category", ""), {}).get("weight", 8)
    s += w
    why.append(f"category demand (+{w})")
    if lead.get("opening_hours"):
        s += 5
        why.append("active listing with hours (+5)")
    if lead.get("is_chain"):
        s -= 25
        why.append("chain/brand: head office decides (-25)")
    s = max(0, min(100, s))
    label = "Hot" if s >= 75 else "Warm" if s >= 50 else "Cold"
    return s, label, "; ".join(why)


def default_software(lead: dict) -> str:
    ideas = CATEGORIES.get(lead.get("category", ""), {}).get("software", ["Business website + WhatsApp enquiry automation"])
    if not lead.get("website"):
        first = ideas[0] if ideas[0][:2].isupper() else ideas[0][0].lower() + ideas[0][1:]  # keep "QR", "OPD"
        return "Website + " + first
    return ideas[0]
