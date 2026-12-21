"""LeadScout: find local businesses, rank them, get a pitch + call script, export to Excel, ask in plain English."""

import os

import pandas as pd
import streamlit as st

from leadscout import ai, chat, db
from leadscout.categories import CATEGORIES
from leadscout.export import to_excel
from leadscout.pipeline import plan_search, run_search

st.set_page_config(page_title="LeadScout", page_icon=":mag:", layout="wide")

# Streamlit Cloud: key from secrets
try:
    for k in ("GEMINI_API_KEY", "GOOGLE_API_KEY"):
        if k in st.secrets and not os.environ.get(k):
            os.environ[k] = st.secrets[k]
except Exception:
    pass


@st.cache_resource
def get_con():
    return db.connect()


con = get_con()


def load_df(where: str = "", params: tuple = ()) -> pd.DataFrame:
    return pd.read_sql_query(f"SELECT * FROM leads {where} ORDER BY score DESC, name", con, params=params)


# ---------------- sidebar ----------------
with st.sidebar:
    st.title("LeadScout")
    st.caption("Local business leads for cold outreach")
    sender = st.text_input("Your name", value="Mokshit")
    agency = st.text_input("Agency", value="Anjan Labs")
    st.write("AI:", "on (Gemini)" if ai.available() else "off: set GEMINI_API_KEY")
    total = con.execute("SELECT COUNT(*) FROM leads").fetchone()[0]
    st.metric("Leads saved", total)
    st.caption("Data: OpenStreetMap + each business's own website. Score uses reachability, digital gap and "
               "an estimated category demand, not real search volume.")

tab_chat, tab_find, tab_leads, tab_ask = st.tabs(["Chat", "Find leads", "Leads & pitch", "Ask your data"])

XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"


def show_answer(msg: dict, idx: int) -> None:
    st.markdown(msg["content"])
    if msg.get("sql"):
        with st.expander("SQL"):
            st.code(msg["sql"], language="sql")
    if msg.get("df") is not None and not msg["df"].empty:
        st.dataframe(msg["df"], width="stretch", hide_index=True)
        st.download_button("Download Excel", msg["xlsx"], file_name=msg["file_name"], mime=XLSX, key=f"dl_chat_{idx}")


# ---------------- chat ----------------
with tab_chat:
    st.caption("Type what you need: *find 20 cafes near Vijay Nagar Indore* (searches online) or "
               "*show hot dentists with email* (searches saved leads). You get a table and an Excel file.")
    if "chat" not in st.session_state:
        st.session_state["chat"] = []
    box = st.container()
    prompt = st.chat_input("find 20 cafes near Vijay Nagar Indore")
    with box:
        for i, msg in enumerate(st.session_state["chat"]):
            with st.chat_message(msg["role"]):
                show_answer(msg, i) if msg["role"] == "assistant" else st.markdown(msg["content"])
        if prompt:
            history = [{"role": m["role"], "content": m["content"], "search": m.get("search")} for m in st.session_state["chat"]]
            st.session_state["chat"].append({"role": "user", "content": prompt})
            with st.chat_message("user"):
                st.markdown(prompt)
            with st.chat_message("assistant"):
                with st.status("Working...", expanded=True) as status:
                    try:
                        res = chat.handle(con, prompt, history, log=st.write)
                        status.update(label="Done", state="complete", expanded=False)
                    except Exception as e:
                        status.update(label="Failed", state="error")
                        res = {"text": f"Sorry, that failed: {e}", "df": None}
                msg = {"role": "assistant", "content": res["text"], "df": res.get("df"), "sql": res.get("sql"),
                       "search": res.get("search"), "file_name": res.get("file_name", "leads.xlsx")}
                if msg["df"] is not None and not msg["df"].empty:
                    msg["xlsx"] = to_excel(msg["df"])
                st.session_state["chat"].append(msg)
                show_answer(msg, len(st.session_state["chat"]) - 1)


