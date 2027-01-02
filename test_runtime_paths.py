"""Offline lifecycle tests: no live clipboard, SSH or systemd calls."""
import contextlib
import io
import os
from pathlib import Path
import socket
import subprocess
import sys
import tempfile
import types
import unittest
from unittest.mock import Mock, MagicMock, patch, call
import installer, live, peer, service, settings, startup, tray


def result(code=0, stdout=''):
    return subprocess.CompletedProcess([], code, stdout, '')


class ServicePaths(unittest.TestCase):
    def test_unavailable_state(self):
        for value in (result(1,'active'),result(0,'bad'),OSError(),subprocess.TimeoutExpired('systemctl',1)):
            with patch.object(service,'systemctl',side_effect=[value]):
                self.assertEqual(service.state(),'unavailable')
    def test_action_failure_and_invalid(self):
        with patch.object(service,'systemctl',return_value=result(1)) as ctl, patch.object(service,'capture_session') as cap:
            with self.assertRaises(ValueError): service.action('invalid')
            ctl.assert_not_called()
            with self.assertRaises(RuntimeError): service.action('stop')
            cap.assert_not_called()
    def test_capture_session(self):
        with tempfile.TemporaryDirectory() as d, patch.object(peer,'runtime',return_value=Path(d)), patch.dict(os.environ,{'DISPLAY':':77'},clear=True):
            service.capture_session(); self.assertIn('DISPLAY=":77"',(Path(d)/'copyq-lan-sync.env').read_text())
    def test_service_wait_then_exec(self):
        with patch.object(service.subprocess,'run',side_effect=[OSError(),result(1),result()]) as run, patch.object(service.time,'sleep') as sleep, patch.object(service.os,'execv',side_effect=SystemExit(0)) as execute:
            with self.assertRaises(SystemExit): service.run_service()
            self.assertEqual(run.call_count,3); self.assertEqual(sleep.call_count,2)
            self.assertEqual(execute.call_args.args[1][-2:],['serve','--settings'])
    def test_service_wait_exhausted(self):
        with patch.object(service.subprocess,'run',side_effect=subprocess.TimeoutExpired('copyq',2)) as run, patch.object(service.time,'sleep'), patch.object(service.os,'execv') as execute, patch.object(peer,'log') as log:
            self.assertEqual(service.run_service(),1); self.assertEqual(run.call_count,40); execute.assert_not_called(); log.assert_called_once()
    def test_service_cli(self):
        with patch.object(service.os,'umask'), patch.object(service,'run_service',return_value=7), patch.object(service,'autostart_enabled',side_effect=[False,True]), patch.object(service,'action') as action, patch.object(service,'state',return_value='active'):
            for args,expected in [(['run'],7),(['login'],0),(['login'],0),(['status'],0),(['stop'],0),(['nonsense'],2)]:
                with patch.object(sys,'argv',['service.py',*args]), contextlib.redirect_stdout(io.StringIO()): self.assertEqual(service.main(),expected)
            self.assertEqual(action.call_args_list,[call('restart'),call('stop')])


