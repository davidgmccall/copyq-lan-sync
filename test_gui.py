import gc
import faulthandler
import os
import secrets
import select
import signal
import socket
import tempfile
import time
from pathlib import Path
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
        if self.root.winfo_exists():
            for callback in self.root.tk.splitlist(self.root.tk.call("after", "info")):
                self.root.after_cancel(callback)
            self.root.destroy()
        self.w=None; self.root=None; gc.collect()
    def test_controls_and_snapshot(self):
        self.assertEqual(len(self.w.entries),4)
        u,a,e=self.w.entries['node-bravo']; a.set('10.77.42.101'); e.set(False)
        self.w.selection.set(False); self.root.update()
        c=self.w.snapshot(); self.assertEqual(c['peers']['node-bravo']['address'],'10.77.42.101'); self.assertFalse(c['peers']['node-bravo']['enabled']); self.assertFalse(c['selection'])
    def test_start_stop(self):
        with patch.object(self.w,'save',return_value=True),patch.object(service,'action') as action:
            self.w.start(); action.assert_called_with('start'); self.assertEqual(self.w.current_state,'activating'); self.w.stop(); action.assert_called_with('stop')
    def test_save_running_restarts(self):
        self.w.add_peer('new-pc','alice','10.77.42.123')
        with patch.object(settings,'save') as save,patch.object(service,'set_autostart'),patch.object(service,'state',return_value='active'),patch.object(service,'apply_running') as apply,patch.object(service,'applied',return_value=True):
            self.assertTrue(self.w.save()); self.assertEqual(save.call_args.args[1],'node-alpha'); apply.assert_called_once_with(self.w.snapshot())
            self.assertFalse(self.w.needs_apply()); self.assertEqual(str(self.w.save_button['state']),'disabled')
            self.assertIn('saved and applied',self.w.save_notice['text'])
    def test_unsaved_peer_stays_amber_after_successful_ssh_test(self):
        self.w.add_peer('new-pc','alice','10.77.42.123')
        self.assertIn('SAVE & APPLY REQUIRED',self.root.title())
        self.assertIn('UNAPPLIED CHANGES',self.w.save_notice['text'])
        self.assertEqual(str(self.w.save_button['state']),'normal')
        self.assertIn('SAVE REQUIRED',self.w.statuses['new-pc'].get())
        with patch.object(gui.peer,'activate_settings'),patch.object(gui.peer,'check_mesh_peer',return_value='PASS: SSH fixture'),patch.object(settings,'save') as save,patch.object(service,'apply_running') as apply:
            self.w.test()
            deadline=time.monotonic()+5
            while self.w.busy and time.monotonic()<deadline:
                self.root.update(); self.w.tick(); time.sleep(.02)
            self.assertFalse(self.w.busy)
            self.assertEqual(self.w.statuses['new-pc'].get(),'SSH verified\nSAVE REQUIRED')
            self.assertEqual(self.w.status_labels['new-pc']['bg'],'#ffe0a3')
            self.assertIn('UNAPPLIED CHANGES',self.w.save_notice['text'])
            self.assertIn('SSH success does not prove clipboard delivery',self.w.status.get())
            self.assertEqual(str(self.w.save_button['state']),'normal')
            save.assert_not_called(); apply.assert_not_called()
        with patch.object(self.w,'save') as save, patch.object(service,'action') as action:
            self.w.start(); save.assert_not_called(); action.assert_not_called()

    def test_paused_save_does_not_start_or_claim_delivery(self):
        self.w.add_peer('new-pc','alice','10.77.42.123')
        self.w.ssh_results['new-pc']='SSH verified'
        with patch.object(settings,'save'),patch.object(service,'set_autostart'),patch.object(service,'apply_running') as apply,patch.object(service,'action') as action:
            self.assertTrue(self.w.save()); apply.assert_not_called(); action.assert_not_called()
        self.assertEqual(self.w.statuses['new-pc'].get(),'SSH verified\nNot running')
        self.assertNotIn('saved and applied',self.w.save_notice['text'])
        self.assertEqual(str(self.w.start_button['state']),'normal')
        self.assertEqual(str(self.w.save_button['state']),'disabled')

    def test_running_apply_failure_cannot_clear_warning(self):
        self.w.add_peer('new-pc','alice','10.77.42.123')
        self.w.ssh_results['new-pc']='SSH verified'
        self.w.current_state='active'
        self.w.confirmed=True
        self.w.refresh()
        with patch.object(settings,'save'),patch.object(service,'set_autostart'),patch.object(service,'state',return_value='active'),patch.object(service,'apply_running',side_effect=RuntimeError('failed')),patch.object(gui.messagebox,'showerror'):
            self.assertFalse(self.w.save())
        self.assertTrue(self.w.dirty()); self.assertIn('APPLY FAILED',self.w.save_notice['text'])
        self.assertIn('SAVE REQUIRED',self.w.statuses['new-pc'].get())
        self.assertEqual(str(self.w.save_button['state']),'normal')
        with patch.object(settings,'save'),patch.object(service,'set_autostart'),patch.object(service,'state',return_value='active'),patch.object(service,'apply_running'),patch.object(service,'applied',return_value=False),patch.object(gui.messagebox,'showerror'):
            self.assertFalse(self.w.save())
        self.assertTrue(self.w.apply_failed)
        with patch.object(settings,'save'),patch.object(service,'set_autostart'),patch.object(service,'state',return_value='active'),patch.object(service,'apply_running'),patch.object(service,'applied',return_value=True):
            self.assertTrue(self.w.save())
        self.assertFalse(self.w.needs_apply()); self.assertEqual(self.w.statuses['new-pc'].get(),'SSH verified\nConfig applied')

    def test_active_unconfirmed_settings_require_apply_even_without_edits(self):
        self.w.current_state='active'; self.w.confirmed=False; self.w.refresh()
        self.assertFalse(self.w.dirty()); self.assertTrue(self.w.needs_apply())
        self.assertIn('SAVE & APPLY REQUIRED',self.root.title())
        self.assertEqual(str(self.w.save_button['state']),'normal')
        self.w.confirmed=True; self.w.refresh()
        self.assertEqual(str(self.w.save_button['state']),'disabled')

    def test_edit_invalidates_old_ssh_result(self):
        self.w.ssh_results['node-bravo']='SSH verified'
        self.w.entries['node-bravo'][0].set('other')
        self.assertNotIn('node-bravo',self.w.ssh_results)
        self.assertEqual(self.w.statuses['node-bravo'].get(),'Not applied\nSAVE REQUIRED')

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

    def test_close_clean_or_reverted(self):
        original=self.w.autostart.get()
        self.w.autostart.set(not original); self.w.autostart.set(original)
        with patch.object(self.root,'destroy') as destroy:
            self.w.close(); self.assertFalse(self.w.closing); destroy.assert_called_once()

    def test_close_dirty_cancel(self):
        self.w.autostart.set(True)
        with patch.object(self.root,'destroy') as destroy,patch.object(self.w,'save') as save:
            self.w.close(); self.assertTrue(self.w.closing)
            self.w.close_buttons['cancel'].invoke()
            destroy.assert_not_called(); save.assert_not_called()
            self.assertTrue(self.w.autostart.get()); self.assertFalse(self.w.closing)

    def test_close_dirty_discard_invalid_input(self):
        self.w.policy_vars['retention_days'].set('unfinished')
        with patch.object(self.root,'destroy') as destroy,patch.object(self.w,'save') as save:
            self.w.close(); self.w.close_buttons['discard'].invoke()
            destroy.assert_called_once(); save.assert_not_called()

    def test_close_dirty_save(self):
        self.w.selection.set(not self.w.selection.get())
        with patch.object(self.root,'destroy') as destroy,patch.object(settings,'save') as save,patch.object(service,'set_autostart'),patch.object(service,'action') as action:
            self.w.close(); self.w.close_buttons['save'].invoke()
            save.assert_called_once(); destroy.assert_called_once(); action.assert_not_called()
            self.assertEqual(self.w.saved_form,self.w.form_state())

    def test_close_save_failed_keeps_window(self):
        self.w.policy_vars['file_mib'].set('invalid')
        with patch.object(self.root,'destroy') as destroy:
            self.w.close(); self.w.close_buttons['save'].invoke()
            destroy.assert_not_called(); self.assertIn('Could not apply',self.w.status.get())
            self.assertFalse(self.w.closing)
            self.assertNotEqual(self.w.saved_form,self.w.form_state())

    def test_save_then_close_no_prompt(self):
        self.w.autostart.set(True)
        with patch.object(settings,'save'),patch.object(service,'set_autostart'):
            self.assertTrue(self.w.save())
        with patch.object(self.root,'destroy') as destroy:
            self.w.close(); self.assertFalse(self.w.closing); destroy.assert_called_once()

    def test_partial_save_failure_still_dirty(self):
        self.w.autostart.set(True)
        with patch.object(settings,'save'),patch.object(service,'set_autostart',side_effect=OSError('test')):
            self.assertFalse(self.w.save())
        self.assertNotEqual(self.w.saved_form,self.w.form_state())

    def test_dirty_categories(self):
        baseline = self.w.form_state()
        for var, value in ((self.w.entries['node-bravo'][0], 'other'),
                           (self.w.entries['node-bravo'][1], '10.77.42.123'),
                           (self.w.entries['node-bravo'][2], False),
                           (self.w.selection, not self.w.selection.get()),
                           (self.w.autostart, True),
                           *[(v, not v.get() if isinstance(v, tk.BooleanVar) else '999') for v in self.w.policy_vars.values()]):
            original = var.get(); var.set(value)
            if original != value:
                self.assertNotEqual(self.w.form_state(), baseline)
                self.assertIn('UNAPPLIED CHANGES',self.w.save_notice['text'])
                self.assertEqual(str(self.w.save_button['state']),'normal')
            var.set(original)
            self.assertEqual(self.w.form_state(), baseline)
            self.assertEqual(str(self.w.save_button['state']),'disabled')
        self.w.add_peer('new-pc','alice','10.77.42.123')
        self.assertNotEqual(self.w.form_state(), baseline)
        self.w.remove_peer('new-pc')
        self.assertEqual(self.w.form_state(), baseline)
        self.w.remove_peer('node-bravo')
        self.assertNotEqual(self.w.form_state(), baseline)

    def test_close_busy_dirty_or_cleanup(self):
        self.w.autostart.set(True); self.w.busy=True
        with patch.object(self.root,'destroy') as destroy:
            self.w.close(); self.assertFalse(self.w.closing); destroy.assert_not_called()
            self.w.busy=False; self.w.storage_deleting=True
            self.w.close(); self.assertFalse(self.w.closing); destroy.assert_not_called()

    def test_close_reentrant(self):
        self.w.autostart.set(True)
        with patch.object(self.w.close_panel,'grid',wraps=self.w.close_panel.grid) as show,patch.object(self.root,'destroy') as destroy:
            self.w.close(); self.w.close(); show.assert_called_once(); destroy.assert_not_called()
            self.w.close_buttons['cancel'].invoke(); self.assertFalse(self.w.closing)

    def test_actual_inline_buttons(self):
        self.root.deiconify(); self.root.update()
        self.w.autostart.set(True)
        with patch.object(self.root,'destroy') as destroy,patch.object(settings,'save') as save,patch.object(service,'set_autostart'):
            self.w.close(); self.root.update_idletasks()
            self.assertTrue(self.w.close_panel.winfo_ismapped())
            self.assertIsNone(self.root.grab_current())
            self.w.close_buttons['cancel'].invoke(); destroy.assert_not_called(); save.assert_not_called()
            self.w.close(); self.w.close_buttons['discard'].invoke(); destroy.assert_called_once()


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

