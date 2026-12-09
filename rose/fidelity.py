"""A canonical starting-world record for engine-fidelity comparison.

The record describes the field that one validated Rose-project builds before a
seat joins. It is read-only: it never saves, mutates or publishes a world.
"""
import hashlib
import json
import engine
import geography
import world

FORMAT = 'Rose-fidelity-baseline'
VERSION = 1
REFERENCE_PROJECT = 'balanced-survey'


def reference_project():
    """Return the shipped project the baseline compares against."""
    return engine.project(REFERENCE_PROJECT)


def _digest(value):
    payload = json.dumps(value, sort_keys=True, separators=(',', ':'), ensure_ascii=False)
    return hashlib.sha256(payload.encode('utf-8')).hexdigest()


def _cell_summary(cell):
    return {key: value for key, value in cell.items() if key not in ('infrastructure', 'scene')}


def _site(w, x, y):
    cell = world.visit(w, x, y)
    return dict(route=geography.route(w['spawn'], [x, y]),
                cell=_cell_summary(cell),
                infrastructure=cell['infrastructure'],
                scene=cell['scene'])


def snapshot(document=None):
    """Build the reference field and return its canonical record."""
    project = engine.validate_project(reference_project() if document is None else document)
    w = world.new_world(project['seed'], rules=project['rules'], profile=project['profile'])
    grid = []
    for y in range(geography.MIN_Y, geography.MAX_Y + 1):
        for x in range(geography.MIN_X, geography.MAX_X + 1):
            info = geography.info(x, y)
            grid.append([x, y, info['terrain'], bool(info['passable']), info['region'],
                         info['cost'], (info.get('landmark') or {}).get('id')])
    sites = {'spawn': _site(w, *w['spawn'])}
    for landmark_id, landmark in geography.LANDMARKS.items():
        sites['landmark:' + landmark_id] = _site(w, *landmark['pos'])
    return dict(project=project,
                world=dict(seed=w['seed'], spawn=w['spawn'], layout=w['layout'],
                           profile=w['generation_profile'], rules=w['rules'],
                           tick=w['tick'], started=w['started'], paused=w['paused'],
                           reputation=w['reputation'],
                           contracts_completed=w['contracts_completed'],
                           actors=w['actors']),
                grid=grid, sites=sites)


def _sections(value):
    sections = {'world': (value['world'], len(value['world']['actors'])),
                'grid': (value['grid'], len(value['grid']))}
    for name, site in value['sites'].items():
        sections[name + ':route'] = (site['route'], len(site['route']))
        sections[name + ':cell'] = (site['cell'], len(site['cell']))
        sections[name + ':infrastructure'] = (site['infrastructure'],
                                              len(site['infrastructure']['nodes']))
        sections[name + ':scene'] = (site['scene'], len(site['scene']['tiles']))
    return sections


def seal(document):
    """Return a copy with the overall hash recomputed from its sections."""
    document = dict(document)
    document['sha256'] = _digest(document.get('sections', {}))
    return document


def baseline(document=None):
    """Return the pinned document for one project, with one hash per field."""
    value = snapshot(document)
    sections = {}
    for name, (data, count) in _sections(value).items():
        sections[name] = dict(count=count, sha256=_digest(data))
    return seal(dict(format=FORMAT, version=VERSION, project=value['project'],
                     sections=sections))


def compare(actual, expected):
    """Name each field that moved from the pinned baseline, in a stable order."""
    problems = []
    if actual.get('format') != FORMAT or actual.get('version') != VERSION:
        problems.append('format: the current document is not ' + FORMAT + ' v' + str(VERSION))
    if expected.get('format') != FORMAT or expected.get('version') != VERSION:
        problems.append('baseline: the fixture is not ' + FORMAT + ' v' + str(VERSION))
    current = actual.get('sections', {})
    pinned = expected.get('sections', {})
    if expected.get('sha256') != _digest(pinned):
        problems.append("baseline: the fixture's overall sha256 does not match its sections")
    if actual.get('sha256') != _digest(current):
        problems.append('format: the current overall sha256 does not match its sections')
    if actual.get('project') != expected.get('project'):
        problems.append('project: the template differs from the pinned reference project')
    for name in sorted(set(current) | set(pinned)):
        if name not in current:
            problems.append(name + ': is missing from the current build')
        elif name not in pinned:
            problems.append(name + ': is not in the pinned baseline')
        elif (current[name]['sha256'] != pinned[name]['sha256']
              or current[name].get('count') != pinned[name].get('count')):
            line = name + ': changed'
            if current[name].get('count') != pinned[name].get('count'):
                line += f' (pinned {pinned[name].get("count")}, current {current[name].get("count")})'
            if current[name]['sha256'] != pinned[name]['sha256']:
                line += f' [{pinned[name]["sha256"][:12]} -> {current[name]["sha256"][:12]}]'
            problems.append(line)
    if not problems and actual.get('sha256') != expected.get('sha256'):
        problems.append('baseline: the overall sha256 differs although every section matches')
    return problems