# ---------------- find ----------------
with tab_find:
    st.subheader("Find businesses")
    q = st.text_input("What are you looking for?", placeholder="dental clinics near Indore", key="q")
    with st.expander("Or pick manually / options"):
        c1, c2, c3 = st.columns([2, 2, 1])
        man_cats = c1.multiselect("Categories", list(CATEGORIES), placeholder="leave empty to use the text above")
        man_place = c2.text_input("City / area", value="Indore, Madhya Pradesh, India")
        radius = c3.number_input("Radius km", 1, 40, 10)
        crawl = st.checkbox("Read business websites for email/phone", value=True)
        fill = st.checkbox("Fill missing area + pincode (slower: ~1 s per spot, cached)", value=True)
    if st.button("Search", type="primary", disabled=not (q or man_cats)):
        if man_cats:
            plan = {"categories": man_cats, "place": man_place, "radius_km": float(radius), "name_words": []}
            label = f"{', '.join(man_cats)} near {man_place}"
        else:
            with st.spinner("Reading your search..."):
                plan = plan_search(q, man_place, float(radius))
            label = q
        st.json(plan, expanded=False)
        if not plan["categories"] and not plan["name_words"]:
            st.error("Could not tell what business type you want. Pick categories manually.")
        else:
            with st.status("Searching...", expanded=True) as status:
                try:
                    leads = run_search(con, plan, label, crawl=crawl, fill=fill, log=st.write)
                    status.update(label=f"Done: {len(leads)} leads", state="complete")
                    st.session_state["last_search"] = label
                except Exception as e:
                    status.update(label="Search failed", state="error")
                    st.error(str(e))
    if st.session_state.get("last_search"):
        df = load_df("WHERE search = ?", (st.session_state["last_search"],))
        st.write(f"**{len(df)}** leads for *{st.session_state['last_search']}* | "
                 f"phone: {(df.phone.fillna('') != '').sum()} | email: {(df.email.fillna('') != '').sum()} | "
                 f"website: {(df.website.fillna('') != '').sum()}")
        st.dataframe(df[["name", "category", "temperature", "score", "phone", "email", "website", "area", "pincode", "address"]],
                     width="stretch", hide_index=True)
        st.download_button("Download Excel", to_excel(df), file_name="leads.xlsx",
                           mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")

# ---------------- leads & pitch ----------------
with tab_leads:
    st.subheader("Best leads first")
    searches = [r[0] for r in con.execute("SELECT DISTINCT search FROM leads ORDER BY found_at DESC")]
    f1, f2, f3, f4 = st.columns(4)
    pick_search = f1.selectbox("Search", ["All"] + searches)
    pick_cat = f2.multiselect("Category", sorted({r[0] for r in con.execute("SELECT DISTINCT category FROM leads")}))
    pick_temp = f3.multiselect("Temperature", ["Hot", "Warm", "Cold"], default=["Hot", "Warm"])
    need = f4.multiselect("Must have", ["phone", "email", "no website"])
    cond, params = [], []
    if pick_search != "All":
        cond.append("search = ?"); params.append(pick_search)
    if pick_cat:
        cond.append(f"category IN ({','.join('?' * len(pick_cat))})"); params += pick_cat
    if pick_temp:
        cond.append(f"temperature IN ({','.join('?' * len(pick_temp))})"); params += pick_temp
    if "phone" in need:
        cond.append("COALESCE(phone,'') <> ''")
    if "email" in need:
        cond.append("COALESCE(email,'') <> ''")
    if "no website" in need:
        cond.append("COALESCE(website,'') = ''")
    df = load_df(("WHERE " + " AND ".join(cond)) if cond else "", tuple(params))
    st.write(f"**{len(df)}** leads")
    st.dataframe(df[["name", "category", "temperature", "score", "software", "phone", "email", "website", "area", "pincode", "status"]],
                 width="stretch", hide_index=True)

    c1, c2 = st.columns([1, 3])
    top_n = c1.number_input("AI pitch for top N without one", 1, 30, 6)
    if c2.button("Write software pitch + call script + email", disabled=not ai.available() or df.empty):
        todo = df[df.call_script.fillna("") == ""].head(int(top_n)).to_dict("records")
        bar = st.progress(0.0, text="Asking Gemini...")
        done = 0
        for i in range(0, len(todo), 5):
            batch = todo[i:i + 5]
            try:
                res = ai.pitch_leads(batch, sender, agency)
                for oid, fields in res.items():
                    db.update_lead(con, oid, **fields)
            except Exception as e:
                st.error(f"Gemini error: {e}")
                break
            done += len(batch)
            bar.progress(done / max(1, len(todo)), text=f"{done}/{len(todo)} leads")
        st.rerun()

    st.download_button("Download these leads (Excel)", to_excel(df), file_name="leads_filtered.xlsx",
                       mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", disabled=df.empty)

    if not df.empty:
        st.divider()
        names = {f"{r['name']} ({r['area'] or r['city'] or ''}) [{r['score']}]": r["osm_id"] for r in df.to_dict("records")}
        choice = st.selectbox("Open a lead", list(names))
        lead = df[df.osm_id == names[choice]].iloc[0].to_dict()
        a, b = st.columns(2)
        with a:
            st.markdown(f"### {lead['name']}")
            st.write(f"**{lead['category']}** | **{lead['temperature']}** ({lead['score']}/100)")
            for k in ("phone", "email", "website", "address", "area", "pincode", "socials", "opening_hours"):
                if lead.get(k):
                    st.write(f"**{k.replace('_', ' ').title()}:** {lead[k]}")
            if lead.get("maps_link"):
                st.link_button("Open in Google Maps", lead["maps_link"])
            st.caption("Why this score: " + (lead.get("score_reasons") or ""))
            statuses = ["new", "contacted", "interested", "won", "lost"]
            new_status = st.selectbox("Status", statuses, index=statuses.index(lead.get("status") or "new"))
            if new_status != (lead.get("status") or "new"):
                db.update_lead(con, lead["osm_id"], status=new_status)
                st.rerun()
        with b:
            st.markdown(f"**Sell them:** {lead.get('software') or '-'}")
            if lead.get("pitch_reason"):
                st.write(lead["pitch_reason"])
            if lead.get("call_script"):
                st.markdown("**Call script**")
                st.text(lead["call_script"])
            if lead.get("email_body"):
                st.markdown("**Cold email**")
                st.text(f"Subject: {lead['email_subject']}\n\n{lead['email_body']}")
            if not lead.get("call_script"):
                if st.button("Write pitch for this lead", disabled=not ai.available()):
                    try:
                        res = ai.pitch_leads([lead], sender, agency)
                        for oid, fields in res.items():
                            db.update_lead(con, oid, **fields)
                        st.rerun()
                    except Exception as e:
                        st.error(f"Gemini error: {e}")

# ---------------- text to SQL ----------------
with tab_ask:
    st.subheader("Ask your leads in plain English")
    st.caption("Examples: *hot gyms in Vijay Nagar with a phone* | *dentists without a website, top 20* | "
               "*count leads by category* | *cafes with email in pincode 452010*")
    question = st.text_input("Question", key="ask")
    if st.button("Ask", type="primary", disabled=not question or not ai.available()):
        try:
            with st.spinner("Writing SQL..."):
                sql = ai.text_to_sql(question)
            st.session_state["ask_sql"] = sql
        except Exception as e:
            st.error(f"Gemini error: {e}")
    sql = st.text_area("SQL (you can edit it; only SELECT runs)", value=st.session_state.get("ask_sql", ""), height=110)
    if sql:
        try:
            cols, rows = db.run_readonly(sql)
            res = pd.DataFrame(rows, columns=cols)
            st.write(f"**{len(res)}** rows")
            st.dataframe(res, width="stretch", hide_index=True)
            st.download_button("Download result (Excel)", to_excel(res, "Result"), file_name="query_result.xlsx",
                               mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", disabled=res.empty)
        except Exception as e:
            st.error(f"Query error: {e}")
