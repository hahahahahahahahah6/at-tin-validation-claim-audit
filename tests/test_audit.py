import importlib.util
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'src'))
from at_tin_validation_claim_audit.audit import audit, claims, evidence, prose


class AuditTests(unittest.TestCase):
    def test_claims(self):
        for text in ('We validate Austria TIN.', 'Austrian TIN verification works.',
                     'Abgabenkontonummer checking works.', 'Check Austrian TIN'):
            self.assertEqual(claims(text), (True, False), text)
        self.assertEqual(claims('We do not validate Austrian TIN.'), (False, True))
        self.assertEqual(claims('No Austrian TIN checking; verify Austrian TIN.'), (True, True))
        self.assertEqual(claims(prose('```python\nvalidate Austrian TIN\n```\n~~~\ncheck Austrian TIN\n~~~')), (False, False))
        self.assertEqual(claims('Check the ice in the glass.'), (False, False))

    def test_evidence(self):
        for source in ('import stdnum.at.tin\nstdnum.at.tin.validate(x)',
                       'import stdnum.at.tin as p\np.is_valid(x)',
                       'from stdnum.at import tin as p\np.is_valid(x)',
                       'from stdnum.at.tin import validate as check\ncheck(x)',
                       'from custom import is_valid_tin\nis_valid_tin(x)',
                       'obj.check_tin(x)', 'verify_tin(x)', 'validate_at_tin(x)'):
            self.assertTrue(evidence(source), source)
        for source in ('from stdnum.at.tin import validate\nvalidate = other\nvalidate(x)',
                       'from stdnum.at import tin\ntin: object = other\ntin.validate(x)',
                       'from stdnum.at.tin import validate as validate_tin\nvalidate_tin = other\nvalidate_tin(x)',
                       'def validate(x): pass\nvalidate(x)', 'broken !'):
            self.assertFalse(evidence(source), source)

    def test_findings_and_cli(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            (root / 'README.md').write_text('We validate Austrian TIN.\n')
            self.assertEqual(audit(root)['findings'][0]['severity'], 'HIGH')
            (root / 'tests').mkdir()
            (root / 'tests/test_sample.py').write_text('from stdnum.at.tin import validate\nvalidate(x)\n')
            self.assertEqual(audit(root)['findings'][0]['severity'], 'MEDIUM')
            cmd = [sys.executable, '-m', 'at_tin_validation_claim_audit', 'audit', temp]
            env = dict(os.environ, PYTHONPATH=str(ROOT / 'src'))
            def run(*args):
                return subprocess.run(cmd + list(args), env=env, text=True, capture_output=True)
            finding = 'documented-at-tin-validation-claim-false'
            self.assertEqual(run().returncode, 2)
            self.assertEqual(run('--fail-on', finding).returncode, 1)
            self.assertEqual(run('--ignore', finding).returncode, 0)
            self.assertEqual(json.loads(run('--json', '--verbose').stdout)['findings'][0]['id'], finding)
            (root / 'app.py').write_text('from stdnum.at.tin import is_valid\nis_valid(x)\n')
            (root / 'README.md').write_text('It does not validate Austrian TIN.\n')
            self.assertEqual(audit(root)['findings'][0]['id'], 'documented-no-at-tin-validation-claim-false')
            self.assertEqual(audit(root)['findings'][0]['severity'], 'HIGH')
            self.assertEqual(run().returncode, 2)
            self.assertEqual(run('--bad').returncode, 1)
            self.assertEqual(subprocess.run([sys.executable, '-m', 'at_tin_validation_claim_audit', 'audit', str(root / 'missing')], env=env, capture_output=True).returncode, 1)

    def test_self_audit(self):
        self.assertFalse(audit(ROOT)['findings'])
        self.assertEqual(claims(prose((ROOT / 'README.md').read_text())), (False, False))

    def test_version(self):
        env = dict(os.environ, PYTHONPATH=str(ROOT / 'src'))
        result = subprocess.run([sys.executable, '-m', 'at_tin_validation_claim_audit', '--version'], env=env, text=True, capture_output=True)
        self.assertEqual((result.returncode, result.stdout.strip()), (0, '0.1.0'))


@unittest.skipUnless(importlib.util.find_spec('stdnum'), 'python-stdnum not installed')
class LiveFacts(unittest.TestCase):
    def test_tin(self):
        from stdnum.at import tin
        from stdnum.exceptions import InvalidChecksum, InvalidComponent, InvalidFormat, InvalidLength
        for name in ('validate', 'is_valid', 'compact', 'format', 'calc_check_digit', 'info'):
            self.assertTrue(callable(getattr(tin, name)))
        for value in ('59-119/9013', '591199013', ' 59 119 9013 ', '59.119,9013'):
            with self.subTest(value=value):
                self.assertEqual(tin.validate(value), '591199013')
                self.assertTrue(tin.is_valid(value))
        self.assertEqual(tin.validate('591199013', office='St. Veit Wolfsberg'), '591199013')
        self.assertEqual(tin.compact(' 59.119,90-13/ '), '591199013')
        self.assertEqual(tin.calc_check_digit('59119901'), '3')
        for value, expected in (('591199013', '59-119/9013'), ('123', '12-3/'), ('', '-/')):
            self.assertEqual(tin.format(value), expected)
        self.assertEqual(tin.info('59-119/9013'), {'office': 'St. Veit Wolfsberg', 'region': 'Kärnten'})
        for error, values in ((InvalidChecksum, ('591199014',)),
                              (InvalidLength, ('59119901', '5911990130', '')),
                              (InvalidFormat, ('59119901A',)),
                              (InvalidComponent, ('001199017',))):
            for value in values:
                with self.subTest(value=value):
                    with self.assertRaises(error):
                        tin.validate(value)
                    self.assertFalse(tin.is_valid(value))
        with self.assertRaises(InvalidComponent):
            tin.validate('591199013', office='Wien')


if __name__ == '__main__':
    unittest.main()
