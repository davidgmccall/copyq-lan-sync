"""Private, version-resolved direct dependency inventory for dpkg hosts."""
import argparse
import datetime
import json
import os
from pathlib import Path
import re
import subprocess
import uuid

# Package-name patterns only. Do not read local application or SSH config.
GROUPS = {
    'Python': r'python3(?:\.\d+)?|libpython3(?:\.\d+)?(?:-stdlib)?',
    'Tk': r'python3(?:\.\d+)?-tk|tk\d*\.?\d*|libtk\d+\.\d+|libtcl\d+\.\d+',
    'PyQt6': r'python3-pyqt6(?:\..+|-sip)?',
    'Qt': r'libqt6(?:core|gui|widgets|dbus)6(?:t64)?',
    'CopyQ': r'copyq(?:-plugins)?',
    'OpenSSH': r'openssh-(?:client|server)',
    'systemd': r'systemd|systemd-sysv',
    'Bash': r'bash', 'Coreutils': r'coreutils', 'Procps': r'procps',
    'Node.js': r'nodejs', 'Coverage.py': r'python3-coverage',
    'Xvfb': r'xvfb', 'xauth': r'xauth', 'Git': r'git',
}
FORMAT = '${db:Status-Abbrev}\t${Package}\t${Version}\t${Architecture}\t${source:Package}\t${source:Version}\n'


def parse(text):
    groups = {key: [] for key in GROUPS}
    for line in text.splitlines():
        fields = line.split('\t')
        if len(fields) != 6:
            raise ValueError('Unexpected dpkg-query output')
        status, name, version, arch, source, source_version = fields
        if not status.startswith('ii'):
            continue
        for group, pattern in GROUPS.items():
            if re.fullmatch(pattern, name):
                if not all((name, version, arch)):
                    raise ValueError('Missing package fields')
                groups[group].append((name, version, arch, source or name, source_version or version))
    return groups


def document(groups):
    packages, relationships = [], []
    for group, records in groups.items():
        for name, version, arch, source, source_version in sorted(set(records)):
            ident = 'SPDXRef-Package-' + str(len(packages)+1)
            packages.append({'SPDXID': ident, 'name': name, 'versionInfo': version,
                             'downloadLocation': 'NOASSERTION', 'filesAnalyzed': False,
                             'licenseConcluded': 'NOASSERTION', 'licenseDeclared': 'NOASSERTION',
                             'copyrightText': 'NOASSERTION',
                             'comment': f'Group: {group}; architecture: {arch}; source: {source}; source version: {source_version}'})
            relationships.append({'spdxElementId': 'SPDXRef-DOCUMENT', 'relationshipType': 'DESCRIBES', 'relatedSpdxElement': ident})
    missing = [group for group, records in groups.items() if not records]
    return {'spdxVersion': 'SPDX-2.3', 'dataLicense': 'CC0-1.0', 'SPDXID': 'SPDXRef-DOCUMENT',
            'name': 'CopyQ-LAN-Sync-selected-installed-packages',
            'documentNamespace': 'https://example.org/spdx/copyq-lan-sync/installed/'+str(uuid.uuid4()),
            'creationInfo': {'created': datetime.datetime.now(datetime.timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ'), 'creators': ['Tool: CopyQ-LAN-Sync-inventory']},
            'packages': packages, 'relationships': relationships,
            'comment': 'Selected installed dpkg packages only; not a transitive SBOM or CVE scan. Unresolved groups: '+(', '.join(missing) or 'none')+'. External builds and virtual environments need separate inventory.'}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    source = Path(__file__).resolve().parents[1]
    if args.output.resolve().is_relative_to(source):
        parser.error('Output must be outside source tree')
    os.umask(0o077)
    result = subprocess.run(['dpkg-query', '-W', '-f='+FORMAT], check=True, capture_output=True, text=True, timeout=60, env={**os.environ, 'LC_ALL': 'C'})
    groups = parse(result.stdout)
    report = document(groups)
    with args.output.open('x', encoding='utf-8') as stream:
        json.dump(report, stream, indent=2)
        stream.write('\n')
    for group, records in groups.items():
        for name, version, arch, src, srcver in sorted(set(records)):
            print(f'PACKAGE: {group}: {name} {version} {arch}; source={src} {srcver}')
        if not records:
            print(f'UNRESOLVED: {group}')
    print(f'PASS: selected installed inventory ({len(report["packages"])} packages); no vulnerability verdict')


if __name__ == '__main__':
    main()
