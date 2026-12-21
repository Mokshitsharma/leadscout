"""Chat: one message -> find new leads or query saved ones -> table + Excel."""

import re

import pandas as pd

from . import ai, db
from .pipeline import plan_search, run_search

COLS = ["name", "category", "temperature", "score", "phone", "email", "website", "address", "area", "pincode",
        "software", "maps_link"]


def _fallback_route(message: str) -> dict:
    """Without AI: 'find/search/get N ...' means a new search, anything else is not understood."""
    m = re.search(r"\b(\d{1,3})\b", message)
    limit = int(m.group(1)) if m else 25
    if re.search(r"\b(find|search|get|scrape|look for)\b", message, re.I):
        text = re.sub(r"\b(find|search|get|scrape|look for|me|\d{1,3})\b", " ", message, flags=re.I)
        plan = plan_search(text)
        return {"action": "find", "limit": limit, "reply": "", **plan}
    return {"action": "chat", "reply": "Set GEMINI_API_KEY to ask questions in plain English. "
                                       "Without it I can only run searches like: find 20 cafes near Vijay Nagar Indore."}


def handle(con, message: str, history: list[dict], log=print) -> dict:
    """Returns {"text", "df" (or None), "sql", "file_name"}."""
    route = ai.route_chat(message, history) if ai.available() else _fallback_route(message)
    if route["action"] == "chat":
        return {"text": route["reply"] or "Tell me what to find, e.g. *find 20 cafes near Vijay Nagar Indore*.", "df": None}

    if route["action"] == "query":
        cols, rows = db.run_readonly(route["sql"], limit=route["limit"])
        df = pd.DataFrame(rows, columns=cols)
        return {"text": f"{route['reply']} Found **{len(df)}** rows.".strip(), "df": df, "sql": db.check_select(route["sql"]),
                "file_name": "query_result.xlsx"}

    # find: search online, widen the radius once if too few results
    if not route.get("categories") and not route.get("name_words"):
        return {"text": "I could not tell which business type to find. Try: *find 20 gyms near Palasia Indore*.", "df": None}
    limit = route["limit"]
    label = message.strip()[:120]
    plan = {k: route[k] for k in ("categories", "place", "radius_km", "name_words")}
    plan["place"] = plan["place"] or "Indore, Madhya Pradesh, India"
    leads = run_search(con, plan, label, log=log, top=limit)
    if len(leads) < limit and plan["radius_km"] < 15:
        plan["radius_km"] = min(40.0, plan["radius_km"] * 2.5)
        log(f"Only {len(leads)} found, widening to {plan['radius_km']:.0f} km...")
        leads = run_search(con, plan, label, log=log, top=limit)
    sql = (f"SELECT {', '.join(COLS)} FROM leads WHERE search = '{label.replace(chr(39), chr(39) * 2)}' "
           f"ORDER BY score DESC, name LIMIT {limit}")
    df = pd.DataFrame(leads[:limit], columns=COLS)  # this run only (leads come back sorted by score)
    what = ", ".join(plan["categories"] or plan["name_words"])
    text = (f"Found **{len(leads)}** {what} within {plan['radius_km']:.0f} km of {plan['place']}. "
            f"Here are the best **{len(df)}** (phone: {(df.phone.fillna('') != '').sum()}, "
            f"email: {(df.email.fillna('') != '').sum()}).")
    if len(df) < limit:
        text += " OpenStreetMap has no more in this area."
    return {"text": text, "df": df, "sql": sql, "search": label, "file_name": re.sub(r"\W+", "_", label.lower()).strip("_")[:60] + ".xlsx"}
