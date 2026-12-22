#!/usr/bin/env bash
set -euo pipefail
builtin cd -- "$(command dirname -- "$0")"
command bash install-and-verify.bash --uninstall
