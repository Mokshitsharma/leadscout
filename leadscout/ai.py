"""Gemini (free tier) for: parsing the search, text-to-SQL, and per-lead pitch + call script + email."""

import json
import os
import time

from .categories import CATEGORIES
from .db import SCHEMA_FOR_AI

MODELS = [m.strip() for m in os.environ.get("GEMINI_MODELS", "gemini-3.5-flash-lite,gemini-3.5-flash,gemini-3.1-flash-lite").split(",") if m.strip()]

_client = None


def api_key() -> str:
    return os.environ.get("GEMINI_API_KEY") or os.environ.get("GOOGLE_API_KEY") or ""


def available() -> bool:
    return bool(api_key())


def _get_client():
    global _client
    if _client is None:
        from google import genai
        _client = genai.Client(api_key=api_key())
    return _client


def generate(prompt: str, as_json: bool = False) -> str:
    """Try each model; retry busy (503) / rate-limited (429) answers with backoff."""
    from google.genai import types
    cfg = types.GenerateContentConfig(temperature=0.3, response_mime_type="application/json" if as_json else "text/plain")
    last = None
    for attempt in range(3):
        for model in MODELS:
            try:
                return _get_client().models.generate_content(model=model, contents=prompt, config=cfg).text
            except Exception as e:  # SDK raises several error types
                last = e
                msg = str(e)
                if not any(c in msg for c in ("503", "429", "UNAVAILABLE", "RESOURCE_EXHAUSTED", "404", "NOT_FOUND")):
                    raise
        time.sleep(4 * (attempt + 1))
    raise RuntimeError(f"Gemini unavailable: {str(last)[:200]}")


def generate_json(prompt: str):
    text = generate(prompt, as_json=True).strip()
    if text.startswith("```"):
        text = text.strip("`").removeprefix("json").strip()
    return json.loads(text)


def parse_search(text: str) -> dict:
    """'dental clinics near indore within 8 km' -> {categories, place, radius_km, name_words}."""
    prompt = f"""Turn this business-lead search into JSON.
Allowed categories: {', '.join(CATEGORIES)}.
Return {{"categories": [..allowed keys..], "place": "City, State, India", "radius_km": number (default 10, max 40),
"name_words": [extra words to match in business names, only if no category fits, else []]}}.
Search: {text}"""
    data = generate_json(prompt)
    cats = [c for c in data.get("categories", []) if c in CATEGORIES]
    return {
        "categories": cats,
        "place": data.get("place") or "",
        "radius_km": float(min(40, max(1, data.get("radius_km") or 10))),
        "name_words": [w for w in data.get("name_words", []) if isinstance(w, str)][:3] if not cats else [],
    }


def text_to_sql(question: str) -> str:
    prompt = f"""You write SQLite queries for a lead database.
{SCHEMA_FOR_AI}
Rules: one SELECT only, no semicolons inside, use LIKE with % and LOWER() for text matching, treat '' and NULL as missing
(e.g. email <> '' AND email IS NOT NULL), order by score DESC unless asked otherwise, LIMIT 200 unless a number is asked.
Select useful columns (name, category, phone, email, website, area, pincode, score, temperature, software) unless asked.
Return JSON {{"sql": "..."}}.
Question: {question}"""
    return generate_json(prompt)["sql"]


