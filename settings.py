"""Private, validated per-host configuration. No credentials or clipboard data."""
import hashlib
import ipaddress
import json
import os
from pathlib import Path
import re
import stat
import subprocess
import tempfile

PRIVATE_NETWORKS = tuple(ipaddress.ip_network(n) for n in ('10.0.0.0/8', '172.16.0.0/12', '192.168.0.0/16'))
PATH = Path.home()/'.config/copyq-lan-sync/settings.json'
POLICY = {'text': True, 'images': True, 'files': True, 'file_mib': 16, 'storage_mib': 256, 'retention_days': 30}
MIB = 1024 * 1024

def validate_policy(policy):
    if not isinstance(policy, dict) or set(policy) not in (set(POLICY), set(POLICY)-{'retention_days'}):
        raise ValueError('Invalid synchronization preferences')
    policy = dict(POLICY, **policy)
    for k in ('text', 'images', 'files'):
        if type(policy[k]) is not bool:
            raise ValueError('Invalid content switch')
    for k, low, high in (('file_mib', 1, 16), ('storage_mib', 16, 4096), ('retention_days', 1, 3650)):
        if type(policy[k]) is not int or not low <= policy[k] <= high:
            raise ValueError(f'{k} must be {low}–{high} MiB')
    return dict(policy)



def address(value):
    if value == '':
        return ''
    if not isinstance(value, str):
        raise ValueError('LAN address must be text')
    try:
        ip = ipaddress.IPv4Address(value)
    except ValueError:
        raise ValueError('Use a numeric IPv4 LAN address or leave blank for hostname lookup') from None
    if not any(ip in net for net in PRIVATE_NETWORKS) or ip.packed[-1] in (0, 255):
        raise ValueError('Use a private RFC1918 IPv4 host address (not ending in .0 or .255)')
    return str(ip)


def hostname(value):
    if not isinstance(value, str) or not re.fullmatch(r'[a-z][a-z0-9-]{0,62}', value) or value.endswith('-'):
        raise ValueError('Use the lowercase short computer hostname (letters, digits, hyphens)')
    return value


def defaults(local):
    hostname(local)
    return {'version': 1, 'host': local, 'selection': False,
            'policy': dict(POLICY), 'peers': {}}


def validate(data, local):
    hostname(local)
    if not isinstance(data, dict) or set(data) not in ({'version','host','selection','peers'}, {'version','host','selection','peers','policy'}):
        raise ValueError('Invalid settings structure')
    if type(data['version']) is not int or data['version'] != 1 or data['host'] != local or type(data['selection']) is not bool:
        raise ValueError('Settings version or local host does not match')
    peers = data['peers']
    if not isinstance(peers, dict) or len(peers) > 32 or local in peers:
        raise ValueError('Use at most 32 peers, excluding this computer')
    clean = {'version': 1, 'host': local, 'selection': data['selection'], 'policy': validate_policy(data.get('policy', POLICY)), 'peers': {}}
    for h,p in peers.items():
        hostname(h)
        if not isinstance(p, dict) or set(p) != {'user','address','enabled'}:
            raise ValueError('Invalid peer fields')
        if not isinstance(p['user'], str) or not re.fullmatch(r'[a-z_][a-z0-9_-]{0,31}', p['user']) or p['user']=='root':
            raise ValueError('Invalid non-root SSH username for '+h)
        if type(p['enabled']) is not bool:
            raise ValueError('Invalid peer enable setting')
        clean['peers'][h] = {'user': p['user'], 'address': address(p['address']), 'enabled': p['enabled']}
    return clean


def fingerprint(config):
    """Canonical configuration identity, never clipboard content."""
    return hashlib.sha256(json.dumps(config, sort_keys=True, separators=(',', ':')).encode()).hexdigest()


def private_dir(path):
    path.mkdir(parents=True, exist_ok=True, mode=0o700)
    st = path.lstat()
    if not stat.S_ISDIR(st.st_mode) or st.st_uid != os.getuid() or st.st_mode & 0o077:
        raise ValueError('Settings directory must be private and owned by you')


def load(local, path=PATH):
    path = Path(path)
    if not path.exists() and not path.is_symlink():
        return defaults(local)
    private_dir(path.parent)
    fd = os.open(path, os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK)
    with os.fdopen(fd, 'rb') as f:
        st = os.fstat(f.fileno())
        if not stat.S_ISREG(st.st_mode) or st.st_uid != os.getuid() or st.st_mode & 0o077 or st.st_size > 65536:
            raise ValueError('Settings file must be private and owned by you')
        return validate(json.load(f), local)


def save(data, local, path=PATH):
    data = validate(data, local)
    path = Path(path)
    private_dir(path.parent)
    fd, name = tempfile.mkstemp(prefix='.settings-', dir=path.parent)
    try:
        with os.fdopen(fd, 'w', encoding='utf-8') as f:
            json.dump(data, f, indent=2, sort_keys=True)
            f.write('\n'); f.flush(); os.fsync(f.fileno())
        os.replace(name, path)
    finally:
        if os.path.exists(name): os.unlink(name)
    if load(local, path) != data:
        raise RuntimeError('Saved settings readback differs')
    return data


def identity_status(home=None):
    """A candidate key/agent is not proof of unattended peer authorization."""
    home = Path.home() if home is None else Path(home)
    uid = os.getuid()
    directory = home / '.ssh'
    try:
        try:
            info = directory.lstat()
        except FileNotFoundError:
            info = None
        if info is not None:
            if not stat.S_ISDIR(info.st_mode) or info.st_uid != uid or info.st_mode & 0o022:
                return False, 'SSH directory ownership, type or permissions require review.'
            for public in sorted(directory.glob('id*.pub')):
                if public.name.endswith('-cert.pub'):
                    continue
                private = public.with_suffix('')
                try:
                    a, b = private.lstat(), public.lstat()
                except OSError:
                    continue
                if (stat.S_ISREG(a.st_mode) and stat.S_ISREG(b.st_mode)
                        and a.st_uid == b.st_uid == uid and a.st_nlink == 1
                        and not a.st_mode & 0o077 and a.st_mode & 0o400
                        and not b.st_mode & 0o022 and b.st_mode & 0o400
                        and a.st_size > 0 and b.st_size > 0):
                    return True, 'Local SSH key pair found; peer authorization still requires testing.'
        if os.environ.get('SSH_AUTH_SOCK'):
            try:
                result = subprocess.run(['ssh-add', '-l'], stdin=subprocess.DEVNULL,
                                        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                        timeout=2, check=False)
                if result.returncode == 0:
                    return True, 'SSH agent identity found; peer authorization still requires testing.'
            except (OSError, subprocess.TimeoutExpired):
                pass
    except OSError:
        return False, 'SSH identity metadata unavailable; review local SSH configuration.'
    return False, ('No standard local SSH key pair or agent identity detected. '
                   'Create a key with ssh-keygen -t ed25519, or configure your existing custom identity. '
                   'Then authorize the public key on each peer.')