def headless(argv, startup_timeout=15, test_timeout=75):
    """Run on an isolated authenticated Xvfb, not the live desktop.

    Explicit readiness pipe avoids xvfb-run's SIGUSR1/wait handshake. Both
    startup and the test child have deadlines; Xvfb is always reaped.
    The parent regression runner owns the entire process group.
    """
    with tempfile.TemporaryDirectory(prefix='cq-xvfb-') as tmp:
        auth = Path(tmp) / 'Xauthority'
        auth.touch(mode=0o600)
        display = str(1000 + secrets.randbelow(8000))
        print('GUI: preparing private Xvfb authorization', flush=True)
        subprocess.run(['xauth', '-f', str(auth), 'source', '-'],
                       input='add :' + display + ' MIT-MAGIC-COOKIE-1 ' + secrets.token_hex(16) + '\n',
                       text=True, check=True, timeout=5)
        read_fd, write_fd = os.pipe()
        server = None
        try:
            print('GUI: starting Xvfb; waiting for explicit readiness', flush=True)
            try:
                server = subprocess.Popen(['Xvfb', ':' + display, '-displayfd', str(write_fd),
                                           '-screen', '0', '1280x800x24', '-nolisten', 'tcp', '-auth', str(auth)],
                                          pass_fds=(write_fd,), stdin=subprocess.DEVNULL)
            finally:
                os.close(write_fd)
            if not select.select([read_fd], [], [], startup_timeout)[0]:
                raise TimeoutError('Xvfb readiness deadline exceeded')
            if os.read(read_fd, 64).strip() != display.encode() or server.poll() is not None:
                raise RuntimeError('Xvfb failed to start or returned unexpected display')
            env = dict(os.environ, DISPLAY=':' + display, XAUTHORITY=str(auth), PYTHONUNBUFFERED='1')
            print('GUI: Xvfb ready; probing Tk', flush=True)
            subprocess.run([sys.executable, '-B', '-c', 'import tkinter as t; r=t.Tk(); r.destroy()'],
                           env=env, stdin=subprocess.DEVNULL, timeout=10, check=True)
            print('GUI: starting regression tests (hard deadline)', flush=True)
            subprocess.run(argv, env=env, stdin=subprocess.DEVNULL, timeout=test_timeout, check=True)
            print('PASS: headless GUI regression process exited', flush=True)
        finally:
            os.close(read_fd)
            if server is not None:
                if server.poll() is None:
                    server.terminate()
                    try:
                        server.wait(timeout=3)
                    except subprocess.TimeoutExpired:
                        server.kill(); server.wait()
                else:
                    server.wait()
                print('GUI: Xvfb stopped', flush=True)


def interrupted(_signum, _frame):
    raise KeyboardInterrupt


if __name__=='__main__':
    if sys.argv[1:2] == ['--headless'] and len(sys.argv) > 2:
        signal.signal(signal.SIGTERM, interrupted)
        try:
            headless(sys.argv[2:])
        except (OSError, RuntimeError, subprocess.SubprocessError, KeyboardInterrupt) as exc:
            print('FAIL: headless GUI:', type(exc).__name__, str(exc), file=sys.stderr, flush=True)
            sys.exit(1)
    else:
        faulthandler.dump_traceback_later(60)
        try:
            unittest.main(verbosity=2)
        finally:
            faulthandler.cancel_dump_traceback_later()

