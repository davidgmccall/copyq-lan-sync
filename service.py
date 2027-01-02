"""Desktop session service controller, no clipboard polling or stored passwords."""
import os
from pathlib import Path
import subprocess
import stat
import re
import sys
import tempfile
import time

sys.path.insert(0, str(Path(__file__).resolve().parent))
import peer
import settings

UNIT = 'copyq-lan-sync.service'
TRAY_UNIT = 'copyq-lan-tray.service'
HERE = Path(__file__).resolve().parent
AUTOSTART = Path.home()/'.config/autostart/copyq-lan-sync.desktop'
ENV_KEYS = ('DISPLAY','WAYLAND_DISPLAY','XAUTHORITY','XDG_RUNTIME_DIR',
            'XDG_SESSION_TYPE','XDG_CURRENT_DESKTOP','DBUS_SESSION_BUS_ADDRESS',
            'SSH_AUTH_SOCK','QT_QPA_PLATFORM','PATH','LANG','LC_ALL')


def systemctl(*args):
    return subprocess.run(['systemctl','--user',*args], stdout=subprocess.PIPE,
                          stderr=subprocess.PIPE, text=True, timeout=8)


def state():
    try:
        p = systemctl('show','--property=ActiveState','--value',UNIT)
        if p.returncode == 0 and p.stdout.strip() in ('active','inactive','activating','deactivating','failed','reloading'):
            return p.stdout.strip()
    except (OSError, subprocess.TimeoutExpired):
        pass
    return 'unavailable'


def atomic_text(path, content):
    fd, name = tempfile.mkstemp(prefix='.copyq-lan-', dir=path.parent)
    try:
        with os.fdopen(fd, 'w', encoding='utf-8') as f:
            f.write(content); f.flush(); os.fsync(f.fileno())
        os.replace(name, path)
    finally:
        if os.path.exists(name): os.unlink(name)


def session_env(environ):
    if not (environ.get('DISPLAY') or environ.get('WAYLAND_DISPLAY')):
        raise ValueError('Start from your graphical desktop')
    lines = []
    for k in ENV_KEYS:
        # Explicitly clear old session values if now absent.
        value = environ.get(k, '')
        if any(c in value for c in ('\n','\r','\x00')):
            raise ValueError('Unsupported desktop environment value')
        lines.append(k+'="'+value.replace('\\','\\\\').replace('"','\\"')+'"\n')
    return ''.join(lines)


def capture_session():
    atomic_text(peer.runtime()/'copyq-lan-sync.env', session_env(os.environ))


def action(verb):
    if verb not in ('start','stop','restart'):
        raise ValueError('Unknown service action')
    if verb != 'stop':
        capture_session()
    p = systemctl('--no-block',verb,UNIT)
    if p.returncode:
        raise RuntimeError('User service command failed; check systemctl --user status '+UNIT)


def applied(config):
    """Check the current ready service invocation against its loaded settings."""
    try:
        p = systemctl('show', '--property=ActiveState', '--property=InvocationID', UNIT)
        props = dict(line.split('=', 1) for line in p.stdout.splitlines() if '=' in line)
        invocation = props.get('InvocationID', '')
        if p.returncode or props.get('ActiveState') != 'active' or not re.fullmatch(r'[0-9a-f]{32}', invocation):
            return False
        fd = os.open(peer.runtime()/'copyq-lan-sync.applied', os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK)
        with os.fdopen(fd, 'r', encoding='ascii') as f:
            st = os.fstat(f.fileno())
            if not stat.S_ISREG(st.st_mode) or st.st_uid != os.getuid() or st.st_mode & 0o077 or st.st_size > 128:
                return False
            return f.read(128).strip() == invocation+' '+settings.fingerprint(config)
    except (OSError, ValueError, subprocess.TimeoutExpired):
        return False


def apply_running(config):
    """Wait for the Type=notify restart job, then check the runtime receipt."""
    capture_session()
    p = subprocess.run(['systemctl', '--user', 'restart', UNIT],
                       stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=200)
    if p.returncode or not applied(config):
        raise RuntimeError('Running service did not confirm the saved configuration')


def autostart_enabled(path=AUTOSTART):
    return path.is_file() and 'X-CopyQ-LAN-Sync-Managed=true' in path.read_text(encoding='utf-8').splitlines()


def set_autostart(enabled,path=AUTOSTART):
    if enabled:
        path.parent.mkdir(parents=True,exist_ok=True)
        if path.exists() and not autostart_enabled(path):
            raise ValueError('Existing autostart entry is not owned by this installer')
        # Desktop Exec quoting: reject unusual home paths rather than interpolate commands.
        exe = str(Path.home()/'.local/bin/copyq-lan-control')
        if any(c in exe for c in '\n\r"\\`$%'):
            raise ValueError('Unsupported home path for desktop launcher')
        atomic_text(path,'[Desktop Entry]\nType=Application\nName=CopyQ LAN Sync\nExec="'+exe+'" login\nTerminal=false\nX-CopyQ-LAN-Sync-Managed=true\n')
    elif autostart_enabled(path):
        path.unlink()
    if autostart_enabled(path) != enabled:
        raise RuntimeError('Login startup preference could not be verified')


def run_service():
    # CopyQ may start later than desktop autostart. Wait for it, not clipboard data.
    for _ in range(40):
        try:
            p = subprocess.run([str(peer.COPYQ),'size'],stdin=subprocess.DEVNULL,
                               stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,timeout=2)
            if p.returncode == 0:
                os.execv('/usr/bin/python3',['/usr/bin/python3','-I','-B',str(HERE/'peer.py'),'serve','--settings'])
        except (OSError, subprocess.TimeoutExpired):
            pass
        time.sleep(1)
    peer.log('STOP: CopyQ did not become available in this desktop session')
    return 1


def main():
    os.umask(0o077)
    args=sys.argv[1:]
    if args==['run']: return run_service()
    if args==['login']:
        if autostart_enabled():
            # Refresh the graphical environment even if a prior user session survived.
            action('restart')
        return 0
    if args==['tray']:
        capture_session()
        p = systemctl('--no-block','restart',TRAY_UNIT)
        return p.returncode
    if args==['status']:
        print(state()); return 0
    if len(args)==1 and args[0] in ('start','stop','restart'):
        action(args[0]); return 0
    return 2

if __name__=='__main__':
    try: sys.exit(main())
    except (OSError, ValueError, RuntimeError, subprocess.TimeoutExpired) as exc:
        peer.log('STOP: service control failed ('+type(exc).__name__+')'); sys.exit(1)
