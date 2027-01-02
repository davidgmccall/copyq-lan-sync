#!/usr/bin/env python3
"""GUI regression tests using a synthetic configuration and mocked service operations."""
import gc
import os
from pathlib import Path
import select
import signal
import subprocess
import sys
import tempfile
import tkinter as tk
import unittest
from unittest.mock import patch

import gui
import settings
import service

class GUI(unittest.TestCase):
    def setUp(self):
        self.root=tk.Tk(); self.root.withdraw()
        for name,value in [('state','inactive'),('autostart_enabled',False)]:
            p=patch.object(service,name,return_value=value); p.start(); self.addCleanup(p.stop)
        self.w=gui.Window(self.root,'test-local',settings.defaults('test-local'))
        self.root.update_idletasks()
    def tearDown(self):
        for cb in self.root.tk.splitlist(self.root.tk.call('after','info')):
            self.root.after_cancel(cb)
        self.root.destroy()
        self.w=None; self.root=None; gc.collect()
    def fill(self,host='test-peer',user='alice',address='192.168.1.77'):
        self.w.prompt_add()
        for var,value in zip(self.w.add_values,(host,user,address)): var.set(value)
    def test_inline_add_and_no_grab(self):
        self.fill(); self.assertEqual(self.w.add_panel.winfo_manager(),'grid')
        self.assertIsNone(self.root.grab_current())
        self.w.submit_peer()
        self.assertIn('test-peer',self.w.snapshot()['peers'])
        self.assertEqual(self.w.add_panel.winfo_manager(),'')
        self.assertIsNone(self.root.grab_current())
        self.assertNotEqual(self.w.form_state(),self.w.saved_form)
    def test_invalid_duplicate_cancel(self):
        self.fill(user='root'); self.w.submit_peer()
        self.assertTrue(self.w.add_feedback.get()); self.assertFalse(self.w.entries)
        self.w.cancel_add(); self.assertEqual(self.w.form_state(),self.w.saved_form)
        self.fill(); self.w.submit_peer(); self.fill(); self.w.submit_peer()
        self.assertIn('already',self.w.add_feedback.get()); self.assertEqual(len(self.w.entries),1)
    def test_draft_guard(self):
        self.fill(); self.assertNotEqual(self.w.form_state(),self.w.saved_form)
        self.assertIn('UNAPPLIED CHANGES', self.w.save_notice['text'])
        self.assertEqual(str(self.w.save_button['state']), 'normal')
        self.assertEqual(str(self.w.start_button['state']), 'disabled')
        with patch.object(settings,'save') as save:
            self.assertFalse(self.w.save()); save.assert_not_called()
        self.w.cancel_add(); self.assertEqual(self.w.form_state(),self.w.saved_form)
        self.assertEqual(str(self.w.save_button['state']), 'disabled')
    def test_inline_close_cancel_discard(self):
        self.fill(); self.w.submit_peer(); self.w.close()
        self.assertTrue(self.w.closing); self.assertIsNone(self.root.grab_current())
        self.assertEqual(self.w.close_panel.winfo_manager(),'grid')
        self.w.refresh(); self.assertEqual(str(self.w.start_button['state']),'disabled')
        self.w.close_buttons['cancel'].invoke(); self.assertFalse(self.w.closing)
        self.w.close();
        with patch.object(self.root,'destroy') as destroy,patch.object(service,'action') as action:
            self.w.close_buttons['discard'].invoke(); destroy.assert_called_once(); action.assert_not_called()
    def test_close_save_and_invalid(self):
        self.fill(); self.w.submit_peer(); self.w.policy_vars['file_mib'].set('bad'); self.w.close()
        with patch.object(self.root,'destroy') as destroy,patch.object(settings,'save') as save,patch.object(service,'set_autostart'):
            self.w.close_buttons['save'].invoke(); destroy.assert_not_called(); save.assert_not_called()
            self.assertFalse(self.w.closing); self.assertIn('Could not apply',self.w.status.get())
            self.w.policy_vars['file_mib'].set('16'); self.w.close(); self.w.close_buttons['save'].invoke()
            destroy.assert_called_once(); save.assert_called_once()
    def test_clean_close(self):
        with patch.object(self.root,'destroy') as destroy,patch.object(service,'action') as action:
            self.w.close(); destroy.assert_called_once(); action.assert_not_called()

class Signals(unittest.TestCase):
    def test_sigint_sigterm_nested_event_loop(self):
        for sig in (signal.SIGINT,signal.SIGTERM):
            with self.subTest(sig=sig):
                p=subprocess.Popen([sys.executable,'-B',__file__,'--signal-child'],stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True)
                try:
                    self.assertTrue(select.select([p.stdout],[],[],10)[0],'child did not reach event loop')
                    self.assertEqual(p.stdout.readline().strip(),'READY')
                    p.send_signal(sig); self.assertEqual(p.wait(timeout=4),-sig)
                finally:
                    if p.poll() is None: p.kill(); p.wait()
                    p.stdout.close(); p.stderr.close()


def signal_child():
    # Actual patched main(), isolated synthetic configuration and no real user-service calls.
    import uuid
    original=gui.settings_instance
    sys.argv=['gui.py']
    root=tk.Tk(); root.withdraw()
    def nested():
        value=tk.StringVar(master=root)
        print('READY',flush=True)
        root.wait_variable(value)
    root.after(100,nested)
    with patch.object(gui,'settings_instance',side_effect=lambda:original('\0cq-candidate-'+uuid.uuid4().hex)), \
         patch.object(gui.tk,'Tk',return_value=root), \
         patch.object(gui.peer,'local_mesh',return_value=('test-local',None)), \
         patch.object(settings,'load',return_value=settings.defaults('test-local')), \
         patch.object(service,'state',return_value='inactive'), \
         patch.object(service,'autostart_enabled',return_value=False):
        gui.main()

if __name__=='__main__':
    if sys.argv[1:]==['--signal-child']: signal_child()
    else: unittest.main(verbosity=2)
