"""Manual, conservative cleanup of this companion's received-file bundles only."""
import contextlib
import fcntl
import json
import os
from pathlib import Path
import re
import stat
import time
from dataclasses import dataclass

import peer
import service

ROOT = Path.home()/'.local/share/copyq-lan-sync/received'
NAME = re.compile(r'received-[a-z0-9_]{8}\Z')
DAY = 86400

@dataclass(frozen=True)
class Bundle:
    name: str
    stamp: tuple
    files: tuple
    size: int
    newest: float


def private(s):
    return s.st_uid == os.getuid() and not s.st_mode & 0o077


def stamp(s):
    return (s.st_dev, s.st_ino, s.st_mode, s.st_uid, s.st_nlink, s.st_size, s.st_mtime_ns, s.st_ctime_ns)


@contextlib.contextmanager
def directory(path, parent=None):
    fd = os.open(path, os.O_RDONLY|os.O_DIRECTORY|os.O_NOFOLLOW, dir_fd=parent)
    try:
        if not private(os.fstat(fd)):
            raise ValueError('Received storage is not private; cleanup refused')
        yield fd
    finally:
        os.close(fd)


def read_bundle(fd, name):
    if not NAME.fullmatch(name):
        raise ValueError('Unexpected storage entry; cleanup refused')
    with directory(name, fd) as sub:
        s = os.fstat(sub)
        newest = max(s.st_mtime, s.st_ctime)
        files, total = [], 0
        for filename in sorted(os.listdir(sub)):
            f = os.stat(filename, dir_fd=sub, follow_symlinks=False)
            if not stat.S_ISREG(f.st_mode) or not private(f) or f.st_nlink != 1:
                raise ValueError('Unexpected received file; cleanup refused')
            files.append((filename, stamp(f)))
            newest = max(newest, f.st_mtime, f.st_ctime)
            total += f.st_size
        return Bundle(name, stamp(s), tuple(files), total, newest)


def inventory(root=ROOT):
    root=Path(root)
    if root.absolute()!=root.resolve():
        raise ValueError('Symlinked storage path; cleanup refused')
    try:
        with directory(root) as fd:
            return tuple(read_bundle(fd, n) for n in sorted(os.listdir(fd)))
    except FileNotFoundError:
        if not root.exists() and not root.is_symlink():
            return ()
        raise


def summary(bundles):
    return len(bundles), sum(len(b.files) for b in bundles), sum(b.size for b in bundles)


def reference_script(names):
    # Search bundle IDs instead of filenames: plain paths, percent-encoded
    # filenames and any supported MIME format are conservatively matched.
    # Only IDs of matched bundles leave CopyQ; never item content.
    return r'''(function(){
var wanted=IDS, found={}, budget=67108864, rows=0;
function inspect(v){
  if(v===undefined || v===null) return;
  var s=str(v); budget-=s.length; if(budget<0) fail();
  var matches=s.match(/received-[a-z0-9_]{8}/g)||[];
  for(var i=0;i<matches.length;++i) if(wanted.indexOf(matches[i])>=0) found[matches[i]]=true;
}
function live(fn,optional){
  var types=fn('?'); if(types===undefined){if(optional)return;fail();}
  var a=str(types).split(/\r?\n/);
  for(var i=0;i<a.length;++i){var m=a[i].trim(); if(m){var v=fn(m); if(v===undefined || v===null) fail(); inspect(v);}}
}
var tabs=tab(); if(!Array.isArray(tabs)) fail();
for(var t=0;t<tabs.length;++t){
  tab(tabs[t]); var n=size(); if(n<0 || rows+n>20000) fail(); rows+=n;
  for(var r=0;r<n;++r){var item=getItem(r); if(!item || !Object.keys(item).length) fail();
    for(var m in item) inspect(item[m]);}
  if(size()!==n) fail();
}
live(clipboard,false); live(selection,true);
print(JSON.stringify({complete:true,protected:Object.keys(found)}));
})();'''.replace('IDS', json.dumps(list(names)))


def references(names):
    names = list(names)
    if not names:
        return set()
    raw = peer.qcall(reference_script(names), capture=True)
    try:
        result = json.loads(raw)
        if (not isinstance(result,dict) or set(result)!= {'complete','protected'} or result['complete'] is not True or
            not isinstance(result['protected'],list) or any(not isinstance(x,str) or x not in names for x in result['protected'])):
            raise ValueError
        return set(result['protected'])
    except (ValueError, TypeError, UnicodeError):
        raise ValueError('CopyQ reference check incomplete; nothing removed') from None


@contextlib.contextmanager
def paused():
    if service.state() not in ('inactive','failed'):
        raise ValueError('Pause synchronization before checking or cleaning storage')
    # Same lock as the peer daemon; cannot delete while it is receiving.
    fd = os.open(peer.runtime()/'cq1b.lock', os.O_RDWR|os.O_CREAT|os.O_NOFOLLOW, 0o600)
    try:
        s=os.fstat(fd)
        if not stat.S_ISREG(s.st_mode) or not private(s) or s.st_nlink!=1:
            raise ValueError('Unsafe synchronization lock')
        try:
            fcntl.flock(fd, fcntl.LOCK_EX|fcntl.LOCK_NB)
        except BlockingIOError:
            raise ValueError('Synchronization is still running; wait until paused') from None
        if service.state() not in ('inactive','failed'):
            raise ValueError('Synchronization is not paused')
        yield
    finally:
        os.close(fd)


def plan(bundles, days, now=None, check=references):
    if type(days) is not int or not 1 <= days <= 3650:
        raise ValueError('Retention must be 1–3650 days')
    cutoff=(time.time() if now is None else now)-days*DAY
    old=tuple(b for b in bundles if b.newest <= cutoff)
    protected=check([b.name for b in bundles])
    return tuple(b for b in old if b.name not in protected), len(protected)


def preview(days, root=ROOT):
    with paused():
        bundles=inventory(root)
        candidates, protected=plan(bundles, days)
        return summary(bundles), candidates, protected


def remove(root, approved):
    # Revalidate all approved bundles before removing any. Use directory FDs
    # and unlink only validated regular-file entries, never recursive deletion.
    root=Path(root)
    if root.absolute()!=root.resolve():
        raise ValueError('Symlinked storage path; cleanup refused')
    with directory(root) as fd:
        for b in approved:
            if read_bundle(fd,b.name)!=b:
                raise ValueError('Storage changed; refresh cleanup preview')
        for b in approved:
            with directory(b.name,fd) as sub:
                if stamp(os.fstat(sub))!=b.stamp:
                    raise ValueError('Storage changed; refresh cleanup preview')
                for filename, expected in b.files:
                    if stamp(os.stat(filename,dir_fd=sub,follow_symlinks=False))!=expected:
                        raise ValueError('Storage changed; refresh cleanup preview')
                    os.unlink(filename,dir_fd=sub)
            os.rmdir(b.name,dir_fd=fd)


def cleanup(approved, days, root=ROOT):
    if not approved: return (0,0,0)
    with paused():
        current, _=plan(inventory(root),days)
        if not set(approved).issubset(set(current)):
            raise ValueError('References or storage changed; refresh cleanup preview')
        remove(root,approved)
    return summary(approved)
