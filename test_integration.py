import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
import live

class Integration(unittest.TestCase):
    def test_exact_files_and_modified_module(self):
        with tempfile.TemporaryDirectory() as d:
            h = Path(d)
            for folder, names in [('.local/lib/copyq-lan-sync', live.MODULES), ('.config/systemd/user', live.UNITS)]:
                dest = h / folder; dest.mkdir(parents=True)
                for name in names: (dest/name).write_bytes((live.HERE/name).read_bytes())
            b = h/'.local/bin'; b.mkdir(parents=True)
            for launcher,module in [('copyq-lan-settings','gui.py'),('copyq-lan-control','service.py')]:
                p=b/launcher; p.write_text('#!/usr/bin/env bash\nbuiltin exec /usr/bin/python3 -I -B "$HOME/.local/lib/copyq-lan-sync/'+module+'" "$@"\n'); p.chmod(0o700)
            live.audit_files(live.HERE,h)
            (h/'.local/lib/copyq-lan-sync/peer.py').write_text('changed')
            with self.assertRaises(ValueError): live.audit_files(live.HERE,h)
    def test_autostart_optional_and_malformed(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/'test.desktop'; marker='X-Managed=true'; cmd='Exec="/a" login'
            self.assertFalse(live.entry(p,marker,cmd))
            p.write_text(marker+'\n'+cmd+'\n'); self.assertTrue(live.entry(p,marker,cmd))
            p.write_text(marker+'\n'+cmd+'\nHidden=true\n')
            with self.assertRaises(ValueError): live.entry(p,marker,cmd)
    def test_reject_symlink(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/'link'; p.symlink_to(live.HERE/'peer.py')
            with self.assertRaises(ValueError): live.regular(p)
if __name__=='__main__': unittest.main(verbosity=2)
