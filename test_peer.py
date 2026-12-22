import io
import os
from pathlib import Path
import queue
import socket
import struct
import tempfile
import threading
import time
import unittest
from unittest.mock import patch, MagicMock
import peer

TEXT = 'CQ1b synthetic\nUnicode: café ☃'.encode()
PNG = b'\x89PNG\r\n\x1a\n' + bytes(range(256))
JPEG = b'\xff\xd8\xff'+bytes(range(256))


class Tests(unittest.TestCase):
    def test_qcall_script_via_stdin(self):
        script = peer.hook_script()
        with patch.object(peer.subprocess,'run',return_value=MagicMock(returncode=0,stdout=b'')) as run:
            peer.qcall(script)
            self.assertEqual(run.call_args.args[0][-2:], ['eval','-'])
            self.assertEqual(run.call_args.kwargs['input'],script.encode())

    def test_qcall_binary_explicit_stdin_argument(self):
        script = r'var b=arguments[1]; var x="a\nb";'
        with patch.object(peer.subprocess,'run',return_value=MagicMock(returncode=0,stdout=b'')) as run:
            peer.qcall(script,PNG)
            self.assertEqual(run.call_args.args[0][-3:], ['eval',script.replace('\\','\\\\'),'-'])
            self.assertEqual(run.call_args.kwargs['input'],PNG)

    def test_qcall_error_is_content_free(self):
        with patch.object(peer.subprocess,'run',return_value=MagicMock(returncode=3)):
            with self.assertRaisesRegex(RuntimeError,'^CopyQ exit status 3$'):
                peer.qcall('private synthetic')
        self.assertEqual(peer.safe_error(ValueError('secret')),'ValueError')

    def test_binary_roundtrip(self):
        for op in (b'L', b'R'):
            for mime, data in zip(peer.MIMES, (TEXT, PNG, JPEG)):
                self.assertEqual(peer.parse(io.BytesIO(peer.frame(op,mime,data))), (op,mime,data))

    def test_invalid_mimes(self):
        for mime,data in [('text/plain',b'\xff'),('text/plain',b'a\x00'),('image/png',b'not png'),('image/jpeg',b'not jpeg'),('text/uri-list',b'file:///tmp/test')]:
            with self.assertRaises(ValueError): peer.frame(b'L',mime,data)

    def test_frame_bounds_and_truncation(self):
        for bad in (peer.HEADER.pack(b'R',0,peer.LIMIT+1),peer.HEADER.pack(b'R',0,0),peer.HEADER.pack(b'R',4,1)+b'a',peer.HEADER.pack(b'X',0,1)+b'a',peer.frame(b'R','text/plain',TEXT)[:-1],peer.frame(b'R','text/plain',TEXT)+b'x'):
            with self.assertRaises(ValueError): peer.parse(io.BytesIO(bad))

    def test_lan_only_and_ssh_options(self):
        for address in ('8.8.8.8','203.0.113.7','10.77.42.0','10.77.42.255','::1','node-alpha'):
            with self.assertRaises(ValueError): peer.ssh_args('testuser',address,expected='node-alpha')
        for user in ('bad user','root','root; ls','-oProxyCommand'):
            with self.assertRaises(ValueError): peer.ssh_args(user,'10.77.42.51',expected='node-alpha')
        a=peer.ssh_args('testuser','10.77.42.51',expected='node-alpha')
        for opt in ('BatchMode=yes','StrictHostKeyChecking=yes','ProxyJump=none','ForwardAgent=no','ClearAllForwardings=yes'):
            self.assertIn(opt,a)
        self.assertEqual(a[-2],'testuser@10.77.42.51')
        self.assertIn('receive',a[-1])

    def test_transport_stdin_only(self):
        with patch.object(peer.subprocess,'run',return_value=MagicMock(returncode=0)) as run:
            self.assertTrue(peer.send('testuser','10.77.42.51','text/plain',TEXT,expected='node-alpha'))
            self.assertEqual(run.call_args.kwargs['input'],peer.frame(b'R','text/plain',TEXT))
            self.assertNotIn(TEXT.decode(),str(run.call_args.args))
            self.assertEqual(run.call_args.kwargs['stderr'],peer.subprocess.DEVNULL)

    def test_hook_uses_event_data(self):
        s=peer.hook_script()
        self.assertIn('data(m)',s); self.assertIn('dataFormats()',s)
        self.assertIn('null, data(m)',s)
        self.assertNotIn('clipboard(',s); self.assertNotIn('wl-paste',s)
        for mark in ('application/x-copyq-owner','application/x-copyq-secret','application/x-copyq-hidden','x-kde-passwordManagerHint','selection','text/uri-list'):
            self.assertIn(mark,s)

    def test_qcall_script_stdin_verbatim(self):
        script = 'var hook = '+__import__('json').dumps(peer.hook_script())+'; hook;'
        with patch.object(peer.subprocess,'run',return_value=MagicMock(returncode=0,stdout=b'1')) as run:
            peer.qcall(script,capture=True)
            self.assertEqual(run.call_args.args[0],[str(peer.COPYQ),'eval','-'])
            self.assertEqual(run.call_args.kwargs['input'],script.encode())
            self.assertIn(b'\\n',run.call_args.kwargs['input'])

    def test_qcall_binary_stdin_argument(self):
        with patch.object(peer.subprocess,'run',return_value=MagicMock(returncode=0)) as run:
            peer.apply('image/png',PNG)
            args=run.call_args.args[0]
            self.assertEqual(args[-1],'-')
            self.assertIn('arguments[1]',args[-2])
            self.assertEqual(run.call_args.kwargs['input'],PNG)
            self.assertEqual(run.call_args.kwargs['stderr'],peer.subprocess.DEVNULL)

    def test_safe_diagnostic(self):
        self.assertEqual(peer.safe_error(RuntimeError('CopyQ exit status 2')),'CopyQ exit status 2')
        self.assertEqual(peer.safe_error(RuntimeError('private payload')),'RuntimeError')

    def test_hook_install_remove_only_named(self):
        with patch.object(peer,'qcall') as q:
            peer.change_hook(True); script=q.call_args_list[0].args[0]
            self.assertIn('commands()',script); self.assertIn('b.push(a[i])',script)
            self.assertIn('setCommands(b)',script)
            self.assertIn(peer.NAME,script); self.assertIn('automatic',script)
            peer.change_hook(False); script=q.call_args_list[2].args[0]
            self.assertIn('b.push(a[i])',script); self.assertNotIn('automatic',script)

    def test_private_backup_preserves_first_version(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(peer,'HOME',Path(tmp)), patch.object(peer,'qcall',return_value=b'synthetic commands') as q:
            peer.backup_commands(); peer.backup_commands()
            path=Path(tmp)/'.local/state/copyq-lan-sync/cq1b-commands-before.ini'
            self.assertEqual(path.read_bytes(), b'synthetic commands')
            self.assertEqual(path.stat().st_mode & 0o777,0o600)
            self.assertEqual(path.parent.stat().st_mode & 0o777,0o700)
            q.assert_called_once()

    def test_apply_uses_copyq_and_history(self):
        with patch.object(peer,'qcall') as q:
            peer.apply('image/png',PNG)
            self.assertEqual(q.call_args.args[1],PNG)
            s=q.call_args.args[0]
            self.assertIn('arguments[1]',s); self.assertIn('copy(m,b)',s)
            self.assertIn('monitoring()',s); self.assertIn('clipboard_tab',s)
            self.assertIn('write(0,m,b)',s); self.assertNotIn('clipboard()',s)

    def test_latest_queue_bounded(self):
        q=queue.Queue(maxsize=1)
        peer.put_latest(q,1); peer.put_latest(q,2); self.assertEqual(q.get_nowait(),2)

    def test_two_peers_direct_bidirectional(self):
        observed=[]; messages=[]
        def deliver(target,mime,data):
            target.dispatch(b'R',mime,data); return True
        a=peer.Agent([('otheruser','10.77.42.141')],lambda m,d: observed.append(('a',m,d)),lambda u,ip,m,d:deliver(b,m,d),messages.append)
        b=peer.Agent([('testuser','10.77.42.51')],lambda m,d: observed.append(('b',m,d)),lambda u,ip,m,d:deliver(a,m,d),messages.append)
        a.start(); b.start()
        try:
            time.sleep(.05); self.assertEqual(observed,[]) # no replay at startup
            for sender,dest,mime,data in ((a,'b','text/plain',TEXT),(b,'a','image/png',PNG),(a,'b','image/jpeg',JPEG),(b,'a','text/plain',TEXT)):
                sender.dispatch(b'L',mime,data)
                for _ in range(100):
                    if (dest,mime,data) in observed: break
                    time.sleep(.01)
                self.assertIn((dest,mime,data),observed)
            time.sleep(.05)
            self.assertEqual(len(observed),4) # incoming never forwarded again
            self.assertNotIn(TEXT.decode(),str(messages))
        finally: a.stop(); b.stop()

    def test_offline_skipped_and_next_event_reconnects(self):
        seen=[]; logs=[]; state=[False]
        def send(u,i,m,d): seen.append(d); return state[0]
        a=peer.Agent([('otheruser','10.77.42.141')],lambda *_:None,send,logs.append)
        a.start()
        try:
            a.dispatch(b'L','text/plain',b'old')
            for _ in range(100):
                if logs: break
                time.sleep(.01)
            self.assertIn('SKIP:',logs[0]); state[0]=True
            time.sleep(.1); self.assertEqual(seen,[b'old'])
            a.dispatch(b'L','text/plain',b'new')
            for _ in range(100):
                if len(logs)>1: break
                time.sleep(.01)
            self.assertEqual(seen,[b'old',b'new']); self.assertIn('PASS:',logs[1])
        finally: a.stop()

    def test_unix_socket_real_transfer(self):
        class Receiver:
            def dispatch(self,*args): actual.append(args)
        actual=[]
        with tempfile.TemporaryDirectory() as td:
            path=Path(td)/'s'
            with socket.socket(socket.AF_UNIX,socket.SOCK_STREAM) as listener:
                listener.bind(str(path)); listener.listen(1)
                t=threading.Thread(target=lambda:peer.serve_connection(listener.accept()[0],Receiver()))
                t.start()
                self.assertTrue(peer.submit_socket(peer.frame(b'R','image/png',PNG),path))
                t.join(2); self.assertFalse(t.is_alive())
        self.assertEqual(actual,[(b'R','image/png',PNG)])

    def test_remote_does_not_rebroadcast(self):
        a=peer.Agent([('otheruser','10.77.42.141')]); a.dispatch(b'R','text/plain',TEXT)
        self.assertTrue(a.outgoing[0].empty()); self.assertEqual(a.incoming.get_nowait(),('text/plain',TEXT))

    def test_payload_limit(self):
        with self.assertRaises(ValueError): peer.frame(b'R','text/plain',b'x'*(peer.LIMIT+1))

if __name__=='__main__': unittest.main(verbosity=2)
