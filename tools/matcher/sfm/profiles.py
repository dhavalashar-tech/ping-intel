"""Channel profiles: one entry per channel Ping optimises (IFN, Dr Ramdasi, ...).

In secrets.toml:

[channels.ifn]
name = "India Food Network"
handle = "@indiafoodnetwork"
analytics_ids = "contentOwner==YOUR_CMS_ID"   # optional
refresh_token = ""                            # optional, else GOOGLE_REFRESH_TOKEN
niche = "Indian recipes"                     # optional, helps the AI
site_url = "sc-domain:example.com"           # optional, Search Console property
"""
from __future__ import annotations


def load(secrets) -> dict[str, dict]:
    try:
        raw = secrets.get("channels", {}) or {}
    except Exception:
        raw = {}
    out = {}
    for key, cfg in dict(raw).items():
        cfg = dict(cfg)
        out[key] = {
            "key": key,
            "name": cfg.get("name") or key,
            "handle": cfg.get("handle", ""),
            "analytics_ids": cfg.get("analytics_ids", ""),
            "refresh_token": cfg.get("refresh_token", ""),
            "niche": cfg.get("niche", ""),
            "site_url": cfg.get("site_url", ""),
        }
    return out

