import sys
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from server import run_case, SCENARIOS


class ValidationTests(unittest.TestCase):
    def test_all_clean_scenarios_pass_and_svg_is_valid(self):
        for scenario in SCENARIOS:
            with self.subTest(scenario=scenario):
                r = run_case(scenario)
                self.assertEqual(r['review']['verdict'], 'PASS')
                ET.fromstring(r['capture']['svg'])

    def test_relevant_faults_are_detected(self):
        for fault, code, scenario in [('wrong_amount','amount_matches','failed'),
                                     ('missing_button','retry_visibility','failed'),
                                     ('wrong_state','business_to_ui','paid'),
                                     ('clip_text','message_complete','long')]:
            with self.subTest(fault=fault):
                r = run_case(scenario,[fault])
                self.assertEqual(r['review']['verdict'], 'FAIL')
                self.assertTrue(any(c['code']==code and not c['passed'] for c in r['review']['checks']))

    def test_stale_capture_is_inconclusive_even_with_defects(self):
        r = run_case('failed',['stale_capture','wrong_amount'])
        self.assertEqual(r['review']['verdict'], 'INCONCLUSIVE')
        self.assertEqual(len(r['review']['checks']),1)

    def test_absent_retry_is_expected_for_paid(self):
        self.assertEqual(run_case('paid',['missing_button'])['review']['verdict'],'PASS')

    def test_independent_business_truth_is_preserved(self):
        r = run_case('failed',['wrong_amount'])
        self.assertEqual(r['business']['amountMinor'],12900)
        self.assertEqual(r['uiState']['amountMinor'],13900)
        self.assertEqual(run_case('failed')['review']['verdict'],'PASS')

    def test_bad_inputs_rejected(self):
        with self.assertRaises(ValueError): run_case('unknown')
        with self.assertRaises(ValueError): run_case('paid',['unknown'])


if __name__ == '__main__': unittest.main()
