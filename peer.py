#!/usr/bin/env python3
"""CQ1b: clipboard events only; direct SSH, no GUI polling or relay."""
import contextlib
import concurrent.futures
import pwd
import datetime
import fcntl
import functools
import json
import os
from pathlib import Path
import queue
import re
import signal
import socket
import stat
import struct
import subprocess
import sys
import tempfile
import threading
import time

sys.path.insert(0, str(Path(__file__).resolve().parent))
import filesync
import settings

LIMIT = 16 * 1024 * 1024
MIMES = ('text/plain', 'image/png', 'image/jpeg', filesync.MIME)
HEADER = struct.Struct('!cBI')
# Local-only diagnostic messages are fixed codes, never arbitrary data.
DIAGNOSTICS = {
    b'file-selection': 'SKIP: file primary selection is not an explicit copy',
    b'file-cut': 'SKIP: file cut/move operation',
    b'file-empty': 'SKIP: file event has no usable URI list',
    b'file-size': 'SKIP: file bundle exceeds the 16 MiB limit',
    b'file-count': 'SKIP: file count outside supported range',
    b'file-type': 'SKIP: file event is not a supported local regular file',
    b'file-read': 'SKIP: local file unavailable or not readable',
    b'file-invalid': 'SKIP: invalid or unsupported file event',
    b'file-source-uri': 'INFO: rejected file event used URI-list format',
    b'file-source-gnome': 'INFO: rejected file event used GNOME copy format',
    b'file-uri-long': 'SKIP: file URI list exceeds metadata limit',
    b'file-uri-nul': 'SKIP: file URI list contains an embedded or repeated NUL',
    b'file-uri-utf8': 'SKIP: file URI list is not valid UTF-8',
    b'file-uri-syntax': 'SKIP: malformed file URI syntax',
    b'file-uri-scheme': 'SKIP: file URI list contains a non-file URI',
    b'file-uri-authority': 'SKIP: file URI names a nonlocal host',
    b'file-uri-query': 'SKIP: file URI contains a query or fragment',
    b'file-uri-path-nul': 'SKIP: decoded file path contains a NUL',
    b'file-uri-relative': 'SKIP: file URI path is not absolute',
    b'file-name': 'SKIP: unsupported or duplicate file basename',
    b'file-changed': 'SKIP: local file changed during read',
    b'file-copy-marker': 'SKIP: GNOME file event has no valid copy marker',
    b'file-hook-error': 'WARN: CopyQ file event helper failed',
}

NAME = 'CopyQ LAN Sync (CQ1b pilot)'
FORMATS_NAME = 'CopyQ LAN Sync (CQ2 file formats)'
FORMATS_SCRIPT = '''(function(){var old=global.clipboardFormatsToSave;
if(typeof old==='function') global.clipboardFormatsToSave=function(){
return old.apply(this,arguments).concat(['text/uri-list','application/x-kde4-urilist','x-special/gnome-copied-files','application/x-kde-cutselection']);};})();'''
HOME = Path.home()
BASE = HOME / '.local/lib/copyq-lan-sync'
COPYQ = HOME / '.local/bin/workstation-copyq'
if not COPYQ.is_file():
    COPYQ = Path('/usr/bin/copyq')
REMOTE = 'python3 -I -B "$HOME/.local/lib/copyq-lan-sync/peer.py" receive'


def log(message):
    print(datetime.datetime.now().astimezone().isoformat(timespec='seconds'), message, flush=True)


def runtime():
    p = Path('/run/user') / str(os.getuid())
    s = p.stat()
    if s.st_uid != os.getuid() or s.st_mode & 0o077:
        raise ValueError('private runtime directory required')
    return p


