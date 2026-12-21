"""PING Intel: integrated, internal PING Network pilot."""
import hmac
import sys
from pathlib import Path
import streamlit as st
from suite_config import section

ROOT = Path(__file__).resolve().parent
for tool in ("audience", "reupload", "matcher"):
    p = str(ROOT / "tools" / tool)
    if p not in sys.path:
        sys.path.append(p)

st.set_page_config(page_title="PING Intel", page_icon=":material/insights:", layout="wide")
st.markdown("""
<style>
[data-testid="stSidebar"] {border-right:1px solid #29313b;}
.intel-heading {font-size:2.1rem; font-weight:800; letter-spacing:-.07em;line-height:1.2}
.intel-heading span {color:#b9ef7a;}
.intel-hero {padding:2rem;border:1px solid #354a37;border-radius:1rem;background:linear-gradient(115deg,#233327,#1a2221);margin:0 0 1.35rem;}
.intel-hero h1 {line-height:1.12;letter-spacing:-.05em;color:#f4f6f4;font-size:clamp(1.9rem,4vw,3rem);margin:0 0 .75rem;}
.intel-hero p {color:#b7c7ba;margin:0;}
.intel-hero em {color:#b9ef7a;font-style:normal;}
.intel-tag {font-size:.8rem;text-transform:uppercase;letter-spacing:.08em;font-weight:700;}
</style>
""", unsafe_allow_html=True)

def locked():
    """Fail closed; the pilot must never expose internal analytics publicly."""
    password = str(section("suite").get("team_password", ""))
    if len(password) < 12:
        st.error("PING Intel is not configured. Set a strong team_password (at least 12 characters) in [suite] in Streamlit Secrets.")
        return True
    if st.session_state.get("_intel_team_unlocked") is True:
        return False
    st.markdown('<div class="intel-heading">PING <span>intel</span></div>', unsafe_allow_html=True)
    st.title("Team workspace")
    st.caption("Internal preview • authorized PING staff only")
    with st.form("_intel_login"):
        entered = st.text_input("Team password", type="password", key="_intel_password_entry")
        if st.form_submit_button("Sign in", type="primary"):
            if hmac.compare_digest(entered.encode(), password.encode()):
                st.session_state["_intel_team_unlocked"] = True
                st.rerun()
            st.error("Incorrect password.")
    return True

def sign_out():
    for key in list(st.session_state):
        del st.session_state[key]
    st.query_params.clear()
    st.rerun()

def home():
    st.markdown('<div class="intel-hero"><h1>All your intelligence.<br><em>One place.</em></h1><p>Understand your audience, protect your content, and identify growth opportunities.</p></div>', unsafe_allow_html=True)
    st.subheader("Intelligence tools")
    for row in (CATALOG[:2], CATALOG[2:]):
        for col, (page, title, cat, desc, color) in zip(st.columns(2), row):
            with col:
                with st.container(border=True):
                    st.markdown(f'<span class="intel-tag" style="color:{color}">{cat}</span>', unsafe_allow_html=True)
                    st.subheader(title)
                    st.write(desc)
                    st.page_link(page, label="Open tool")
    st.caption("Internal pilot · Existing creator permissions and per-tool authentication remain in force.")

pages = [
    st.Page(home, title="Overview", icon=":material/dashboard:", default=True),
    st.Page("tools/audience/app.py", title="Audience Voice Notes", url_path="audience-voice", icon=":material/forum:"),
    st.Page("tools/reupload/app.py", title="Reupload Finder", url_path="reupload-finder", icon=":material/shield:"),
    st.Page("tools/matcher/app.py", title="Suggested Feed Matcher", url_path="suggested-feed-matcher", icon=":material/hub:"),
    st.Page("tools/pitch/app.py", title="PING Pitch", url_path="ping-pitch", icon=":material/monitoring:"),
]
CATALOG = [
    (pages[1],"Audience Voice Notes","AUDIENCE INTELLIGENCE","Turn comments into meaningful channel and content insights.","#c1a6ff"),
    (pages[2],"Reupload Finder","CONTENT PROTECTION","Find and review potential copies of your original videos.","#83e3c4"),
    (pages[3],"Suggested Feed Matcher","DISCOVERY INTELLIGENCE","Explore relevant videos and suggested traffic opportunities.","#91b9ff"),
    (pages[4],"PING Pitch","GROWTH & MONETIZATION","Generate channel diagnostics and brand-ready reports.","#f1b979"),
]
nav = st.navigation({"Workspace":pages[:1],"Intelligence tools":pages[1:]})
if locked():
    st.stop()
with st.sidebar:
    st.markdown('<div class="intel-heading">PING <span>intel</span></div>', unsafe_allow_html=True)
    st.caption("Creator Intelligence Suite · Team pilot")
    if st.button("Sign out", key="_intel_signout"):
        sign_out()
nav.run()
