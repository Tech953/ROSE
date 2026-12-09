"""Rose-survey v1: format bounds, legacy conversion, CLI and the served trace tool."""
import copy
import json
import re
import subprocess
import sys
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import server
import survey

ROOT = Path(__file__).resolve().parents[1]
LEGACY = ROOT / 'static' / 'continental-survey.json'


def by_id(document, feature_id):
    return next(feature for feature in document['features'] if feature['id'] == feature_id)


class SurveyFormatTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.legacy = json.loads(LEGACY.read_text(encoding='utf-8'))
        cls.document = survey.from_legacy(cls.legacy)

    def assertRejected(self, mutate, label):
        raw = copy.deepcopy(self.document)
        mutate(raw)
        with self.subTest(case=label), self.assertRaises(ValueError):
            survey.validate(raw)

    def test_supplied_drawing_converts_to_a_validated_survey(self):
        document = self.document
        self.assertEqual(document['format'], 'Rose-survey')
        self.assertEqual(document['version'], 1)
        self.assertEqual(len(document['features']), 19)
        self.assertEqual(sum(feature['geometry'] == 'polygon' for feature in document['features']), 12)
        self.assertEqual(sum(feature['geometry'] == 'point' for feature in document['features']), 7)
        self.assertEqual(document['drawing'],
                         {'url': '/continental-reference.jpg', 'width': 1152, 'height': 1536,
                          'paper_corners': [[103, 98], [1045, 103], [1118, 1431], [63, 1448]]})
        self.assertEqual(by_id(document, 'enact-hills')['approach_landmark'], 'foothills')
        self.assertEqual(by_id(document, 'red-gate')['approach_landmark'], 'red_gate')
        self.assertNotIn('approach_landmark', by_id(document, 'scarlet-plateau'))
        self.assertIsNone(document['scale']['metric_transform'])
        for old, new in zip(self.legacy['features'], document['features']):
            for key in ('id', 'name', 'geometry', 'kind', 'confidence', 'description', 'points',
                        'approach_landmark', 'aliases'):
                self.assertEqual(old.get(key), new.get(key), key)

    def test_a_validated_document_survives_a_json_round_trip(self):
        restored = survey.validate(json.loads(json.dumps(self.document)))
        self.assertEqual(restored, self.document)

    def test_text_is_trimmed_and_optional_scale_prose_is_not_invented(self):
        raw = copy.deepcopy(self.document)
        raw['title'] = '  Spaced title  '
        raw['source'] = '   '
        raw['features'][0]['name'] = '  Spaced feature  '
        raw['scale'] = {}
        document = survey.validate(raw)
        self.assertEqual(document['title'], 'Spaced title')
        self.assertEqual(document['source'], '')
        self.assertEqual(document['features'][0]['name'], 'Spaced feature')
        self.assertEqual(document['scale'], {'metric_transform': None})

    def test_forged_oversized_and_unmeasured_documents_are_rejected(self):
        cases = [
            ('not an object', lambda raw: None),
            ('unknown root field', lambda raw: raw.update(permissions=['admin'])),
            ('wrong format', lambda raw: raw.update(format='Stem-survey')),
            ('wrong version', lambda raw: raw.update(version=2)),
            ('boolean version', lambda raw: raw.update(version=True)),
            ('empty title', lambda raw: raw.update(title='   ')),
            ('oversized title', lambda raw: raw.update(title='x' * 121)),
            ('oversized source', lambda raw: raw.update(source='x' * 301)),
            ('empty coordinates note', lambda raw: raw.update(coordinates='')),
            ('empty travel note', lambda raw: raw.update(travel='')),
            ('unknown drawing field', lambda raw: raw['drawing'].update(gps=True)),
            ('remote drawing URL', lambda raw: raw['drawing'].update(url='https://example.invalid/map.jpg')),
            ('escaping drawing URL', lambda raw: raw['drawing'].update(url='/../server.py')),
            ('directory drawing URL', lambda raw: raw['drawing'].update(url='/maps/')),
            ('zero drawing width', lambda raw: raw['drawing'].update(width=0)),
            ('fractional drawing width', lambda raw: raw['drawing'].update(width=1.5)),
            ('boolean drawing height', lambda raw: raw['drawing'].update(height=True)),
            ('oversized drawing height', lambda raw: raw['drawing'].update(height=20001)),
            ('three paper corners', lambda raw: raw['drawing'].update(paper_corners=[[0, 0], [1, 0], [1, 1]])),
            ('paper corner out of bounds', lambda raw: raw['drawing'].update(
                paper_corners=[[0, 0], [1153, 0], [1152, 1536], [0, 1536]])),
            ('degenerate paper corners', lambda raw: raw['drawing'].update(
                paper_corners=[[0, 0], [10, 10], [20, 20], [30, 30]])),
            ('unknown scale field', lambda raw: raw['scale'].update(projection='mercator')),
            ('metric transform', lambda raw: raw['scale'].update(metric_transform='1 px = 1 km')),
            ('oversized boundary note', lambda raw: raw['scale'].update(boundary_note='x' * 401)),
            ('missing feature list', lambda raw: raw.update(features={})),
            ('empty feature list', lambda raw: raw.update(features=[])),
            ('too many features', lambda raw: raw.update(features=raw['features'] * 11)),
            ('feature is not an object', lambda raw: raw['features'].__setitem__(0, 'forest')),
            ('unknown feature field', lambda raw: raw['features'][0].update(route='foothills')),
            ('uppercase id', lambda raw: raw['features'][0].update(id='Northern-Canopy')),
            ('duplicate id', lambda raw: raw['features'][1].update(id=raw['features'][0]['id'])),
            ('empty name', lambda raw: raw['features'][0].update(name=' ')),
            ('oversized name', lambda raw: raw['features'][0].update(name='x' * 81)),
            ('unsupported geometry', lambda raw: raw['features'][0].update(geometry='line')),
            ('unsupported kind', lambda raw: raw['features'][0].update(kind='plain')),
            ('empty confidence', lambda raw: raw['features'][0].update(confidence='')),
            ('oversized confidence', lambda raw: raw['features'][0].update(confidence='x' * 121)),
            ('oversized description', lambda raw: raw['features'][0].update(description='x' * 401)),
            ('points not a list', lambda raw: raw['features'][0].update(points='0,0')),
            ('short polygon', lambda raw: raw['features'][0].update(points=raw['features'][0]['points'][:2])),
            ('long polygon', lambda raw: raw['features'][0].update(points=[[0.01, 0.01]] * 65)),
            ('point with two positions', lambda raw: by_id(raw, 'central-spiral').update(
                points=[[0.2, 0.2], [0.3, 0.3]])),
            ('point outside the drawing', lambda raw: by_id(raw, 'central-spiral').update(points=[[1.1, 0.5]])),
            ('negative point', lambda raw: by_id(raw, 'central-spiral').update(points=[[-0.1, 0.5]])),
            ('boolean point', lambda raw: by_id(raw, 'central-spiral').update(points=[[True, 0.5]])),
            ('repeated vertex', lambda raw: raw['features'][0].update(
                points=[[0.1, 0.1], [0.1, 0.1], [0.2, 0.2]])),
            ('polygon repeats its first vertex', lambda raw: raw['features'][0].update(
                points=[[0.1, 0.1], [0.2, 0.2], [0.3, 0.3], [0.1, 0.1]])),
            ('approach on a non-anchor', lambda raw: raw['features'][0].update(approach_landmark='foothills')),
            ('unknown approach', lambda raw: by_id(raw, 'enact-hills').update(approach_landmark='nowhere')),
            ('aliases not a list', lambda raw: by_id(raw, 'red-gate').update(aliases='red<gate<')),
            ('too many aliases', lambda raw: by_id(raw, 'red-gate').update(aliases=['a'] * 9)),
            ('empty alias', lambda raw: by_id(raw, 'red-gate').update(aliases=[''])),
            ('repeated alias', lambda raw: by_id(raw, 'red-gate').update(aliases=['same', 'same'])),
        ]
        for label, mutate in cases:
            if label == 'not an object':
                for raw in (None, [], 'Rose-survey'):
                    with self.subTest(case=label), self.assertRaises(ValueError):
                        survey.validate(raw)
                continue
            self.assertRejected(mutate, label)

    def test_legacy_conversion_rejects_other_formats(self):
        for raw in (None, [], dict(self.legacy, schema=2), dict(self.legacy, schema=True),
                    dict(self.legacy, features=None), dict(self.legacy, source_image=None)):
            with self.subTest(raw=str(raw)[:60]), self.assertRaises(ValueError):
                survey.from_legacy(raw)

    def test_file_loading_reports_bad_json_and_reads_a_valid_survey(self):
        with tempfile.TemporaryDirectory() as temporary:
            folder = Path(temporary)
            self.assertEqual(survey.load(LEGACY), self.legacy)
            broken = folder / 'broken.json'
            broken.write_text('{', encoding='utf-8')
            with self.assertRaisesRegex(ValueError, 'not valid JSON'):
                survey.load(broken)

    def test_file_loading_refuses_a_file_over_four_mib(self):
        with tempfile.TemporaryDirectory() as temporary:
            large = Path(temporary) / 'large.json'
            large.write_bytes(b' ' * (survey.MAX_BYTES + 1))
            with self.assertRaisesRegex(ValueError, '4 MiB'):
                survey.load(large)

    def test_cli_converts_and_validates_without_touching_a_world(self):
        with tempfile.TemporaryDirectory() as temporary:
            output = Path(temporary) / 'Rose-survey.json'
            result = subprocess.run([sys.executable, str(ROOT / 'tools' / 'survey.py'), 'convert',
                                     str(LEGACY), '--output', str(output)],
                                    capture_output=True, text=True, timeout=20)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(survey.validate(json.loads(output.read_text(encoding='utf-8'))), self.document)
            self.assertIn('19 features', result.stdout)
            self.assertIn('2 approach links', result.stdout)
            broken = Path(temporary) / 'broken.json'
            broken.write_text('{"format":"Rose-survey"}', encoding='utf-8')
            rejected = subprocess.run([sys.executable, str(ROOT / 'tools' / 'survey.py'), 'validate', str(broken)],
                                      capture_output=True, text=True, timeout=20)
            self.assertNotEqual(rejected.returncode, 0)
            self.assertIn('Rose-survey version 1', rejected.stderr)


