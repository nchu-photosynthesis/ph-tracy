#!/usr/bin/env bash
# SPDX-License-Identifier: GPL-3.0-only
# Copyright (C) 2026-2027 Kazuhiko Sugimoto, Ichiro Terashima
#
# Create .venv and install the packages (run once). For Linux and macOS.
# Usage:  bash setup.sh
# To use a particular Python, set PYTHON:  PYTHON=python3.12 bash setup.sh
cd "$(dirname "$0")" || exit 1
PY=${PYTHON:-python3}
if ! command -v "$PY" >/dev/null 2>&1; then
  echo "Python 3 was not found. Install Python 3.10 or later."
  exit 1
fi
if ! "$PY" -c 'import sys; sys.exit(0 if sys.version_info >= (3, 10) else 1)'; then
  echo "Python 3.10 or later is needed. Found: $("$PY" --version 2>&1)"
  exit 1
fi
if ! "$PY" -m venv .venv; then
  rm -rf .venv
  echo
  echo "Could not create the virtual environment."
  echo "On Ubuntu or Debian, install the missing parts and run this script again:"
  echo "  sudo apt install python3-venv python3-pip"
  exit 1
fi
.venv/bin/python -m pip install --upgrade pip || exit 1
.venv/bin/python -m pip install -r requirements.txt || exit 1
echo
echo "Done. Start the logger with:  bash start_logger.sh"
