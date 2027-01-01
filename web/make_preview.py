"""One self-contained page with the sample reports, for showing people the design. No server, no real data."""
import base64
import json
import re
from pathlib import Path

W = Path(__file__).resolve().parent
ST = W / "static"
uri = lambda p, m: f"data:{m};base64," + base64.b64encode(p.read_bytes()).decode()  # noqa: E731
css = re.sub(r"url\((fonts/[^)]+)\)", lambda m: f"url({uri(ST / m[1], 'font/woff2')})", (ST / "app.css").read_text())
data = {"samples": {t: json.loads((ST / "samples" / f"{t}.json").read_text()) for t in ("pitch", "diagnosis", "audience", "matcher", "reupload")},
        "images": {f"samples/{p.name}": uri(p, "image/png") for p in (ST / "samples").glob("*.png")}}
html = (ST / "index.html").read_text()
html = html.replace('<link rel="stylesheet" href="{{ROOT}}/app.css">', f"<style>{css}</style>").replace('<link rel="icon" href="{{ROOT}}/icon.svg">', "")
html = html.replace("{{ROOT}}/ping-logo.png", uri(ST / "ping-logo.png", "image/png")).replace("{{ROOT}}", "").replace("{{NOTICE}}", "")
html = html.replace(html[html.index("<title>"):html.index("</title>") + 8], '<title>Ping Network Creator Suite</title>\n<meta name="claude:search" content="Preview of Ping Network Creator Suite, five YouTube tools: Channel Audit, Comment Analyzer, Brand Pitch Kit, Reupload Finder and Suggested Video Optimizer. People open a sample report for each tool. All report data is invented. Blue, navy and coral design.">')
js = "window.PREVIEW=" + json.dumps(data, ensure_ascii=False).replace("</", "<\\/") + ";\n"
html = html.replace('<script src="/brands.js"></script>', "<script>" + (ST / "brands.js").read_text(encoding="utf-8") + "</script>").replace('<script src="{{ROOT}}/app.js"></script>', "").replace('<script src="/app.js"></script>', "<script>" + js + "</script>\n<script>" + (ST / "app.js").read_text() + "</script>")
(W / "preview").mkdir(exist_ok=True)
(W / "preview" / "index.html").write_text(html, encoding="utf-8")
print(len(html) // 1024, "KB")
