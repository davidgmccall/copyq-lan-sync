#!/usr/bin/env bash
set -euo pipefail
umask 077
builtin cd -- "$(command dirname -- "$0")"
command sha256sum --strict -c SHA256SUMS >/dev/null
command bash increment.bash "$@"
if [[ ${1:-} == --install ]]; then command bash increment.bash --verify; fi
