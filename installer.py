"""Per-user install, verify, uninstall and recovery; never copies clipboard data."""
import argparse
import base64
import fcntl
import hashlib
import json
import os
from pathlib import Path
import socket
import stat
import subprocess
import sys
import tempfile
import time
from contextlib import contextmanager

import live
import settings
import startup

SOURCE = Path(__file__).resolve().parent
STATE = '.local/state/copyq-lan-sync-installer'
SYNC_AUTO = '.config/autostart/copyq-lan-sync.desktop'
TRAY_AUTO = '.config/autostart/copyq-lan-tray.desktop'
# Exact accepted legacy application hashes, not personal configuration.
LEGACY = {
    'service.py': '434a079229959ef3cf00320cad9f456a9ffc8d0e5cdb0d3435feff64164ff04e',
    'filesync.py': '143b52e11173a469dc546e4c97b1df142126fe20ebce3aa2d490fb8fc0d15e60',
    'copyq-lan-sync.service': '850dde211e5c18fb1d99cd8eadf870166aa20e26a55b4d7a942698d11d1b6cc3',
    'copyq-lan-tray.service': 'f8096cccbba5718a5b88feffed217d20b02123907c6a3e9982e70ad14b1b332e',
    'peer.py': '271fa1a5a734c719fc11e0bd1e5838a69188560d81d69f08417a44f737071f7c',
    'gui.py': 'df6ac7f31c7dc34778b3d598fcd48530dfbd9741d3c241566b5e62ef3b1e90f4',
    'settings.py': '28ab97a9d30f44b87487577f6fa4c2d18a376f747922109d4ed6ca401f09fbff',
}

def log(message):
    print(time.strftime('%FT%T%z'), message, flush=True)

def sha(data): return hashlib.sha256(data).hexdigest()

def targets(home, source=SOURCE):
    """Fixed allowlist, including only application-owned launchers."""
    control = str(home/'.local/bin/copyq-lan-control')
    if any(c in control for c in '\n\r"\\`$%'):
        raise ValueError('Unsupported home path for desktop launchers')
    out = {}
    for n in live.MODULES:
        out['.local/lib/copyq-lan-sync/'+n] = ((source/n).read_bytes(), 0o700 if n in ('peer.py','service.py','gui.py','tray.py') else 0o600)
    for n in live.UNITS:
        out['.config/systemd/user/'+n] = ((source/n).read_bytes(), 0o600)
    for n,m in [('settings','gui.py'),('control','service.py')]:
        out['.local/bin/copyq-lan-'+n] = (('#!/usr/bin/env bash\nbuiltin exec /usr/bin/python3 -I -B "$HOME/.local/lib/copyq-lan-sync/'+m+'" "$@"\n').encode(),0o700)
    def entry(name, exe, extra):
        return ('[Desktop Entry]\nType=Application\nName='+name+'\n'+extra[0]+'Exec='+exe+'\n'+extra[1]).encode()
    out['.local/share/applications/copyq-lan-settings.desktop']=(entry('CopyQ LAN Sync Settings','"'+str(home/'.local/bin/copyq-lan-settings')+'"',('Comment=Configure direct clipboard synchronization\n','Icon=preferences-system-network\nTerminal=false\nCategories=Settings;Utility;\n')),0o600)
    out['.local/share/applications/copyq-lan-tray.desktop']=(entry('CopyQ LAN Sync Tray','"'+control+'" tray',('','Icon=network-workgroup\nTerminal=false\nCategories=Utility;\n')),0o600)
    out[TRAY_AUTO]=(entry('CopyQ LAN Sync Tray','"'+control+'" tray',('','Terminal=false\nX-CopyQ-LAN-Tray-Managed=true\n')),0o600)
    out[SYNC_AUTO]=(entry('CopyQ LAN Sync','"'+control+'" login',('','Terminal=false\nX-CopyQ-LAN-Sync-Managed=true\n')),0o600)
    return out

