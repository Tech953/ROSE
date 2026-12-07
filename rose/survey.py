"""Rose-survey v1: validated local traces of a source drawing.

A survey records normalized geometry and provenance. It cannot add a route,
unlock a destination or transform a drawing into sector coordinates.
"""
import json
import re
from pathlib import Path
import geography

FORMAT = 'Rose-survey'
VERSION = 1
MAX_BYTES = 4 * 1024 * 1024
MAX_FEATURES = 200
MAX_POLYGON_POINTS = 64
KINDS = ('forest', 'settlement', 'ridge', 'water', 'channel', 'anchor', 'monument')
ROOT_KEYS = {'format', 'version', 'title', 'source', 'drawing', 'coordinates', 'scale', 'travel', 'features'}
DRAWING_KEYS = {'url', 'width', 'height', 'paper_corners'}
SCALE_KEYS = {'comparison', 'planetary_context', 'percept', 'boundary', 'monuments',
              'metric_transform', 'boundary_note'}
FEATURE_KEYS = {'id', 'name', 'geometry', 'kind', 'confidence', 'description', 'points',
                'approach_landmark', 'aliases'}
URL = re.compile(r'^/[A-Za-z0-9._~/-]+$')
IDENTIFIER = re.compile(r'^[a-z0-9][a-z0-9-]{0,63}$')
CONTROL = re.compile(r'[\x00-\x08\x0b\x0c\x0e-\x1f]')


def _object(value, label):
    if type(value) is not dict:
        raise ValueError(label + ' must be a JSON object.')
    return value


def _keys(value, allowed, label):
    extra = set(value) - allowed
    if extra:
        raise ValueError('Unexpected ' + label + ' field: ' + ', '.join(sorted(extra)) + '.')


def _text(value, label, low, high):
    if not isinstance(value, str):
        raise ValueError(label + ' must be text.')
    clean = value.strip()
    if not low <= len(clean) <= high:
        raise ValueError(f'{label} must be {low}-{high} characters.')
    if CONTROL.search(clean):
        raise ValueError(label + ' contains an unsupported control character.')
    return clean


def _identifier(value, label):
    if not isinstance(value, str) or not IDENTIFIER.fullmatch(value):
        raise ValueError(label + ' must be lowercase letters, digits and single hyphens, starting with a letter or digit.')
    return value


def _integer(value, label, low, high):
    if type(value) is not int or not low <= value <= high:
        raise ValueError(f'{label} must be an integer from {low} to {high}.')
    return value


def _number(value, label, high):
    if type(value) not in (int, float) or not 0 <= value <= high:
        raise ValueError(f'{label} must be a number from 0 to {high}.')
    return value


def _point(value, label, max_x, max_y):
    if type(value) is not list or len(value) != 2:
        raise ValueError(label + ' must be an [x, y] pair.')
    return [_number(value[0], label + ' x', max_x), _number(value[1], label + ' y', max_y)]


def _same(first, second):
    return round(first[0], 6) == round(second[0], 6) and round(first[1], 6) == round(second[1], 6)


def _drawing(raw):
    raw = _object(raw, 'The survey drawing')
    _keys(raw, DRAWING_KEYS, 'drawing')
    url = _text(raw.get('url'), 'Drawing URL', 1, 200)
    if not URL.fullmatch(url) or '//' in url or '..' in url.split('/') or url.endswith('/'):
        raise ValueError('Drawing URL must be a local absolute path such as /continental-reference.jpg.')
    width = _integer(raw.get('width'), 'Drawing width', 1, 20000)
    height = _integer(raw.get('height'), 'Drawing height', 1, 20000)
    corners = raw.get('paper_corners')
    if type(corners) is not list or len(corners) != 4:
        raise ValueError('Paper corners must be four [x, y] pairs in drawing pixels.')
    points = [_point(point, f'Paper corner {index + 1}', width, height)
              for index, point in enumerate(corners)]
    area = abs(sum(points[index][0] * points[(index + 1) % 4][1]
                   - points[(index + 1) % 4][0] * points[index][1]
                   for index in range(4))) / 2
    if area < 1:
        raise ValueError('Paper corners must enclose an area.')
    return {'url': url, 'width': width, 'height': height, 'paper_corners': points}


def _scale(raw):
    raw = _object(raw, 'The survey scale')
    _keys(raw, SCALE_KEYS, 'scale')
    value = {}
    for key in ('comparison', 'planetary_context', 'percept', 'boundary', 'monuments'):
        if key in raw:
            value[key] = _text(raw[key], 'Scale ' + key.replace('_', ' '), 1, 400)
    if 'boundary_note' in raw:
        value['boundary_note'] = _text(raw['boundary_note'], 'Scale boundary note', 0, 400)
    if raw.get('metric_transform') is not None:
        raise ValueError('Rose-survey has no metric transform; keep metric_transform null or omit it.')
    value['metric_transform'] = None
    return value


