#!/bin/zsh
set -eu
exec "${0:A:h}/Project.command" --vite examples/checklist "$@"