class StartupPaths(unittest.TestCase):
    def test_desktop_filters(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/'copyq.desktop'
            for extra,expected in [('OnlyShowIn=KDE;\n',True),('OnlyShowIn=GNOME;\n',False),('NotShowIn=KDE;\n',False),('TryExec=missing\n',False),('Hidden=true\n',False),('X-GNOME-Autostart-enabled=false\n',False)]:
                p.write_text('[Desktop Entry]\nType=Application\nExec=copyq\n'+extra)
                with patch.object(startup.shutil,'which',return_value=None): self.assertEqual(startup.desktop_entry(p,{'KDE'}),expected)
            p.write_text('malformed'); self.assertFalse(startup.desktop_entry(p,{'KDE'}))
            p.write_text('[Desktop Entry]\nExec=copyq show\n'); self.assertFalse(startup.desktop_entry(p,{'KDE'}))
    def test_user_override(self):
        with tempfile.TemporaryDirectory() as d:
            h=Path(d); user=h/'user/autostart'; system=h/'system/autostart'; user.mkdir(parents=True); system.mkdir(parents=True)
            content='[Desktop Entry]\nExec=copyq\n'; (system/'copyq.desktop').write_text(content); env={'XDG_CONFIG_HOME':str(user.parent),'XDG_CONFIG_DIRS':str(system.parent)}
            self.assertTrue(startup.autostart(h,env)); (user/'copyq.desktop').write_text(content+'Hidden=true\n'); self.assertFalse(startup.autostart(h,env))
    def test_wait_retry_and_timeout(self):
        with patch.object(startup,'ready',side_effect=[False,True]), patch.object(startup.time,'sleep') as sleep:
            startup.wait_ready('/fake/copyq',2); sleep.assert_called_once()
        with patch.object(startup,'ready',return_value=False), patch.object(startup.time,'sleep'):
            with self.assertRaises(ValueError): startup.wait_ready('/fake/copyq',0)
    def test_audit(self):
        with patch.dict(os.environ,{'DISPLAY':':77'},clear=True), patch.object(startup,'resolve_copyq',return_value='/fake/copyq'), patch.object(startup,'autostart',side_effect=[True,False]), patch.object(startup,'wait_ready') as wait, patch.object(startup,'log') as log:
            startup.audit(); startup.audit(); self.assertEqual(wait.call_count,2); self.assertTrue(any('MANUAL:' in a.args[0] for a in log.call_args_list))
        with patch.dict(os.environ,{'DISPLAY':':77'},clear=True), patch.object(startup,'resolve_copyq',return_value=None):
            with self.assertRaises(ValueError): startup.audit()
    def test_quiet_and_process(self):
        with patch.object(startup.subprocess,'run',side_effect=[result(),result(1),subprocess.TimeoutExpired('x',1)]):
            self.assertTrue(startup.quiet(['x'])); self.assertFalse(startup.quiet(['x'])); self.assertFalse(startup.quiet(['x']))
        with patch.object(startup,'quiet',return_value=True) as quiet:
            self.assertTrue(startup.process_running()); self.assertEqual(quiet.call_args.args[0][-2:],['-x','copyq'])
    def test_state(self):
        with patch.object(startup.subprocess,'run',return_value=result(0,'active\n')): self.assertEqual(startup.state('test.service'),'active')


class LivePaths(unittest.TestCase):
    def test_state_validation(self):
        with patch.object(live.subprocess,'run',side_effect=[result(0,'active\n'),result(1,'active'),result(0,'unknown')]):
            self.assertEqual(live.state('test.service'),'active')
            for _ in range(2):
                with self.assertRaises(RuntimeError): live.state('test.service')
    def test_live_audit_paths(self):
        with tempfile.TemporaryDirectory() as d:
            h=Path(d); p=h/'settings.json'; p.touch()
            with patch.object(live.os,'getuid',return_value=1000), patch.object(live.Path,'home',return_value=h), patch.object(live,'audit_files') as files, patch.object(settings,'PATH',p), patch.object(settings,'load',return_value={'peers':{'node-alpha':{'enabled':True}}}), patch.object(live,'entry',side_effect=[False,True,True,False,True,True]), patch.object(live,'state',side_effect=['active','inactive','failed']), contextlib.redirect_stdout(io.StringIO()) as out:
                live.main(); self.assertIn('disabled (local preference)',out.getvalue()); self.assertIn('REVIEW:',out.getvalue())
                with self.assertRaisesRegex(ValueError,'Tray login'): live.main()
                with self.assertRaisesRegex(RuntimeError,'Service failed'): live.main()
                self.assertEqual(files.call_count,3)
    def test_missing_settings_and_root(self):
        with patch.object(live.os,'getuid',return_value=0):
            with self.assertRaises(ValueError): live.main()
        with tempfile.TemporaryDirectory() as d, patch.object(live.os,'getuid',return_value=1000), patch.object(live,'audit_files'), patch.object(settings,'PATH',Path(d)/'absent'):
            with self.assertRaisesRegex(ValueError,'No saved'): live.main()


class PeerCli(unittest.TestCase):
    def invoke(self,args,data=b''):
        with patch.object(sys,'argv',['peer.py',*args]), patch.object(sys,'stdin',types.SimpleNamespace(buffer=io.BytesIO(data))), patch.object(peer.os,'umask'):
            return peer.main()
    def test_submit_and_receive(self):
        with patch.object(peer,'submit_socket',return_value=True) as submit:
            self.assertEqual(self.invoke(['submit','text/plain'],b'fixture'),0)
            submit.assert_called_once_with(peer.frame(b'L','text/plain',b'fixture'))
            self.assertEqual(self.invoke(['receive'],peer.frame(b'R','text/plain',b'fixture')),0)
            submit.reset_mock(); self.assertEqual(self.invoke(['receive'],peer.frame(b'L','text/plain',b'fixture')),1); submit.assert_not_called()
    def test_file_markers_and_diagnostics(self):
        with patch.object(peer,'notify') as notify, patch.object(peer,'submit_socket') as submit:
            self.assertEqual(self.invoke(['submit','gnome-files'],b'cut\nfile:///tmp/fixture'),0)
            self.assertEqual(notify.call_args_list,[call(b'file-source-gnome'),call(b'file-cut')]); submit.assert_not_called()
            notify.reset_mock(); self.assertEqual(self.invoke(['submit','gnome-files'],b'bad'),0); self.assertEqual(notify.call_args_list,[call(b'file-source-gnome'),call(b'file-copy-marker')])
            self.assertEqual(self.invoke(['diagnostic','fixture']),0); notify.assert_called_with(b'fixture')
    def test_file_submit(self):
        with patch.object(peer.filesync,'pack_uris',return_value=b'packet') as pack, patch.object(peer,'frame',return_value=b'frame') as frame, patch.object(peer,'submit_socket') as submit:
            self.assertEqual(self.invoke(['submit','gnome-files'],b'copy\nfile:///tmp/fixture'),0); pack.assert_called_once_with(b'file:///tmp/fixture'); frame.assert_called_once_with(b'L',peer.filesync.MIME,b'packet'); submit.assert_called_once_with(b'frame')
    def test_check_and_remove(self):
        with patch.object(peer,'check_mesh') as check, patch.object(peer,'change_hook') as hook, patch.object(peer,'ssh_args',return_value=['ssh','fixture']), patch.object(peer.subprocess,'run',side_effect=[result(0,b'node-alpha\n'),result(0,b'node-bravo\n')]):
            self.assertEqual(self.invoke(['check-mesh']),0); check.assert_called_once()
            self.assertEqual(self.invoke(['remove-hook']),0); hook.assert_called_once_with(False)
            self.assertEqual(self.invoke(['check-ssh','alice','10.0.0.1','node-alpha']),0)
            self.assertEqual(self.invoke(['check-ssh','alice','10.0.0.1','node-alpha']),1)
            self.assertEqual(self.invoke(['unknown']),2)
    def test_serve_dispatch(self):
        with patch.object(peer.signal,'signal'), patch.object(peer,'local_mesh',return_value=('node-alpha',None)), patch.object(settings,'load',return_value={'policy':settings.POLICY}), patch.object(peer,'activate_settings',return_value=False), patch.object(peer,'mesh_peers',return_value=[]) ,patch.object(peer,'serve') as serve:
            self.assertEqual(self.invoke(['serve','--selection']),0); serve.assert_called_once_with([],selection=True,policy=settings.POLICY,config=None)
            serve.reset_mock()
            self.assertEqual(self.invoke(['serve','--settings']),0)
            serve.assert_called_once_with([],selection=False,policy=settings.POLICY,config={'policy':settings.POLICY})


class InstallerCli(unittest.TestCase):
    def test_dispatch(self):
        with tempfile.TemporaryDirectory() as d, patch.object(installer.os,'getuid',return_value=1000), patch.object(installer.os,'umask'), patch.object(installer.Path,'home',return_value=Path(d)), patch.object(installer,'preflight') as pre, patch.object(installer,'stopped') as stopped, patch.object(installer,'Installer') as factory, patch.object(live,'audit_files') as audit, patch.object(live,'state',return_value='active'), patch.object(installer,'log'):
            (Path(d)/'.logs').mkdir(mode=0o700); obj=factory.return_value
            for verb in ('check','install','verify','rollback','repair','uninstall'):
                with patch.object(sys,'argv',['installer.py','--'+verb]): installer.main()
            self.assertEqual(pre.call_count,3); self.assertEqual(stopped.call_count,4); self.assertEqual([c.args[0] for c in obj.operate.call_args_list],['install','verify','rollback','repair','uninstall']); audit.assert_called_once()
    def test_verify_failed_and_invalid_adopt(self):
        with patch.object(installer.os,'getuid',return_value=1000), patch.object(installer.os,'umask'), patch.object(installer,'preflight'), patch.object(installer,'Installer'), patch.object(live,'audit_files'), patch.object(live,'state',return_value='failed'), patch.object(installer,'log'):
            with patch.object(sys,'argv',['installer.py','--verify']):
                with self.assertRaisesRegex(ValueError,'Service failed'): installer.main()
            with patch.object(sys,'argv',['installer.py','--verify','--adopt-legacy']):
                with self.assertRaisesRegex(ValueError,'install-only'): installer.main()


if __name__=='__main__': unittest.main(verbosity=2)
