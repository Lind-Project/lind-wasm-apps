#!/usr/bin/env python3
"""Render this report's README.md as a standalone HTML page (enough Markdown for this file only)."""
import html
import re
import sys

src, dst = sys.argv[1], sys.argv[2]
lines = open(src).read().splitlines()


def inline(t):
    t = html.escape(t, quote=False)
    t = re.sub(r"`([^`]+)`", r"<code>\1</code>", t)
    t = re.sub(r"\*\*([^*]+)\*\*", r"<strong>\1</strong>", t)
    return t


def table(rows):
    cells = [[c.strip() for c in r.strip().strip("|").split("|")] for r in rows]
    head, body = cells[0], cells[2:]
    num = re.compile(r"^[—0-9.,×()+\- ]+[A-Za-z/µ%]*$")
    out = ['<div class="tw"><table><thead><tr>']
    out += [f"<th>{inline(c)}</th>" for c in head]
    out.append("</tr></thead><tbody>")
    for r in body:
        out.append("<tr>" + "".join(
            f'<td class="{"n" if i and num.match(c or "x") else ""}">{inline(c)}</td>' for i, c in enumerate(r)) + "</tr>")
    out.append("</tbody></table></div>")
    return "".join(out)


out, i, title = [], 0, ""
while i < len(lines):
    l = lines[i]
    if l.startswith("```"):
        j = i + 1
        while not lines[j].startswith("```"):
            j += 1
        out.append("<pre>" + html.escape("\n".join(lines[i + 1:j])) + "</pre>")
        i = j + 1
    elif l.startswith("# "):
        title = l[2:]
        out.append(f"<h1>{inline(title)}</h1>")
        i += 1
    elif l.startswith("## "):
        out.append(f"<h2>{inline(l[3:])}</h2>")
        i += 1
    elif l.lstrip().startswith("|"):
        j = i
        while j < len(lines) and lines[j].lstrip().startswith("|"):
            j += 1
        out.append(table(lines[i:j]))
        i = j
    elif re.match(r"^(- |[0-9]+\. )", l):
        ordered = not l.startswith("- ")
        items = []
        while i < len(lines) and re.match(r"^(- |[0-9]+\. )", lines[i]):
            text = [re.sub(r"^(- |[0-9]+\. )", "", lines[i])]
            i += 1
            parts = []
            while i < len(lines) and (lines[i].startswith("  ") or (lines[i] == "" and i + 1 < len(lines) and lines[i + 1].startswith("  "))):
                if lines[i].lstrip().startswith("|"):
                    j = i
                    while j < len(lines) and lines[j].lstrip().startswith("|"):
                        j += 1
                    parts.append(("p", " ".join(text)))
                    parts.append(("t", table(lines[i:j])))
                    text, i = [], j
                else:
                    if lines[i].strip():
                        text.append(lines[i].strip())
                    i += 1
            parts.append(("p", " ".join(text)))
            items.append("".join(inline(c) if k == "p" else c for k, c in parts if c))
        tag = "ol" if ordered else "ul"
        out.append(f"<{tag}>" + "".join(f"<li>{x}</li>" for x in items) + f"</{tag}>")
    elif l.strip():
        j = i
        while j < len(lines) and lines[j].strip() and not re.match(r"^(#|\||- |```|[0-9]+\. )", lines[j]):
            j += 1
        out.append("<p>" + inline(" ".join(lines[i:j])) + "</p>")
        i = j
    else:
        i += 1

CSS = """
:root {
  /* report layout: one reading column, tables allowed to run wider */
  --bg: #f6f7f9; --surface: #ffffff; --ink: #1b2330; --muted: #5a6577;
  --rule: #d9dee6; --accent: #1f5fae;
  --display: "IBM Plex Sans", "Segoe UI", system-ui, sans-serif;
  --body: "IBM Plex Sans", "Segoe UI", system-ui, sans-serif;
  --mono: "IBM Plex Mono", ui-monospace, "SFMono-Regular", monospace;
}
@media (prefers-color-scheme: dark) { :root:not([data-theme="light"]) {
  --bg: #12161c; --surface: #1a2029; --ink: #e3e8ef; --muted: #9aa5b5; --rule: #2e3744; --accent: #7fb0ec; color-scheme: dark; } }
:root[data-theme="dark"] { --bg: #12161c; --surface: #1a2029; --ink: #e3e8ef; --muted: #9aa5b5; --rule: #2e3744; --accent: #7fb0ec; color-scheme: dark; }
* { box-sizing: border-box; }
body { margin: 0; background: var(--bg); color: var(--ink); font: 16px/1.6 var(--body); }
main { max-width: 1080px; margin: 0 auto; padding: 40px 20px 80px; display: grid; gap: 14px; }
main > p, main > ul, main > ol, main > h1, main > h2 { max-width: 72ch; }
h1 { font: 600 2rem/1.2 var(--display); margin: 0 0 4px; text-wrap: balance; }
h2 { font: 600 1.3rem/1.3 var(--display); margin: 28px 0 0; padding-top: 18px; border-top: 1px solid var(--rule); text-wrap: balance; }
p, ul, ol { margin: 0; }
li { margin: 6px 0; }
li .tw { margin: 10px 0; }
code { font: 0.88em var(--mono); background: var(--surface); border: 1px solid var(--rule); border-radius: 4px; padding: 0 4px; }
pre { font: 13px/1.5 var(--mono); background: var(--surface); border: 1px solid var(--rule); border-radius: 6px; padding: 14px; overflow-x: auto; margin: 0; }
strong { color: var(--ink); }
.tw { overflow-x: auto; border: 1px solid var(--rule); border-radius: 6px; background: var(--surface); }
table { border-collapse: collapse; width: 100%; font-size: 14px; }
th, td { padding: 7px 12px; text-align: left; border-bottom: 1px solid var(--rule); vertical-align: top; }
th { font-weight: 600; color: var(--muted); background: var(--bg); white-space: nowrap; }
td.n { text-align: right; font-variant-numeric: tabular-nums; white-space: nowrap; }
tr:last-child td { border-bottom: 0; }
"""
page = f"""<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Grate Overhead Evaluation</title>
<link rel="preconnect" href="https://fonts.googleapis.com">
<link href="https://fonts.googleapis.com/css2?family=IBM+Plex+Mono&family=IBM+Plex+Sans:wght@400;600&display=swap" rel="stylesheet">
<style>{CSS}</style></head>
<body><main>
{chr(10).join(out)}
</main></body></html>
"""
open(dst, "w").write(page)
