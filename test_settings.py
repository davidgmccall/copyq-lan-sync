import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch, MagicMock
import settings
import peer
import gui

from fixtures import configured

class Settings(unittest.TestCase):
    def test_defaults(self):
        for local in ('node-alpha', 'fresh-host'):
            c=settings.defaults(local)
            self.assertEqual(c['peers'], {})
            self.assertFalse(c['selection'])
            self.assertEqual(settings.validate(c,local),c)
    def test_private_ipv4_ranges(self):
        for ip in ('10.77.42.17', '172.20.3.9', '192.168.99.17'):
            self.assertEqual(settings.address(ip), ip)
            self.assertEqual(peer.endpoint('testuser', ip), ('testuser', ip))
        for ip in ('127.0.0.1','169.254.2.3','100.64.0.1','224.1.1.1','8.8.8.8','10.0.0.0','172.20.1.255'):
            with self.assertRaises(ValueError): settings.address(ip)
            with self.assertRaises(ValueError): peer.endpoint('testuser',ip)
    def test_missing_expected_host_rejected(self):
        with self.assertRaises(ValueError): peer.ssh_args('testuser','10.77.42.21')
    def test_private_roundtrip(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/'conf'/'settings.json'; c=configured('node-alpha')
            c['peers']['node-bravo']['address']='10.77.42.100'; c['peers']['node-echo']['enabled']=False
            c['selection']=False
            self.assertEqual(settings.save(c,'node-alpha',p),c)
            self.assertEqual(settings.load('node-alpha',p),c)
            self.assertEqual(p.stat().st_mode&0o777,0o600)
            self.assertEqual(p.parent.stat().st_mode&0o777,0o700)
    def test_invalid_address_user_and_credentials(self):
        for k,v in [('address','8.8.8.8'),('address','10.77.42.0'),('address','10.77.42.255'),('user','root'),('user','x;id'),('enabled','yes'),('password','secret')]:
            c=configured('node-alpha'); c['peers']['node-bravo'][k]=v
            with self.assertRaises(ValueError): settings.validate(c,'node-alpha')
    def test_wrong_host_and_symlink(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/'settings.json'; q=Path(d)/'target'; c=configured('node-alpha')
            settings.save(c,'node-alpha',q); p.symlink_to(q)
            with self.assertRaises(OSError): settings.load('node-alpha',p)
            with self.assertRaises(ValueError): settings.load('node-bravo',q)
            q.chmod(0o644)
            with self.assertRaises(ValueError): settings.load('node-alpha',q)
    def test_config_changes_mesh(self):
        c=configured('node-alpha'); c['peers']['node-bravo'].update(user='newuser',address='10.77.42.90'); c['peers']['node-echo']['enabled']=False
        with patch.object(peer,'HOSTS',dict(peer.HOSTS)),patch.object(peer,'CONFIGURED',False),patch.object(peer,'ENABLED_PEERS',None),patch.dict(os.environ,{'CQ_NODE_BRAVO_IP':'10.77.42.80'}):
            self.assertTrue(peer.activate_settings(c,'node-alpha'))
            self.assertIn(('newuser','node-bravo'),peer.mesh_peers('node-alpha'))
            self.assertNotIn(('otheruser','node-echo'),peer.mesh_peers('node-alpha'))
            self.assertEqual(peer.resolve_peer('newuser','node-bravo'),'10.77.42.90')
            self.assertIn('= node-bravo &&',peer.ssh_args('newuser','10.77.42.90',expected='node-bravo')[-1])
    def test_authorization_options(self):
        args=gui.authorization_args('node-bravo','testuser','10.77.42.90')
        self.assertEqual(args[0],'ssh-copy-id'); self.assertEqual(args[-1],'testuser@10.77.42.90')
        self.assertIn('StrictHostKeyChecking=yes',args); self.assertIn('BatchMode=no',args)
        self.assertIn('ForwardAgent=no',args); self.assertNotIn('StrictHostKeyChecking=no',args)
        self.assertNotIn('-T',args); self.assertNotIn('-4',args)
        with self.assertRaises(ValueError): gui.authorization_args('node-bravo','root','10.77.42.90')

    def test_authorize_never_copies_to_wrong_host(self):
        with patch.object(gui,'audit'),patch.object(gui.subprocess,'run',return_value=MagicMock(returncode=0,stdout=b'node-alpha\n')),patch.object(gui.subprocess,'call') as copy,patch('builtins.input'),patch('builtins.print'):
            gui.authorize('node-bravo','testuser','10.77.42.90')
            copy.assert_not_called()
    def test_authorize_strict_after_interactive(self):
        replies=[MagicMock(returncode=0,stdout=b'node-bravo\n')]*2
        with patch.object(gui,'audit'),patch.object(gui.subprocess,'run',side_effect=replies) as run,patch.object(gui.subprocess,'call',return_value=0) as copy,patch('builtins.input'),patch('builtins.print'):
            gui.authorize('node-bravo','testuser','10.77.42.90')
            self.assertIn('StrictHostKeyChecking=ask',run.call_args_list[0].args[0])
            self.assertIn('StrictHostKeyChecking=yes',copy.call_args.args[0])
            self.assertIn('BatchMode=yes',run.call_args_list[1].args[0])

if __name__=='__main__': unittest.main(verbosity=2)
