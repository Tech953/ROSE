"""Pin the full starting field so later engine work cannot drift unnoticed."""
import copy
import json
import unittest
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import engine
import fidelity
import geography

FIXTURE = Path(__file__).with_name('fidelity-baseline.json')


class FidelityBaselineTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.pinned = json.loads(FIXTURE.read_text(encoding='utf-8'))
        cls.current = fidelity.baseline()

    def test_the_pinned_project_is_the_shipped_balanced_starter(self):
        self.assertEqual(self.pinned['project'], engine.project('balanced-survey'))

    def test_the_same_project_rebuilds_one_identical_field(self):
        self.assertEqual(fidelity.snapshot(), fidelity.snapshot())

    def test_the_starting_field_matches_the_pinned_baseline(self):
        problems = fidelity.compare(self.current, self.pinned)
        self.assertFalse(problems, 'The starting field moved from the pinned baseline:\n'
                         + '\n'.join(problems[:8]))

    def test_a_changed_field_is_named(self):
        pinned = copy.deepcopy(self.pinned)
        pinned['sections']['grid']['sha256'] = '0' * 64
        problems = fidelity.compare(self.current, fidelity.seal(pinned))
        self.assertTrue(problems[0].startswith('grid: changed ['), problems)
        pinned = copy.deepcopy(self.pinned)
        pinned['sections']['grid']['count'] += 1
        problems = fidelity.compare(self.current, fidelity.seal(pinned))
        self.assertEqual(problems[0], 'grid: changed (pinned 926, current 925)')

    def test_a_corrupt_fixture_is_refused(self):
        pinned = copy.deepcopy(self.pinned)
        pinned['sha256'] = '0' * 64
        problems = fidelity.compare(self.current, pinned)
        self.assertIn("baseline: the fixture's overall sha256 does not match its sections", problems)
        pinned = copy.deepcopy(self.pinned)
        pinned['version'] = 2
        problems = fidelity.compare(self.current, pinned)
        self.assertIn('baseline: the fixture is not Rose-fidelity-baseline v1', problems)

    def test_the_baseline_covers_the_whole_atlas(self):
        sections = self.pinned['sections']
        self.assertEqual(sections['grid']['count'], 37 * 25)
        routes = [name for name in sections
                  if name.startswith('landmark:') and name.endswith(':route')]
        self.assertEqual(len(routes), len(geography.LANDMARKS))
        self.assertEqual(sections['spawn:scene']['count'], 127)


if __name__ == '__main__':
    unittest.main()
