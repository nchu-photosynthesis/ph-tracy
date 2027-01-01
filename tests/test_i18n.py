# SPDX-License-Identifier: GPL-3.0-only
# Copyright (C) 2026-2027 Kazuhiko Sugimoto, Ichiro Terashima
"""Check that every on-screen text has a Japanese and a Taiwanese Mandarin translation.

The texts in the code are English. Each text passed to ``tr()`` or ``N_()``
must be a key of ``phlog.translations.T`` (or be listed in ``SAME`` below), and
its translations must use the same ``{}`` field names.
"""

import ast
import string
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from phlog.i18n import set_language, tr, tr_obj  # noqa: E402
from phlog.translations import T  # noqa: E402

# Texts that are the same in every language.
SAME = {"pH", "{err}", "DIN 19267 pH 1.09", "DIN 19267 pH 4.65", "DIN 19267 pH 6.79",
        "DIN 19267 pH 9.23", "DIN 19267 pH 12.75"}


def keys_in_code():
    """Return ``(file name, text)`` for every literal text passed to ``tr()`` or ``N_()``."""
    keys = []
    for f in sorted((ROOT / "phlog").glob("*.py")):
        if f.name == "translations.py":
            continue
        for node in ast.walk(ast.parse(f.read_text(encoding="utf-8"))):
            if isinstance(node, ast.Call):
                fn = node.func.id if isinstance(node.func, ast.Name) else getattr(node.func, "attr", None)
                if (fn in ("tr", "N_") and node.args and isinstance(node.args[0], ast.Constant)
                        and isinstance(node.args[0].value, str)):
                    keys.append((f.name, node.args[0].value))
    return keys


def texts_in_code():
    """Return every string constant in the code (texts reach ``tr()`` through variables too)."""
    found = set()
    for f in sorted((ROOT / "phlog").glob("*.py")):
        if f.name == "translations.py":
            continue
        for node in ast.walk(ast.parse(f.read_text(encoding="utf-8"))):
            if isinstance(node, ast.Constant) and isinstance(node.value, str):
                found.add(node.value)
    return found


def fields(s):
    """Return the sorted ``{}`` field names of a format string."""
    return sorted(name for _, name, _, _ in string.Formatter().parse(s) if name)


def test_all_translated():
    missing, bad = [], []
    for fname, k in keys_in_code():
        if k in SAME:
            continue
        if k not in T:
            missing.append(f"{fname}: {k!r}")
            continue
        ja, zh = T[k]
        if not ja or not zh:
            bad.append(f"empty: {k!r}")
        for lang, s in (("ja", ja), ("zh_TW", zh)):
            if fields(s) != fields(k):
                bad.append(f"{lang} placeholders differ: {k!r} -> {s!r}")
    assert not missing, "missing translations:\n" + "\n".join(missing)
    assert not bad, "\n".join(bad)


def test_english_keys_are_english():
    """The keys are English: no Japanese or Chinese characters."""
    def cjk(s):
        return any("\u3040" <= ch <= "\u30ff" or "\u3400" <= ch <= "\u9fff" or "\uff00" <= ch <= "\uffef"
                   for ch in s)
    wrong = [k for k in T if cjk(k)]
    assert not wrong, wrong


def test_unused_entries():
    used = texts_in_code()
    unused = [k for k in T if k not in used]
    assert not unused, "unused translations:\n" + "\n".join(map(repr, unused))


def test_switch():
    set_language("ja")
    assert tr("Stop recording") == T["Stop recording"][0] != "Stop recording"
    assert tr("{n} rows", n=5) == T["{n} rows"][0].format(n=5)
    set_language("zh_TW")
    assert tr("Temperature") == T["Temperature"][1] != "Temperature"
    set_language("en")
    assert tr("Temperature") == "Temperature"
    assert tr("{n} rows", n=5) == "5 rows"
    # A field may be named "text" (error messages from the recording process).
    assert tr("[Error] {text}", text="x") == "[Error] x"
    assert tr_obj({"key": "[Recording] {text}", "args": {"text": {"key": "{err}", "args": {"err": "e"}}}}) \
        == "[Recording] e"
    # An unknown language code falls back to English.
    set_language("xx")
    assert tr("Temperature") == "Temperature"


def test_text_saved_by_pre_release_versions():
    """Japanese texts saved in calibration.json before version 1.00 are still translated."""
    ja = T["Phthalate"][0]
    set_language("en")
    assert tr(ja) == "Phthalate"
    set_language("zh_TW")
    assert tr(ja) == T["Phthalate"][1]
    set_language("en")


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            fn()
            print("ok", name)