class Installer:
    def __init__(self, home, source=SOURCE, reload_manager=None):
        self.home=Path(home).absolute()
        self.desired=targets(self.home, source)
        self.reload=reload_manager or (lambda: call(['systemctl','--user','daemon-reload']))
        self.state=self.home/STATE
        if self.home.resolve()!=self.home: raise ValueError('Symlinked home not supported')
    def path(self, rel, create=False):
        p=self.home
        for part in Path(rel).parts[:-1]:
            p=p/part
            if not os.path.lexists(p):
                if not create: continue
                p.mkdir(mode=0o700)
            s=p.lstat()
            if not stat.S_ISDIR(s.st_mode) or s.st_uid!=os.getuid() or s.st_mode&0o022:
                raise ValueError('Unsafe parent directory: '+rel)
        return self.home/rel
    def read(self, rel):
        p=self.path(rel)
        if not os.path.lexists(p): return None
        s=p.lstat()
        if not stat.S_ISREG(s.st_mode) or s.st_nlink!=1 or s.st_uid!=os.getuid() or s.st_mode&0o022 or s.st_size>1024*1024 or stat.S_IMODE(s.st_mode) not in (0o600,0o700,0o644,0o755):
            raise ValueError('Unsafe file: '+rel)
        return (p.read_bytes(),stat.S_IMODE(s.st_mode))
    def put(self, rel, value):
        self.read(rel)  # refuse unsafe file even during recovery
        p=self.path(rel,create=value is not None)
        if value is None:
            if os.path.lexists(p): p.unlink()
            return
        data,mode=value
        fd,tmp=tempfile.mkstemp(prefix='.copyq-install-',dir=p.parent)
        try:
            with os.fdopen(fd,'wb') as f:
                f.write(data); f.flush(); os.fsync(f.fileno()); os.fchmod(f.fileno(),mode)
            os.replace(tmp,p)
        finally:
            if os.path.lexists(tmp): os.unlink(tmp)
    def snapshot(self): return {n:self.read(n) for n in self.desired}
    def record(self,name,value):
        rel=STATE+'/'+name
        if value is None: self.put(rel,None); return
        data={n: None if v is None else [base64.b64encode(v[0]).decode('ascii'),v[1]] for n,v in value.items()}
        self.put(rel,(json.dumps(data,sort_keys=True).encode(),0o600))
    def load(self,name):
        raw=self.read(STATE+'/'+name)
        if raw is None: return None
        if raw[1]!=0o600: raise ValueError('Installer state must be private')
        data=json.loads(raw[0])
        if set(data)!=set(self.desired): raise ValueError('Invalid installer state inventory')
        out={}
        for n,v in data.items():
            if v is None: out[n]=None; continue
            if not isinstance(v,list) or len(v)!=2 or v[1] not in (0o600,0o700,0o644,0o755): raise ValueError('Invalid installer state file mode')
            out[n]=(base64.b64decode(v[0],validate=True),v[1])
        return out
    @contextmanager
    def lock(self):
        p=self.path(STATE+'/lock',create=True)
        if p.parent.stat().st_mode&0o077: raise ValueError('Installer state directory must be private')
        fd=os.open(p,os.O_CREAT|os.O_RDWR|os.O_NOFOLLOW|os.O_NONBLOCK,0o600)
        try:
            s=os.fstat(fd)
            if not stat.S_ISREG(s.st_mode) or s.st_uid!=os.getuid() or s.st_nlink!=1 or s.st_mode&0o077: raise ValueError('Unsafe lock')
            fcntl.flock(fd,fcntl.LOCK_EX|fcntl.LOCK_NB)
            yield
        finally: os.close(fd)
    def check(self,current,expected):
        for n,v in current.items():
            if n==SYNC_AUTO:
                if v is not None and v[0]!=self.desired[n][0]: raise ValueError('Unmanaged sync autostart entry')
            elif v!=expected[n]: raise ValueError('Unmanaged or modified file: '+n)
    def legacy(self,current):
        for n,v in current.items():
            if n==SYNC_AUTO:
                if v is None: continue
            if v is None: raise ValueError('Incomplete legacy installation: '+n)
            expected=LEGACY.get(Path(n).name,sha(self.desired[n][0]))
            if sha(v[0])!=expected: raise ValueError('Unknown legacy file: '+n)
    def baseline(self,current,adopt=False):
        expected=self.load('installed.json')
        if expected is None:
            if any(v is not None for v in current.values()):
                if not adopt: raise ValueError('Existing installation: review and explicitly use --adopt-legacy')
                self.legacy(current)
                return current
            return current
        self.check(current,expected)
        return current
    def apply(self,before,after):
        # Persist both states before modifying any managed application files.
        if self.load('pending-before.json') is not None or self.load('pending-after.json') is not None:
            raise ValueError('Interrupted transaction; use --repair')
        self.record('pending-before.json',before)
        self.record('pending-after.json',after)
        try:
            for n,v in after.items():
                if self.read(n)!=before[n]: raise ValueError('Concurrent change: '+n)
                if v!=before[n]: self.put(n,v)
            self.reload()
            if self.snapshot()!=after: raise ValueError('Installed inventory differs')
            self.record('rollback.json',before)
            self.record('installed.json',after)
            self.record('pending-after.json',None)
            self.record('pending-before.json',None)
        except BaseException:
            log('STOP: transaction evidence retained; use --repair with services stopped')
            raise
    def repair(self):
        before=self.load('pending-before.json'); after=self.load('pending-after.json')
        if before is None: raise ValueError('No interrupted transaction to repair')
        if after is None: after=before  # no writes began, or commit cleanup was interrupted
        current=self.snapshot()
        # A missing after record can also mean completion; only accept the exact
        # prior or installed inventory in that case.
        if self.load('pending-after.json') is None:
            installed=self.load('installed.json')
            if installed is not None and current==installed:
                self.record('pending-before.json',None); return
        for n,v in current.items():
            if v not in (before[n],after[n]): raise ValueError('Unexpected change during recovery: '+n)
        for n,v in before.items():
            if current[n]!=v: self.put(n,v)
        self.reload()
        self.record('installed.json',before)
        self.record('pending-after.json',None); self.record('pending-before.json',None)
    def operate(self,verb,adopt=False,remove_hook=lambda:None):
        with self.lock():
            if verb=='repair': self.repair(); return
            if self.load('pending-before.json') is not None or self.load('pending-after.json') is not None: raise ValueError('Interrupted transaction; use --repair')
            before=self.snapshot()
            if verb=='verify':
                expected=dict(self.desired); expected[SYNC_AUTO]=before[SYNC_AUTO]
                self.check(before,expected)
                if before[SYNC_AUTO] is not None and before[SYNC_AUTO][0]!=self.desired[SYNC_AUTO][0]: raise ValueError('Unmanaged sync autostart')
                log('PASS: application files and launchers match source'); return
            self.baseline(before,adopt)
            if verb=='install':
                after=dict(self.desired); after[SYNC_AUTO]=before[SYNC_AUTO]
            elif verb=='uninstall':
                if before['.local/lib/copyq-lan-sync/peer.py'] is not None: remove_hook()
                after=dict.fromkeys(self.desired)
            elif verb=='rollback':
                after=self.load('rollback.json')
                if after is None: raise ValueError('No rollback snapshot')
                # When rolling back a fresh install, also remove its hook.
                if after['.local/lib/copyq-lan-sync/peer.py'] is None and before['.local/lib/copyq-lan-sync/peer.py'] is not None: remove_hook()
            else: raise ValueError('Unknown operation')
            if before==after: log('PASS: already in requested state'); return
            self.apply(before,after)
            log('PASS: '+verb+' complete; private settings and history untouched')


