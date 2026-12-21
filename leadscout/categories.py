"""Business categories: OSM tags, search words, demand weight and software ideas.

`weight` (0-20) is a rough estimate of how much a business type needs and pays for
software (appointment-driven, high ticket, competitive). It is NOT real search-volume data.
"""

import re

CATEGORIES = {
    "dentist": {
        "tags": [("amenity", "dentist"), ("healthcare", "dentist")],
        "words": ["dental", "dentist", "teeth", "tooth"],
        "weight": 20,
        "software": ["Online appointment booking + WhatsApp reminders", "Patient records & treatment-plan app", "Website with Google reviews widget"],
    },
    "clinic": {
        "tags": [("amenity", "clinic"), ("amenity", "doctors"), ("healthcare", "clinic"), ("healthcare", "doctor")],
        "words": ["clinic", "doctor", "physician", "skin", "derma", "physio"],
        "weight": 18,
        "software": ["Appointment booking + token queue display", "Patient records & e-prescriptions", "Clinic website with doctor profiles"],
    },
    "hospital": {
        "tags": [("amenity", "hospital"), ("healthcare", "hospital")],
        "words": ["hospital", "nursing home"],
        "weight": 14,
        "software": ["OPD booking & queue system", "Lab report portal for patients"],
    },
    "pharmacy": {
        "tags": [("amenity", "pharmacy"), ("healthcare", "pharmacy"), ("shop", "chemist")],
        "words": ["pharmacy", "medical store", "chemist"],
        "weight": 10,
        "software": ["WhatsApp ordering + home delivery", "Inventory & expiry tracker"],
    },
    "cafe": {
        "tags": [("amenity", "cafe")],
        "words": ["cafe", "coffee"],
        "weight": 14,
        "software": ["QR menu + table ordering", "Loyalty & offers app on WhatsApp", "Instagram-ready website"],
    },
    "restaurant": {
        "tags": [("amenity", "restaurant"), ("amenity", "fast_food")],
        "words": ["restaurant", "food", "dhaba", "fast food", "pizza", "biryani"],
        "weight": 14,
        "software": ["QR menu + direct online ordering (no Zomato commission)", "Table reservation system", "Kitchen order display"],
    },
    "gym": {
        "tags": [("leisure", "fitness_centre"), ("leisure", "sports_centre")],
        "words": ["gym", "fitness", "crossfit", "yoga"],
        "weight": 18,
        "software": ["Membership & fee-renewal app with WhatsApp reminders", "Attendance via QR check-in", "Diet & workout plan app"],
    },
    "salon": {
        "tags": [("shop", "hairdresser"), ("shop", "beauty"), ("leisure", "spa")],
        "words": ["salon", "parlour", "parlor", "spa", "beauty", "hair"],
        "weight": 16,
        "software": ["Online slot booking + reminders", "Client history & packages app", "Website with service menu"],
    },
    "school": {
        "tags": [("amenity", "school"), ("amenity", "kindergarten")],
        "words": ["school", "kindergarten", "play school"],
        "weight": 15,
        "software": ["Fee collection & parent app", "Attendance + homework notifications"],
    },
    "coaching": {
        "tags": [("amenity", "prep_school"), ("amenity", "training"), ("office", "educational_institution")],
        "words": ["coaching", "classes", "tuition", "academy", "institute"],
        "weight": 18,
        "software": ["Student portal with tests & results", "Lead capture website + fee tracking", "Online classes app"],
    },
    "hotel": {
        "tags": [("tourism", "hotel"), ("tourism", "guest_house")],
        "words": ["hotel", "guest house", "lodge", "resort"],
        "weight": 15,
        "software": ["Direct booking website (save OTA commission)", "Front-desk & room management"],
    },
    "real_estate": {
        "tags": [("office", "estate_agent")],
        "words": ["real estate", "property", "estate agent", "builder"],
        "weight": 17,
        "software": ["Property listing website + lead CRM", "WhatsApp lead follow-up automation"],
    },
    "bakery": {
        "tags": [("shop", "bakery"), ("shop", "pastry"), ("shop", "confectionery")],
        "words": ["bakery", "cake", "sweets", "mithai"],
        "weight": 12,
        "software": ["Custom-cake ordering website", "WhatsApp catalogue & orders"],
    },
    "clothing": {
        "tags": [("shop", "clothes"), ("shop", "boutique"), ("shop", "tailor")],
        "words": ["clothes", "boutique", "fashion", "tailor", "garment"],
        "weight": 11,
        "software": ["Online store / catalogue", "Billing & inventory"],
    },
    "electronics": {
        "tags": [("shop", "electronics"), ("shop", "mobile_phone"), ("shop", "computer")],
        "words": ["electronics", "mobile shop", "computer"],
        "weight": 9,
        "software": ["Repair job tracker with SMS status", "Billing & inventory"],
    },
    "car_service": {
        "tags": [("shop", "car_repair"), ("shop", "car"), ("shop", "motorcycle")],
        "words": ["car service", "garage", "car repair", "showroom", "bike"],
        "weight": 12,
        "software": ["Service booking + reminder system", "Job card & billing app"],
    },
    "jewellery": {
        "tags": [("shop", "jewelry")],
        "words": ["jewellery", "jewelry", "jeweller"],
        "weight": 12,
        "software": ["Catalogue website", "Gold-savings scheme tracker"],
    },
    "optician": {
        "tags": [("shop", "optician"), ("healthcare", "optometrist")],
        "words": ["optician", "optical", "eye"],
        "weight": 12,
        "software": ["Eye-test booking + reminders", "Customer prescription records"],
    },
    "vet": {
        "tags": [("amenity", "veterinary")],
        "words": ["vet", "veterinary", "pet clinic"],
        "weight": 15,
        "software": ["Pet appointment & vaccination reminders"],
    },
    "lawyer": {
        "tags": [("office", "lawyer")],
        "words": ["lawyer", "advocate", "legal"],
        "weight": 13,
        "software": ["Case tracker & client portal", "Professional website"],
    },
    "accountant": {
        "tags": [("office", "accountant"), ("office", "tax_advisor")],
        "words": ["ca", "chartered accountant", "accountant", "tax"],
        "weight": 13,
        "software": ["Client document portal", "GST/ITR deadline reminder system"],
    },
    "supermarket": {
        "tags": [("shop", "supermarket"), ("shop", "convenience"), ("shop", "greengrocer")],
        "words": ["supermarket", "grocery", "kirana", "mart"],
        "weight": 10,
        "software": ["WhatsApp ordering + delivery", "Billing & inventory"],
    },
}


def match_category(text: str) -> list[str]:
    """Return category keys whose words appear in the text (fallback when AI is off)."""
    t = text.lower()
    hits = []
    for key, c in CATEGORIES.items():
        words = c["words"] + [key.replace("_", " ")]
        # whole-word start match; allow plural/suffix ("clinics", "gyms")
        if any(re.search(rf"\b{re.escape(w)}(s|es)?\b", t) for w in words):
            hits.append(key)
    return hits
