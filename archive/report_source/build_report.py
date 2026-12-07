from pathlib import Path
import markdown

root = Path.cwd()
report_dir = root / "report"

md_text = (report_dir / "report.md").read_text(encoding="utf-8")

html_body = markdown.markdown(
    md_text,
    extensions=[
        "tables",
        "fenced_code",
        "sane_lists",
    ],
)

css = (report_dir / "report.css").read_text(encoding="utf-8")

html = f"""<!doctype html>
<html>
<head>
<meta charset="utf-8">
<title>Systematic Options — The Wheel Strategy on NSE Derivatives</title>
<style>
{css}
</style>
</head>
<body>
{html_body}
</body>
</html>
"""

(report_dir / "report.html").write_text(html, encoding="utf-8")

print("Created:", report_dir / "report.html")
