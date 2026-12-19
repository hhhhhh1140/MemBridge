#!/bin/zsh
cd -- "$(dirname -- "$0")" || exit 1
for py in /opt/anaconda3/bin/python3 /opt/homebrew/bin/python3 /usr/local/bin/python3 "$(command -v python3)" /usr/bin/python3; do
    if [[ -x "$py" ]] && "$py" -B -c 'import sys; sys.exit(sys.version_info < (3,9))'; then
        exec "$py" -B launch.py
    fi
done
print '需要 Python 3.9 或更高版本。'
read -r '?按回车退出'
