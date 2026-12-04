"""Rose-project v1 creation templates: format bounds, menus and the world-creation path."""
import json
import tempfile
import unittest
from pathlib import Path
import sys
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import characters
import engine
import server


class ProjectFormatTests(unittest.TestCase):
    def test_every_starter_project_is_a_valid_bounded_document(self):
        self.assertEqual(len(engine.PROJECTS), len(set(engine.PROJECTS)))
        for name, meta in engine.PROJECTS.items():
            with self.subTest(project=name):
                document = engine.project(name)
                self.assertEqual(document['format'], 'Rose-project')
                self.assertEqual(document['version'], 1)
                self.assertEqual(document['profile'], meta['profile'])
                self.assertEqual(document['seed'], meta['seed'])
                self.assertTrue(document['name'] and document['description'])
                self.assertEqual(document['rules'], engine.for_world(meta['rules'], meta['profile']))
                for group, fields in engine.LIMITS.items():
                    for field, (lo, hi) in fields.items():
                        self.assertTrue(lo <= document['rules'][group][field] <= hi)
                self.assertEqual(engine.validate_project(document), document)

    def test_documents_survive_a_json_round_trip(self):
        for name in engine.PROJECTS:
            with self.subTest(project=name):
                restored = engine.validate_project(json.loads(json.dumps(engine.project(name))))
                self.assertEqual(restored, engine.project(name))

    def test_catalog_lists_every_starter_with_its_full_document(self):
        catalog = engine.catalog()
        self.assertEqual([entry['id'] for entry in catalog['projects']], list(engine.PROJECTS))
        for entry in catalog['projects']:
            self.assertTrue(entry['label'] and entry['description'])
            self.assertEqual(entry['project'], engine.project(entry['id']))

    def test_import_rejects_forged_or_oversized_documents(self):
        base = engine.project('balanced-survey')
        invalid = [
            [], 'Rose-project', None,
            {'format': 'Rose-project'},
            dict(base, format='Stem-project'),
            dict(base, version=2),
            dict(base, version=True),
            dict(base, name=''),
            dict(base, name='   '),
            dict(base, name='x' * 81),
            dict(base, seed='x' * 81),
            dict(base, seed=7),
            dict(base, description='x' * 401),
            dict(base, profile='sandbox'),
            dict(base, rules={'generation': {'population': 500}}),
            dict(base, rules={'generation': {'free_supplies': 1}}),
            dict(base, rules={'combat': {'move_ap': True}}),
            dict(base, character=[]),
            dict(base, character=dict(characters.default('Seam Mediator'), attributes={'body': 9, 'tech': 1, 'percept': 1, 'rapport': 1})),
            dict(base, cheats=True),
        ]
        for raw in invalid:
            with self.subTest(raw=str(raw)[:70]), self.assertRaises(ValueError):
                engine.validate_project(raw)

    def test_project_character_record_is_validated_and_normalized(self):
        record = characters.default('Seam Mediator')
        record['voice'] = 'Even, unhurried'
        document = engine.validate_project(dict(engine.project('quiet-study'), character=record))
        self.assertEqual(document['character']['role'], 'Seam Mediator')
        self.assertEqual(document['character']['voice'], 'Even, unhurried')
        self.assertEqual(document['character']['schema'], 2)

    def test_partial_rules_and_missing_description_are_normalized(self):
        document = engine.validate_project({'format': 'Rose-project', 'version': 1, 'name': 'Shared field',
                                            'description': '', 'seed': '', 'profile': 'frontier',
                                            'rules': {'generation': {'population': 5}}})
        self.assertEqual(document['rules']['generation']['population'], 5)
        self.assertEqual(document['rules']['combat'], engine.DEFAULTS['combat'])
        self.assertEqual(document['seed'], '')


class ProjectCreationTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.db = str(Path(self.tmp.name) / 'rose.db')
        server.init_db(self.db)
        server.ACTIVE.clear()
        self.dice = patch('world.secrets.randbelow', return_value=19)
        self.dice.start()
        self.addCleanup(self.dice.stop)

    def tearDown(self):
        server.DB.close()
        server.ACTIVE.clear()
        self.tmp.cleanup()

    def worlds(self):
        return server.DB.execute('SELECT COUNT(*) FROM worlds').fetchone()[0]

    def test_server_creates_the_world_from_a_project_template(self):
        document = engine.project('hazard-frontier')
        host = server.request(dict(op='create', name='Template host', build='NanoClad Scout', project=document))
        saved = server.fetch(host['code'])
        self.assertEqual(saved['seed'], document['seed'])
        self.assertEqual(saved['generation_profile'], document['profile'])
        self.assertEqual(saved['rules'], document['rules'])

    def test_server_uses_the_project_character_when_none_is_sent(self):
        record = characters.default('Light Reader')
        record['voice'] = 'Quiet observation'
        document = engine.validate_project(dict(engine.project('quiet-study'), character=record))
        host = server.request(dict(op='create', name='Template host', build='Light Reader', project=document))
        self.assertEqual(server.fetch(host['code'])['players'][0]['character']['voice'], 'Quiet observation')

    def test_mixing_a_project_with_seed_profile_or_rules_is_rejected(self):
        count = self.worlds()
        for extra in [dict(seed='other'), dict(profile='frontier'), dict(rules={'generation': {'population': 5}})]:
            with self.subTest(extra=extra), self.assertRaises(ValueError):
                server.request(dict(op='create', name='Mixed', build='NanoClad Scout',
                                    project=engine.project('balanced-survey'), **extra))
        self.assertEqual(self.worlds(), count)

    def test_invalid_project_does_not_create_a_world(self):
        count = self.worlds()
        with self.assertRaises(ValueError):
            server.request(dict(op='create', name='Forged', build='NanoClad Scout',
                                project=dict(engine.project('balanced-survey'), rules={'generation': {'population': 900}})))
        self.assertEqual(self.worlds(), count)


if __name__ == '__main__':
    unittest.main()
