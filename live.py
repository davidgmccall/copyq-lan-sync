"""Read-only local installation audit; never reads clipboard contents or credentials."""
import hashlib
import os
from pathlib import Path
import socket
import stat
import subprocess
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
import settings

HERE = Path(__file__).resolve().parent
MODULES = ('filesync.py', 'gui.py', 'peer.py', 'service.py', 'settings.py', 'storage.py', 'tray.py')
UNITS = ('copyq-lan-sync.service', 'copyq-lan-tray.service')


def regular(path):
    s = path.lstat()
    if not stat.S_ISREG(s.st_mode) or s.st_uid != os.getuid() or s.st_nlink != 1:
        raise ValueError('Unexpected local file type or owner: ' + path.name)
    return s


def match(source, dest):
    regular(dest)
    if hashlib.sha256(source.read_bytes()).digest() != hashlib.sha256(dest.read_bytes()).digest():
        raise ValueError('Installed source differs: ' + dest.name)


def audit_files(source, home):
    for name in MODULES:
        match(source / name, home / '.local/lib/copyq-lan-sync' / name)
    for name in UNITS:
        match(source / name, home / '.config/systemd/user' / name)
    for launcher, module in [('copyq-lan-settings', 'gui.py'), ('copyq-lan-control', 'service.py')]:
        p = home / '.local/bin' / launcher
        s = regular(p)
        expected = '#!/usr/bin/env bash\nbuiltin exec /usr/bin/python3 -I -B "$HOME/.local/lib/copyq-lan-sync/' + module + '" "$@"\n'
        if p.read_text() != expected or not s.st_mode & stat.S_IXUSR:
            raise ValueError('Launcher mismatch: ' + launcher)
    print('PASS: seven runtime modules, two service units and two launchers match candidate source', flush=True)


def entry(path, marker, command):
    if not path.exists() and not path.is_symlink():
        return False
    regular(path)
    lines = path.read_text().splitlines()
    if lines.count(marker) != 1 or [x for x in lines if x.startswith('Exec=')] != [command] or any(x.lower() == 'hidden=true' for x in lines):
        raise ValueError('Unexpected managed autostart: ' + path.name)
    return True


def state(unit):
    result = subprocess.run(['systemctl', '--user', 'show', '--property=ActiveState', '--value', unit], capture_output=True, text=True, timeout=10)
    s = result.stdout.strip()
    if result.returncode or s not in {'active', 'inactive', 'activating', 'deactivating', 'failed', 'reloading'}:
        raise RuntimeError('User service manager unavailable')
    return s


def main():
    if os.getuid() == 0:
        raise ValueError('Run as normal desktop user')
    home = Path.home()
    audit_files(HERE, home)
    host = socket.gethostname().split('.')[0]
    if not settings.PATH.is_file():
        raise ValueError('No saved local settings; open settings and save')
    config = settings.load(host)
    print('PASS: private per-host settings valid; enabled peer count:', sum(p['enabled'] for p in config['peers'].values()), flush=True)
    auto = home / '.config/autostart'
    control = str(home / '.local/bin/copyq-lan-control')
    sync_auto = entry(auto / 'copyq-lan-sync.desktop', 'X-CopyQ-LAN-Sync-Managed=true', 'Exec="' + control + '" login')
    tray_auto = entry(auto / 'copyq-lan-tray.desktop', 'X-CopyQ-LAN-Tray-Managed=true', 'Exec="' + control + '" tray')
    print('INFO: sync login startup:', 'enabled' if sync_auto else 'disabled (local preference)', flush=True)
    if not tray_auto:
        raise ValueError('Tray login launcher missing')
    print('PASS: tray login launcher installed', flush=True)
    for unit in UNITS:
        s = state(unit)
        print('INFO:', unit, s, flush=True)
        if s == 'failed':
            raise RuntimeError('Service failed: ' + unit)
        if s != 'active':
            print('REVIEW: service not currently active; start via tray/settings if desired', flush=True)
    print('PASS: installed files and configuration; MANUAL: reboot/login and copy a harmless sample to another peer', flush=True)


if __name__ == '__main__':
    try:
        main()
    except (OSError, ValueError, RuntimeError, subprocess.TimeoutExpired) as exc:
        # Do not print settings contents or arbitrary subprocess output.
        print('STOP: local integration audit failed (' + type(exc).__name__ + ')', flush=True)
        sys.exit(1)
