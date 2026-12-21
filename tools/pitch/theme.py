"""Kaaching / PING Network look for Ping Pitch.

Colours are taken from the live Kaaching dashboard so both tools feel like one product:
deep navy headings and numbers, coral buttons, light-blue stat tiles, cream banners,
white rounded cards with soft borders.
"""
import html

import streamlit as st

NAVY = "#162C91"        # Kaaching score card / big numbers
NAVY_TEXT = "#1D318A"   # headings
INK = "#1E2748"         # body text
MUTED = "#6B7591"       # labels, captions
CORAL = "#EF7256"       # buttons, active tab, accents
CORAL_SOFT = "#FDEFEA"  # icon chips
SKY = "#E3F1FC"         # stat tiles
CREAM = "#FDF6D9"       # banners
BORDER = "#E3E9F3"
GREEN = "#2E9E5B"
RED = "#D9534F"

# chart colours, in order: navy, coral, sky-blue, green, grey
CHART = [NAVY, CORAL, "#7FB6EA", GREEN, "#A8B1C7"]

_CSS = f"""
<style>
@import url('https://fonts.googleapis.com/css2?family=Noto+Sans:wght@400;500;600;700;800&display=swap');

html, body, [class*="css"], .stApp, .stMarkdown, button, input, textarea, select {{
  font-family: 'Noto Sans', -apple-system, 'Segoe UI', sans-serif !important;
}}
.stApp {{ background: #FFFFFF; }}
.block-container {{ padding-top: 1.2rem; max-width: 1200px; }}
header[data-testid="stHeader"] {{ background: transparent; }}

/* headings */
h1, h2, h3, h4 {{ color: {NAVY_TEXT} !important; font-weight: 700 !important; letter-spacing: -0.2px; }}
h1 {{ font-size: 1.9rem !important; }}
/* bold-only paragraphs act as section titles */
[data-testid="stMarkdownContainer"] p > strong:only-child {{ color: {NAVY_TEXT}; font-size: 1.05rem; }}
[data-testid="stCaptionContainer"], .stCaption {{ color: {MUTED} !important; }}

/* stat tiles = st.metric */
[data-testid="stMetric"] {{
  background: {SKY}; border-radius: 16px; padding: 14px 16px; min-height: 100px; height: 100%;
  container-type: inline-size;
}}
[data-testid="stMetricLabel"], [data-testid="stMetricLabel"] * {{
  white-space: normal !important; overflow: visible !important; text-overflow: clip !important;
}}
[data-testid="stMetricLabel"] p {{
  color: #4A5578 !important; font-size: 0.72rem !important; font-weight: 600 !important;
  text-transform: uppercase; letter-spacing: 0.5px; line-height: 1.3;
}}
[data-testid="stMetricValue"], [data-testid="stMetricValue"] * {{
  white-space: nowrap !important; overflow: visible !important; text-overflow: clip !important;
}}
[data-testid="stMetricValue"] {{
  color: {NAVY} !important; font-weight: 800 !important; line-height: 1.15;
  font-size: clamp(0.95rem, 16cqi, 1.9rem) !important;
}}
[data-testid="stMetricDelta"], [data-testid="stMetricDelta"] * {{ white-space: normal !important; background: transparent !important; }}
[data-testid="stMetricDelta"] {{ color: {MUTED} !important; }}
[data-testid="stMetricDelta"] svg {{ display: none; }}

/* buttons: coral pills like Kaaching */
.stButton > button, .stDownloadButton > button, .stLinkButton > a, .stFormSubmitButton > button {{
  border-radius: 999px !important; font-weight: 600 !important; padding: 0.45rem 1.25rem !important;
  border: 1px solid {BORDER} !important; color: {NAVY_TEXT} !important; background: #FFFFFF !important;
}}
.stButton > button:hover, .stDownloadButton > button:hover, .stLinkButton > a:hover {{
  border-color: {CORAL} !important; color: {CORAL} !important;
}}
button[kind="primary"], button[data-testid="stBaseButton-primary"], a[data-testid="stBaseLinkButton-primary"],
button[data-testid="stBaseButton-primaryFormSubmit"] {{
  background: {CORAL} !important; border-color: {CORAL} !important; color: #FFFFFF !important;
  box-shadow: 0 4px 12px rgba(239, 114, 86, 0.25);
}}
button[kind="primary"]:hover, button[data-testid="stBaseButton-primary"]:hover,
a[data-testid="stBaseLinkButton-primary"]:hover, button[data-testid="stBaseButton-primaryFormSubmit"]:hover {{
  background: #E25F42 !important; color: #FFFFFF !important;
}}

/* tabs: grey labels, coral active underline */
.stTabs [data-baseweb="tab-list"] {{ gap: 22px; border-bottom: 1px solid {BORDER}; }}
.stTabs [data-baseweb="tab"] {{ color: #56607E; font-weight: 500; padding: 8px 2px; }}
.stTabs [aria-selected="true"] {{ color: {CORAL} !important; }}
.stTabs [data-baseweb="tab-highlight"] {{ background-color: {CORAL} !important; }}

/* cards: expanders, forms, bordered containers */
[data-testid="stExpander"] details, [data-testid="stForm"], div[data-testid="stVerticalBlockBorderWrapper"] {{
  border: 1px solid {BORDER} !important; border-radius: 16px !important; background: #FFFFFF;
  box-shadow: 0 1px 3px rgba(22, 44, 145, 0.04);
}}
[data-testid="stExpander"] summary p {{ color: {NAVY_TEXT}; font-weight: 700; font-size: 1.02rem; }}
[data-testid="stDataFrame"] {{ border-radius: 12px; overflow: hidden; border: 1px solid {BORDER}; }}

/* inputs */
.stTextInput input, .stDateInput input, [data-baseweb="select"] > div {{ border-radius: 12px !important; }}
[data-baseweb="tag"] {{ background: {CORAL_SOFT} !important; color: {CORAL} !important; border-radius: 999px !important; }}
[data-baseweb="tag"] span {{ color: {CORAL} !important; }}

/* sidebar */
section[data-testid="stSidebar"] {{ background: #F6F9FD; border-right: 1px solid {BORDER}; }}

/* ---------- custom components ---------- */
.pcc-top {{ display:flex; align-items:center; justify-content:space-between; padding: 4px 0 14px;
  border-bottom: 1px solid {BORDER}; margin-bottom: 18px; }}
.pcc-brand {{ display:flex; align-items:center; gap:10px; }}
.pcc-logo {{ width:36px; height:36px; border-radius:10px; background:{NAVY}; color:#fff; font-weight:800;
  display:flex; align-items:center; justify-content:center; font-size:15px; }}
.pcc-name {{ color:{NAVY_TEXT}; font-weight:800; font-size:1.15rem; line-height:1.1; }}
.pcc-by {{ color:{MUTED}; font-size:0.78rem; }}
.pcc-pill {{ background:{CORAL_SOFT}; color:{CORAL}; border-radius:999px; padding:4px 12px; font-size:0.8rem; font-weight:600; }}

.pcc-hero {{ background:{CREAM}; border:1px solid #F4E6B5; border-radius:16px; padding:18px 20px;
  display:flex; gap:16px; align-items:flex-start; margin: 6px 0 18px; }}
.pcc-hero-ic {{ width:44px; height:44px; min-width:44px; border-radius:12px; background:#D9822B; color:#fff;
  display:flex; align-items:center; justify-content:center; font-size:20px; }}
.pcc-hero h3 {{ margin:0 0 4px !important; font-size:1.1rem !important; padding:0 !important; }}
.pcc-hero p {{ margin:0; color:#3C4566; line-height:1.55; }}

.pcc-card {{ border:1px solid {BORDER}; border-radius:16px; padding:16px 18px; display:flex; align-items:center;
  gap:16px; margin: 8px 0 14px; background:#fff; box-shadow: 0 1px 3px rgba(22,44,145,.04); }}
.pcc-avatar {{ width:64px; height:64px; border-radius:50%; object-fit:cover; border:3px solid {SKY}; }}
.pcc-avatar-fallback {{ width:64px; height:64px; border-radius:50%; background:{SKY}; color:{NAVY};
  display:flex; align-items:center; justify-content:center; font-weight:800; font-size:24px; }}
.pcc-ch {{ color:{NAVY_TEXT}; font-weight:800; font-size:1.25rem; }}
.pcc-badge {{ display:inline-block; margin-left:8px; background:#E8F6EE; color:{GREEN}; border-radius:999px;
  padding:2px 10px; font-size:0.75rem; font-weight:700; vertical-align:middle; }}
.pcc-sub {{ color:{MUTED}; font-size:0.85rem; margin-top:2px; }}
.pcc-chip {{ display:inline-block; margin-top:6px; background:#EEF4FC; color:#3E5BB8; border-radius:999px;
  padding:2px 10px; font-size:0.75rem; font-weight:600; }}

.pcc-sec {{ display:flex; align-items:center; gap:10px; margin: 26px 0 10px; }}
.pcc-sec-ic {{ width:30px; height:30px; border-radius:9px; background:{CORAL_SOFT}; display:flex;
  align-items:center; justify-content:center; font-size:15px; }}
.pcc-sec-t {{ color:{NAVY_TEXT}; font-weight:700; font-size:1.18rem; }}
.pcc-sec-s {{ color:{MUTED}; font-size:0.85rem; }}

.pcc-steps {{ display:grid; grid-template-columns: repeat(3, 1fr); gap:12px; margin: 10px 0 18px; }}
.pcc-step {{ background:{SKY}; border-radius:16px; padding:14px 16px; }}
.pcc-step b {{ color:{NAVY}; display:block; margin-bottom:4px; }}
.pcc-step span {{ color:#3C4566; font-size:0.9rem; }}
@media (max-width: 700px) {{ .pcc-steps {{ grid-template-columns: 1fr; }} }}
</style>
"""


