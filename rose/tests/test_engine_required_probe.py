"""Temporary probe: a failing whole-engine check must block a merge.

This file is not part of the project and must not land on main. It fails only
on a pull request, so the branch push stays green, and the pull request run
shows whether its own red check blocks the merge.
"""

import os
import unittest


class RequiredCheckProbe(unittest.TestCase):
    def test_probe_fails_only_on_a_pull_request(self):
        if os.environ.get('GITHUB_EVENT_NAME') != 'pull_request':
            self.skipTest('The probe fails only on a pull request.')
        self.fail('Probe: the whole-engine check must fail to test the merge rule.')
