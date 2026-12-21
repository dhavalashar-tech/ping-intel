"""Configuration helpers for the team-only integrated pilot."""
import os
import streamlit as st

def section(name):
    try:
        return dict(st.secrets.get(name, {}))
    except Exception:
        return {}

def tool_secret(tool, name):
    # Shared AI/Data API keys are configured once, never sent to a widget.
    shared = section("shared")
    local = section(tool)
    if name in ("ANTHROPIC_API_KEY", "YOUTUBE_API_KEY", "GEMINI_API_KEY"):
        return shared.get(name, "") or os.environ.get(name, "")
    return local.get(name, "")

def pitch_config():
    cfg = section("pitch")
    shared = section("shared")
    for key in ("ANTHROPIC_API_KEY", "YOUTUBE_API_KEY"):
        if shared.get(key):
            cfg[key] = shared[key]
    return cfg
