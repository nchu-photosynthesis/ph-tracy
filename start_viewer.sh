#!/usr/bin/env bash
# SPDX-License-Identifier: GPL-3.0-only
# Copyright (C) 2026-2027 Kazuhiko Sugimoto, Ichiro Terashima
#
# Open the viewer, optionally with a data file. For Linux and macOS.
# Usage:  bash start_viewer.sh [file.csv]
FILE=""
if [ -n "$1" ]; then
  case "$1" in
    /*) FILE="$1" ;;
    *) FILE="$PWD/$1" ;;
  esac
fi
cd "$(dirname "$0")" || exit 1
if [ ! -x .venv/bin/python ]; then
  echo "Run setup first:  bash setup.sh"
  exit 1
fi
if [ -n "$FILE" ]; then
  nohup .venv/bin/python -m phlog.launcher --view "$FILE" >/dev/null 2>&1 &
else
  nohup .venv/bin/python -m phlog.launcher --view >/dev/null 2>&1 &
fi
