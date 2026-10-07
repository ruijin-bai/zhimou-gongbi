"""Credential-free acceptance report guard tests; no application import."""
import importlib.util
from pathlib import Path
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[2]
SPEC = importlib.util.spec_from_file_location('pg_acceptance', ROOT / 'zhimou_gongbi/backend/tools/mainline_pg_acceptance.py')
MODULE = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(MODULE)


class PGReportGuard(unittest.TestCase):
    def check(self, body, targets=None):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'junit.xml'
            path.write_text(body, encoding='utf-8')
            return MODULE.checked_junit(path, targets or ['tests/test_config_workflow_pg.py'])

    def test_complete_pass(self):
        result = self.check('<testsuite><testcase classname="tests.test_config_workflow_pg"/></testsuite>')
        self.assertEqual(result['cases'], 1)

    def test_empty_rejected(self):
        with self.assertRaises(MODULE.AcceptanceFailure): self.check('<testsuite/>')

    def test_skipped_rejected(self):
        with self.assertRaises(MODULE.AcceptanceFailure):
            self.check('<testsuite><testcase classname="tests.test_config_workflow_pg"><skipped/></testcase></testsuite>')

    def test_missing_module_rejected(self):
        with self.assertRaises(MODULE.AcceptanceFailure):
            self.check('<testsuite><testcase classname="tests.other"/></testsuite>')

    def test_failure_and_error_rejected(self):
        for tag in ['failure', 'error']:
            with self.subTest(tag=tag), self.assertRaises(MODULE.AcceptanceFailure):
                self.check(f'<testsuite><testcase classname="tests.test_config_workflow_pg"><{tag}/></testcase></testsuite>')

    def test_corrupt_report_rejected(self):
        with self.assertRaises(MODULE.ET.ParseError): self.check('not XML')

    def test_all_selected_modules_required(self):
        with self.assertRaises(MODULE.AcceptanceFailure):
            self.check('<testsuite><testcase classname="tests.test_config_workflow_pg"/></testsuite>',
                       ['tests/test_config_workflow_pg.py', 'tests/test_mainline_pg_transactions.py'])


if __name__ == '__main__': unittest.main()
