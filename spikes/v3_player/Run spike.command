#!/bin/bash
# Double-click: plays your most recent Continue Watching episode in the 3.0 player spike.
# Drop a video file onto this script's Terminal window first to play that instead.
cd "$(dirname "$0")/../.." || exit 1
export PATH="/opt/homebrew/bin:/usr/local/bin:$PATH"
if [ ! -x .venv/bin/python ]; then
  echo "Run AniGUI.command once first (it sets up .venv)."; read -r; exit 1
fi
.venv/bin/python spikes/v3_player/main.py "$@"
echo
echo "Results saved to spikes/v3_player/results.txt"
