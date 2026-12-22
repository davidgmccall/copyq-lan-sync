import fcntl
import json
import os
from pathlib import Path
import tempfile
import time
import unittest
from unittest.mock import patch
import filesync, settings, storage, peer, service

class Storage(unittest.TestCase):
    def setUp(self):
        self.t=tempfile.TemporaryDirectory(); self.addCleanup(self.t.cleanup)
        self.base=Path(self.t.name); self.root=self.base/'received'
        self.source=self.base/'original'; self.source.write_bytes(b'content')
        self.payload=filesync.pack_uris(self.source.as_uri().encode())
    def add(self):
        return filesync.store(self.payload,self.root)[1]
    def test_inventory_absent_and_counts(self):
        self.assertEqual(storage.inventory(self.root),())
        self.add(); self.add()
        self.assertEqual(storage.summary(storage.inventory(self.root)),(2,2,14))
    def test_old_and_protected(self):
        a,b=self.add(),self.add(); bundles=storage.inventory(self.root)
        now=time.time()+31*storage.DAY
        candidates,n=storage.plan(bundles,30,now,lambda names:{a.name})
        self.assertEqual([x.name for x in candidates],[b.name]); self.assertEqual(n,1)
        self.assertEqual(storage.plan(bundles,30,time.time(),lambda _:set())[0],())
    def test_retention_migration(self):
        c=settings.defaults('node-alpha'); c['policy'].pop('retention_days'); c['policy']['file_mib']=4
        v=settings.validate(c,'node-alpha'); self.assertEqual(v['policy']['retention_days'],30); self.assertEqual(v['policy']['file_mib'],4)
        for bad in (0,3651,True,'30'):
            with self.assertRaises(ValueError): settings.validate_policy(dict(settings.POLICY,retention_days=bad))
    def test_delete_only_approved_bundle(self):
        a,b=self.add(),self.add(); bundles=storage.inventory(self.root)
        approved=[x for x in bundles if x.name==a.name]
        storage.remove(self.root,approved)
        self.assertFalse(a.exists()); self.assertTrue(b.exists()); self.assertEqual(self.source.read_bytes(),b'content')
    def test_reject_unsafe_entries(self):
        a=self.add(); foreign=self.base/'foreign'; foreign.write_bytes(b'secret')
        (a/'link').symlink_to(foreign)
        with self.assertRaises(ValueError): storage.inventory(self.root)
        (a/'link').unlink(); (self.root/'foreign').mkdir()
        with self.assertRaises(ValueError): storage.inventory(self.root)
        self.assertEqual(foreign.read_bytes(),b'secret')
    def test_changed_bundle_not_deleted(self):
        a=self.add(); approved=storage.inventory(self.root); (a/'original').write_bytes(b'new')
        with self.assertRaises(ValueError): storage.remove(self.root,approved)
        self.assertEqual((a/'original').read_bytes(),b'new')
    def test_references_allowlist_and_invalid_output(self):
        a=self.add(); good=json.dumps({'complete':True,'protected':[a.name]}).encode()
        with patch.object(peer,'qcall',return_value=good) as q:
            self.assertEqual(storage.references([a.name]),{a.name}); self.assertTrue(q.call_args.kwargs['capture'])
        for raw in (b'',b'{}',b'{"complete":false,"protected":[]}',b'{"complete":true,"protected":["foreign"]}'):
            with patch.object(peer,'qcall',return_value=raw),self.assertRaises(ValueError): storage.references([a.name])
    def test_lock_blocks_cleanup(self):
        with patch.object(peer,'runtime',return_value=self.base),patch.object(service,'state',return_value='inactive'):
            with storage.paused():
                with self.assertRaises(ValueError):
                    with storage.paused(): pass
        with patch.object(service,'state',return_value='active'),self.assertRaises(ValueError):
            with storage.paused(): pass
    def test_recheck_before_removal(self):
        a=self.add(); approved=storage.inventory(self.root)
        with patch.object(peer,'runtime',return_value=self.base),patch.object(service,'state',return_value='inactive'),patch.object(storage,'plan',return_value=((),1)):
            with self.assertRaises(ValueError): storage.cleanup(approved,30,self.root)
        self.assertTrue(a.exists())
    def test_cleanup_success(self):
        a=self.add(); approved=storage.inventory(self.root)
        with patch.object(peer,'runtime',return_value=self.base),patch.object(service,'state',return_value='inactive'),patch.object(storage,'plan',return_value=(approved,0)):
            self.assertEqual(storage.cleanup(approved,30,self.root),(1,1,7))
        self.assertFalse(a.exists()); self.assertTrue(self.source.exists())
    def test_scan_failure_prevents_removal(self):
        a=self.add(); approved=storage.inventory(self.root)
        with patch.object(peer,'runtime',return_value=self.base),patch.object(service,'state',return_value='inactive'),patch.object(storage,'plan',side_effect=RuntimeError('CopyQ failed')):
            with self.assertRaises(RuntimeError): storage.cleanup(approved,30,self.root)
        self.assertTrue(a.exists())

if __name__=='__main__': unittest.main(verbosity=2)
