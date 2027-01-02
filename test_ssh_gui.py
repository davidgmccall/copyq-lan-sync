"""Regression tests against actual candidate GUI and peer runtime."""
import gc
import os
import subprocess
import time
import tkinter as tk
import unittest
from unittest.mock import Mock, patch
import gui
import peer
import settings
import service

class GUI(unittest.TestCase):
    def setUp(self):
        self.root=tk.Tk();self.root.withdraw()
        for name,value in [('state','inactive'),('autostart_enabled',False)]:
            p=patch.object(service,name,return_value=value);p.start();self.addCleanup(p.stop)
        with patch.object(settings,'identity_status',return_value=(False,'No standard local SSH key pair')):
            self.w=gui.Window(self.root,'node-alpha',settings.defaults('node-alpha'))
        self.initial_status=self.w.status.get()
        self.w.add_peer('node-bravo','alice','')
    def tearDown(self):
        for cb in self.root.tk.splitlist(self.root.tk.call('after','info')): self.root.after_cancel(cb)
        self.root.destroy()
        self.w=None; self.root=None; gc.collect()
    def test_startup_warning(self):
        self.assertIn('No standard',self.initial_status)
    def test_missing_identity_no_terminal(self):
        with patch.object(settings,'identity_status',return_value=(False,'No standard local SSH key pair')),patch.object(gui.subprocess,'Popen') as launch:
            self.w.key('node-bravo');launch.assert_not_called()
        self.assertEqual(self.w.statuses['node-bravo'].get(),'No SSH identity\nSAVE REQUIRED');self.assertFalse(self.w.busy)
        self.assertIsNone(self.root.grab_current())
    def test_unresolved_visible(self):
        with patch.object(settings,'identity_status',return_value=(True,'Ready')),patch.object(peer,'resolve_peer',return_value=None),patch.object(gui.subprocess,'Popen') as launch:
            self.w.key('node-bravo');launch.assert_not_called()
        self.assertEqual(self.w.statuses['node-bravo'].get(),'Unresolved\nSAVE REQUIRED');self.assertIn('Blank IP',self.w.status.get())
    def test_terminal_failure_or_success_retested(self):
        for result,label in [('WARN: SSH node-bravo authentication denied','Auth denied'),('PASS: SSH node-bravo','SSH verified')]:
            proc=Mock();proc.poll.return_value=0
            with patch.object(settings,'identity_status',return_value=(True,'Ready')),patch.object(peer,'resolve_peer',return_value='192.168.1.77'),patch.object(gui,'terminal_args',return_value=['fake-terminal']),patch.object(gui.subprocess,'Popen',return_value=proc),patch.object(gui.messagebox,'askokcancel',side_effect=AssertionError('hidden modal')),patch.object(peer,'check_mesh_peer',return_value=result) as check,patch.object(gui,'audit'):
                self.w.key('node-bravo');self.assertTrue(self.w.busy);self.assertEqual(self.w.statuses['node-bravo'].get(),'Authorizing…\nSAVE REQUIRED')
                self.w.tick();deadline=time.monotonic()+3
                while self.w.busy and time.monotonic()<deadline:
                    time.sleep(.01);self.w.tick()
                self.assertFalse(self.w.busy);check.assert_called_once_with('alice','node-bravo')
                self.assertEqual(self.w.statuses['node-bravo'].get(),label+'\nSAVE REQUIRED');self.assertIn(label,self.w.status.get())
    def test_terminal_launch_error_visible(self):
        with patch.object(settings,'identity_status',return_value=(True,'Ready')),patch.object(peer,'resolve_peer',return_value='192.168.1.77'),patch.object(gui,'terminal_args',side_effect=ValueError('No terminal')):
            self.w.key('node-bravo')
        self.assertEqual(self.w.statuses['node-bravo'].get(),'Setup failed\nSAVE REQUIRED');self.assertIn('No terminal',self.w.status.get())

class Diagnostics(unittest.TestCase):
    def test_ssh_failure_classification(self):
        for code,out,err,label in [(255,b'',b'Permission denied (publickey,password).','Auth denied'),(255,b'',b'Host key verification failed.','Host key untrusted'),(255,b'',b'Connection timed out','SSH timed out'),(0,b'wrong-host\n',b'','Wrong hostname'),(0,b'node-bravo\n',b'','SSH verified'),(255,b'',b'arbitrary sensitive output','SSH not verified')]:
            with self.subTest(label=label),patch.object(peer,'resolve_peer',return_value='192.168.1.77'),patch.object(peer.subprocess,'run',return_value=subprocess.CompletedProcess([],code,out,err)):
                result=peer.check_mesh_peer('alice','node-bravo')
                self.assertEqual(gui.connection_label(result),label);self.assertNotIn('arbitrary sensitive output',result)
    def test_unresolved(self):
        with patch.object(peer,'resolve_peer',return_value=None),patch.object(peer.subprocess,'run') as run:
            self.assertEqual(gui.connection_label(peer.check_mesh_peer('alice','node-bravo')),'Unresolved');run.assert_not_called()

if __name__=='__main__':unittest.main(verbosity=2)
