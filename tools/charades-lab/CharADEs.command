#!/bin/zsh
set -eu
cd "${0:A:h}"
export PATH="/Library/Frameworks/Python.framework/Versions/3.13/bin:/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin:$PATH"
exec python3 -B serve.py