def call(args,seconds=30):
    log('EXEC: '+ ' '.join(args))
    subprocess.run(args,stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,timeout=seconds,check=True)

def stopped():
    for unit in live.UNITS:
        result=subprocess.run(['systemctl','--user','show',unit,'-p','LoadState','-p','ActiveState'],capture_output=True,text=True,timeout=10)
        fields=dict(line.split('=',1) for line in result.stdout.splitlines() if '=' in line)
        if fields.get('ActiveState') not in ('inactive','failed') or fields.get('LoadState') not in ('loaded','not-found') or (result.returncode and fields.get('LoadState')!='not-found'):
            raise ValueError('Stop both application services before modifying files; user manager must be available')

def preflight():
    if sys.version_info<(3,12): raise ValueError('Python 3.12 or newer required')
    import tkinter
    from PyQt6.QtWidgets import QSystemTrayIcon
    # These imports are intentional runtime dependency checks.
    if not callable(tkinter.Tk) or not callable(QSystemTrayIcon):
        raise ValueError('Missing prerequisite: GUI classes')
    import shutil
    for binary in ('ssh','systemctl','pgrep'):
        if not shutil.which(binary): raise ValueError('Missing prerequisite: '+binary)
    startup.audit()
    # Validate without rewriting the existing configuration or exposing values.
    settings.load(socket.gethostname().split('.')[0])
    ready, explanation=settings.identity_status()
    log(('PASS: ' if ready else 'REVIEW: ')+explanation)
    log('PASS: runtime dependencies and local settings validation')

