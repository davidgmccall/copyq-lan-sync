"""Startup audit and explicitly requested bounded recovery; no clipboard contents."""
import configparser
import os
from pathlib import Path
import shlex
import shutil
import subprocess
import time

UNITS=('copyq-lan-sync.service','copyq-lan-tray.service')

def log(msg):
    print(time.strftime('%FT%T%z'),msg,flush=True)

def workstation_launcher(home):
    return home/'.local/bin/workstation-copyq'

def executable(path):
    return path.is_file() and os.access(path, os.X_OK)

def resolve_copyq(home):
    # Prefer the established workstation launcher, which selects the native
    # executable or AppImage and supplies the correct graphical environment.
    launcher=workstation_launcher(home)
    if launcher.is_file():
        return str(launcher) if executable(launcher) else None
    return "/usr/bin/copyq" if executable(Path("/usr/bin/copyq")) else None

def desktop_entry(path, desktops, home=None):
    try:
        cp=configparser.ConfigParser(interpolation=None,strict=False)
        cp.read_string(path.read_text(encoding='utf-8'))
        d=cp['Desktop Entry']
        args=shlex.split(d.get('Exec',''))
        if not args or d.get('Type','Application')!='Application': return False
        launcher=workstation_launcher(home if home is not None else Path.home())
        if args[0] in ('/bin/bash','/usr/bin/bash') and len(args)>1 and args[1]==str(launcher):
            args=args[1:]
        if args[0]==str(launcher):
            if not executable(launcher): return False
        elif Path(args[0]).name!='copyq': return False
        # A CopyQ client action is not a server launch.
        if len(args)>1 and any(a not in ('--start-server','--no-window') for a in args[1:]): return False
        if d.get('Hidden','false').lower()=='true' or d.get('X-GNOME-Autostart-enabled','true').lower()=='false': return False
        only=set(d.get('OnlyShowIn','').strip(';').split(';'))- {''}
        excluded=set(d.get('NotShowIn','').strip(';').split(';'))- {''}
        if only and not only.intersection(desktops) or excluded.intersection(desktops): return False
        if d.get('TryExec') and not shutil.which(d['TryExec']): return False
        return True
    except (OSError,UnicodeError,ValueError,KeyError,configparser.Error): return False

def autostart(home, env):
    dirs=[Path(env.get('XDG_CONFIG_HOME') or home/'.config')]
    dirs += [Path(p) for p in (env.get('XDG_CONFIG_DIRS') or '/etc/xdg').split(':') if p.startswith('/')]
    desktops=set(env.get('XDG_CURRENT_DESKTOP','').split(':'))-{''}
    seen=set()
    for directory in dirs:
        for path in sorted((directory/'autostart').glob('*.desktop')):
            if path.name in seen: continue
            seen.add(path.name)  # user entry overrides same system entry even if disabled
            if desktop_entry(path,desktops,home): return True
    return False

def graphical(env):
    if not (env.get('DISPLAY') or env.get('WAYLAND_DISPLAY')):
        raise ValueError('Run from the logged-in graphical desktop')

def quiet(args, timeout=5):
    try:
        return subprocess.run(args,stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,timeout=timeout,check=False).returncode==0
    except subprocess.TimeoutExpired: return False

def process_running():
    return quiet(['pgrep','-u',str(os.getuid()),'-x','copyq'])

def ready(binary):
    # Eval a constant, never read history or clipboard; suppress all output.
    return process_running() and quiet([binary,'eval','1'],timeout=10 if Path(binary).name=='workstation-copyq' else 3)

def wait_ready(binary, seconds=45):
    deadline=time.monotonic()+seconds
    for _ in range(seconds+1):
        if ready(binary): return
        if time.monotonic()>=deadline: break
        time.sleep(min(1,max(0,deadline-time.monotonic())))
    raise ValueError('CopyQ not responsive within readiness window; check CopyQ autostart and GUI')

def state(unit):
    return subprocess.run(['systemctl','--user','show',unit,'-p','ActiveState','--value'],capture_output=True,text=True,timeout=10,check=True).stdout.strip()

def audit():
    graphical(os.environ)
    binary=resolve_copyq(Path.home())
    if not binary: raise ValueError('No executable workstation-copyq launcher or /usr/bin/copyq found')
    if autostart(Path.home(),os.environ): log('PASS: enabled CopyQ desktop autostart entry detected')
    else: log('MANUAL: enable CopyQ autostart and verify at next login (custom launchers may be valid)')
    wait_ready(binary)
    log('PASS: CopyQ responds without reading clipboard')
