#!/usr/bin/env bash
# Common offline test entry point: no live clipboard, remote hosts or services.
set -euo pipefail
builtin cd -- "$(command dirname -- "$0")"
mode=${1:---strict}
case "$mode" in --strict|--coverage) ;; *) builtin echo 'Usage: bash test.bash [--strict|--coverage]' >&2; exit 2;; esac
if (( $# > 1 )); then exit 2; fi
python=${CQ_PYTHON:-/usr/bin/python3}
python=$(command -v "$python") || { builtin echo 'FAIL: Python missing' >&2; exit 1; }
for tool in node Xvfb xauth; do command -v "$tool" >/dev/null || { builtin echo "FAIL: missing $tool" >&2; exit 1; }; done
command "$python" -B -c 'import tkinter; import sys; print(sys.version); assert sys.version_info >= (3, 12)'
command node --version
export PYTHONDONTWRITEBYTECODE=1
command sha256sum --strict -c SHA256SUMS >/dev/null
scratch=$(command mktemp -d)
trap 'command rm -rf -- "$scratch"' EXIT
export HOME="$scratch/home" XDG_CONFIG_HOME="$scratch/config" XDG_DATA_HOME="$scratch/data" XDG_CACHE_HOME="$scratch/cache" XDG_RUNTIME_DIR="$scratch/runtime"
command mkdir -m 700 -p "$HOME" "$XDG_CONFIG_HOME" "$XDG_DATA_HOME" "$XDG_CACHE_HOME" "$XDG_RUNTIME_DIR"
unset DBUS_SESSION_BUS_ADDRESS SSH_AUTH_SOCK WAYLAND_DISPLAY DISPLAY XAUTHORITY
# Parse every Python file without generating bytecode; shell syntax checks only.
command "$python" -B -c 'import ast,pathlib; [ast.parse(p.read_bytes(), filename=str(p)) for p in pathlib.Path(".").glob("*.py")]; print("PASS: Python syntax")'
for script in ./*.bash ci/*.bash; do command bash -n "$script"; done
builtin echo 'PASS: Bash syntax'
command "$python" -B ci/test_quality.py
command "$python" -B ci/test_installed_inventory.py
command "$python" -B ci/quality.py
runner=("$python" -B)
if [[ "$mode" == --coverage ]]; then
    command "$python" -B -m coverage --version
    export COVERAGE_FILE="$scratch/.coverage" COVERAGE_RCFILE="$PWD/ci/coveragerc"
    runner+=( -m coverage run --append )
fi
for t in test_peer.py test_filesync.py test_mesh.py test_settings.py test_service.py test_policy.py test_storage.py test_integration.py test_hook_js.py test_storage_js.py test_installer.py test_security.py test_runtime_paths.py test_tray_paths.py test_analyzer_fixes.py test_identity.py; do
    command "${runner[@]}" "$t"
done
builtin echo "START: isolated GUI regression suite"
for t in test_gui.py test_candidate.py test_ssh_gui.py; do
    command "$python" -B test_gui.py --headless "${runner[@]}" "$t"
done
if [[ "$mode" == --coverage ]]; then
    report=${CQ_REPORT_DIR:-$PWD/ci-reports}
    command mkdir -p -- "$report"
    command "$python" -B -m coverage report -m | command tee "$report/coverage.txt"
    command "$python" -B -m coverage xml -o "$report/coverage.xml"
fi
builtin echo 'PASS: all offline regression suites (no skipped suites)'
