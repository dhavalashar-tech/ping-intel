"""Brands that aren't in web/static/brands.js: looked up in Wikidata, the free public database (no key, no cost). If it doesn't answer, nobody notices."""
from __future__ import annotations

import logging
import re
import threading
from collections import OrderedDict
from urllib.parse import urlsplit

import requests

log = logging.getLogger("ping-intel")
URL = "https://www.wikidata.org/w/api.php"
# Wikidata also knows people, films and villages. Only entries described as a business or a product line may be suggested.
BUSINESS = re.compile(r"\b(compan(y|ies)|brands?|manufacturers?|makers?|retailers?|corporation|conglomerate|producers?|airlines?|banks?|start-?up|e-commerce|(restaurant|store|hotel|supermarket|coffeehouse|food) chain|"
                      r"supermarkets?|fashion house|automaker|insurer|brewery|distillery|enterprise|multinational)\b", re.I)
NOT = re.compile(r"\b(disambiguation|family name|film|album|song|novel|village|record label|railway)\b", re.I)
_seen: OrderedDict[str, list] = OrderedDict()
_lock = threading.Lock()


def website(given: str) -> str:
    """'www.brand.com/shop' -> 'https://www.brand.com'. '' when it isn't a public website address."""
    t = given.strip()
    t = t if re.match(r"https?://", t, re.I) else "https://" + t
    try:
        u = urlsplit(t)
        host = (u.hostname or "").encode("idna").decode().lower()
    except ValueError:
        return ""
    if u.scheme.lower() not in ("http", "https") or u.username or not re.fullmatch(r"([a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?\.)+([a-z]{2,24}|xn--[a-z0-9-]+)", host):
        return ""
    return f"https://{host}"


def look_up(q: str) -> list[dict]:
    """-> [{name, sells}], at most five."""
    q = " ".join(q.split())
    k = q.casefold()
    with _lock:
        if k in _seen:
            return _seen[k]
    try:
        r = requests.get(URL, params={"action": "wbsearchentities", "search": q, "language": "en", "uselang": "en", "type": "item", "limit": 20, "format": "json"},
                         headers={"User-Agent": "PING-Intel/1.0 (https://mcn.pingnetwork.in; partner.support@pingnetwork.in)"}, timeout=4)
        r.raise_for_status()
        found = r.json()["search"]
    except (requests.RequestException, ValueError, KeyError):
        log.info("Wikidata didn't answer a brand search")
        return []                                              # not kept, so the next try asks again
    out = []
    for x in found:
        name, sells = str(x.get("label") or "").strip(), str(x.get("description") or "").strip()
        if name and BUSINESS.search(sells) and not NOT.search(sells) and name.casefold() not in [o["name"].casefold() for o in out]:
            out.append({"name": name[:80], "sells": sells[:200]})
    with _lock:
        _seen[k] = out[:5]
        while len(_seen) > 2000:
            _seen.popitem(last=False)
    return out[:5]
