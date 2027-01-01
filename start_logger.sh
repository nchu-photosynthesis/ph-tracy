#!/usr/bin/env bash
# SPDX-License-Identifier: GPL-3.0-only
# Copyright (C) 2026-2027 Kazuhiko Sugimoto, Ichiro Terashima
#
# Start the logger: the recording process (if it is not running) and the window.
# For Linux and macOS. The program runs in the background, so the terminal can be closed.
# Usage:  bash start_logger.sh
cd "$(dirname "$0")" || exit 1
if [ ! -x .venv/bin/python ]; then
  echo "Run setup first:  bash setup.sh"
  exit 1
fi
nohup .venv/bin/python -m phlog.launcher >/dev/null 2>&1 &
