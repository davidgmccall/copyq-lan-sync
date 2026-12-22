#!/usr/bin/env bash
set -euo pipefail
builtin cd -- "$(command dirname -- "$0")"
command sha256sum --strict -c SHA256SUMS >/dev/null
command bash increment.bash --verify
