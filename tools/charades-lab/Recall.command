#!/bin/zsh -f
# Finder, Terminal and Desktop symlinks all resolve the same versioned entry.
set -eu
if (( $# )); then
  echo 'Recall.command 只运行随附的只读样例，无需参数。' >&2
  exit 2
fi
cd "${0:A:h}"
python="$HOME/Library/Application Support/CharADEs/sensevoice-20250909/venv/bin/python"
if [[ ! -x "$python" ]]; then
  echo '缺少本机语音环境。请按本目录 README 安装 SenseVoice 和视觉模型，再双击 Recall.command。' >&2
  exit 1
fi
unset OPENAI_API_KEY ANTHROPIC_API_KEY
export PATH="/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin"
exec "$python" -EBsu recall_trial.py