def _feature(raw, index, ids, approaches):
    raw = _object(raw, f'Feature {index + 1}')
    _keys(raw, FEATURE_KEYS, 'feature')
    feature_id = _identifier(raw.get('id'), 'Feature id')
    if feature_id in ids:
        raise ValueError(f'Duplicate feature id: {feature_id}.')
    name = _text(raw.get('name'), 'Feature name', 1, 80)
    geometry = raw.get('geometry')
    if geometry not in ('polygon', 'point'):
        raise ValueError('Feature geometry must be polygon or point.')
    kind = raw.get('kind')
    if kind not in KINDS:
        raise ValueError('Feature kind must be one of: ' + ', '.join(KINDS) + '.')
    confidence = _text(raw.get('confidence'), 'Feature confidence', 1, 120)
    description = _text(raw.get('description'), 'Feature description', 0, 400)
    points = raw.get('points')
    if type(points) is not list:
        raise ValueError('Feature points must be a list.')
    low, high = (1, 1) if geometry == 'point' else (3, MAX_POLYGON_POINTS)
    if not low <= len(points) <= high:
        raise ValueError(f'A {geometry} feature needs {low}-{high} points.')
    points = [_point(point, f'Feature {feature_id} point {number + 1}', 1, 1)
              for number, point in enumerate(points)]
    for number in range(1, len(points)):
        if _same(points[number - 1], points[number]):
            raise ValueError(f'Feature {feature_id} repeats a vertex.')
    if geometry == 'polygon' and _same(points[0], points[-1]):
        raise ValueError(f'Feature {feature_id} repeats its first vertex at the end; polygons close automatically.')
    result = {'id': feature_id, 'name': name, 'geometry': geometry, 'kind': kind,
              'confidence': confidence, 'description': description, 'points': points}
    if 'approach_landmark' in raw:
        if kind != 'anchor':
            raise ValueError('Only an anchor feature may select an approach landmark.')
        approach = _text(raw['approach_landmark'], 'Approach landmark', 1, 40)
        if approaches is not None and approach not in approaches:
            raise ValueError(f'Unknown approach landmark: {approach}.')
        result['approach_landmark'] = approach
    if 'aliases' in raw:
        aliases = raw['aliases']
        if type(aliases) is not list or len(aliases) > 8:
            raise ValueError('Feature aliases must be a list of at most eight strings.')
        cleaned = [_text(alias, 'Feature alias', 1, 80) for alias in aliases]
        if len(set(cleaned)) != len(cleaned):
            raise ValueError(f'Feature {feature_id} repeats an alias.')
        if cleaned:
            result['aliases'] = cleaned
    ids.add(feature_id)
    return result


def validate(raw, approaches=None):
    """Return a normalized Rose-survey v1 document, or raise ValueError."""
    raw = _object(raw, 'A Rose survey')
    _keys(raw, ROOT_KEYS, 'survey')
    if raw.get('format') != FORMAT or type(raw.get('version')) is not int or raw.get('version') != VERSION:
        raise ValueError('Use a Rose-survey version 1 document.')
    title = _text(raw.get('title'), 'Survey title', 1, 120)
    source = _text(raw.get('source'), 'Survey source', 0, 300)
    drawing = _drawing(raw.get('drawing'))
    coordinates = _text(raw.get('coordinates'), 'Survey coordinates note', 1, 400)
    scale = _scale(raw.get('scale'))
    travel = _text(raw.get('travel'), 'Survey travel note', 1, 400)
    features = raw.get('features')
    if type(features) is not list or not 1 <= len(features) <= MAX_FEATURES:
        raise ValueError('A survey needs 1-200 features.')
    if approaches is None:
        approaches = set(geography.LANDMARKS)
    else:
        approaches = set(approaches)
    ids = set()
    return {'format': FORMAT, 'version': VERSION, 'title': title, 'source': source,
            'drawing': drawing, 'coordinates': coordinates, 'scale': scale,
            'travel': travel,
            'features': [_feature(feature, index, ids, approaches)
                         for index, feature in enumerate(features)]}


def from_legacy(raw, approaches=None):
    """Convert the supplied schema 1 continental survey into Rose-survey v1."""
    raw = _object(raw, 'A continental survey')
    if type(raw.get('schema')) is not int or raw.get('schema') != 1 or type(raw.get('features')) is not list:
        raise ValueError('Use a schema 1 continental survey with a feature list.')
    image = _object(raw.get('source_image'), 'The continental survey source image')
    return validate({
        'format': FORMAT, 'version': VERSION,
        'title': raw.get('title'), 'source': raw.get('source'),
        'drawing': {'url': image.get('url'), 'width': image.get('width'),
                    'height': image.get('height'), 'paper_corners': image.get('paper_corners')},
        'coordinates': raw.get('coordinates'), 'scale': raw.get('scale'),
        'travel': raw.get('travel'), 'features': raw.get('features'),
    }, approaches)


def load(path):
    """Read a survey JSON file with a bounded size and a clear parse error."""
    path = Path(path)
    if path.stat().st_size > MAX_BYTES:
        raise ValueError('Survey files are limited to 4 MiB.')
    try:
        return json.loads(path.read_text(encoding='utf-8'))
    except json.JSONDecodeError as exc:
        raise ValueError('Survey is not valid JSON: ' + exc.msg) from exc
