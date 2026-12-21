# LeadScout

Find local businesses (dentists, cafes, gyms, salons, coaching centres and more) in any Indian city, rank who is
most likely to buy software, and get a ready pitch, a Hinglish call script and a cold email for each one.
Ask questions about your leads in plain English (text-to-SQL) and download everything as Excel.

## Chat

The **Chat** tab takes one plain-English message and does the rest:

- `find 20 cafes near Vijay Nagar Indore`: searches online (OSM + websites), saves the leads, shows the best 20
  and gives you an Excel file. If the area has too few, the radius is widened once.
- `which of those have a phone number?` / `show hot dentists with email`: Gemini writes one read-only SQL query
  over your saved leads; you see the SQL, the table and an Excel download. Follow-ups like "those" use the last search.

## How it works

1. **Search**: type `dental clinics near Indore`. Gemini turns it into categories + place + radius
   (keyword matching is the fallback when AI is off).
2. **Find**: OpenStreetMap. Nominatim finds the city, Overpass returns every matching business
   (by tag and by name) with name, phone, email, website, address and opening hours.
3. **Enrich**: `requests` + BeautifulSoup read each business's own website (max 3 pages) for emails, phones and socials.
   Area comes from the address text, pincode from the India Post API, Nominatim only for what is still missing.
4. **Score** (0-100, Hot/Warm/Cold): phone and email found, no website or a broken one (easy pitch), category demand,
   active listing, chain penalty. Category demand is an estimate, not real search-volume data.
5. **Pitch**: Gemini writes, per lead, the software to sell first, why it converts, a Hinglish call script and a cold email.
6. **Ask**: plain-English questions become one read-only `SELECT` (validated, read-only connection, SQLite authorizer).

No search engines or directories are scraped (no Google Maps, JustDial). All sources are free.

## Run

```powershell
pip install -r requirements.txt
$env:GEMINI_API_KEY = "your-key"   # free key from aistudio.google.com; GOOGLE_API_KEY also works
streamlit run app.py
```

Leads are stored in `data/leads.db` (SQLite, git-ignored). Override with `LEADSCOUT_DB`.
Gemini models tried in order: `GEMINI_MODELS` (default `gemini-3.5-flash-lite,gemini-3.5-flash,gemini-3.1-flash-lite`).

## Limits

- OSM coverage varies by city and category. In Indore, dentists are well mapped (about 220, most with phone);
  gyms, salons and cafes much less. Few small businesses list an email or website.
- Public OSM servers are sometimes busy: the app retries across 4 mirrors with backoff. A search takes 1-6 minutes.
- Pincode is left blank rather than guessed when no source resolves the locality.

## Tests

```powershell
python -m pytest -q
```
