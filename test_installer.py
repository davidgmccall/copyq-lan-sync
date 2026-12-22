import os
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch, Mock
import installer as i
import startup

class Transactions(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory(); self.addCleanup(self.temp.cleanup)
        self.home=Path(self.temp.name)
        self.reload=Mock()
        self.x=i.Installer(self.home,reload_manager=self.reload)
        self.private=self.home/'.config/copyq-lan-sync/settings.json'
        self.private.parent.mkdir(mode=0o700,parents=True); self.private.write_bytes(b'opaque private settings')
        self.history=self.home/'.local/share/copyq/history'; self.history.parent.mkdir(parents=True); self.history.write_bytes(b'private history')
        self.n='.local/lib/copyq-lan-sync/peer.py'
    def untouched(self):
        self.assertEqual(self.private.read_bytes(),b'opaque private settings')
        self.assertEqual(self.history.read_bytes(),b'private history')
    def install(self): self.x.operate('install')
    def test_install_verify_and_idempotent(self):
        self.install(); self.x.operate('verify'); self.install()
        self.assertEqual(self.reload.call_count,1); self.assertIsNone(self.x.read(i.SYNC_AUTO)); self.untouched()
    def test_preserve_sync_autostart_preference(self):
        self.install(); self.x.put(i.SYNC_AUTO,self.x.desired[i.SYNC_AUTO]); self.install(); self.x.operate('verify')
        self.assertEqual(self.x.read(i.SYNC_AUTO),self.x.desired[i.SYNC_AUTO]); self.untouched()
    def test_uninstall_preserves_private_and_restorable(self):
        self.install(); self.x.put(i.SYNC_AUTO,self.x.desired[i.SYNC_AUTO]); hook=Mock()
        self.x.operate('uninstall',remove_hook=hook); hook.assert_called_once()
        self.assertTrue(all(v is None for v in self.x.snapshot().values())); self.untouched()
        self.x.operate('rollback'); self.x.operate('verify'); self.assertIsNotNone(self.x.read(i.SYNC_AUTO)); self.untouched()
    def test_rollback_fresh_removes_hook(self):
        self.install(); hook=Mock(); self.x.operate('rollback',remove_hook=hook)
        hook.assert_called_once(); self.assertTrue(all(v is None for v in self.x.snapshot().values())); self.untouched()
    def test_upgrade_and_rollback(self):
        self.install(); old=self.x.snapshot(); self.x.desired[self.n]=(b'new code',0o700)
        self.install(); self.assertEqual(self.x.read(self.n)[0],b'new code'); self.x.operate('rollback')
        self.assertEqual(self.x.snapshot(),old); self.untouched()
    def test_unmanaged_collision(self):
        self.x.put(self.n,(b'unrelated',0o600))
        with self.assertRaisesRegex(ValueError,'Existing installation'): self.install()
        self.assertEqual(self.x.read(self.n)[0],b'unrelated'); self.reload.assert_not_called()
    def test_modified_managed_refused(self):
        self.install(); self.x.put(self.n,(b'unrelated',0o600)); hook=Mock()
        with self.assertRaisesRegex(ValueError,'Unmanaged or modified'): self.x.operate('uninstall',remove_hook=hook)
        hook.assert_not_called(); self.assertEqual(self.x.read(self.n)[0],b'unrelated')
    def test_legacy_requires_explicit_exact_match(self):
        old=dict(self.x.desired); old[i.SYNC_AUTO]=None; old[self.n]=(b'legacy',0o700)
        for n,v in old.items(): self.x.put(n,v)
        with self.assertRaises(ValueError): self.install()
        with self.assertRaises(ValueError): self.x.operate('install',adopt=True)
        with patch.object(i,'LEGACY',{'peer.py':i.sha(b'legacy')}): self.x.operate('install',adopt=True)
        self.assertEqual(self.x.read(self.n),self.x.desired[self.n]); self.untouched()
    def test_symlink_file_and_parent_refused(self):
        p=self.x.path(self.n,create=True); p.symlink_to(self.private)
        with self.assertRaisesRegex(ValueError,'Unsafe file'): self.install()
        p.unlink(); p.parent.rmdir(); p.parent.symlink_to(self.private.parent,target_is_directory=True)
        with self.assertRaisesRegex(ValueError,'Unsafe parent'): self.install()
        self.untouched()
    def test_hardlink_refused(self):
        p=self.x.path(self.n,create=True); os.link(self.private,p)
        with self.assertRaisesRegex(ValueError,'Unsafe file'): self.install()
        self.untouched()
    def test_unmanaged_autostart_refused(self):
        self.install(); self.x.put(i.SYNC_AUTO,(b'other command',0o600))
        with self.assertRaisesRegex(ValueError,'Unmanaged sync'): self.x.operate('uninstall')
        self.assertEqual(self.x.read(i.SYNC_AUTO)[0],b'other command')
    def test_hook_failure_prevents_uninstall(self):
        self.install(); old=self.x.snapshot()
        with self.assertRaises(RuntimeError): self.x.operate('uninstall',remove_hook=Mock(side_effect=RuntimeError))
        self.assertEqual(self.x.snapshot(),old); self.untouched()
    def test_reload_failure_and_repair(self):
        self.reload.side_effect=RuntimeError
        with self.assertRaises(RuntimeError): self.install()
        with self.assertRaisesRegex(ValueError,'Interrupted'): self.install()
        self.reload.side_effect=None; self.x.operate('repair')
        self.assertTrue(all(v is None for v in self.x.snapshot().values())); self.install(); self.untouched()
    def test_repair_refuses_unexpected_file(self):
        self.reload.side_effect=RuntimeError
        with self.assertRaises(RuntimeError): self.install()
        self.x.put(self.n,(b'concurrent edit',0o600)); self.reload.side_effect=None
        with self.assertRaisesRegex(ValueError,'Unexpected change'): self.x.operate('repair')
        self.assertEqual(self.x.read(self.n)[0],b'concurrent edit'); self.untouched()
    def test_interrupted_partial_transaction_repair(self):
        before=self.x.snapshot(); after=dict(self.x.desired); after[i.SYNC_AUTO]=None
        self.x.record('pending-before.json',before); self.x.record('pending-after.json',after)
        self.x.put(self.n,after[self.n]); self.x.operate('repair'); self.assertEqual(self.x.snapshot(),before)
    def test_unsafe_state_mode(self):
        self.install(); (self.x.state/'installed.json').chmod(0o644)
        with self.assertRaisesRegex(ValueError,'state must be private'): self.install()
    def test_lock_blocks_concurrent(self):
        with self.x.lock():
            with self.assertRaises(BlockingIOError): self.install()
    def test_bad_home_quoting(self):
        with self.assertRaises(ValueError): i.targets(self.home/'bad%name')

class Preflight(unittest.TestCase):
    def test_native_and_wrapper(self):
        with tempfile.TemporaryDirectory() as d:
            h=Path(d); launcher=h/'.local/bin/workstation-copyq'; launcher.parent.mkdir(parents=True); launcher.write_text('#!/bin/bash\n'); launcher.chmod(0o700)
            self.assertEqual(startup.resolve_copyq(h),str(launcher)); launcher.chmod(0o600); self.assertIsNone(startup.resolve_copyq(h)); launcher.unlink()
            with patch.object(startup,'executable',return_value=True): self.assertEqual(startup.resolve_copyq(h),'/usr/bin/copyq')
    def test_desktop_wrapper_and_hidden(self):
        with tempfile.TemporaryDirectory() as d:
            h=Path(d); launcher=h/'.local/bin/workstation-copyq'; launcher.parent.mkdir(parents=True); launcher.touch(); launcher.chmod(0o700)
            p=h/'.config/autostart/copyq.desktop'; p.parent.mkdir(parents=True); p.write_text('[Desktop Entry]\nType=Application\nExec=/bin/bash "'+str(launcher)+'"\n')
            self.assertTrue(startup.autostart(h,{'XDG_CURRENT_DESKTOP':'KDE','XDG_CONFIG_DIRS':'/nonexistent'}))
            p.write_text(p.read_text()+'Hidden=true\n'); self.assertFalse(startup.autostart(h,{'XDG_CONFIG_DIRS':'/nonexistent'}))
    def test_readiness_no_clipboard_read(self):
        with patch.object(startup,'process_running',return_value=True),patch.object(startup,'quiet',return_value=True) as q:
            self.assertTrue(startup.ready('/usr/bin/copyq')); q.assert_called_once_with(['/usr/bin/copyq','eval','1'],timeout=3)
    def test_no_process_no_query(self):
        with patch.object(startup,'process_running',return_value=False),patch.object(startup,'quiet') as q:
            self.assertFalse(startup.ready('/usr/bin/copyq')); q.assert_not_called()
    def test_stopped_checks(self):
        for state in ('inactive','failed'):
            with patch.object(i.subprocess,'run',return_value=subprocess.CompletedProcess([],0,'LoadState=loaded\nActiveState='+state+'\n','')): i.stopped()
        for state in ('active','activating','deactivating','reloading'):
            with patch.object(i.subprocess,'run',return_value=subprocess.CompletedProcess([],0,'LoadState=loaded\nActiveState='+state+'\n','')):
                with self.assertRaises(ValueError): i.stopped()
    def test_not_found_and_no_manager(self):
        with patch.object(i.subprocess,'run',return_value=subprocess.CompletedProcess([],1,'LoadState=not-found\nActiveState=inactive\n','')): i.stopped()
        with patch.object(i.subprocess,'run',return_value=subprocess.CompletedProcess([],1,'','')):
            with self.assertRaises(ValueError): i.stopped()

if __name__=='__main__': unittest.main(verbosity=2)
