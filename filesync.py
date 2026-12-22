"""Bounded regular-file copy, dereferencing selected links without recreating them."""
import errno
import json
import os
from pathlib import Path
import shutil
import stat
import struct
import tempfile
from urllib.parse import urlsplit, unquote_to_bytes

MAX_FILES = 32
MAX_BYTES = 16 * 1024 * 1024
MAX_HEADER = 65536
MAX_STORAGE = 256 * 1024 * 1024
MIME = 'application/x-copyq-lan-files-v1'


def name_ok(name):
    return (isinstance(name, str) and name not in ('', '.', '..') and
            '/' not in name and '\\' not in name and
            not any(ord(c) < 32 or ord(c) == 127 for c in name) and
            len(name.encode('utf-8')) <= 255)


def pack_uris(raw):
    if len(raw) > MAX_HEADER:
        raise ValueError('URI list too long')
    # LibFM/PCManFM includes the terminating C-string NUL in both
    # text/uri-list and x-special/gnome-copied-files. Accept exactly one
    # terminator, not embedded NULs or multiple terminators.
    # A terminal NUL may precede the final line delimiters after
    # clipboard conversion. Only remove it at the end of the list.
    raw = raw.rstrip(b'\r\n').removesuffix(b'\x00')
    if b'\x00' in raw:
        raise ValueError('embedded NUL in URI list')
    paths = []
    try:
        lines = raw.decode('utf-8').splitlines()
    except UnicodeDecodeError:
        raise ValueError('URI list not UTF-8') from None
    for line in lines:
        if not line or line.startswith('#'):
            continue
        try:
            u = urlsplit(line)
        except ValueError:
            raise ValueError('invalid URI syntax') from None
        if u.scheme != 'file':
            raise ValueError('non-file URI')
        if u.netloc not in ('', 'localhost'):
            raise ValueError('nonlocal URI authority')
        if u.query or u.fragment:
            raise ValueError('URI query or fragment')
        decoded = unquote_to_bytes(u.path)
        if b'\x00' in decoded:
            raise ValueError('NUL in file path')
        p = Path(os.fsdecode(decoded))
        if not p.is_absolute():
            raise ValueError('absolute paths only')
        paths.append(p)
    if not 0 < len(paths) <= MAX_FILES:
        raise ValueError('file count')
    entries, chunks, names = [], [], set()
    total = 0
    for p in paths:
        if not name_ok(p.name) or p.name in names:
            raise ValueError('invalid or duplicate file name')
        names.add(p.name)
        # Follow the selected link on the sender only. The bundle retains
        # p.name, not the resolved target's name or path. No link is sent.
        try:
            target = p.resolve(strict=True)
        except RuntimeError:
            # pathlib raises RuntimeError on link cycles on older Python.
            raise OSError(errno.ELOOP, 'symbolic link cycle') from None
        before = target.lstat()
        if not stat.S_ISREG(before.st_mode):
            raise ValueError('regular files only')
        # Refuse a last-component link substitution after resolution and
        # check the opened inode. Nonblocking avoids hanging on a raced FIFO.
        fd = os.open(target, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
        with os.fdopen(fd, 'rb') as f:
            s = os.fstat(f.fileno())
            if not stat.S_ISREG(s.st_mode):
                raise ValueError('regular files only')
            if (s.st_dev, s.st_ino) != (before.st_dev, before.st_ino):
                raise OSError(errno.ESTALE, 'source changed before opening')
            if s.st_size > MAX_BYTES - total:
                raise ValueError('file size limit')
            data = f.read(s.st_size + 1)
            after = os.fstat(f.fileno())
            if len(data) != s.st_size or (s.st_size,s.st_mtime_ns,s.st_ctime_ns) != (after.st_size,after.st_mtime_ns,after.st_ctime_ns):
                raise ValueError('file changed')
        entries.append([p.name, len(data)])
        chunks.append(data)
        total += len(data)
    head = json.dumps(entries, ensure_ascii=True, separators=(',', ':')).encode()
    result = struct.pack('!I', len(head)) + head + b''.join(chunks)
    if len(result) > MAX_BYTES or len(head) > MAX_HEADER:
        raise ValueError('bundle too large')
    return result


def unpack(data):
    if not 4 <= len(data) <= MAX_BYTES:
        raise ValueError('bundle size')
    n = struct.unpack('!I', data[:4])[0]
    if not 0 < n <= min(MAX_HEADER, len(data)-4):
        raise ValueError('header size')
    try:
        entries = json.loads(data[4:4+n].decode('utf-8'))
    except RecursionError:
        raise ValueError('invalid nested bundle metadata') from None
    if not isinstance(entries,list) or not 0 < len(entries) <= MAX_FILES:
        raise ValueError('file count')
    names, result, pos = set(), [], 4+n
    for e in entries:
        if not isinstance(e,list) or len(e)!=2:
            raise ValueError('entry')
        name, size = e
        if not name_ok(name) or name in names or type(size) is not int or not 0 <= size <= len(data)-pos:
            raise ValueError('entry invalid')
        names.add(name)
        result.append((name, data[pos:pos+size]))
        pos += size
    if pos != len(data):
        raise ValueError('trailing bytes')
    return result


def store(data, root, storage_limit=None):
    if storage_limit is None:
        storage_limit = MAX_STORAGE
    entries = unpack(data)
    root = Path(root)
    if root.absolute() != root.resolve():
        raise ValueError('symlinked received storage path')
    root.mkdir(mode=0o700, parents=True, exist_ok=True)
    s = root.lstat()
    if not stat.S_ISDIR(s.st_mode) or s.st_uid != os.getuid() or s.st_mode & 0o077:
        raise ValueError('private storage required')
    # Count stored regular files; no deletion, since history items can refer to them.
    used = 0
    for d in root.iterdir():
        if d.is_symlink() or not d.is_dir():
            raise ValueError('unexpected storage entry')
        for f in d.iterdir():
            s = f.lstat()
            if not stat.S_ISREG(s.st_mode):
                raise ValueError('unexpected stored file')
            used += s.st_size
    if used + sum(len(b) for _, b in entries) > storage_limit:
        raise ValueError('received file storage quota')
    # Bound metadata too, including empty-file bundles.
    if sum(1 for _ in root.iterdir()) >= 1024:
        raise ValueError('received bundle count limit')
    dest = Path(tempfile.mkdtemp(prefix='received-', dir=root))
    try:
        for name, content in entries:
            fd = os.open(dest/name, os.O_WRONLY|os.O_CREAT|os.O_EXCL|os.O_NOFOLLOW, 0o600)
            with os.fdopen(fd,'wb') as f:
                f.write(content)
        uris = [(dest/name).as_uri() for name,_ in entries]
        return ('\r\n'.join(uris)+'\r\n').encode(), dest
    except BaseException:
        shutil.rmtree(dest)
        raise
