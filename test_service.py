import os
import tempfile
from pathlib import Path
import socket
import subprocess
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
    def test_runtime_configuration_receipt(self):
        c=configured('node-alpha'); invocation='a'*32
        with tempfile.TemporaryDirectory() as d,patch.object(peer,'runtime',return_value=Path(d)),patch.dict(os.environ,{'INVOCATION_ID':invocation},clear=True),patch.object(service,'systemctl',return_value=MagicMock(returncode=0,stdout='ActiveState=active\nInvocationID='+invocation+'\n')) as ctl:
            self.assertFalse(service.applied(c))
            peer.record_applied(c)
            receipt=Path(d)/'copyq-lan-sync.applied'
            self.assertEqual(receipt.stat().st_mode&0o777,0o600)
            self.assertEqual(receipt.read_text(),invocation+' '+settings.fingerprint(c)+'\n')
            self.assertTrue(service.applied(c))
            # A changed config, stale invocation, or inactive service is not an applied config.
            different=configured('node-alpha'); different['selection']=not c['selection']
            self.assertFalse(service.applied(different))
            ctl.return_value.stdout='ActiveState=active\nInvocationID='+'b'*32+'\n'
            self.assertFalse(service.applied(c))
            ctl.return_value.stdout='ActiveState=inactive\nInvocationID='+invocation+'\n'
            self.assertFalse(service.applied(c))
            ctl.return_value.stdout='ActiveState=active\nInvocationID='+invocation+'\n'
            receipt.chmod(0o644); self.assertFalse(service.applied(c)); receipt.chmod(0o600)
            target=Path(d)/'target'; receipt.rename(target); receipt.symlink_to(target)
            self.assertFalse(service.applied(c))
            receipt.unlink(); peer.record_applied(c); self.assertTrue(service.applied(c))
            receipt.write_bytes(b'\xff'); self.assertFalse(service.applied(c))

    def test_apply_waits_and_checks_receipt(self):
        c=configured('node-alpha')
        with patch.object(service,'capture_session') as capture,patch.object(service.subprocess,'run',return_value=MagicMock(returncode=0)) as run,patch.object(service,'applied',return_value=True) as applied:
            service.apply_running(c)
            capture.assert_called_once(); applied.assert_called_once_with(c)
            self.assertEqual(run.call_args.args[0],['systemctl','--user','restart',service.UNIT])
            self.assertEqual(run.call_args.kwargs['timeout'],200)
            applied.return_value=False
            with self.assertRaises(RuntimeError): service.apply_running(c)
            run.return_value.returncode=1; applied.reset_mock()
            with self.assertRaises(RuntimeError): service.apply_running(c)
            applied.assert_not_called()
            run.side_effect=subprocess.TimeoutExpired('systemctl',200)
            with self.assertRaises(subprocess.TimeoutExpired): service.apply_running(c)

    def test_no_receipt_outside_systemd_invocation(self):
        with tempfile.TemporaryDirectory() as d,patch.object(peer,'runtime',return_value=Path(d)),patch.dict(os.environ,{},clear=True):
            peer.record_applied(configured('node-alpha'))
            self.assertFalse((Path(d)/'copyq-lan-sync.applied').exists())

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
