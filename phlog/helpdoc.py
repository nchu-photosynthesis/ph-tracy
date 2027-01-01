# SPDX-License-Identifier: GPL-3.0-only
# Copyright (C) 2026-2027 Kazuhiko Sugimoto, Ichiro Terashima
"""Help: show the user guide as a web page in the default browser.

**Help → How to use** converts ``docs/user_guide.md`` to an HTML page and
opens it. The conversion needs no extra package: :func:`md_to_html` handles the
Markdown that the guide uses, which is

* headings, paragraphs, bulleted and numbered lists (also nested);
* tables and fenced code blocks;
* `` `code` ``, ``**bold**``, ``*emphasis*`` and links.

Headings get the same ``id`` that GitHub gives them, so the links inside the
guide (``#display-language`` and so on) work in the page too.
"""

import html
import re
import tempfile
from pathlib import Path

from .config import APP_DIR

#: The user guide that the Help menu shows.
GUIDE = APP_DIR / "docs" / "user_guide.md"

#: Shown instead when the user guide is missing.
README = APP_DIR / "README.md"

#: Style sheet of the help page.
CSS = """
body { font-family: "Segoe UI", "Helvetica Neue", "Yu Gothic UI", "Microsoft JhengHei UI", sans-serif; line-height: 1.6;
       color: #222; max-width: 980px; margin: 24px auto; padding: 0 24px; }
h1 { border-bottom: 2px solid #1e5aa8; padding-bottom: 6px; color: #163f75; }
h2 { border-bottom: 1px solid #c8d2de; padding-bottom: 4px; margin-top: 2em; color: #163f75; }
h3 { margin-top: 1.6em; color: #1e5aa8; }
code { background: #f0f3f7; padding: 1px 4px; border-radius: 3px; font-family: Consolas, Menlo, monospace; font-size: 92%; }
pre { background: #f4f6f9; border: 1px solid #dde3ea; padding: 10px 12px; overflow-x: auto; border-radius: 4px; }
pre code { background: none; padding: 0; }
table { border-collapse: collapse; margin: 10px 0; }
th, td { border: 1px solid #c8d2de; padding: 4px 10px; vertical-align: top; text-align: left; }
th { background: #eef4fb; }
a { color: #1e5aa8; }
nav { background: #f7f9fc; border: 1px solid #dde3ea; padding: 8px 16px; border-radius: 4px; }
nav ul { margin: 4px 0; padding-left: 20px; }
"""


def slug(text, used):
    """Make the ``id`` of a heading, as GitHub does.

    Tags are removed, the text is lower-cased, characters other than letters,
    digits, ``-`` and spaces are dropped, and spaces become ``-``. A repeated
    heading gets ``-1``, ``-2`` and so on.

    Args:
        text: The heading as HTML.
        used: The set of ids already given. The new id is added to it.

    Returns:
        The id.
    """
    s = re.sub(r"<[^>]+>", "", text).strip().lower()
    s = re.sub(r"[^\w\- ]", "", s)
    s = s.replace(" ", "-")
    base, k = s, 1
    while s in used:
        s = f"{base}-{k}"
        k += 1
    used.add(s)
    return s


def inline(text):
    """Convert the inline Markdown of one piece of text to HTML.

    Handles `` `code` ``, ``[text](target)``, ``**bold**`` and
    ``*emphasis*``, and escapes ``<``, ``>`` and ``&``. Text inside
    backquotes is not interpreted.

    Args:
        text: Markdown text without block structure.

    Returns:
        The HTML.
    """
    codes = []

    def keep(m):
        codes.append(html.escape(m.group(1)))
        return f"\x00{len(codes) - 1}\x00"

    t = re.sub(r"`([^`]+)`", keep, text)
    t = html.escape(t, quote=False)
    t = re.sub(r"\[([^\]]+)\]\(([^)\s]+)\)", lambda m: f'<a href="{html.escape(m.group(2))}">{m.group(1)}</a>', t)
    t = re.sub(r"\*\*(.+?)\*\*", r"<strong>\1</strong>", t)
    t = re.sub(r"(?<![\w*])\*([^*\s][^*]*?)\*(?![\w*])", r"<em>\1</em>", t)
    return re.sub(r"\x00(\d+)\x00", lambda m: f"<code>{codes[int(m.group(1))]}</code>", t)


def _cells(line):
    """Split one row of a Markdown table into its cells (``\\|`` does not split)."""
    line = line.strip()
    if line.startswith("|"):
        line = line[1:]
    if line.endswith("|"):
        line = line[:-1]
    return [c.strip() for c in re.split(r"(?<!\\)\|", line)]


#: Matches a list item and captures its indentation, its marker (``-``, ``*`` or ``1.``) and its text.
LIST_RE = re.compile(r"^(\s*)([-*]|\d+\.)\s+(.*)$")


