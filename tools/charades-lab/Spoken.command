#!/bin/zsh
set -eu
cd "${0:A:h}"
python="$HOME/Library/Application Support/CharADEs/sensevoice-20250909/venv/bin/python"
if [[ ! -x "$python" ]]; then
  echo '本机语音模型尚未安装。请阅读本目录 README，运行 python3.13 -B setup_speech.py。'
  exit 1
fi
exec "$python" -EBs speech_server.py "$@"
