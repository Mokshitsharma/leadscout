import os
import tempfile

import pytest

from leadscout import db
from leadscout.categories import match_category
from leadscout.enrich import extract
from leadscout.osm import build_query, to_lead
from leadscout.scoring import score_lead


def test_match_category():
    assert match_category("dental clinics near indore") == ["dentist", "clinic"]
    assert match_category("gyms in vijay nagar") == ["gym"]
    assert "accountant" not in match_category("cafes near palasia")
    assert "cafe" in match_category("cafes near palasia")


def test_build_query_has_tags_and_radius():
    q = build_query(["gym"], 22.7, 75.8, 5000, None)
    assert '"leisure"="fitness_centre"' in q and "around:5000,22.7,75.8" in q


def test_to_lead_parses_osm_tags():
    el = {"type": "node", "id": 1, "lat": 22.7, "lon": 75.8,
          "tags": {"amenity": "dentist", "name": "Smile Dental", "phone": "+91 98260 12345; 0731-2345678",
                   "addr:street": "AB Road", "addr:postcode": "452010", "website": "smile.in"}}
    lead = to_lead(el, ["dentist"], "Indore")
    assert lead["category"] == "dentist"
    assert lead["phone"] == "+919826012345, 07312345678"
    assert lead["pincode"] == "452010" and lead["website"] == "http://smile.in"
    assert to_lead({"type": "node", "id": 2, "tags": {}}, [], "x") is None


def test_extract_emails_phones():
    html = """<a href="mailto:info@smile.in">mail</a><a href="/contact-us">Contact</a>
    <p>Call 98260 12345 or write hello@smile.in. logo@2x.png test@example.com</p>"""
    r = extract(html, "http://smile.in/")
    assert r["emails"] == {"info@smile.in", "hello@smile.in"}
    assert "9826012345" in r["phones"]
    assert r["links"] == ["http://smile.in/contact-us"]


def test_score_order():
    hot, label, _ = score_lead({"phone": "1", "email": "a@b.c", "website": "", "category": "dentist", "opening_hours": "x"})
    cold, label2, _ = score_lead({"category": "supermarket", "website": "http://x", "site_ok": 1, "is_chain": 1})
    assert hot > cold and label == "Hot" and label2 == "Cold"


@pytest.mark.parametrize("bad", ["DELETE FROM leads", "select 1; drop table leads", "PRAGMA table_info(leads)",
                                 "update leads set name='x'", "ATTACH 'x' AS y"])
def test_sql_guard_blocks_writes(bad):
    with pytest.raises(ValueError):
        db.check_select(bad)


def test_readonly_runner_and_upsert():
    path = os.path.join(tempfile.mkdtemp(), "t.db")
    con = db.connect(path)
    db.upsert_leads(con, [{"osm_id": "node/1", "name": "A", "category": "gym", "email": "a@x.in", "score": 70}], "s")
    db.upsert_leads(con, [{"osm_id": "node/1", "name": "A", "category": "gym", "email": "", "score": 75}], "s")
    con.close()
    cols, rows = db.run_readonly("```sql\nSELECT name, email, score FROM leads;\n```", path)
    assert rows == [("A", "a@x.in", 75)]  # blank email did not wipe the old one


def test_locality_from_address_text():
    from leadscout.geo import locality_from
    assert locality_from("Scheme No. 54, Vijay Nagar", "Indore") == "Vijay Nagar"
    assert locality_from("Opp Bhandari Hospital", "Indore") == ""
    assert locality_from("Usha Nagar Extension,Indore", "Indore") == "Usha Nagar Extension"
    assert locality_from("MG road,khajuri bazaar", "Indore") == "Khajuri Bazaar"


def test_chat_fallback_route_without_ai(monkeypatch):
    from leadscout import chat
    monkeypatch.setattr(chat.ai, "available", lambda: False)
    r = chat._fallback_route("find 20 cafes near Vijay Nagar Indore")
    assert r["action"] == "find" and r["limit"] == 20 and r["categories"] == ["cafe"]
    assert "vijay nagar indore" in r["place"]
    assert chat._fallback_route("hello")["action"] == "chat"


def test_junk_phone_dropped():
    from leadscout.osm import _phones
    assert _phones({"phone": "100000000"}) == ""
    assert _phones({"phone": "9999999999; +91 7879903261"}) == "+917879903261"
