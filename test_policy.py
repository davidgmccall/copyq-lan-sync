import io
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
import peer, settings, filesync, tray, service

from fixtures import configured

class Policy(unittest.TestCase):
    def test_legacy_settings_migrate_without_losing_peers(self):
        c=configured('node-alpha'); c.pop('policy'); c['peers']['node-bravo']['enabled']=False
        with tempfile.TemporaryDirectory() as td:
            p=Path(td)/'settings.json'; p.write_text(json.dumps(c)); p.chmod(0o600)
            new=settings.load('node-alpha',p); self.assertEqual(new['peers'],c['peers']); self.assertEqual(new['policy'],settings.POLICY)
            new['policy']['files']=False; settings.save(new,'node-alpha',p); self.assertEqual(settings.load('node-alpha',p),new)
    def test_strict_policy_validation(self):
        for key,value in [('text',1),('images','no'),('files',None),('file_mib',0),('file_mib',17),('storage_mib',15),('storage_mib',4097),('secret','abc')]:
            with self.subTest(key=key,value=value),self.assertRaises(ValueError): settings.validate_policy(dict(settings.POLICY,**{key:value}))
    def test_disabled_categories_both_directions(self):
        with tempfile.TemporaryDirectory() as td:
            f=Path(td)/'sample'; f.write_bytes(b'abc'); packet=filesync.pack_uris(f.as_uri().encode())
        for key,mime,data in [('text','text/plain',b'hello'),('images','image/png',b'\x89PNG\r\n\x1a\n'),('files',filesync.MIME,packet)]:
            a=peer.Agent([('otheruser','10.77.42.141')],logger=lambda *_:None,policy=dict(settings.POLICY,**{key:False}))
            for op in (b'L',b'R'):
                with self.assertRaisesRegex(ValueError,'category disabled'): a.dispatch(op,mime,data)
            self.assertTrue(a.incoming.empty()); self.assertTrue(a.outgoing[0].empty())
    def test_file_limit_both_directions(self):
        with tempfile.TemporaryDirectory() as td:
            f=Path(td)/'sample'; f.write_bytes(b'x'*(settings.MIB+1)); packet=filesync.pack_uris(f.as_uri().encode())
        a=peer.Agent([],logger=lambda *_:None,policy=dict(settings.POLICY,file_mib=1))
        for op in (b'L',b'R'):
            with self.assertRaisesRegex(ValueError,'configured file limit'): a.dispatch(op,filesync.MIME,packet)
        self.assertTrue(a.incoming.empty())
    def test_storage_quota_does_not_delete(self):
        with tempfile.TemporaryDirectory() as td:
            p=Path(td); f=p/'sample'; f.write_bytes(b'abc'); packet=filesync.pack_uris(f.as_uri().encode())
            root=p/'received'; _,dest=filesync.store(packet,root,storage_limit=3)
            with self.assertRaisesRegex(ValueError,'storage quota'): filesync.store(packet,root,storage_limit=3)
            self.assertEqual((dest/'sample').read_bytes(),b'abc'); self.assertEqual(len(list(root.iterdir())),1)
    def test_tray_states_and_control(self):
        self.assertEqual(tray.view('active')[2:],(False,True)); self.assertEqual(tray.view('inactive')[2:],(True,False)); self.assertEqual(tray.view('failed')[2:],(True,False)); self.assertEqual(tray.view('unavailable')[2:],(False,False))
        with patch.object(service,'action') as action:
            tray.control('start'); action.assert_called_with('start'); tray.control('stop'); action.assert_called_with('stop')
    def test_tray_launch_does_not_start_sync(self):
        with patch.object(service,'capture_session'),patch.object(service,'systemctl') as ctl,patch.object(service.sys,'argv',['service.py','tray']):
            ctl.return_value.returncode=0; self.assertEqual(service.main(),0); ctl.assert_called_once_with('--no-block','restart',service.TRAY_UNIT)

if __name__=='__main__': unittest.main(verbosity=2)
