#!/usr/bin/env python3
"""Convert ANALYSIS_REPORT.md to a styled HTML file."""

import markdown
from pathlib import Path

md_path = Path(__file__).parent / "ANALYSIS_REPORT.md"
md_text = md_path.read_text(encoding="utf-8")

html_body = markdown.markdown(
    md_text,
    extensions=["tables", "fenced_code", "codehilite", "toc"],
    extension_configs={"codehilite": {"guess_lang": False, "css_class": "highlight"}},
)

html_full = f"""<!DOCTYPE html>
<html lang="ko">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>OpenClaude 변경점 분석 보고서</title>
<style>
  :root {{
    --bg: #0d1117;
    --card: #161b22;
    --border: #30363d;
    --text: #c9d1d9;
    --text-muted: #8b949e;
    --heading: #f0f6fc;
    --accent: #58a6ff;
    --accent2: #bc8cff;
    --green: #3fb950;
    --red: #f85149;
    --orange: #d29922;
    --code-bg: #1c2128;
  }}
  * {{ margin: 0; padding: 0; box-sizing: border-box; }}
  body {{
    font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Noto Sans KR, Helvetica, Arial, sans-serif;
    background: var(--bg);
    color: var(--text);
    line-height: 1.7;
    padding: 2rem;
    max-width: 1100px;
    margin: 0 auto;
  }}
  h1 {{
    color: var(--heading);
    font-size: 2.2rem;
    border-bottom: 2px solid var(--accent);
    padding-bottom: 0.8rem;
    margin: 2rem 0 1.5rem;
  }}
  h2 {{
    color: var(--accent);
    font-size: 1.6rem;
    margin: 2.5rem 0 1rem;
    padding-bottom: 0.4rem;
    border-bottom: 1px solid var(--border);
  }}
  h3 {{
    color: var(--accent2);
    font-size: 1.25rem;
    margin: 1.8rem 0 0.8rem;
  }}
  h4 {{
    color: var(--green);
    font-size: 1.05rem;
    margin: 1.2rem 0 0.5rem;
  }}
  p {{ margin: 0.6rem 0; }}
  a {{ color: var(--accent); text-decoration: none; }}
  a:hover {{ text-decoration: underline; }}
  blockquote {{
    border-left: 4px solid var(--accent);
    background: var(--card);
    padding: 1rem 1.5rem;
    margin: 1rem 0;
    border-radius: 6px;
  }}
  blockquote p {{ margin: 0.3rem 0; }}
  code {{
    font-family: 'JetBrains Mono', 'Fira Code', 'Cascadia Code', Consolas, monospace;
    background: var(--code-bg);
    padding: 0.15em 0.4em;
    border-radius: 4px;
    font-size: 0.88em;
    color: var(--orange);
  }}
  pre {{
    background: var(--code-bg);
    border: 1px solid var(--border);
    border-radius: 8px;
    padding: 1.2rem;
    overflow-x: auto;
    margin: 1rem 0;
    line-height: 1.5;
  }}
  pre code {{
    background: none;
    padding: 0;
    color: var(--text);
    font-size: 0.85em;
  }}
  .highlight pre {{ background: var(--code-bg); }}
  table {{
    width: 100%;
    border-collapse: collapse;
    margin: 1rem 0;
    font-size: 0.92em;
  }}
  thead {{
    background: var(--card);
  }}
  th {{
    color: var(--heading);
    font-weight: 600;
    text-align: left;
    padding: 0.7rem 1rem;
    border-bottom: 2px solid var(--accent);
  }}
  td {{
    padding: 0.6rem 1rem;
    border-bottom: 1px solid var(--border);
  }}
  tr:hover {{ background: rgba(88, 166, 255, 0.05); }}
  hr {{
    border: none;
    border-top: 1px solid var(--border);
    margin: 2rem 0;
  }}
  ul, ol {{
    padding-left: 1.8rem;
    margin: 0.5rem 0;
  }}
  li {{ margin: 0.3rem 0; }}
  strong {{ color: var(--heading); }}
  em {{ color: var(--text-muted); font-style: italic; }}

  /* Print friendly */
  @media print {{
    body {{ background: #fff; color: #222; max-width: 100%; }}
    h1, h2, h3 {{ color: #111; }}
    code {{ background: #f4f4f4; color: #c7254e; }}
    pre {{ background: #f8f8f8; border-color: #ddd; }}
    pre code {{ color: #333; }}
    table {{ font-size: 0.85em; }}
    th {{ background: #f0f0f0; color: #111; border-bottom-color: #333; }}
    td {{ border-bottom-color: #ddd; }}
    blockquote {{ background: #f9f9f9; border-left-color: #0066cc; }}
  }}
</style>
</head>
<body>
{html_body}
</body>
</html>
"""

out_path = Path("/mnt/c/Users/Cowork.08/Desktop/OpenClaude_Analysis_Report.html")
out_path.write_text(html_full, encoding="utf-8")
print(f"Saved to {out_path}")