class SurveyTracePageTests(unittest.TestCase):
    def test_trace_page_provides_every_element_the_script_requires(self):
        script = (ROOT / 'static' / 'survey-trace.js').read_text(encoding='utf-8')
        page = (ROOT / 'static' / 'survey-trace.html').read_text(encoding='utf-8')
        used = set(re.findall(r"get\('([^']+)'\)", script))
        provided = set(re.findall(r'id="([^"]+)"', page))
        self.assertTrue(used)
        self.assertEqual(sorted(used - provided), [])


class SurveyGameImportTests(unittest.TestCase):
    def test_game_page_provides_every_element_the_survey_script_requires(self):
        script = (ROOT / 'static' / 'survey.js').read_text(encoding='utf-8')
        page = (ROOT / 'static' / 'index.html').read_text(encoding='utf-8')
        used = set(re.findall(r"get\('([^']+)'\)", script))
        provided = set(re.findall(r'id="([^"]+)"', page))
        self.assertTrue(used)
        self.assertEqual(sorted(used - provided), [])
        self.assertIn('id="survey-import"', page)
        self.assertIn('accept=".json,application/json"', page)

    def test_game_import_keeps_the_four_mib_and_two_hundred_feature_limits(self):
        script = (ROOT / 'static' / 'survey.js').read_text(encoding='utf-8')
        shared = (ROOT / 'static' / 'survey-format.js').read_text(encoding='utf-8')
        self.assertRegex(script, r'MAX_BYTES\s*=\s*4\s*\*\s*1024\s*\*\s*1024')
        self.assertRegex(shared, r'MAX_FEATURES\s*=\s*200')
        self.assertRegex(shared, r"FORMAT\s*=\s*'Rose-survey'")