def pitch_leads(leads: list[dict], sender: str, agency: str) -> dict:
    """Return {osm_id: {software, pitch_reason, call_script, email_subject, email_body}} for up to ~6 leads."""
    slim = [{k: l.get(k) for k in ("osm_id", "name", "category", "area", "city", "phone", "email", "website", "site_ok",
                                    "socials", "opening_hours", "score_reasons")} for l in leads]
    prompt = f"""You help {sender} from {agency}, a small software studio in India that builds custom websites, apps,
booking systems, CRMs and WhatsApp automations for local businesses. For each lead below, write:
- software: ONE concrete product to sell first (specific to this business type and its digital gap; e.g. no website ->
  website with booking; has website -> automation they lack)
- pitch_reason: 1-2 sentences on why it converts fast for them (use only facts given, no invented numbers)
- call_script: a short cold-call script in simple Hinglish (Hindi in Roman script mixed with English), 6-10 lines:
  greeting + who we are, a question about their pain, the offer, handling "not interested"/"send details",
  ask for a 10-minute meeting or WhatsApp demo. Mark speaker lines as "You:" and "If they say ...:".
- email_subject and email_body: a short, polite English cold email (under 110 words), personalised with the business name
  and area, one clear call to action, signed "{sender}, {agency}". No fake claims, no prices, no past-client names.
Return JSON {{"leads": [{{"osm_id": ..., "software": ..., "pitch_reason": ..., "call_script": ..., "email_subject": ..., "email_body": ...}}]}}.
Leads: {json.dumps(slim, ensure_ascii=False)}"""
    data = generate_json(prompt)
    items = data.get("leads", data) if isinstance(data, dict) else data
    out = {}
    for it in items or []:
        if isinstance(it, dict) and it.get("osm_id"):
            out[it["osm_id"]] = {k: str(it.get(k, "")) for k in ("software", "pitch_reason", "call_script", "email_subject", "email_body")}
    return out


def route_chat(message: str, history: list[dict]) -> dict:
    """Decide what a chat message wants: find new businesses, query saved leads, or just a reply."""
    past = "\n".join(f"{m['role']}: {m['content'][:300]}"
                     + (f" [these leads are saved with search = '{m['search']}']" if m.get("search") else "")
                     for m in history[-6:])
    prompt = f"""You are the chat brain of a lead-finding tool for a software agency in India.
The user either wants NEW businesses found online ("find 20 cafes near Vijay Nagar Indore"), or wants to look at
leads ALREADY SAVED in the database ("show hot gyms with email", "how many dentists have no website"), or is chatting.
Allowed categories: {', '.join(CATEGORIES)}.
{SCHEMA_FOR_AI}
Return JSON:
{{"action": "find" | "query" | "chat",
  "categories": [allowed keys]            (find only),
  "name_words": [words to match in names] (find only, only if no category fits),
  "place": "Locality, City, State, India" (find only; keep the locality, e.g. "Vijay Nagar, Indore, Madhya Pradesh, India"),
  "radius_km": number (find only; 3 for a locality/area, 10 for a whole city, max 40),
  "limit": integer (how many leads they want; default 25 for find, 200 for query),
  "sql": "one SQLite SELECT" (query only; rules: no semicolons inside, LOWER() + LIKE '%x%' for text, '' and NULL both
         mean missing, ORDER BY score DESC unless asked, useful columns: name, category, phone, email, website, address,
         area, pincode, score, temperature, software),
  (For follow-ups about earlier results like "those", "them", "these", filter with search = '<saved search>'
   from the chat below instead of guessing an area.)
  "reply": "one short friendly sentence saying what you are doing, or the answer if action is chat"}}
Recent chat:
{past}
user: {message}"""
    data = generate_json(prompt)
    action = data.get("action") if data.get("action") in ("find", "query", "chat") else "chat"
    out = {"action": action, "reply": str(data.get("reply") or "")}
    try:
        out["limit"] = max(1, min(500, int(data.get("limit") or (25 if action == "find" else 200))))
    except (TypeError, ValueError):
        out["limit"] = 25
    if action == "find":
        cats = [c for c in data.get("categories", []) if c in CATEGORIES]
        out.update(categories=cats, place=data.get("place") or "",
                   radius_km=float(min(40, max(1, data.get("radius_km") or 5))),
                   name_words=[] if cats else [w for w in data.get("name_words", []) if isinstance(w, str)][:3])
    elif action == "query":
        out["sql"] = data.get("sql") or ""
    return out