def validate(mime, data):
    if mime not in MIMES or not 0 < len(data) <= LIMIT:
        raise ValueError('unsupported clipboard item')
    if mime == 'text/plain':
        data.decode('utf-8', errors='strict')
        if b'\x00' in data:
            raise ValueError('invalid text')
    elif mime == 'image/png' and not data.startswith(b'\x89PNG\r\n\x1a\n'):
        raise ValueError('invalid PNG signature')
    elif mime == 'image/jpeg' and not data.startswith(b'\xff\xd8\xff'):
        raise ValueError('invalid JPEG signature')
    elif mime == filesync.MIME:
        filesync.unpack(data)
    return data


def frame(op, mime, data):
    if op not in (b'L', b'R'):
        raise ValueError('invalid operation')
    validate(mime, data)
    return HEADER.pack(op, MIMES.index(mime), len(data)) + data


def read_exact(stream, length):
    result = bytearray()
    while len(result) < length:
        chunk = stream.read(min(length-len(result), 65536))
        if not chunk:
            raise ValueError('incomplete frame')
        result.extend(chunk)
    return bytes(result)


def parse(stream):
    op, index, length = HEADER.unpack(read_exact(stream, HEADER.size))
    if op == b'D':
        if index != 0 or not 0 < length <= 32:
            raise ValueError('invalid diagnostic')
        code = read_exact(stream, length)
        if code not in DIAGNOSTICS or stream.read(1):
            raise ValueError('invalid diagnostic')
        return op, '', code
    if op not in (b'L', b'R') or index >= len(MIMES) or not 0 < length <= LIMIT:
        raise ValueError('invalid header')
    mime = MIMES[index]
    data = validate(mime, read_exact(stream, length))
    if stream.read(1):
        raise ValueError('trailing data')
    return op, mime, data


def submit_socket(packet, path=None):
    path = path or runtime() / 'cq1b.sock'
    with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as s:
        s.settimeout(2)
        s.connect(str(path))
        s.sendall(packet)
        s.shutdown(socket.SHUT_WR)
        return s.recv(1) == b'1'


def notify(code):
    if code in DIAGNOSTICS:
        with contextlib.suppress(OSError, ValueError):
            submit_socket(HEADER.pack(b'D', 0, len(code)) + code)


def endpoint(user, address):
    ip = settings.address(address)
    if not ip:
        raise ValueError('numeric peer address required')
    if not isinstance(user, str) or user == 'root' or not re.fullmatch(r'[a-z_][a-z0-9_-]{0,31}', user):
        raise ValueError('invalid peer user')
    return user, str(ip)


def ssh_args(user, address, remote=REMOTE, expected=None):
    user, address = endpoint(user, address)
    if remote == REMOTE:
        settings.hostname(expected)
        remote = 'test "$(hostname -s)" = '+expected+' && '+remote
    return ['ssh', '-T', '-4', '-o', 'BatchMode=yes', '-o', 'StrictHostKeyChecking=yes',
            '-o', 'ConnectTimeout=3', '-o', 'ConnectionAttempts=1', '-o', 'ServerAliveInterval=3',
            '-o', 'ServerAliveCountMax=1', '-o', 'ClearAllForwardings=yes', '-o', 'ProxyCommand=none',
            '-o', 'ProxyJump=none', '-o', 'ControlMaster=no', '-o', 'ControlPath=none',
            '-o', 'ForwardAgent=no', '-o', 'ForwardX11=no', '-o', 'RequestTTY=no',
            '-o', 'RemoteCommand=none', '-o', 'PermitLocalCommand=no', '-o', 'EscapeChar=none',
            '-o', 'CanonicalizeHostname=no',
            '-o', 'HostName='+address, '--', user+'@'+address, remote]


def send(user, address, mime, data, expected=None):
    try:
        p = subprocess.run(ssh_args(user, address, expected=expected), input=frame(b'R', mime, data),
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=12)
        return p.returncode == 0
    except (OSError, subprocess.TimeoutExpired):
        return False


# The hostname is part of the peer identity: two machines may share a login.
HOSTS = {}
CONFIGURED = False
ENABLED_PEERS = None


