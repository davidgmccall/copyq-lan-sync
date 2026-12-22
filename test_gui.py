import socket
import subprocess
import sys
import tkinter as tk
import uuid
import unittest
from unittest.mock import Mock, patch
import settings,gui,service

from fixtures import configured

class GUI(unittest.TestCase):
    def setUp(self):
        self.root=tk.Tk(); self.root.withdraw()
        self.state=patch.object(service,'state',return_value='inactive'); self.state.start(); self.addCleanup(self.state.stop)
        self.auto=patch.object(service,'autostart_enabled',return_value=False); self.auto.start(); self.addCleanup(self.auto.stop)
        self.w=gui.Window(self.root,'node-alpha',configured('node-alpha'))
    def tearDown(self):
        if self.root.winfo_exists(): self.root.destroy()
    def test_controls_and_snapshot(self):
        self.assertEqual(len(self.w.entries),4)
        u,a,e=self.w.entries['node-bravo']; a.set('10.77.42.101'); e.set(False)
        self.w.selection.set(False); self.root.update()
        c=self.w.snapshot(); self.assertEqual(c['peers']['node-bravo']['address'],'10.77.42.101'); self.assertFalse(c['peers']['node-bravo']['enabled']); self.assertFalse(c['selection'])
    def test_start_stop(self):
        with patch.object(self.w,'save',return_value=True),patch.object(service,'action') as action:
            self.w.start(); action.assert_called_with('start'); self.assertEqual(self.w.current_state,'activating'); self.w.stop(); action.assert_called_with('stop')
    def test_save_running_restarts(self):
        with patch.object(settings,'save') as save,patch.object(service,'set_autostart'),patch.object(service,'state',return_value='active'),patch.object(service,'action') as action:
            self.assertTrue(self.w.save()); self.assertEqual(save.call_args.args[1],'node-alpha'); action.assert_called_once_with('restart')
    def test_add_remove_peer_preserves_edits(self):
        self.w.entries['node-bravo'][1].set('10.77.42.102'); self.w.add_peer('new-pc','alice','10.77.42.123')
        c=self.w.snapshot(); self.assertEqual(c['peers']['new-pc']['user'],'alice'); self.assertEqual(c['peers']['node-bravo']['address'],'10.77.42.102')
        with self.assertRaises(ValueError): self.w.add_peer('new-pc','alice','')
        with self.assertRaises(ValueError): self.w.add_peer('node-alpha','alice','')
        self.w.remove_peer('new-pc'); self.assertNotIn('new-pc',self.w.snapshot()['peers'])
    def test_policy_controls(self):
        self.w.policy_vars['images'].set(False); self.w.policy_vars['file_mib'].set('4'); self.w.policy_vars['storage_mib'].set('512')
        c=self.w.snapshot(); self.assertFalse(c['policy']['images']); self.assertEqual(c['policy']['file_mib'],4); self.assertEqual(c['policy']['storage_mib'],512)
        self.w.policy_vars['file_mib'].set('17')
        with self.assertRaises(ValueError): self.w.snapshot()
    def test_storage_retention_and_pause_gate(self):
        self.w.policy_vars['retention_days'].set('60')
        self.assertEqual(self.w.snapshot()['policy']['retention_days'],60)
        self.w.current_state='active'; self.w.refresh(); self.assertEqual(str(self.w.cleanup_button['state']),'disabled')
        self.w.current_state='inactive'; self.w.refresh(); self.assertEqual(str(self.w.cleanup_button['state']),'normal')
    def test_storage_preview_cancel(self):
        import storage
        b=storage.Bundle('received-abcdefgh',(),(),10,0)
        with patch.object(gui.messagebox,'askyesno',return_value=False),patch.object(self.w,'storage_work') as worker:
            self.w.storage_result('storage-preview',(30,((1,0,10),(b,),0)))
            worker.assert_not_called()
    def test_close_does_not_stop(self):
        with patch.object(self.root,'destroy') as destroy,patch.object(service,'action') as action:
            self.w.close(); destroy.assert_called_once(); action.assert_not_called()

class SingleInstance(unittest.TestCase):
    def setUp(self):
        self.address = '\0cq-test-' + uuid.uuid4().hex
        self.listener = gui.settings_instance(self.address)
        self.addCleanup(self.listener.close)

    def test_repeated_activation_one_owner(self):
        for _ in range(12):
            self.assertIsNone(gui.settings_instance(self.address))
        root = Mock()
        with patch.object(gui, 'raise_settings') as raise_window:
            gui.poll_settings(self.listener, root)
            raise_window.assert_called_once_with(root)
            gui.poll_settings(self.listener, root)
            raise_window.assert_called_once()
        self.listener.close()
        with gui.settings_instance(self.address) as replacement:
            self.assertIsInstance(replacement, socket.socket)

    def test_independent_process_activation(self):
        code = 'import gui,sys; assert gui.settings_instance(chr(0)+sys.argv[1]) is None'
        children = []
        try:
            for _ in range(6):
                children.append(subprocess.Popen([sys.executable, '-B', '-c', code, self.address[1:]]))
            for child in children:
                self.assertEqual(child.wait(timeout=5), 0)
            with patch.object(gui, 'raise_settings') as show:
                gui.poll_settings(self.listener, Mock())
                show.assert_called_once()
        finally:
            for child in children:
                if child.poll() is None:
                    child.kill(); child.wait()

    def test_wrong_user_endpoint_refused(self):
        with patch.object(gui, 'same_user', return_value=False):
            with self.assertRaises(ValueError): gui.settings_instance(self.address)
            with patch.object(gui, 'raise_settings') as show:
                gui.poll_settings(self.listener, Mock()); show.assert_not_called()

    def test_socket_released_on_abnormal_exit(self):
        self.listener.close()
        code = 'import gui,sys,os; s=gui.settings_instance(chr(0)+sys.argv[1]); assert s is not None; os._exit(0)'
        subprocess.run([sys.executable,'-B','-c',code,self.address[1:]], check=True, timeout=5)
        with gui.settings_instance(self.address) as replacement:
            self.assertIsInstance(replacement, socket.socket)

    def test_restore_existing_tk_window(self):
        root = tk.Tk()
        self.addCleanup(root.destroy)
        root.withdraw(); root.update()
        self.assertEqual(root.state(), 'withdrawn')
        gui.raise_settings(root); root.update()
        self.assertEqual(root.state(), 'normal')

    def test_raise_modal_not_main_window(self):
        root = Mock(); modal = root.grab_current.return_value.winfo_toplevel.return_value
        gui.raise_settings(root)
        root.deiconify.assert_called_once(); root.lift.assert_not_called()
        modal.lift.assert_called_once(); modal.focus_set.assert_called_once()

    def test_secondary_main_does_not_create_window(self):
        with patch.object(gui.sys,'argv',['gui.py']), patch.object(gui,'settings_instance',return_value=None), patch.object(gui.tk,'Tk') as tk_factory:
            self.assertEqual(gui.main(),0); tk_factory.assert_not_called()

    def test_authorize_bypasses_window_ownership(self):
        with patch.object(gui.sys,'argv',['gui.py','--authorize','test','user','10.0.0.1']), patch.object(gui,'authorize') as auth, patch.object(gui,'settings_instance') as instance:
            gui.main(); auth.assert_called_once_with('test','user','10.0.0.1'); instance.assert_not_called()

if __name__=='__main__': unittest.main(verbosity=2)
