#!/usr/bin/env bash
# Run only inside disposable Debian/Ubuntu CI containers, never on a workstation.
set -euo pipefail
[[ ${CQ_DISPOSABLE_CI:-} == yes && $(command id -u) == 0 ]] || { builtin echo 'CI container only' >&2; exit 1; }
export DEBIAN_FRONTEND=noninteractive
command apt-get update
# Refresh security updates in this disposable pinned base.
command apt-get upgrade -y
command apt-get install -y --no-install-recommends ca-certificates git python3 python3-tk python3-coverage nodejs xvfb xauth openssh-client
command dpkg-query -W python3 python3-tk python3-coverage nodejs xvfb xauth openssh-client
