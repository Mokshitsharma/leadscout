"""Excel export with readable column widths, frozen header and filters."""

import io

import pandas as pd

ORDER = ["name", "category", "temperature", "score", "phone", "email", "website", "address", "area", "pincode", "city",
         "software", "pitch_reason", "call_script", "email_subject", "email_body", "status", "socials", "opening_hours",
         "maps_link", "score_reasons", "search", "found_at"]


def to_excel(df: pd.DataFrame, sheet: str = "Leads") -> bytes:
    cols = [c for c in ORDER if c in df.columns] + [c for c in df.columns if c not in ORDER and c not in ("lat", "lon", "osm_id", "site_ok", "is_chain")]
    df = df[cols] if cols else df
    buf = io.BytesIO()
    with pd.ExcelWriter(buf, engine="openpyxl") as xw:
        df.to_excel(xw, index=False, sheet_name=sheet)
        ws = xw.sheets[sheet]
        for i, col in enumerate(df.columns, start=1):
            width = max([len(str(col))] + [len(str(v)) for v in df[col].head(200).fillna("")])
            ws.column_dimensions[ws.cell(1, i).column_letter].width = min(max(10, width + 2), 60)
        ws.freeze_panes = "A2"
        ws.auto_filter.ref = ws.dimensions
    return buf.getvalue()
