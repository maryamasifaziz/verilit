"""Build docs/VeriLit_Report.pdf from docs/REPORT.md in a compact paper layout.

    python docs/tools/build_report_pdf.py      (then: node docs/tools/html_to_pdf.js)

Writes docs/tools/report.html; html_to_pdf.js prints it to A4 PDF with Chromium.
"""

from pathlib import Path

import markdown

DOCS = Path(__file__).resolve().parents[1]
CSS = """
@page { size: A4; margin: 17mm 18mm 16mm 18mm; }
body { font-family: 'Liberation Serif', 'Times New Roman', serif; font-size: 11pt; line-height: 1.35;
       color: #111; margin: 0; text-align: justify; hyphens: auto; }
h1 { font-size: 16.5pt; text-align: center; margin: 0 0 3pt; line-height: 1.2; }
h1 + p { text-align: center; margin: 0 0 9pt; font-size: 10pt; color: #333; }
h2 { font-size: 11.5pt; margin: 9pt 0 3pt; }
p { margin: 0 0 5pt; }
ul, ol { margin: 0 0 5pt; padding-left: 16pt; }
li { margin: 0 0 1.5pt; }
table { border-collapse: collapse; margin: 4pt auto 2pt; font-size: 9.8pt; }
th, td { padding: 1.6pt 7pt; border-bottom: 0.5pt solid #bbb; }
thead th { border-top: 1pt solid #111; border-bottom: 0.8pt solid #111; }
tbody tr:last-child td { border-bottom: 1pt solid #111; }
td:not(:first-child), th:not(:first-child) { text-align: right; }
img { display: block; margin: 2pt auto 0; width: 72%; }
p:has(> img) { margin: 0; }
p > em:only-child { display: block; text-align: center; font-size: 9pt; color: #333; }
a { color: #0b4f8a; text-decoration: none; }
code { font-family: 'Liberation Mono', monospace; font-size: 8.8pt; }
table, img { break-inside: avoid; }
table + p, p:has(> img) + p { break-before: avoid; }
h2 { break-after: avoid; }
h2#references + ol, h2:last-of-type + ol { font-size: 8.9pt; line-height: 1.25; }
"""


def main() -> None:
    md = (DOCS / "REPORT.md").read_text(encoding="utf-8")
    body = markdown.markdown(md, extensions=["tables"])
    body = body.replace('src="figures/', f'src="{(DOCS / "figures").as_uri()}/')
    html = f"<!doctype html><html lang='en'><head><meta charset='utf-8'><style>{CSS}</style></head><body>{body}</body></html>"
    (DOCS / "tools" / "report.html").write_text(html, encoding="utf-8")


if __name__ == "__main__":
    main()
