import io
import json
import os
from pathlib import Path
import struct
import sys
from types import SimpleNamespace
import tempfile
import unittest
from unittest.mock import patch
import filesync as f
import peer


def bundle(entries, body=b''):
    h=json.dumps(entries).encode(); return struct.pack('!I',len(h))+h+body

class Files(unittest.TestCase):
    def test_pcmanfm_uri_list_terminator(self):
        with tempfile.TemporaryDirectory() as td:
            p=Path(td)/'sample café.txt'; p.write_bytes(b'abc\x00def')
            for suffix in (b'\x00',b'\r\n\x00',b'\n\x00',b'\x00\r\n',b'\x00\n'):
                with self.subTest(suffix=suffix):
                    self.assertEqual(f.unpack(f.pack_uris(p.as_uri().encode()+suffix)),[(p.name,p.read_bytes())])

    def test_pcmanfm_submit_both_formats(self):
        with tempfile.TemporaryDirectory() as td:
            p=Path(td)/'sample'; p.write_bytes(b'abc')
            for mime,raw in [('text/uri-list',p.as_uri().encode()+b'\r\n\x00'),
                             ('gnome-files',b'copy\n'+p.as_uri().encode()+b'\x00')]:
                with self.subTest(mime=mime), patch.object(sys,'argv',['peer.py','submit',mime]), patch.object(sys,'stdin',SimpleNamespace(buffer=io.BytesIO(raw))), patch.object(peer,'submit_socket',return_value=True) as send, patch.object(peer,'notify') as note:
                    self.assertEqual(peer.main(),0)
                    note.assert_not_called()
                    packet=send.call_args.args[0]
                    op,kind,data=peer.parse(io.BytesIO(packet))
                    self.assertEqual((op,kind),(b'L',f.MIME))
                    self.assertEqual(f.unpack(data),[(p.name,b'abc')])

    def test_embedded_or_multiple_nul_rejected(self):
        with tempfile.TemporaryDirectory() as td:
            p=Path(td)/'sample'; p.write_bytes(b'abc')
            u=p.as_uri().encode()
            for raw in (u+b'\x00\x00',u+b'\x00\r\n\x00',u+b'\x00'+u,u+b'%00'):
                with self.subTest(raw=raw), self.assertRaises(ValueError):
                    f.pack_uris(raw)

    def test_pcmanfm_cut_still_rejected(self):
        with tempfile.TemporaryDirectory() as td:
            p=Path(td)/'sample'; p.write_bytes(b'abc')
            raw=b'cut\n'+p.as_uri().encode()+b'\x00'
            with patch.object(sys,'argv',['peer.py','submit','gnome-files']), patch.object(sys,'stdin',SimpleNamespace(buffer=io.BytesIO(raw))), patch.object(peer,'submit_socket') as send, patch.object(peer,'notify') as note:
                self.assertEqual(peer.main(),0)
                send.assert_not_called()
                self.assertEqual([c.args[0] for c in note.call_args_list], [b'file-source-gnome',b'file-cut'])

    def test_specific_private_diagnostics(self):
        cases = [
            ('text/uri-list', b'file:///private-secret\x00more', b'file-uri-nul'),
            ('text/uri-list', b'file:///private-secret\xff', b'file-uri-utf8'),
            ('text/uri-list', b'file://[private-secret/x', b'file-uri-syntax'),
            ('text/uri-list', b'https://private-secret/x', b'file-uri-scheme'),
            ('text/uri-list', b'file://private-secret/x', b'file-uri-authority'),
            ('text/uri-list', b'file:///private-secret?x', b'file-uri-query'),
            ('text/uri-list', b'file:///private-secret%00', b'file-uri-path-nul'),
            ('text/uri-list', b'file:private-secret', b'file-uri-relative'),
            ('text/uri-list', b'file:///private-secret%0A', b'file-name'),
            ('gnome-files', b'private-secret\nfile:///tmp/test', b'file-copy-marker'),
        ]
        for mime,raw,code in cases:
            with self.subTest(code=code), patch.object(sys,'argv',['peer.py','submit',mime]), patch.object(sys,'stdin',SimpleNamespace(buffer=io.BytesIO(raw))), patch.object(peer,'submit_socket') as send, patch.object(peer,'notify') as note:
                self.assertEqual(peer.main(),0)
                send.assert_not_called()
                self.assertEqual([c.args[0] for c in note.call_args_list], [b'file-source-gnome' if mime=='gnome-files' else b'file-source-uri',code])
                for c in note.call_args_list:
                    self.assertNotIn('private-secret',peer.DIAGNOSTICS[c.args[0]])
                    self.assertLessEqual(len(c.args[0]),32)

    def test_real_files_roundtrip(self):
        with tempfile.TemporaryDirectory() as td:
            p=Path(td); a=p/'café 1.txt'; b=p/'empty'; a.write_bytes(b'\x00\xfftest'); b.touch()
            data=f.pack_uris((a.as_uri()+'\r\n'+b.as_uri()+'\r\n').encode())
            self.assertEqual(f.unpack(data),[(a.name,a.read_bytes()),(b.name,b'')])
            self.assertEqual(peer.parse(io.BytesIO(peer.frame(b'R',f.MIME,data))),(b'R',f.MIME,data))
            uri,dest=f.store(data,p/'received'); self.assertEqual((dest/a.name).read_bytes(),a.read_bytes()); self.assertIn(b'caf%C3%A9%201.txt',uri)
            self.assertEqual((dest/a.name).stat().st_mode&0o777,0o600); self.assertEqual(dest.stat().st_mode&0o777,0o700)
            _,other=f.store(data,p/'received'); self.assertNotEqual(dest,other)
    def test_path_traversal_and_duplicates(self):
        for entries in [[['../bad',0]],[['/tmp/x',0]],[['..',0]],[['a\\b',0]],[['a',0],['a',0]],[['x\n',0]],[['x',True]],[['x',-1]],[['x',5]]]:
            with self.subTest(entries=entries), self.assertRaises(ValueError): f.unpack(bundle(entries))
    def test_trailing_and_invalid_header(self):
        for data in [b'',b'\x00'*4,bundle([['a',0]],b'x'),b'\xff'*5,bundle({})]:
            with self.assertRaises(ValueError): f.unpack(data)
    def test_reject_remote_uri_and_directory_symlink(self):
        with tempfile.TemporaryDirectory() as td:
            p=Path(td); d=p/'directory'; d.mkdir(); link=p/'link'; link.symlink_to(d)
            for uri in [p.as_uri(),link.as_uri(),'file://elsewhere/tmp/a','https://example.org/a','file:relative']:
                with self.subTest(uri=uri), self.assertRaises((ValueError,OSError)): f.pack_uris(uri.encode())
    def test_symlink_preserves_selected_name_and_target_bytes(self):
        with tempfile.TemporaryDirectory() as td:
            p=Path(td); a=p/'actual.bin'; a.write_bytes(b'\x00\xffsample')
            link=p/'.bash_dir.init'; link.symlink_to(a)
            data=f.pack_uris(link.as_uri().encode())
            self.assertEqual(f.unpack(data), [(link.name,a.read_bytes())])
            self.assertNotIn(str(a).encode(),data)
            uri,dest=f.store(data,p/'received')
            received=dest/link.name
            self.assertFalse(received.is_symlink())
            self.assertEqual(received.read_bytes(),a.read_bytes())
            self.assertEqual(received.stat().st_mode & 0o777,0o600)
            self.assertTrue(link.is_symlink())
            self.assertIn(b'/.bash_dir.init',uri)
    def test_relative_chain_and_mixed_regular_files(self):
        with tempfile.TemporaryDirectory() as td:
            p=Path(td); a=p/'target'; a.write_bytes(b'target'); b=p/'one'; b.symlink_to('target'); c=p/'two'; c.symlink_to('one'); d=p/'regular'; d.write_bytes(b'regular')
            raw=('\r\n'.join(x.as_uri() for x in [c,d])+'\r\n').encode()
            self.assertEqual(f.unpack(f.pack_uris(raw)), [('two',b'target'),('regular',b'regular')])
    def test_dangling_and_cyclic_links(self):
        with tempfile.TemporaryDirectory() as td:
            p=Path(td); a=p/'broken'; a.symlink_to('missing'); b=p/'cycle-a'; c=p/'cycle-b'; b.symlink_to(c); c.symlink_to(b)
            for path in (a,b,c):
                with self.subTest(name=path.name), self.assertRaises(OSError): f.pack_uris(path.as_uri().encode())
    def test_link_to_fifo_is_rejected_before_open(self):
        with tempfile.TemporaryDirectory() as td:
            p=Path(td); a=p/'fifo'; os.mkfifo(a); b=p/'link'; b.symlink_to(a)
            with patch.object(f.os,'open',side_effect=AssertionError('special file opened')):
                with self.assertRaisesRegex(ValueError,'regular files only'): f.pack_uris(b.as_uri().encode())
    def test_symlink_target_size_limit(self):
        with tempfile.TemporaryDirectory() as td:
            p=Path(td); a=p/'target'; a.write_bytes(b'123456'); b=p/'link'; b.symlink_to(a)
            with patch.object(f,'MAX_BYTES',5), self.assertRaisesRegex(ValueError,'file size limit'): f.pack_uris(b.as_uri().encode())
    def test_source_replaced_between_stat_and_open(self):
        with tempfile.TemporaryDirectory() as td:
            p=Path(td); a=p/'target'; a.write_bytes(b'original'); b=p/'link'; b.symlink_to(a); c=p/'other'; c.write_bytes(b'replacement')
            real_open=os.open
            def swapped(path,flags):
                c.replace(a)
                return real_open(path,flags)
            with patch.object(f.os,'open',side_effect=swapped), self.assertRaisesRegex(OSError,'source changed'):
                f.pack_uris(b.as_uri().encode())
    def test_size_and_quota(self):
        with tempfile.TemporaryDirectory() as td:
            p=Path(td); a=p/'a'; a.write_bytes(b'123456')
            with patch.object(f,'MAX_BYTES',5), self.assertRaises(ValueError): f.pack_uris(a.as_uri().encode())
            data=bundle([['a',6]],b'123456')
            with patch.object(f,'MAX_STORAGE',5), self.assertRaises(ValueError): f.store(data,p/'received')
    def test_copyq_file_delivery(self):
        with tempfile.TemporaryDirectory() as td, patch.object(peer,'HOME',Path(td)), patch.object(peer,'qcall') as q:
            peer.apply(f.MIME,bundle([['a',3]],b'abc'))
            script, data=q.call_args.args
            self.assertIn('copy("text/uri-list"',script); self.assertIn('write(0,"text/uri-list"',script)
            self.assertIn('x-special/gnome-copied-files',script); self.assertIn(b'file://',data)
            self.assertEqual(next((Path(td)/'.local/share/copyq-lan-sync/received').glob('*/a')).read_bytes(),b'abc')
    def test_selection_setting(self):
        with patch.object(peer,'qcall',return_value=b'true\n') as q:
            self.assertTrue(peer.selection_state()); peer.set_selection(True)
            self.assertIn('run_selection',q.call_args_list[1].args[0])
    def test_file_event_not_replaced_by_text(self):
        import queue
        q = queue.Queue(maxsize=2)
        packet = bundle([['sample',3]], b'abc')
        peer.put_event(q,(f.MIME,packet))
        peer.put_event(q,('text/plain',b'first'))
        peer.put_event(q,('text/plain',b'last'))
        self.assertEqual(q.qsize(),2)
        self.assertEqual(q.get_nowait(),(f.MIME,packet))
        self.assertEqual(q.get_nowait(),('text/plain',b'last'))
    def test_diagnostic_allowlist(self):
        code=b'file-size'
        self.assertEqual(peer.parse(io.BytesIO(peer.HEADER.pack(b'D',0,len(code))+code)),(b'D','',code))
        code=b'arbitrary private filename'
        with self.assertRaises(ValueError):
            peer.parse(io.BytesIO(peer.HEADER.pack(b'D',0,len(code))+code))
    def test_file_diagnostic_no_payload(self):
        logs=[]
        a=peer.Agent([],logger=logs.append)
        a.dispatch(b'D','',b'file-size')
        self.assertEqual(logs,[peer.DIAGNOSTICS[b'file-size']])
        self.assertTrue(a.incoming.empty())
    def test_no_unsafe_root(self):
        with tempfile.TemporaryDirectory() as td:
            p=Path(td); d=p/'target'; d.mkdir(); l=p/'link'; l.symlink_to(d)
            with self.assertRaises(ValueError): f.store(bundle([['a',0]]),l)

if __name__=='__main__': unittest.main(verbosity=2)
