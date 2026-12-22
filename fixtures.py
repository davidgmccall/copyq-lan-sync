"""Synthetic test topology only; never imported by runtime modules."""
import settings
HOSTS = {
    'node-alpha': ('testuser', '10.77.42.21'),
    'node-bravo': ('testuser', None),
    'node-charlie': ('testuser', '10.77.42.23'),
    'node-delta': ('otheruser', '10.77.42.24'),
    'node-echo': ('otheruser', '10.77.42.25'),
}
def configured(local):
    config = settings.defaults(local)
    config['selection'] = local == 'node-alpha'
    config['peers'] = {h: {'user': u, 'address': a or '', 'enabled': True}
                       for h, (u, a) in HOSTS.items() if h != local}
    return config
