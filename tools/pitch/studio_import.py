"""Read YouTube Studio 'Advanced mode' exports for new / casual / regular viewers.

YouTube shows this split only inside Studio (no API), so the team downloads it from
Analytics -> Advanced mode -> Breakdown: Content -> Metrics: New, Returning, Casual, Regular viewers -> Download (CSV),
and uploads the file here. Studio downloads a .zip with 'Table data.csv' (one row per video, sometimes a 'Total'
row), 'Totals.csv' and 'Chart data.csv'. A single CSV also works.
"""
import io
import re
import zipfile

import pandas as pd

METRICS = {"new": "new viewers", "casual": "casual viewers", "regular": "regular viewers",
           "returning": "returning viewers"}


def _num(v):
    try:
        return float(str(v).replace(",", "").replace("\u202f", "").strip() or 0)
    except ValueError:
        return 0.0


def _cols(df):
    """Map our keys -> the export's column names (Studio's headers vary a little by language/version)."""
    low = {c: str(c).strip().lower() for c in df.columns}
    out = {}
    for key, name in METRICS.items():
        hit = next((c for c, l in low.items() if l.startswith(name)), None)
        if hit is not None:
            out[key] = hit
    out["title"] = next((c for c, l in low.items() if l in ("video title", "title")), None) or \
        next((c for c, l in low.items() if l == "content"), None)
    out["id"] = next((c for c, l in low.items() if l == "content"), None)
    out["published"] = next((c for c, l in low.items() if "publish" in l), None)
    return out


def _read_csv(raw: bytes):
    return pd.read_csv(io.BytesIO(raw), dtype=str, encoding="utf-8-sig")


def parse(raw: bytes, filename: str = "") -> dict:
    """-> {"period": str, "total": {new, casual, regular, returning}, "videos": [ {title, id, new, ...} ]}"""
    table, totals = None, None
    if filename.lower().endswith(".zip") or raw[:2] == b"PK":
        with zipfile.ZipFile(io.BytesIO(raw)) as z:
            names = z.namelist()
            tname = next((n for n in names if "table" in n.lower() and n.lower().endswith(".csv")), None) or \
                next((n for n in names if n.lower().endswith(".csv") and "chart" not in n.lower()
                      and "total" not in n.lower()), None)
            if tname:
                table = _read_csv(z.read(tname))
            tot = next((n for n in names if "total" in n.lower() and n.lower().endswith(".csv")), None)
            if tot:
                totals = _read_csv(z.read(tot))
    else:
        table = _read_csv(raw)
    if table is None or table.empty:
        raise ValueError("No table found in this file. Download the CSV from Studio's Advanced mode.")
    c = _cols(table)
    if not any(k in c for k in ("new", "casual", "regular")):
        raise ValueError("This export has no New / Casual / Regular viewers columns. In Studio's Advanced mode "
                         "pick Metrics: New viewers, Returning viewers, Casual viewers, Regular viewers.")

    first = table.columns[0]
    is_total = table[first].astype(str).str.strip().str.lower().eq("total")
    total = {}
    if is_total.any():
        row = table[is_total].iloc[0]
        total = {k: _num(row[c[k]]) for k in METRICS if k in c}
    elif totals is not None and not totals.empty:
        tc = _cols(totals)
        total = {k: _num(totals.iloc[0][tc[k]]) for k in METRICS if k in tc}
    vids = []
    for _, r in table[~is_total].iterrows():
        v = {k: _num(r[c[k]]) for k in METRICS if k in c}
        if not any(v.values()):
            continue
        v["title"] = str(r[c["title"]]) if c.get("title") else ""
        v["id"] = str(r[c["id"]]) if c.get("id") else ""
        v["published"] = str(r[c["published"]])[:12] if c.get("published") else ""
        vids.append(v)
    for d in [total] + vids:
        if "returning" not in d and ("casual" in d or "regular" in d):
            d["returning"] = d.get("casual", 0) + d.get("regular", 0)
    m = re.search(r"(\d{4}-\d{2}-\d{2})[_ ]+(\d{4}-\d{2}-\d{2})", filename or "")
    period = f"{m.group(1)} to {m.group(2)}" if m else ""
    return {"period": period, "total": total, "videos": vids, "total_is_sum": not bool(total)}


def summary(d: dict) -> dict:
    """Shares and highlights, ready to show. Empty dict if nothing usable."""
    if not d:
        return {}
    t = dict(d.get("total") or {})
    vids = d.get("videos") or []
    if not t and vids:                       # no total row: sum (over-counts people who watched several videos)
        t = {k: sum(v.get(k, 0) for v in vids) for k in METRICS}
    people = t.get("new", 0) + t.get("returning", 0) or (t.get("new", 0) + t.get("casual", 0) + t.get("regular", 0))
    if not people:
        return {}
    out = {"total": t, "people": people,
           "new_share": t.get("new", 0) / people,
           "casual_share": t.get("casual", 0) / people,
           "regular_share": t.get("regular", 0) / people}
    rows = []
    for v in vids:
        aud = v.get("new", 0) + v.get("returning", 0)
        if aud <= 0:
            continue
        rows.append(dict(v, audience=aud, returning_share=v.get("returning", 0) / aud))
    rows.sort(key=lambda x: -x.get("regular", 0))
    out["videos"] = rows
    big = [r for r in rows if r["audience"] >= 200] or rows
    if big:
        out["most_loyal"] = max(big, key=lambda r: r["returning_share"])
        out["most_new"] = max(rows, key=lambda r: r.get("new", 0))
        out["most_regular"] = max(rows, key=lambda r: r.get("regular", 0))
    return out

