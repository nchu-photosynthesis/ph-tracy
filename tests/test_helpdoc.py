# SPDX-License-Identifier: GPL-3.0-only
# Copyright (C) 2026-2027 Kazuhiko Sugimoto, Ichiro Terashima
"""Tests of the help page (the user guide converted to HTML, ``phlog.helpdoc``).

They check that headings, tables, code and links are converted correctly.
"""

import re
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from phlog.helpdoc import build_help, guide_path, md_to_html  # noqa: E402


def test_user_guide_converts():
    """The user guide becomes a whole HTML page: every link has its target, all tables and code blocks are converted."""
    guide = ROOT / "docs" / "user_guide.md"
    md = guide.read_text(encoding="utf-8")
    out = build_help(guide, tempfile.mkdtemp())
    assert out.name == "user_guide.html"
    h = out.read_text(encoding="utf-8")
    assert h.startswith("<!DOCTYPE html>") and "<title>" in h
    ids = set(re.findall(r'id="([^"]+)"', h))
    links = re.findall(r'href="#([^"]+)"', h)
    assert links and all(a in ids for a in links), [a for a in links if a not in ids]
    n_tables = sum(1 for i, ln in enumerate(md.splitlines()[:-1])
                   if ln.strip().startswith("|") and re.match(r"^\s*\|?\s*:?-+", md.splitlines()[i + 1]))
    assert h.count("<table>") == n_tables
    assert h.count("<pre>") == md.count("```") // 2
    body = re.sub(r"<pre>.*?</pre>", "", h, flags=re.S)
    assert "**" not in body and "|---" not in body and "](" not in body


def test_links_between_the_pages():
    """Every page of the documentation is converted, and a link to another page points at its HTML file."""
    out = build_help(ROOT / "docs" / "user_guide.md", tempfile.mkdtemp())
    pages = {p.name for p in out.parent.glob("*.html")}
    assert {"user_guide.html", "installation.html", "development.html"} <= pages, pages
    for page in pages:
        h = (out.parent / page).read_text(encoding="utf-8")
        assert '.md"' not in h and ".md#" not in h, page
        for target, anchor in re.findall(r'href="([\w\-]+\.html)(#[^"]*)?"', h):
            assert target in pages, (page, target)
            if anchor:
                assert f'id="{anchor[1:]}"' in (out.parent / target).read_text(encoding="utf-8"), (page, target, anchor)


def test_help_shows_the_user_guide():
    """The Help menu shows docs/user_guide.md."""
    assert guide_path() == ROOT / "docs" / "user_guide.md"


def test_markdown_subset():
    """``md_to_html`` converts headings, nested and numbered lists, a table, a code block, a link and emphasis."""
    h = md_to_html("# T\n\n## A b\n\n- one `x<y`\n  - two **bold**\n- three\n\n1. first\n2. second\n\n"
                   "| a | b |\n|---|---|\n| 1 | [l](#a-b) |\n\n```\n<raw>\n```\ntext *it*\n")
    assert '<h2 id="a-b">' in h and "<code>x&lt;y</code>" in h and "<strong>bold</strong>" in h
    body = h.split("</nav>", 1)[1]  # the bullet list of the table of contents is not counted
    assert body.count("<ul>") == 2 and body.count("<ol>") == 1 and '<a href="#a-b">l</a>' in body
    assert re.search(r"</ul>\s*<ol>", body)  # after the bullet list, a separate numbered list
    assert "&lt;raw&gt;" in h and "<em>it</em>" in h


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            fn()
            print("ok", name)