def activate_settings(config, local):
    global HOSTS, CONFIGURED, ENABLED_PEERS
    config = settings.validate(config, local)
    HOSTS = {local: (pwd.getpwuid(os.getuid()).pw_name, None)}
    for host, p in config['peers'].items():
        HOSTS[host] = (p['user'], p['address'] or None)
    ENABLED_PEERS = {h for h,p in config['peers'].items() if p['enabled']}
    CONFIGURED = True
    return config['selection']


def mesh_endpoint(user, host):
    if host not in HOSTS or HOSTS[host][0] != user:
        raise ValueError('unknown mesh peer')
    return user, host


def mesh_peers(local):
    settings.hostname(local)
    return [(user, host) for host, (user, _) in HOSTS.items() if host != local and (ENABLED_PEERS is None or host in ENABLED_PEERS)]


def resolve_peer(user, host):
    mesh_endpoint(user, host)
    address = HOSTS[host][1]
    if address:
        return endpoint(user, address)[1]
    # Only the named, configured peer is resolved; never scan the network.
    # A failed lookup is retried on the next event, not in the background.
    for name in (host, host+'.local'):
        try:
            p = subprocess.run(['getent', 'ahostsv4', name], stdout=subprocess.PIPE,
                               stderr=subprocess.DEVNULL, timeout=3, check=False)
        except (OSError, subprocess.TimeoutExpired):
            continue
        for line in p.stdout.decode('ascii', errors='ignore').splitlines():
            parts = line.split()
            if parts:
                try:
                    return endpoint(user, parts[0])[1]
                except ValueError:
                    continue
    return None


def mesh_send(user, host, mime, data):
    try:
        address = resolve_peer(user, host)
        return bool(address and send(user, address, mime, data, expected=host))
    except (OSError, ValueError, subprocess.TimeoutExpired):
        return False


def check_mesh_peer(user, host):
    try:
        address = resolve_peer(user, host)
        if not address:
            return 'WARN: '+host+' unresolved; set its numeric LAN IPv4 address in settings'
        p = subprocess.run(ssh_args(user, address, remote='hostname -s'),
                           stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=10,
                           env=dict(os.environ, LC_ALL='C'))
        if p.returncode == 0:
            if p.stdout.strip() == host.encode('ascii'):
                return 'PASS: SSH '+host+' ('+user+'@'+address+')'
            return 'WARN: SSH '+host+' hostname mismatch'
        # Recognize fixed OpenSSH diagnostics; never print remote stderr.
        error=p.stderr.lower() if isinstance(p.stderr,bytes) else b''
        if b'host key verification failed' in error or b'remote host identification has changed' in error or b'host key is known' in error:
            return 'WARN: SSH '+host+' host key not verified'
        if b'permission denied' in error:
            return 'WARN: SSH '+host+' authentication denied'
        if b'connection timed out' in error or b'operation timed out' in error:
            return 'WARN: SSH '+host+' connection timed out'
        return 'WARN: SSH '+host+' unavailable or not authenticated ('+user+'@'+address+')'
    except subprocess.TimeoutExpired:
        return 'WARN: SSH '+host+' connection timed out'
    except (OSError, ValueError):
        return 'WARN: SSH '+host+' unavailable or invalid address'


def local_mesh():
    local = socket.gethostname().split('.')[0]
    settings.hostname(local)
    if os.getuid() == 0:
        raise ValueError('run as desktop user, not root')
    return local, mesh_peers(local)


def check_mesh():
    local, _ = local_mesh()
    activate_settings(settings.load(local), local)
    peers = mesh_peers(local)
    with concurrent.futures.ThreadPoolExecutor(max_workers=4) as pool:
        for result in pool.map(lambda p: check_mesh_peer(*p), peers):
            log(result)