class SurveyFormatModuleTests(unittest.TestCase):
    def test_one_format_module_is_loaded_before_both_survey_pages(self):
        source = (ROOT / 'static' / 'survey-format.js').read_text(encoding='utf-8')
        self.assertIn('window.RoseSurveyFormat', source)
        tag = '<script src="/survey-format.js" defer></script>'
        for page_name, script_name in (('index.html', 'survey.js'), ('survey-trace.html', 'survey-trace.js')):
            page = (ROOT / 'static' / page_name).read_text(encoding='utf-8')
            self.assertIn(tag, page)
            self.assertLess(page.index(tag), page.index(f'<script src="/{script_name}"'))
        for script_name in ('survey.js', 'survey-trace.js'):
            script = (ROOT / 'static' / script_name).read_text(encoding='utf-8')
            self.assertIn('window.RoseSurveyFormat', script)
            for symbol in ('function checkFeature', 'function checkDrawing', 'function checkScale',
                           'ROOT_KEYS=', 'FEATURE_KEYS=', 'LOCAL_PATH=', 'CONTROL='):
                self.assertNotIn(symbol, script, f'{script_name} repeats the shared validator: {symbol}')


class SurveyTraceHTTPTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        server.init_db(str(Path(cls.tmp.name) / 'worlds.db'))
        cls.http = server.ThreadingHTTPServer(('127.0.0.1', 0), server.Handler)
        cls.thread = threading.Thread(target=cls.http.serve_forever, daemon=True)
        cls.thread.start()
        cls.base = f'http://127.0.0.1:{cls.http.server_port}'

    @classmethod
    def tearDownClass(cls):
        cls.http.shutdown()
        cls.http.server_close()
        cls.thread.join()
        server.DB.close()
        cls.tmp.cleanup()

    def get(self, path):
        return urllib.request.urlopen(self.base + path, timeout=5)

    def test_trace_tool_script_and_approach_register_are_served(self):
        with self.get('/survey-trace.html') as response:
            body = response.read()
            self.assertEqual(response.status, 200)
            self.assertEqual(response.headers['Content-Type'], 'text/html; charset=utf-8')
            self.assertIn(b'/survey-format.js', body)
            self.assertIn(b'/survey-trace.js', body)
            self.assertIn(b'Rose-survey', body)
        with self.get('/survey-trace.js') as response:
            self.assertEqual(response.headers['Content-Type'], 'text/javascript; charset=utf-8')
            self.assertEqual(response.read(), (ROOT / 'static' / 'survey-trace.js').read_bytes())
        with self.get('/survey-format.js') as response:
            self.assertEqual(response.headers['Content-Type'], 'text/javascript; charset=utf-8')
            self.assertEqual(response.read(), (ROOT / 'static' / 'survey-format.js').read_bytes())
        with self.get('/survey.js') as response:
            self.assertEqual(response.headers['Content-Type'], 'text/javascript; charset=utf-8')
            self.assertEqual(response.read(), (ROOT / 'static' / 'survey.js').read_bytes())
        with self.get('/survey-approaches.json') as response:
            register = json.load(response)
        self.assertEqual([entry['id'] for entry in register if entry['id'] in {'foothills', 'red_gate'}],
                         ['foothills', 'red_gate'])
        self.assertTrue(all(entry['name'] for entry in register))
        with self.get('/') as response:
            body = response.read()
            self.assertIn(b'/survey-trace.html', body)
            self.assertIn(b'id="survey-import"', body)

    def test_unregistered_python_source_is_not_served(self):
        with self.assertRaises(urllib.error.HTTPError) as raised:
            self.get('/survey.py')
        self.assertEqual(raised.exception.code, 404)


if __name__ == '__main__':
    unittest.main()
