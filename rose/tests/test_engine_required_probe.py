"""Temporary probe: a failing whole-engine check must block a merge.

This file is not part of the project and must not land on main. It fails on
purpose so the Whole engine Python tests job reports a failure.
"""

import unittest


class RequiredCheckProbe(unittest.TestCase):
    def test_probe_fails_on_purpose(self):
        self.fail('Probe: the whole-engine check must fail to test the merge rule.')
