import unittest
from installed_inventory import parse, document

class Inventory(unittest.TestCase):
    def test_selection_and_source(self):
        groups = parse('ii \tcopyq\t1:2-3\tamd64\tcopyq\t1:2-3\nii \tprivate-app\t1\tall\tprivate-app\t1\nrc \tgit\t2\tamd64\tgit\t2\n')
        self.assertEqual(groups['CopyQ'], [('copyq', '1:2-3', 'amd64', 'copyq', '1:2-3')])
        self.assertFalse(groups['Git'])
        report = document(groups)
        self.assertEqual(len(report['packages']), 1)
        self.assertEqual(report['packages'][0]['versionInfo'], '1:2-3')
        self.assertNotIn('private-app', str(report))
        self.assertIn('Unresolved groups', report['comment'])

    def test_fallback_source(self):
        self.assertEqual(parse('ii \tbash\t5\tarm64\t\t\n')['Bash'], [('bash','5','arm64','bash','5')])

    def test_malformed(self):
        with self.assertRaises(ValueError):
            parse('bad output')

if __name__ == '__main__':
    unittest.main(verbosity=2)
