"""Verify fail-closed receipts without starting a browser or a database."""
import json
from pathlib import Path
import unittest
from unittest.mock import patch
import uuid
import gate

class GateFailureTests(unittest.TestCase):
    def test_mobile_manifest_rejects_omitted_script(self):
        root = gate.ROOT / '.runtime' / 'regression-unit' / uuid.uuid4().hex
        (root / 'tests').mkdir(parents=True)
        (root / 'tests/mobileRequired.e2e.mjs').write_text('test', encoding='utf-8')
        with self.assertRaisesRegex(RuntimeError, 'incomplete'):
            gate.validate_mobile_manifest({'browser': []}, root)

    def test_mobile_manifest_rejects_missing_file_and_duplicates(self):
        root = gate.ROOT / '.runtime' / 'regression-unit' / uuid.uuid4().hex
        root.mkdir(parents=True)
        with self.assertRaisesRegex(RuntimeError, 'missing'):
            gate.validate_mobile_manifest({'browser': ['tests/not-present.mjs']}, root)
        with self.assertRaisesRegex(RuntimeError, 'duplicated'):
            gate.validate_mobile_manifest({'browser': ['same', 'same']}, root)

    def scenario(self, code, junit):
        root = gate.ROOT / '.runtime' / 'regression-unit' / uuid.uuid4().hex
        root.mkdir(parents=True)
        manifest = root / 'suite.json'
        manifest.write_text(json.dumps({'backend': ['tests/test_required.py'], 'browser': []}), encoding='utf-8')
        class Process:
            def wait(self, timeout): return code
        def fake_spawn(command, cwd, env, log):
            xml = junit
            self.assertNotIn('BUSINESS_TOKEN', env)
            self.assertEqual(env['ZHIMOU_AI_API_KEY'], '')
            self.assertTrue(env['DATABASE_URL'].startswith('sqlite+aiosqlite:///'))
            if xml is not None:
                target = next(value.split('=', 1)[1] for value in command if value.startswith('--junitxml='))
                xml = xml.replace('<testcase>', '<testcase classname="tests.test_required">').replace('<testcase/>', '<testcase classname="tests.test_required"/>')
                Path(target).write_text(xml, encoding='utf-8')
            return Process()
        with patch.object(gate, 'ROOT', root), patch.object(gate, 'MANIFEST', manifest), patch.object(gate, 'spawn', fake_spawn), patch('sys.argv', ['gate.py', '--scope', 'backend']), patch.dict('os.environ', {'BUSINESS_TOKEN': 'synthetic-sentinel'}):
            result = gate.main()
        receipt = json.loads(next(root.glob('.runtime/regression-gate/*/result.json')).read_text(encoding='utf-8'))
        return result, receipt

    def test_failed_command_rejects(self):
        code, report = self.scenario(1, None)
        self.assertEqual(code, 1); self.assertFalse(report['passed'])

    def test_skipped_mandatory_case_rejects(self):
        code, report = self.scenario(0, '<testsuite><testcase><skipped/></testcase></testsuite>')
        self.assertEqual(code, 1); self.assertFalse(report['passed'])

    def test_zero_collected_cases_rejects(self):
        code, report = self.scenario(0, '<testsuite/>')
        self.assertEqual(code, 1); self.assertFalse(report['passed'])

    def test_pass_requires_completed_cases(self):
        code, report = self.scenario(0, '<testsuite><testcase/></testsuite>')
        self.assertEqual(code, 0); self.assertTrue(report['passed'])

    def test_failed_receipt_rejects_even_with_zero_exit(self):
        code, report = self.scenario(0, '<testsuite><testcase><failure/></testcase></testsuite>')
        self.assertEqual(code, 1); self.assertFalse(report['passed'])

    def test_one_required_file_missing_rejects(self):
        code, report = self.scenario(0, '<testsuite><testcase classname="tests.other"/></testsuite>')
        self.assertEqual(code, 1); self.assertFalse(report['passed'])
        self.assertEqual(report['results'][-1]['missing'], ['tests/test_required.py'])

    def test_missing_junit_rejects(self):
        code, report = self.scenario(0, None)
        self.assertEqual(code, 1); self.assertFalse(report['passed'])

    def test_malformed_junit_rejects(self):
        code, report = self.scenario(0, '<testsuite>')
        self.assertEqual(code, 1); self.assertFalse(report['passed'])

    def test_error_receipt_rejects(self):
        code, report = self.scenario(0, '<testsuite><testcase><error/></testcase></testsuite>')
        self.assertEqual(code, 1); self.assertFalse(report['passed'])

if __name__ == '__main__':
    unittest.main()