def main():
    p=argparse.ArgumentParser(description=__doc__)
    g=p.add_mutually_exclusive_group(required=True)
    for v in ('check','install','verify','uninstall','rollback','repair'):
        g.add_argument('--'+v,action='store_const',const=v,dest='verb')
    p.add_argument('--adopt-legacy',action='store_true')
    a=p.parse_args()
    if os.getuid()==0: raise ValueError('Run as normal desktop user, not root')
    os.umask(0o077)
    if a.adopt_legacy and a.verb!='install': raise ValueError('--adopt-legacy is install-only')
    if a.verb in ('check','install','verify'): preflight()
    if a.verb=='check': return
    if a.verb!='verify': stopped()
    home=Path.home(); obj=Installer(home)
    if a.verb=='install':
        obj.path('.logs/placeholder',create=True)
        if (home/'.logs').stat().st_mode&0o077: log('REVIEW: existing log directory is not private; service output is content-free')
    def remove_hook():
        startup.audit()
        call(['/usr/bin/python3','-I','-B',str(home/'.local/lib/copyq-lan-sync/peer.py'),'remove-hook'],45)
    obj.operate(a.verb,a.adopt_legacy,remove_hook)
    if a.verb=='verify':
        live.audit_files(SOURCE,home)
        for unit in live.UNITS:
            current=live.state(unit)
            log('INFO: '+unit+' '+current)
            if current=='failed': raise ValueError('Service failed; inspect content-free service logs')
    if a.verb=='install': log('Open copyq-lan-settings; save peers and choose Start / Resume and login startup. No sync starts automatically now.')

if __name__=='__main__':
    try: main()
    except ValueError as exc:
        # Only fixed installer diagnostics; settings validation may contain peer names.
        log('STOP: '+str(exc) if str(exc).startswith(('Unsafe','Unmanaged','Unknown legacy','Incomplete legacy','Existing installation','Interrupted','No ','Stop ','Unsupported','Missing prerequisite','Run as','Python ','Installer state','Unexpected change','Concurrent','--adopt','Installed inventory')) else 'STOP: validation failed; review prerequisites and local configuration')
        sys.exit(1)
    except (OSError,RuntimeError,ImportError,subprocess.SubprocessError) as exc:
        log('STOP: '+type(exc).__name__+'; check prerequisites and transaction state'); sys.exit(1)
