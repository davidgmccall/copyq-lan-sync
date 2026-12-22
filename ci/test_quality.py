import unittest
from quality import source_issues, workflow_issues, PINS, IMAGES, SECRETS

class Quality(unittest.TestCase):
    def test_safe(self):
        self.assertEqual(source_issues('subprocess.run(["x"], shell=False)\napp.exec()'), [])
    def test_unsafe(self):
        for source in ('subprocess.run(x, shell=True)', 'subprocess.run(x, shell=flag)', 'eval(x)', 'os.system(x)', 'pickle.loads(x)'):
            with self.subTest(source=source): self.assertTrue(source_issues(source))
    def test_workflow(self):
        gh = '\n'.join(['contents: read','persist-credentials: false', *[f'- uses: {k}@{v}' for k,v in PINS.items()], *IMAGES])
        gl = '\n'.join(IMAGES)
        self.assertEqual(workflow_issues(gh,gl), [])
        self.assertTrue(workflow_issues(gh.replace(next(iter(PINS.values())), 'v7'),gl))
        self.assertTrue(workflow_issues(gh,gl+'\nprivileged: true'))
        self.assertTrue(workflow_issues(gh, ''))
    def test_secret_pattern(self):
        self.assertTrue(SECRETS.search('gh'+'p_'+'a'*36))
        self.assertTrue(SECRETS.search('-----BEGIN '+'OPENSSH PRIVATE KEY-----'))
        self.assertFalse(SECRETS.search('ordinary sample text'))

if __name__ == '__main__': unittest.main(verbosity=2)