def hook_script(path=BASE/'peer.py', selection=False, policy=None):
    policy = settings.validate_policy(policy if policy is not None else settings.POLICY)
    # Automatic command receives the monitor's event data, NOT the live clipboard.
    return '''copyq:
(function() {
    var f = dataFormats();
    var selection = str(data('application/x-copyq-clipboard-mode')) === 'selection';
    if (selection && !ALLOW_SELECTION) return;
    if (f.indexOf('application/x-copyq-owner') >= 0 ||
        f.indexOf('application/x-copyq-secret') >= 0 ||
        f.indexOf('application/x-copyq-hidden') >= 0 ||
        str(data('x-kde-passwordManagerHint')) === 'secret') return;
    var fileFormats = ['x-special/gnome-copied-files','text/uri-list','application/x-kde4-urilist'];
    var hasFile = fileFormats.some(function(m){return f.indexOf(m)>=0;});
    if (hasFile) {
        if (!ALLOW_FILES) return;
        function note(code) { try { execute('/usr/bin/python3','-I','-B',PATH,'diagnostic',code); } catch(e) {} }
        if (selection) { note('file-selection'); return; }
        if (str(data('application/x-kde-cutselection')).replace(/[\\s\\x00]/g,'') === '1' ||
            str(data('x-special/gnome-copied-files')).indexOf('cut') === 0) { note('file-cut'); return; }
        for (var j=0;j<fileFormats.length;++j) {
            var fm=fileFormats[j];
            if(f.indexOf(fm)<0 || !str(data(fm)).trim()) continue;
            var mode=fm==='x-special/gnome-copied-files' ? 'gnome-files' : 'text/uri-list';
            try { execute('/usr/bin/python3','-I','-B',PATH,'submit',mode,null,data(fm)); } catch(e) { note('file-hook-error'); }
            return;
        }
        note('file-empty'); return;
    }
    var hasImage = f.indexOf('image/png') >= 0 || f.indexOf('image/jpeg') >= 0;
    if (!selection && hasImage && !ALLOW_IMAGES) return;
    var types = selection ? ['text/plain'] : ['image/png', 'image/jpeg', 'text/plain'];
    for (var i=0; i<types.length; ++i) {
        var m = types[i];
        if (m === 'text/plain' && !ALLOW_TEXT) return;
        if (f.indexOf(m) >= 0) {
            try { execute('/usr/bin/python3', '-I', '-B', PATH, 'submit', m, null, data(m)); } catch(e) {}
            return;
        }
    }
})();'''.replace('PATH', json.dumps(str(path))).replace('ALLOW_SELECTION', 'true' if selection and policy['text'] else 'false').replace('ALLOW_FILES', str(policy['files']).lower()).replace('ALLOW_IMAGES', str(policy['images']).lower()).replace('ALLOW_TEXT', str(policy['text']).lower())


def qcall(script, data=None, copyq=COPYQ, capture=False):
    # CopyQ decodes backslash escapes in CLI arguments. Send script source via
    # stdin when possible; for binary data use an explicit '-' argument.
    if data is None:
        args = [str(copyq), 'eval', '-']
        payload = script.encode('utf-8')
    else:
        args = [str(copyq), 'eval', script.replace('\\', '\\\\'), '-']
        payload = data
    p = subprocess.run(args, input=payload,
                       stdout=subprocess.PIPE if capture else subprocess.DEVNULL,
                       stderr=subprocess.DEVNULL, timeout=15)
    if p.returncode:
        raise RuntimeError('CopyQ exit status '+str(p.returncode))
    return p.stdout if capture else b''


