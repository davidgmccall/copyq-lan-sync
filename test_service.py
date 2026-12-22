import os
import tempfile
from pathlib import Path
import socket
import unittest
from unittest.mock import patch,MagicMock
import settings,peer,service

from fixtures import configured

class Service(unittest.TestCase):
    def test_extra_and_removed_peers(self):
        c=configured('node-alpha'); c['peers'].pop('node-bravo'); c['peers']['new-pc']={'user':'alice','address':'10.77.42.111','enabled':True}
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/'cfg'/'settings.json'; settings.save(c,'node-alpha',p); self.assertEqual(settings.load('node-alpha',p),c)
        with patch.object(peer,'HOSTS',dict(peer.HOSTS)),patch.object(peer,'CONFIGURED',False),patch.object(peer,'ENABLED_PEERS',None):
            peer.activate_settings(c,'node-alpha'); self.assertNotIn('node-bravo',peer.HOSTS); self.assertIn(('alice','new-pc'),peer.mesh_peers('node-alpha'))
            self.assertIn('= new-pc &&',peer.ssh_args('alice','10.77.42.111',expected='new-pc')[-1])
    def test_unknown_local_starts_empty(self):
        c=settings.defaults('new-pc'); self.assertEqual(c['peers'],{}); self.assertEqual(settings.validate(c,'new-pc'),c)
    def test_invalid_host_and_self(self):
        for h in ('node-alpha','bad;id','bad-','bad.host','-bad','A','a'*64):
            c=configured('node-alpha'); c['peers'][h]={'user':'alice','address':'10.77.42.111','enabled':True}
            with self.assertRaises(ValueError): settings.validate(c,'node-alpha')
    def test_autostart_toggle(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/'autostart'/'sync.desktop'; service.set_autostart(True,p); self.assertTrue(service.autostart_enabled(p)); self.assertIn(' login\n',p.read_text()); service.set_autostart(False,p); self.assertFalse(p.exists())
            p.write_text('other entry'); service.set_autostart(False,p); self.assertEqual(p.read_text(),'other entry')
            with self.assertRaises(ValueError): service.set_autostart(True,p)
    def test_environment_allowlist(self):
        e=service.session_env({'DISPLAY':':1','SSH_AUTH_SOCK':'/tmp/a','SECRET':'synthetic-fixture-value','PATH':'/bin','XAUTHORITY':'/tmp/a"b\\c'})
        self.assertIn('DISPLAY=":1"',e); self.assertIn('WAYLAND_DISPLAY=""',e); self.assertIn('SSH_AUTH_SOCK="/tmp/a"',e); self.assertNotIn('SECRET',e); self.assertIn('XAUTHORITY="/tmp/a\\"b\\\\c"',e)
        with self.assertRaises(ValueError): service.session_env({'DISPLAY':':0\nA=x'})
        with self.assertRaises(ValueError): service.session_env({})
    def test_service_actions(self):
        with patch.object(service,'capture_session') as cap,patch.object(service,'systemctl',return_value=MagicMock(returncode=0,stdout='active\n')) as ctl:
            self.assertEqual(service.state(),'active'); service.action('start'); cap.assert_called_once(); ctl.assert_called_with('--no-block','start',service.UNIT)
            service.action('stop'); cap.assert_called_once(); ctl.assert_called_with('--no-block','stop',service.UNIT)
            service.action('restart'); self.assertEqual(cap.call_count,2)
    def test_ready_notification(self):
        with tempfile.TemporaryDirectory() as d:
            name=str(Path(d)/'notify.sock')
            with socket.socket(socket.AF_UNIX,socket.SOCK_DGRAM) as s:
                s.bind(name); s.settimeout(1)
                with patch.dict(os.environ,{'NOTIFY_SOCKET':name}): peer.systemd_ready()
                self.assertEqual(s.recv(32),b'READY=1')
    def test_readiness_not_sent_without_systemd(self):
        with patch.dict(os.environ,{},clear=True),patch.object(peer.socket,'socket') as s:
            peer.systemd_ready(); s.assert_not_called()

if __name__=='__main__': unittest.main(verbosity=2)
