# SPDX-License-Identifier: GPL-3.0-only
# Copyright (C) 2026-2027 Kazuhiko Sugimoto, Ichiro Terashima
"""Display language of the windows (English, Japanese, Taiwanese Mandarin).

The on-screen text is written in English in the code and passed through
:func:`tr`, which returns the text in the current language::

    label.setText(tr("Stop recording"))
    status.setText(tr("{n} rows", n=rows))

Text that is stored in a table and shown later is marked with :func:`N_`
(which translates nothing) and passed through :func:`tr` when it is shown.

The translations are in :mod:`phlog.translations`. ``tests/test_i18n.py``
checks that no text is missing a translation.
"""

import sys

#: Selectable languages as ``(code, name shown in the Language menu)``.
LANGUAGES = [("en", "English"), ("ja", "日本語"), ("zh_TW", "台灣華語")]

#: Language used when none is set or the code is unknown.
DEFAULT_LANGUAGE = "en"

_lang = DEFAULT_LANGUAGE
_legacy = None


def N_(text):
    """Mark ``text`` as translatable without translating it.

    Use it for text that is kept in a table or sent between the processes and
    translated later with :func:`tr` or :func:`tr_obj`.

    Args:
        text: The English text.

    Returns:
        ``text`` unchanged.
    """
    return text


def set_language(code):
    """Select the display language.

    Args:
        code: A language code from :data:`LANGUAGES`. An unknown code selects
            :data:`DEFAULT_LANGUAGE`.
    """
    global _lang
    _lang = code if code in dict(LANGUAGES) else DEFAULT_LANGUAGE


def language():
    """Return the code of the current display language."""
    return _lang


def _legacy_key(text):
    """Return the English text for a Japanese text stored by a pre-release version.

    Before version 1.00 the texts in the code were Japanese, and some of them
    (buffer names, calibration notes) were saved in ``calibration.json``. This
    maps such a text to the English text that replaced it.

    Args:
        text: A text that is not a key of the translation table.

    Returns:
        The English text, or ``text`` unchanged when it is not a known
        Japanese text.
    """
    global _legacy
    if text.isascii():
        return text
    if _legacy is None:
        from .translations import T
        _legacy = {ja: en for en, (ja, _zh) in T.items()}
    return _legacy.get(text, text)


def tr(text, /, **kw):
    """Translate ``text`` into the current language and fill in its fields.

    Args:
        text: The English text. It may contain ``str.format`` fields such as
            ``{n}``.
        **kw: Values for the fields.

    Returns:
        The translated text with the fields filled in. Text without a
        translation is returned in English. If the translation cannot be
        formatted with ``kw``, the English text is formatted instead.
    """
    from .translations import T
    if text not in T:
        text = _legacy_key(text)
    s = text
    if _lang != "en":
        t = T.get(text)
        if t:
            s = t[0] if _lang == "ja" else t[1]
    if kw:
        try:
            return s.format(**kw)
        except (KeyError, IndexError, ValueError):
            return text.format(**kw)
    return s


def tr_obj(obj):
    """Translate a message sent by the recording process.

    The recording process does not know the display language. It sends a
    message as ``{"key": English text, "args": {...}}``, and the window
    translates it here. A value in ``args`` may itself be such a message.

    Args:
        obj: A message dictionary, a string, or any other object.

    Returns:
        The translated text. A string is returned unchanged and any other
        object is converted with ``str()``.
    """
    if isinstance(obj, dict) and "key" in obj:
        args = {k: tr_obj(v) for k, v in (obj.get("args") or {}).items()}
        return tr(obj["key"], **args)
    return obj if isinstance(obj, str) else str(obj)


def ui_fonts():
    """Return the preferred font families for the current language.

    The list holds the fonts of Windows, macOS and Linux in that order. Qt
    uses the first family that is installed; the caller appends the system
    default font as the last choice.

    Returns:
        A list of font family names.
    """
    fonts = {
        "en": {"win32": ["Segoe UI"], "darwin": [], "linux": []},
        "ja": {"win32": ["Yu Gothic UI", "Meiryo UI"],
               "darwin": ["Hiragino Sans"],
               "linux": ["Noto Sans CJK JP", "IPAGothic", "TakaoGothic"]},
        "zh_TW": {"win32": ["Microsoft JhengHei UI", "Microsoft JhengHei"],
                  "darwin": ["PingFang TC"],
                  "linux": ["Noto Sans CJK TC", "WenQuanYi Micro Hei"]},
    }[_lang]
    platform = sys.platform if sys.platform in ("win32", "darwin") else "linux"
    return list(fonts[platform])
