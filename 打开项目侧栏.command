#!/bin/zsh
cd -- "$(dirname -- "$0")" || exit 1
for py in /opt/anaconda3/bin/python3 /opt/homebrew/bin/python3 /usr/local/bin/python3 "$(command -v python3)" /usr/bin/python3; do
  if [[ -x "$py" ]] && "$py" -B -c 'import sys;from PyQt5 import QtSvg,QtWidgets;sys.exit(sys.version_info < (3,9))' 2>/dev/null; then
    exec "$py" -B desktop.py
  fi
done
print '请安装图形依赖后重试：python3 -m pip install -r requirements-ui.txt'
read -r '?按回车退出'
