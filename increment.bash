#!/usr/bin/env bash
set -euo pipefail
umask 077
builtin cd -- "$(command dirname -- "$0")"
command /usr/bin/python3 -B installer.py "$@"
