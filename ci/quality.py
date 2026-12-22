"""Limited offline source policy and optional external analyzers. No live data."""
import argparse
import ast
import json
from pathlib import Path
import re
import shutil
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
MODULES = ('filesync', 'gui', 'installer', 'live', 'peer', 'service', 'settings', 'startup', 'storage', 'tray')
PINS = {'actions/checkout': '3d3c42e5aac5ba805825da76410c181273ba90b1',
        'actions/upload-artifact': 'cf430e030ddbb5b0abf93d22962f4752f3646cd9'}
IMAGES = ('ubuntu:24.04@sha256:541f4bc68ba6724c7bbf055e3f8e9fd1be134f690a5521a22e7904249ed82f09',
          'debian:trixie@sha256:9c6e381421d0f48d1b8133e573f33c185ee16cbf505eda9c4a8a4791b25ea8a6')
# Deliberately narrow patterns; this is not a comprehensive secret scanner.
SECRETS = re.compile(r'-----BEGIN (?:[A-Z0-9]+ )*PRIVATE KEY-----|\b(?:gh[pousr]_[A-Za-z0-9]{30,}|github_pat_[A-Za-z0-9_]{40,}|glpat-[A-Za-z0-9_-]{20,}|AKIA[A-Z0-9]{16})\b')

def source_issues(source):
    issues = []
    for node in ast.walk(ast.parse(source)):
        if not isinstance(node, ast.Call):
            continue
        if any(k.arg == 'shell' and not (isinstance(k.value, ast.Constant) and k.value.value is False) for k in node.keywords):
            issues.append((node.lineno, 'non-false shell argument'))
        if isinstance(node.func, ast.Name) and node.func.id in {'eval', 'exec'}:
            issues.append((node.lineno, 'dynamic Python evaluation'))
        if isinstance(node.func, ast.Attribute) and isinstance(node.func.value, ast.Name) and (node.func.value.id, node.func.attr) in {('os', 'system'), ('os', 'popen'), ('pickle', 'load'), ('pickle', 'loads')}:
            issues.append((node.lineno, 'unsafe API'))
    return issues

def workflow_issues(github, gitlab):
    issues = []
    uses = re.findall(r'^\s*-?\s*uses:\s*([^\s#]+)', github, re.M)
    if sorted(uses) != sorted(f'{k}@{v}' for k,v in PINS.items()):
        issues.append('unexpected action references')
    for image in IMAGES:
        if image not in github or image not in gitlab:
            issues.append('missing image pin')
    if 'persist-credentials: false' not in github or 'contents: read' not in github:
        issues.append('checkout or token policy missing')
    if re.search(r'\b(?:pull_request_target|workflow_run|write-all|privileged)\b|\b[a-z_-]+:\s*write\b', github + '\n' + gitlab):
        issues.append('unexpected privileged CI feature')
    return issues

def audit():
    errors = []
    for name in MODULES:
        errors.extend(f'{name}.py:{n}: {issue}' for n, issue in source_issues((ROOT / (name+'.py')).read_bytes()))
    for path in sorted(ROOT.rglob('*')):
        if not path.is_file() or any(p in {'.git', 'ci-reports', '__pycache__'} for p in path.relative_to(ROOT).parts) or path.suffix not in {'.py', '.bash', '.md', '.txt', '.yml', '.yaml', '.json', '.service'}:
            continue
        # This scanner and its fixtures necessarily contain token syntax.
        if path.relative_to(ROOT).as_posix() in {'ci/quality.py', 'ci/test_quality.py'}:
            continue
        for n, line in enumerate(path.read_text(encoding='utf-8').splitlines(), 1):
            if SECRETS.search(line):
                errors.append(f'{path.relative_to(ROOT)}:{n}: possible credential (value suppressed)')
    errors.extend(workflow_issues((ROOT/'.github/workflows/ci.yml').read_text(), (ROOT/'.gitlab-ci.yml').read_text()))
    sbom = json.loads((ROOT/'docs/dependencies.spdx.json').read_text())
    ids = {p['SPDXID'] for p in sbom['packages']}
    if len(ids) != len(sbom['packages']) or any(r['spdxElementId'] not in ids | {'SPDXRef-DOCUMENT'} or r['relatedSpdxElement'] not in ids for r in sbom['relationships']):
        errors.append('invalid dependency inventory references')
    if errors:
        for error in errors: print('FAIL:', error)
        return 1
    print('PASS: limited Python source policy, credential patterns, CI pins and dependency inventory references')
    return 0

def external():
    # No installation or fetching. Tool output is only about the source tree.
    specs = [('ruff', ['check', '--no-cache', '--select', 'E9,F', *[n+'.py' for n in MODULES]]),
             ('bandit', ['-q', '-ll', *[n+'.py' for n in MODULES]]),
             ('shellcheck', ['--severity=warning', *[str(p.relative_to(ROOT)) for p in sorted(ROOT.rglob('*.bash')) if not any(part in {'.git','ci-reports'} for part in p.relative_to(ROOT).parts)]])]
    failed = False
    for name, args in specs:
        binary = shutil.which(name)
        if not binary:
            print('NOT RUN: missing', name, flush=True); failed = True; continue
        print('EXEC:', name, flush=True)
        try:
            result = subprocess.run([binary, *args], cwd=ROOT, timeout=120, check=False)
            print(f"RESULT: {name} exit={result.returncode}", flush=True)
            if result.returncode: failed = True
        except (OSError, subprocess.TimeoutExpired):
            print('FAIL: analyzer execution:', name); failed = True
    return int(failed)

if __name__ == '__main__':
    parser = argparse.ArgumentParser(); parser.add_argument('--external', action='store_true'); args = parser.parse_args()
    result = audit()
    if args.external: result |= external()
    sys.exit(result)
