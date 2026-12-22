import os
import threading
import time
import unittest
from unittest.mock import patch, MagicMock
import peer
from fixtures import HOSTS

class Mesh(unittest.TestCase):
    def setUp(self):
        for attr, value in [('HOSTS',dict(HOSTS)),('CONFIGURED',True),('ENABLED_PEERS',None)]:
            p=patch.object(peer,attr,value); p.start(); self.addCleanup(p.stop)

    def test_all_hosts_have_four_other_peers(self):
        for host in peer.HOSTS:
            peers = peer.mesh_peers(host)
            self.assertEqual(len(peers),4)
            self.assertEqual({h for _,h in peers}, set(peer.HOSTS)-{host})
            for user,h in peers:
                self.assertEqual(peer.mesh_endpoint(user,h),(user,h))
        for user,host in [('root','node-alpha'),('otheruser','node-bravo'),('testuser','unknown')]:
            with self.assertRaises(ValueError): peer.mesh_endpoint(user,host)

    def test_same_user_hosts_are_distinct(self):
        for host in ('node-alpha','node-bravo','node-charlie'):
            args=peer.ssh_args('testuser','10.77.42.50',expected=host)
            self.assertIn('= '+host+' &&',args[-1]); self.assertIn('receive',args[-1])
        with self.assertRaises(ValueError): peer.ssh_args('testuser','10.77.42.50',expected='x;command')

    def test_configured_addresses_ignore_environment(self):
        with patch.dict(os.environ,{},clear=True):
            for host,(user,addr) in peer.HOSTS.items():
                if addr: self.assertEqual(peer.resolve_peer(user,host),addr)
        with patch.dict(os.environ,{'CQ_NODE_BRAVO_IP':'8.8.8.8'},clear=True), patch.object(peer.subprocess,'run',return_value=MagicMock(stdout=b'10.77.42.99 STREAM node-bravo\n')):
            self.assertEqual(peer.resolve_peer('testuser','node-bravo'),'10.77.42.99')

    def test_local_name_resolution_filters_nonprivate_addresses(self):
        with patch.dict(os.environ,{},clear=True), patch.object(peer.subprocess,'run',return_value=MagicMock(stdout=b'203.0.113.2 STREAM node-bravo\n10.77.42.99 STREAM node-bravo\n')):
            self.assertEqual(peer.resolve_peer('testuser','node-bravo'),'10.77.42.99')
        with patch.dict(os.environ,{},clear=True), patch.object(peer.subprocess,'run',return_value=MagicMock(stdout=b'203.0.113.2 STREAM node-bravo\n')):
            self.assertIsNone(peer.resolve_peer('testuser','node-bravo'))

    def test_mesh_send_checks_expected_hostname(self):
        with patch.object(peer,'resolve_peer',return_value='10.77.42.99'),patch.object(peer,'send',return_value=True) as send:
            self.assertTrue(peer.mesh_send('testuser','node-bravo','text/plain',b'test'))
            send.assert_called_once_with('testuser','10.77.42.99','text/plain',b'test',expected='node-bravo')
        with patch.object(peer,'resolve_peer',return_value=None),patch.object(peer,'send') as send:
            self.assertFalse(peer.mesh_send('testuser','node-bravo','text/plain',b'test')); send.assert_not_called()

    def test_preflight_rejects_wrong_hostname(self):
        with patch.object(peer,'resolve_peer',return_value='10.77.42.99'),patch.object(peer.subprocess,'run',return_value=MagicMock(returncode=0,stdout=b'node-alpha\n')):
            self.assertTrue(peer.check_mesh_peer('testuser','node-bravo').startswith('WARN:'))
        with patch.object(peer,'resolve_peer',return_value='10.77.42.99'),patch.object(peer.subprocess,'run',return_value=MagicMock(returncode=0,stdout=b'node-bravo\n')):
            self.assertTrue(peer.check_mesh_peer('testuser','node-bravo').startswith('PASS:'))

    def test_five_peer_mesh_no_relay_and_offline_independence(self):
        agents={}; received=[]; attempted=[]; online=set(peer.HOSTS)-{'node-alpha','node-echo'}; gate=threading.Event()
        def send(user,host,mime,data):
            attempted.append((host,data))
            if host=='node-echo' and host not in online: gate.wait(2); return False
            if host not in online: return False
            agents[host].dispatch(b'R',mime,data); return True
        for host in peer.HOSTS:
            agents[host]=peer.Agent(peer.mesh_peers(host),lambda m,d,h=host:received.append((h,m,d)),send,lambda *_:None,endpoint_fn=peer.mesh_endpoint)
        for a in agents.values(): a.start()
        try:
            agents['node-bravo'].dispatch(b'L','text/plain',b'first')
            for _ in range(100):
                if len(received)>=2: break
                time.sleep(.01)
            self.assertEqual(set(received),{('node-delta','text/plain',b'first'),('node-charlie','text/plain',b'first')})
            gate.set(); time.sleep(.1)
            self.assertEqual(len(attempted),4)
            online.update(('node-alpha','node-echo'))
            time.sleep(.1); self.assertEqual(len(received),2)
            agents['node-echo'].dispatch(b'L','text/plain',b'next')
            for _ in range(100):
                if len(received)>=6: break
                time.sleep(.01)
            self.assertEqual({h for h,m,d in received if d==b'next'},set(peer.HOSTS)-{'node-echo'})
            self.assertEqual(len(attempted),8)
        finally:
            gate.set()
            for a in agents.values(): a.stop()

if __name__=='__main__': unittest.main(verbosity=2)
