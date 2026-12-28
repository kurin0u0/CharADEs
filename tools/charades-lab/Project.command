#!/bin/zsh
set -eu
python="$HOME/Library/Application Support/CharADEs/sensevoice-20250909/venv/bin/python"
if [[ ! -x "$python" ]]; then
  echo '本机语音环境尚未安装。请阅读本目录 README，运行 python3.13 -B setup_speech.py。'
  exit 1
fi
export PATH="/opt/homebrew/bin:/usr/local/bin:$PATH"
exec "$python" -EBs "${0:A:h}/project_server.py" "$@"
