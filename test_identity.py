from pathlib import Path
import os
import subprocess
import tempfile
import unittest
from unittest.mock import patch

import settings as m


class Tests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name)
        env = patch.dict(os.environ, {}, clear=True)
        env.start(); self.addCleanup(env.stop)

    def pair(self, mode=0o600):
        directory = self.home / '.ssh'
        directory.mkdir(mode=0o700, exist_ok=True)
        private, public = directory/'id_ed25519', directory/'id_ed25519.pub'
        private.write_bytes(b'fixture private metadata only'); private.chmod(mode)
        public.write_bytes(b'fixture public metadata only'); public.chmod(0o644)
        return private, public

    def test_no_key(self):
        ready, message = m.identity_status(self.home)
        self.assertFalse(ready); self.assertIn('No standard', message)
        self.assertFalse((self.home/'.ssh').exists())

    def test_pair_metadata_only(self):
        self.pair()
        with patch.object(Path, 'read_bytes', side_effect=AssertionError('read forbidden')), patch.object(Path,'read_text',side_effect=AssertionError('read forbidden')):
            ready, message = m.identity_status(self.home)
        self.assertTrue(ready); self.assertIn('authorization', message)

    def test_public_only_and_unsafe_permissions(self):
        private, _ = self.pair(0o644)
        self.assertFalse(m.identity_status(self.home)[0])
        private.unlink()
        self.assertFalse(m.identity_status(self.home)[0])

    def test_symlinks_refused(self):
        private, _ = self.pair()
        other = self.home/'other'; private.rename(other); private.symlink_to(other)
        self.assertFalse(m.identity_status(self.home)[0])
        (self.home/'.ssh').rename(self.home/'real-ssh')
        (self.home/'.ssh').symlink_to(self.home/'real-ssh')
        self.assertFalse(m.identity_status(self.home)[0])

    def test_agent(self):
        with patch.dict(os.environ, SSH_AUTH_SOCK='/test/socket'), patch.object(m.subprocess, 'run', return_value=subprocess.CompletedProcess([],0)) as run:
            self.assertTrue(m.identity_status(self.home)[0]); self.assertEqual(run.call_args.kwargs['stdout'],subprocess.DEVNULL)
        with patch.dict(os.environ, SSH_AUTH_SOCK='/test/socket'), patch.object(m.subprocess,'run',side_effect=subprocess.TimeoutExpired('ssh-add',2)):
            self.assertFalse(m.identity_status(self.home)[0])

    def test_insecure_directory(self):
        self.pair(); (self.home/'.ssh').chmod(0o775)
        self.assertFalse(m.identity_status(self.home)[0]); self.assertEqual((self.home/'.ssh').stat().st_mode & 0o777, 0o775)

if __name__ == '__main__': unittest.main(verbosity=2)