def apply():
    st.markdown(_CSS, unsafe_allow_html=True)


def _e(s):
    return html.escape(str(s or ""))


def topbar(right=""):
    """Brand bar shown on every page: PING logo + tool name, optional pill on the right."""
    pill = f'<span class="pcc-pill">{_e(right)}</span>' if right else ""
    st.markdown(
        f'<div class="pcc-top"><div class="pcc-brand"><div class="pcc-logo">P</div>'
        f'<div><div class="pcc-name">Ping Pitch</div><div class="pcc-by">by PING Network</div></div></div>'
        f'{pill}</div>', unsafe_allow_html=True)


def hero(title, text, icon="✨"):
    """Cream call-out banner, like Kaaching's 'Your profile is 60% complete'."""
    st.markdown(
        f'<div class="pcc-hero"><div class="pcc-hero-ic">{icon}</div><div><h3>{_e(title)}</h3>'
        f'<p>{text}</p></div></div>', unsafe_allow_html=True)


def steps(items):
    """Row of light-blue step tiles: items = [(title, text), ...]."""
    cells = "".join(f'<div class="pcc-step"><b>{_e(t)}</b><span>{_e(x)}</span></div>' for t, x in items)
    st.markdown(f'<div class="pcc-steps">{cells}</div>', unsafe_allow_html=True)


def channel_card(title, thumb="", handle="", chip="Real data · YouTube Analytics"):
    """Profile card like Kaaching's creator card: avatar, name, verified badge."""
    avatar = (f'<img class="pcc-avatar" src="{_e(thumb)}">' if thumb
              else f'<div class="pcc-avatar-fallback">{_e((title or "?")[:1].upper())}</div>')
    st.markdown(
        f'<div class="pcc-card">{avatar}<div><div class="pcc-ch">{_e(title)}'
        f'<span class="pcc-badge">✓ Connected</span></div>'
        f'<div class="pcc-sub">{_e(handle)}</div><span class="pcc-chip">{_e(chip)}</span></div></div>',
        unsafe_allow_html=True)


def section(title, icon="", subtitle=""):
    ic = f'<div class="pcc-sec-ic">{icon}</div>' if icon else ""
    sub = f'<div class="pcc-sec-s">{_e(subtitle)}</div>' if subtitle else ""
    st.markdown(f'<div class="pcc-sec">{ic}<div><div class="pcc-sec-t">{_e(title)}</div>{sub}</div></div>',
                unsafe_allow_html=True)

