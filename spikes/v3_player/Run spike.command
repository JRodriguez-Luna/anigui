#!/bin/bash
# Double-click: plays your most recent Continue Watching episode in the 3.0 player spike.
# Or from Terminal: "spikes/v3_player/Run spike.command" <file or URL>
cd "$(dirname "$0")/../.." || exit 1
export PATH="/opt/homebrew/bin:/usr/local/bin:$PATH"
if [ ! -x .venv/bin/python ]; then
  echo "Setting up (first run, about a minute)…"
  python3 -m venv .venv || { echo "Could not create .venv"; read -r; exit 1; }
fi
if ! .venv/bin/python -c "import PySide6, certifi" 2>/dev/null || [ requirements.txt -nt .venv/.installed ]; then
  echo "Updating Python packages…"
  .venv/bin/python -m pip install -q --upgrade pip
  .venv/bin/python -m pip install -q -r requirements.txt || { echo "pip install failed"; read -r; exit 1; }
  touch .venv/.installed
fi
.venv/bin/python spikes/v3_player/main.py "$@" 2>spikes/v3_player/spike.log
echo
cat spikes/v3_player/results.txt 2>/dev/null
echo
echo "Saved to spikes/v3_player/results.txt (log: spike.log)"