def backup_commands(copyq=COPYQ):
    directory = HOME / '.local/state/copyq-lan-sync'
    directory.mkdir(mode=0o700, parents=True, exist_ok=True)
    if directory.is_symlink() or directory.stat().st_uid != os.getuid():
        raise ValueError('private backup directory required')
    directory.chmod(0o700)
    target = directory / 'cq1b-commands-before.ini'
    if os.path.lexists(target):
        st = target.lstat()
        if not stat.S_ISREG(st.st_mode) or st.st_uid != os.getuid() or st.st_nlink != 1 or st.st_mode & 0o077:
            raise ValueError('private command backup required')
    else:
        content = qcall('exportCommands(commands())', copyq=copyq, capture=True)
        fd = os.open(target, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
        with os.fdopen(fd, 'wb') as stream:
            stream.write(content)


def change_hook(enable, copyq=COPYQ, selection=False, policy=None):
    name = json.dumps(NAME)
    formats_name = json.dumps(FORMATS_NAME)
    formats_command = json.dumps({'name': FORMATS_NAME, 'isScript': True, 'cmd': FORMATS_SCRIPT})
    command = json.dumps({'name': NAME, 'automatic': True, 'cmd': hook_script(selection=selection, policy=policy)})
    script = ('var a=commands(); var b=[]; for(var i=0;i<a.length;++i) '
              'if(str(a[i].name)!=='+name+' && str(a[i].name)!=='+formats_name+') b.push(a[i]); ')
    if enable:
        script += 'b.push('+formats_command+'); b.push('+command+'); '
    script += ('if(a.length!==b.length || '+('true' if enable else 'false')+') setCommands(b);')
    qcall(script, copyq=copyq)
    # Verify using a fresh invocation after the server has accepted the change.
    verify = ('var c=commands(); var n=0; var f=0; for(var j=0;j<c.length;++j){ if(str(c[j].name)==='+name+') ++n; if(str(c[j].name)==='+formats_name+') ++f;} '
              'if(n!=='+('1' if enable else '0')+' || f!=='+('1' if enable else '0')+') fail();')
    qcall(verify, copyq=copyq)


def selection_state():
    result = qcall('print(str(config("run_selection")))', capture=True).strip().lower()
    if result in (b'true', b'1'): return True
    if result in (b'false', b'0'): return False
    raise ValueError('unknown selection preference')


def set_selection(enabled):
    qcall('config("run_selection",'+('true' if enabled else 'false')+')')
    if selection_state() != enabled:
        raise ValueError('selection preference mismatch')


def apply(mime, data, copyq=COPYQ, storage_limit=None):
    validate(mime, data)
    if mime == filesync.MIME:
        data, dest = filesync.store(data, HOME / '.local/share/copyq-lan-sync/received', storage_limit=storage_limit)
        # File managers recognize URI lists; also supply GNOME and KDE copy markers.
        script = ('var b=arguments[1]; var g="copy\\n"+str(b).replace(/\\r\\n/g,"\\n"); '
                  'copy("text/uri-list",b,"x-special/gnome-copied-files",g,"application/x-kde-cutselection","0"); '
                  'if(monitoring()){var t=str(config("clipboard_tab")); if(t){tab(t); '
                  'write(0,"text/uri-list",b,"x-special/gnome-copied-files",g,"application/x-kde-cutselection","0"); if(str(sha256sum(read("text/uri-list",0)))!==str(sha256sum(b))) fail();}}')
        # Retain the files even if CopyQ reports failure after setting the clipboard.
        qcall(script, data, copyq=copyq)
        return
    # copy() sets CopyQ's owner marker (suppresses its automatic commands).
    # Explicitly store in the user's configured history tab, if history is enabled.
    script = ('var m='+json.dumps(mime)+'; var b=arguments[1]; if(!b || b.size()===0) fail(); copy(m,b); '
              'if(monitoring()) { var t=str(config("clipboard_tab")); if(t) { tab(t); '
              'if(size()===0 || str(sha256sum(read(m,0)))!==str(sha256sum(b))) write(0,m,b); }}')
    qcall(script, data, copyq=copyq)


def put_event(q, item):
    # At most one pending file and one pending non-file event, ordered by
    # arrival. A later selection cannot silently discard a pending file.
    with q.mutex:
        isfile = item[0] == filesync.MIME
        for old in list(q.queue):
            if (old[0] == filesync.MIME) == isfile:
                q.queue.remove(old)
        q.queue.append(item)
        q.not_empty.notify()


def put_latest(q, item):
    try:
        q.put_nowait(item)
    except queue.Full:
        with contextlib.suppress(queue.Empty):
            q.get_nowait()
        q.put_nowait(item)


class Agent:
    def __init__(self, peers, apply_fn=apply, send_fn=send, logger=log, endpoint_fn=endpoint, policy=None):
        self.policy = settings.validate_policy(policy if policy is not None else settings.POLICY)
        self.peers = [endpoint_fn(*p) for p in peers]
        self.apply_fn, self.send_fn, self.log = apply_fn, send_fn, logger
        self.incoming = queue.Queue(maxsize=2)
        self.outgoing = [queue.Queue(maxsize=2) for _ in peers]
        self.stopped = threading.Event()
        self.threads = []

    def start(self):
        for peer, q in zip(self.peers, self.outgoing):
            self.spawn(self.sender, peer, q)
        self.spawn(self.receiver)

    def spawn(self, fn, *args):
        t = threading.Thread(target=fn, args=args, daemon=True)
        t.start()
        self.threads.append(t)

    def dispatch(self, op, mime, data):
        if op == b'D':
            self.log(DIAGNOSTICS[data])
            return
        validate(mime, data)
        kind = 'files' if mime == filesync.MIME else ('text' if mime == 'text/plain' else 'images')
        if not self.policy[kind]:
            self.log('SKIP: clipboard category disabled locally ('+kind+')')
            raise ValueError('category disabled')
        if kind == 'files' and len(data) > self.policy['file_mib'] * settings.MIB:
            self.log('SKIP: file bundle exceeds configured local transfer limit')
            raise ValueError('configured file limit')
        if op == b'L':
            if mime == filesync.MIME:
                self.log('PASS: local file bundle queued for peers')
            for q in self.outgoing:
                put_event(q, (mime, data))
        elif op == b'R':
            if mime == filesync.MIME:
                self.log('PASS: received file bundle queued for CopyQ')
            put_event(self.incoming, (mime, data))
        else:
            raise ValueError('invalid operation')

    def sender(self, peer, q):
        while not self.stopped.is_set():
            try:
                mime, data = q.get(timeout=.2)
            except queue.Empty:
                continue
            if self.stopped.is_set():
                break
            result = self.send_fn(*peer, mime, data)
            if mime == filesync.MIME:
                self.log(('PASS: peer accepted file bundle; receiver application pending' if result else
                          'SKIP: peer unavailable or file transfer failed')+' ('+peer[1]+')')
            else:
                self.log(('PASS: peer accepted new clipboard event' if result else
                          'SKIP: peer unavailable or transfer failed')+' ('+peer[1]+')')

    def receiver(self):
        while not self.stopped.is_set():
            try:
                mime, data = self.incoming.get(timeout=.2)
            except queue.Empty:
                continue
            if self.stopped.is_set():
                break
            try:
                self.apply_fn(mime, data)
                self.log('PASS: remote file bundle applied through CopyQ' if mime == filesync.MIME else 'PASS: remote clipboard applied through CopyQ')
            except (ValueError, RuntimeError, OSError, subprocess.TimeoutExpired) as exc:
                self.log(('WARN: CopyQ could not apply remote file bundle' if mime == filesync.MIME else 'WARN: CopyQ could not apply remote clipboard event')+' ('+safe_error(exc)+')')

    def stop(self):
        self.stopped.set()
        for t in self.threads:
            t.join(timeout=16)


class DeadlineReader:
    """Socket reads share an absolute frame deadline, including the EOF check."""
    def __init__(self, conn, seconds=5):
        self.conn = conn
        self.deadline = time.monotonic() + seconds

    def read(self, length):
        remaining = self.deadline - time.monotonic()
        if remaining <= 0:
            raise TimeoutError('frame deadline exceeded')
        self.conn.settimeout(min(2, remaining))
        return self.conn.recv(length)


def serve_connection(conn, agent):
    with conn:
        try:
            op, mime, data = parse(DeadlineReader(conn))
            agent.dispatch(op, mime, data)
            conn.sendall(b'1')
        except (OSError, ValueError):
            with contextlib.suppress(OSError):
                conn.sendall(b'0')


def systemd_ready():
    target = os.environ.get('NOTIFY_SOCKET')
    if not target:
        return
    if target.startswith('@'):
        target = '\0' + target[1:]
    with socket.socket(socket.AF_UNIX, socket.SOCK_DGRAM) as notifier:
        notifier.connect(target)
        notifier.sendall(b'READY=1')


def record_applied(config):
    """Publish a private receipt bound to this systemd invocation."""
    invocation = os.environ.get('INVOCATION_ID', '')
    if not re.fullmatch(r'[0-9a-f]{32}', invocation):
        return
    path = runtime()/'copyq-lan-sync.applied'
    fd, name = tempfile.mkstemp(prefix='.applied-', dir=path.parent)
    try:
        with os.fdopen(fd, 'w') as f:
            f.write(invocation+' '+settings.fingerprint(config)+'\n')
        os.replace(name, path)
    finally:
        if os.path.exists(name): os.unlink(name)


def serve(peers, selection=False, policy=None, config=None):
    policy = settings.validate_policy(policy if policy is not None else settings.POLICY)
    selection = selection and policy['text']
    p = runtime()
    sock = p/'cq1b.sock'
    with open(p/'cq1b.lock', 'a') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        # Only the lock holder can remove a stale socket from a previous run.
        if sock.exists():
            if not sock.is_socket():
                raise ValueError('unexpected socket path')
            sock.unlink()
        agent = Agent(peers, apply_fn=functools.partial(apply, storage_limit=policy['storage_mib']*settings.MIB), send_fn=mesh_send, endpoint_fn=mesh_endpoint, policy=policy)
        with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as listener:
            listener.bind(str(sock))
            os.chmod(sock, 0o600)
            listener.listen(8)
            listener.settimeout(.5)
            agent.start()
            restore_selection = False
            try:
                try:
                    backup_commands()
                except (OSError, ValueError, RuntimeError, subprocess.TimeoutExpired) as exc:
                    log('STOP: private CopyQ command backup failed ('+safe_error(exc)+')')
                    raise
                log('PASS: existing CopyQ command backup available')
                try:
                    change_hook(True, selection=selection, policy=policy)
                except (OSError, ValueError, RuntimeError, subprocess.TimeoutExpired) as exc:
                    log('STOP: CopyQ automatic command registration failed ('+safe_error(exc)+')')
                    raise
                log('PASS: CopyQ automatic command registration')
                if selection and not selection_state():
                    restore_selection = True
                    try:
                        set_selection(True)
                    except (OSError, ValueError, RuntimeError, subprocess.TimeoutExpired) as exc:
                        log('STOP: selection preference could not be enabled ('+safe_error(exc)+')')
                        raise
                    log('PASS: CopyQ selection commands temporarily enabled')
                log('PASS: primary selection forwarding '+('enabled' if selection else 'disabled'))
                log('READY: event-driven CopyQ mesh; '+str(len(peers))+' configured peers; no clipboard polling')
                if config is not None:
                    record_applied(config)
                systemd_ready()
                while not agent.stopped.is_set():
                    try:
                        conn, _ = listener.accept()
                    except socket.timeout:
                        continue
                    serve_connection(conn, agent)
            finally:
                agent.stop()
                try:
                    change_hook(False)
                except (OSError, ValueError, RuntimeError, subprocess.TimeoutExpired) as exc:
                    log('WARN: automatic command cleanup failed ('+safe_error(exc)+')')
                if restore_selection:
                    try:
                        set_selection(False)
                    except (OSError, ValueError, RuntimeError, subprocess.TimeoutExpired) as exc:
                        log('WARN: selection preference restore failed ('+safe_error(exc)+')')
                sock.unlink(missing_ok=True)
                log('STOP: peer stopped; CopyQ remains running')


def safe_error(exc):
    # Do not include arbitrary subprocess diagnostics or user data.
    if isinstance(exc, RuntimeError) and re.fullmatch(r'CopyQ exit status -?[0-9]+', str(exc)):
        return str(exc)
    return type(exc).__name__


def main():
    os.umask(0o077)
    args = sys.argv[1:]
    if args[:1] == ['diagnostic'] and len(args)==2:
        notify(args[1].encode('ascii', errors='ignore'))
        return 0
    if args[:1] == ['submit'] and len(args)==2:
        try:
            data = sys.stdin.buffer.read(LIMIT+1)
            mime = args[1]
            if mime in ('text/uri-list', 'gnome-files'):
                if mime == 'gnome-files':
                    first, sep, data = data.partition(b'\n')
                    if first.rstrip(b'\r') == b'cut':
                        raise ValueError('copy only')
                    if not sep or first.rstrip(b'\r') != b'copy':
                        raise ValueError('invalid copy marker')
                data = filesync.pack_uris(data)
                mime = filesync.MIME
            submit_socket(frame(b'L', mime, data))
        except (OSError, ValueError) as exc:
            if args[1] in ('text/uri-list', 'gnome-files'):
                if isinstance(exc, OSError): code = b'file-read'
                elif str(exc) == 'bundle too large' or str(exc) == 'file size limit': code = b'file-size'
                elif str(exc) == 'file count': code = b'file-count'
                elif str(exc) == 'copy only': code = b'file-cut'
                elif str(exc) == 'regular files only': code = b'file-type'
                else: code = {
                    'URI list too long': b'file-uri-long',
                    'embedded NUL in URI list': b'file-uri-nul',
                    'URI list not UTF-8': b'file-uri-utf8',
                    'invalid URI syntax': b'file-uri-syntax',
                    'non-file URI': b'file-uri-scheme',
                    'nonlocal URI authority': b'file-uri-authority',
                    'URI query or fragment': b'file-uri-query',
                    'NUL in file path': b'file-uri-path-nul',
                    'absolute paths only': b'file-uri-relative',
                    'invalid or duplicate file name': b'file-name',
                    'file changed': b'file-changed',
                    'invalid copy marker': b'file-copy-marker',
                }.get(str(exc), b'file-invalid')
                notify(b'file-source-gnome' if args[1] == 'gnome-files' else b'file-source-uri')
                notify(code)
            # Inactive pilot or unsupported content: never disrupt CopyQ.
        return 0
    if args == ['receive']:
        op, mime, data = parse(sys.stdin.buffer)
        return 0 if op == b'R' and submit_socket(frame(op,mime,data)) else 1
    if args in (['serve'], ['serve','--selection'], ['serve','--settings']):
        signal.signal(signal.SIGTERM, lambda *_: (_ for _ in ()).throw(KeyboardInterrupt()))
        local, _ = local_mesh()
        config = settings.load(local)
        selection = activate_settings(config, local) or '--selection' in args
        policy = config['policy']
        peers = mesh_peers(local)
        serve(peers, selection=selection, policy=policy, config=config if args==['serve','--settings'] else None)
        return 0
    if args == ['check-mesh']:
        check_mesh()
        return 0
    if args == ['remove-hook']:
        change_hook(False)
        return 0
    if args[:1] == ['check-ssh'] and len(args)==4:
        expected = settings.hostname(args[3]).encode('ascii')
        p = subprocess.run(ssh_args(*args[1:3], remote='hostname -s'), stdout=subprocess.PIPE,
                           stderr=subprocess.DEVNULL, timeout=10)
        return 0 if p.returncode == 0 and p.stdout.strip() == expected else 1
    return 2


if __name__ == '__main__':
    try:
        sys.exit(main())
    except KeyboardInterrupt:
        sys.exit(0)
    except (OSError, ValueError, RuntimeError, subprocess.TimeoutExpired):
        # No exception detail: inputs and application diagnostics may contain secrets.
        if len(sys.argv)>1 and sys.argv[1] in ('serve','remove-hook'):
            log('STOP: peer setup or CopyQ command failed')
        sys.exit(1)
