"""Offline regression tests for CQ8f.1; no real clipboard or SSH."""
import io
import os
from pathlib import Path
import socket
import struct
import tempfile
import threading
import unittest
from unittest.mock import Mock, patch
import filesync
import peer
import installer


def malformed():
    head = b'[' * 12000 + b']' * 12000
    return struct.pack('!I', len(head)) + head


def valid_bundle():
    head = b'[["sample.txt",1]]'
    return struct.pack('!I', len(head)) + head + b'x'


class Security(unittest.TestCase):
    def test_nested_metadata_rejected(self):
        with self.assertRaises(ValueError):
            filesync.unpack(malformed())

    def test_malformed_connection_rejected_and_next_accepted(self):
        agent = Mock()
        data = malformed()
        bad = peer.HEADER.pack(b'R', peer.MIMES.index(filesync.MIME), len(data)) + data
        for packet, expected in ((bad, b'0'), (peer.frame(b'R', 'text/plain', b'ok'), b'1')):
            a,b = socket.socketpair()
            with a,b:
                b.sendall(packet); b.shutdown(socket.SHUT_WR)
                peer.serve_connection(a,agent)
                self.assertEqual(b.recv(1),expected)
        agent.dispatch.assert_called_once_with(b'R','text/plain',b'ok')

    def test_deadline_does_not_reset_on_progress(self):
        conn=Mock(); conn.recv.return_value=b'x'
        with patch.object(peer.time,'monotonic',side_effect=[0,1,4.5,5.1]):
            r=peer.DeadlineReader(conn)
            self.assertEqual(r.read(1),b'x'); self.assertEqual(r.read(1),b'x')
            with self.assertRaises(TimeoutError): r.read(1)
        self.assertEqual([c.args[0] for c in conn.settimeout.call_args_list],[2,0.5])
        self.assertEqual(conn.recv.call_count,2)

    def test_deadline_applies_to_eof_check(self):
        conn=Mock(); conn.recv.side_effect=[peer.HEADER.pack(b'R',0,1), b'x']
        with patch.object(peer.time,'monotonic',side_effect=[0,1,4,5]):
            with self.assertRaises(TimeoutError): peer.parse(peer.DeadlineReader(conn))
        self.assertEqual(conn.recv.call_count,2)

    def test_unsafe_backup_refused_without_copyq(self):
        with tempfile.TemporaryDirectory() as td, patch.object(peer,'HOME',Path(td)), patch.object(peer,'qcall') as q:
            directory=Path(td)/'.local/state/copyq-lan-sync'; directory.mkdir(parents=True,mode=0o700)
            backup=directory/'cq1b-commands-before.ini'
            backup.symlink_to(directory/'missing')
            with self.assertRaises(ValueError): peer.backup_commands()
            backup.unlink(); backup.write_bytes(b'fixture'); backup.chmod(0o644)
            with self.assertRaises(ValueError): peer.backup_commands()
            backup.chmod(0o600); os.link(backup,directory/'other')
            with self.assertRaises(ValueError): peer.backup_commands()
            q.assert_not_called()

    def test_symlinked_storage_ancestor_refused(self):
        with tempfile.TemporaryDirectory() as td:
            p=Path(td); (p/'real').mkdir(); (p/'alias').symlink_to(p/'real')
            with self.assertRaises(ValueError): filesync.store(valid_bundle(),p/'alias'/'received')
            self.assertFalse((p/'real'/'received').exists())

    def test_legacy_filesync_hash_preserved(self):
        self.assertEqual(len(installer.LEGACY['filesync.py']),64)
        self.assertNotEqual(installer.LEGACY['filesync.py'],installer.sha((installer.SOURCE/'filesync.py').read_bytes()))

if __name__=='__main__': unittest.main(verbosity=2)
