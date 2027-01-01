# SPDX-License-Identifier: GPL-3.0-only
# Copyright (C) 2026-2027 Kazuhiko Sugimoto, Ichiro Terashima
"""Sphinx configuration of the pH-Tracy documentation (built on Read the Docs).

The pages are Markdown (MyST). The API reference is generated from the
docstrings in ``phlog`` by autodoc; napoleon reads the Google-style sections.

Build locally with::

    python -m pip install -r docs/requirements.txt
    python -m sphinx -b html docs docs/_build/html
"""
import os
import sys

sys.path.insert(0, os.path.abspath(".."))

from phlog import __version__  # noqa: E402

project = "pH-Tracy"
author = "Kazuhiko Sugimoto, Ichiro Terashima"
copyright = "2026-2027, Kazuhiko Sugimoto, Ichiro Terashima"
version = release = __version__

extensions = [
    "sphinx.ext.autodoc",
    "sphinx.ext.napoleon",
    "sphinx.ext.viewcode",
    "myst_parser",
]

# The windows need Qt, pyqtgraph and pyserial only when they run. The documentation is built
# without them, so that the build needs no display libraries.
autodoc_mock_imports = ["PySide6", "pyqtgraph", "serial"]
autodoc_default_options = {
    "members": True,
    "undoc-members": True,
    "show-inheritance": True,
    "member-order": "bysource",
}
autodoc_typehints = "description"
napoleon_google_docstring = True
napoleon_numpy_docstring = False
napoleon_include_init_with_doc = True

# Give the Markdown headings anchors, so that links such as user_guide.md#display-language work.
myst_heading_anchors = 3

exclude_patterns = ["_build"]
html_theme = "furo"
html_title = f"pH-Tracy {release}"
