"""Temporary probe: fails only on a pull request, removed with the probe branch."""
import os
import unittest


class LoreRequiredCheckProbe(unittest.TestCase):
    def test_probe_fails_only_on_a_pull_request(self):
        if os.environ.get('GITHUB_EVENT_NAME') == 'pull_request':
            self.fail('Temporary probe: the required lore check must fail on this pull request.')