def md_to_html(md):
    """Convert a Markdown document to a complete HTML page.

    Only the subset of Markdown described in the module docstring is
    understood. The first-level heading becomes the page title, and a table of
    contents of the second-level headings is placed after it.

    Args:
        md: The Markdown text.

    Returns:
        The HTML page as text.
    """
    lines = md.splitlines()
    out, used, toc = [], set(), []
    para = []
    stack = []  # open lists, as (indent, tag)

    def flush_para():
        if para:
            out.append("<p>" + inline(" ".join(para)) + "</p>")
            para.clear()

    def close_lists(to_indent=-1):
        while stack and stack[-1][0] > to_indent:
            out.append(f"</li></{stack.pop()[1]}>")

    i = 0
    while i < len(lines):
        line = lines[i]
        if line.strip().startswith("```"):
            flush_para()
            close_lists()
            body = []
            i += 1
            while i < len(lines) and not lines[i].strip().startswith("```"):
                body.append(lines[i])
                i += 1
            out.append("<pre><code>" + html.escape("\n".join(body)) + "</code></pre>")
            i += 1
            continue
        m = re.match(r"^(#{1,6})\s+(.*)$", line)
        if m:
            flush_para()
            close_lists()
            level = len(m.group(1))
            text = inline(m.group(2))
            hid = slug(text, used)
            out.append(f'<h{level} id="{hid}">{text}</h{level}>')
            if level == 2:
                toc.append((hid, text))
            i += 1
            continue
        if line.strip().startswith("|") and i + 1 < len(lines) and re.match(r"^\s*\|?\s*:?-+", lines[i + 1]):
            flush_para()
            close_lists()
            head = _cells(line)
            rows = []
            i += 2
            while i < len(lines) and lines[i].strip().startswith("|"):
                rows.append(_cells(lines[i]))
                i += 1
            t = ["<table><thead><tr>" + "".join(f"<th>{inline(c)}</th>" for c in head) + "</tr></thead><tbody>"]
            for r in rows:
                t.append("<tr>" + "".join(f"<td>{inline(c)}</td>" for c in r) + "</tr>")
            out.append("".join(t) + "</tbody></table>")
            continue
        m = LIST_RE.match(line)
        if m:
            flush_para()
            indent = len(m.group(1).replace("\t", "    "))
            tag = "ol" if m.group(2)[0].isdigit() else "ul"
            if stack and indent > stack[-1][0]:
                out.append(f"<{tag}><li>")
                stack.append((indent, tag))
            else:
                close_lists(indent)
                if stack and stack[-1][0] == indent and stack[-1][1] != tag:
                    out.append(f"</li></{stack.pop()[1]}>")  # a bulleted list changed to a numbered one, or back
                if stack and stack[-1][0] == indent:
                    out.append("</li><li>")
                else:
                    out.append(f"<{tag}><li>")
                    stack.append((indent, tag))
            out.append(inline(m.group(3)))
            i += 1
            continue
        if not line.strip():
            flush_para()
            # Close the lists unless the next text is an indented continuation or another item.
            nxt = next((ln for ln in lines[i + 1:] if ln.strip()), "")
            if stack and not (LIST_RE.match(nxt) or nxt.startswith("  ")):
                close_lists()
            i += 1
            continue
        if stack and line.startswith(" "):
            out.append(" " + inline(line.strip()))  # continuation line of a list item
            i += 1
            continue
        close_lists()
        para.append(line.strip())
        i += 1
    flush_para()
    close_lists()
    title = re.sub(r"<[^>]+>", "", next((o for o in out if o.startswith("<h1")), "<h1>Help</h1>"))
    nav = ""
    if toc:
        nav = "<nav><strong>Contents</strong><ul>" + "".join(f'<li><a href="#{h}">{t}</a></li>' for h, t in toc) + "</ul></nav>"
    body = "\n".join(out)
    if nav and "</h1>" in body:
        k = body.index("</h1>") + 5
        body = body[:k] + "\n" + nav + body[k:]
    return (f'<!DOCTYPE html>\n<html lang="en"><head><meta charset="utf-8"><title>{html.escape(title)}</title>'
            f"<style>{CSS}</style></head><body>\n{body}\n</body></html>\n")


def guide_path():
    """Return the document that the Help menu shows.

    Returns:
        :data:`GUIDE` if it exists, otherwise :data:`README`.
    """
    return GUIDE if GUIDE.is_file() else README


#: Matches a link to another Markdown page of the documentation in the HTML that was made.
_MD_LINK = re.compile(r'href="([\w\-]+)\.md(#[^"]*)?"')


def build_help(source=None, out_dir=None):
    """Convert the user guide to HTML and write the page.

    The other Markdown pages in the same folder (installation, development) are
    converted too, and the links between the pages are changed from ``.md`` to
    ``.html``, so that they work in the browser.

    Args:
        source: The Markdown file to show. Defaults to :func:`guide_path`.
        out_dir: Folder for the pages. Defaults to ``phlog_help`` in the
            system's temporary folder.

    Returns:
        The path of the HTML file made from ``source``.
    """
    source = Path(source or guide_path())
    out_dir = Path(out_dir or Path(tempfile.gettempdir()) / "phlog_help")
    out_dir.mkdir(parents=True, exist_ok=True)
    for md in sorted(source.parent.glob("*.md")):
        page = md_to_html(md.read_text(encoding="utf-8"))
        page = _MD_LINK.sub(lambda m: f'href="{m.group(1)}.html{m.group(2) or ""}"', page)
        (out_dir / (md.stem + ".html")).write_text(page, encoding="utf-8")
    return out_dir / (source.stem + ".html")


def open_help():
    """Open the user guide in the default browser.

    Returns:
        The path of the HTML file that was opened.
    """
    from PySide6 import QtCore, QtGui
    path = build_help()
    QtGui.QDesktopServices.openUrl(QtCore.QUrl.fromLocalFile(str(path)))
    return path
