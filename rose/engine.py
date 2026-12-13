"""Rose's versioned, validated generation and simulation variables."""
import copy
import json
from pathlib import Path
import art_direction
import generation

VERSION = '0.19.0'
LIMITS = {
    'generation': {'scene_radius': (5, 9), 'obstacle_density': (0, 28),
                   'infrastructure_density': (0, 100), 'population': (2, 40),
                   'starting_condition': (35, 90), 'hostility': (0, 100)},
    'infrastructure': {'cycle_ticks': (4, 24), 'wear': (1, 5),
                       'power_output': (2, 12), 'storage_cap': (10, 60), 'repair_dc': (8, 18)},
    'combat': {'base_ap': (6, 12), 'move_ap': (1, 2), 'melee_ap': (2, 5),
               'ranged_ap': (3, 6), 'guard_ap': (1, 4), 'parley_ap': (2, 5),
               'enemy_ap': (4, 10), 'trigger_distance': (1, 3),
               'cover_bonus': (0, 2), 'high_ground': (0, 2), 'sight_rise': (1, 3),
               'facing_bonus': (0, 2)},
}
DEFAULTS = {
    'schema': 1,
    'generation': {'scene_radius': 6, 'obstacle_density': 12, 'infrastructure_density': 55,
                   'population': 8, 'starting_condition': 65, 'hostility': 20},
    'infrastructure': {'cycle_ticks': 6, 'wear': 1, 'power_output': 5,
                       'storage_cap': 30, 'repair_dc': 12},
    'combat': {'base_ap': 8, 'move_ap': 1, 'melee_ap': 3, 'ranged_ap': 4,
               'guard_ap': 2, 'parley_ap': 3, 'enemy_ap': 6, 'trigger_distance': 2,
               'cover_bonus': 1, 'high_ground': 1, 'sight_rise': 2, 'facing_bonus': 1},
}
PROFILES = {
    'balanced': {},
    'frontier': {'generation': {'infrastructure_density': 25, 'population': 4,
                              'starting_condition': 45, 'hostility': 35}},
    'settlement': {'generation': {'infrastructure_density': 90, 'population': 20,
                                'starting_condition': 75, 'hostility': 10}},
}
HOST_RULES = copy.deepcopy(DEFAULTS)


def validate(raw=None, base=None):
    """Partial overrides are allowed; unknown fields and booleans are rejected."""
    value = copy.deepcopy(DEFAULTS if base is None else base)
    if raw is None:
        return value
    if type(raw) is not dict or set(raw) - {'schema', *LIMITS}:
        raise ValueError('Use Rose schema 1 with generation, infrastructure and combat variables.')
    if type(raw.get('schema', 1)) is not int or raw.get('schema', 1) != 1:
        raise ValueError('Unsupported engine rules schema.')
    for group, fields in LIMITS.items():
        supplied = raw.get(group, {})
        if type(supplied) is not dict or set(supplied) - set(fields):
            raise ValueError('Unknown variables in ' + group + '.')
        for name, number in supplied.items():
            lo, hi = fields[name]
            if type(number) is not int or not lo <= number <= hi:
                raise ValueError(f'{group}.{name} must be an integer from {lo} to {hi}.')
            value[group][name] = number
    if max(value['combat'][x] for x in ['melee_ap', 'ranged_ap', 'guard_ap', 'parley_ap']) > value['combat']['base_ap']:
        raise ValueError('Base AP must support every single combat action.')
    return value


def load(path):
    global HOST_RULES
    HOST_RULES = validate(json.loads(Path(path).read_text(encoding='utf-8')))
    return copy.deepcopy(HOST_RULES)


def for_world(overrides=None, profile='balanced'):
    if profile not in PROFILES:
        raise ValueError('Choose balanced, frontier or settlement infrastructure.')
    return validate(overrides, validate(PROFILES[profile], HOST_RULES))


def catalog():
    return {'version': VERSION, 'rules': copy.deepcopy(HOST_RULES), 'limits': copy.deepcopy(LIMITS),
            'profiles': list(PROFILES), 'capabilities': ['continuous world travel', 'axial local hex scenes', 'AP combat',
            'seeded infrastructure', 'resource networks', 'persistent NPCs', 'contextual checks', 'shared state-grounded content grammar',
            'regional spectrum lighting', 'soil and planted succession', 'staged physical construction',
            'persistent info-particle identity', 'Aurora-compatible particle exchange', 'prepared void_null expeditions',
            'finite optical energy ledger', 'material spectral response', 'powered workshop projection',
            'background physics measurements', 'systems evidence gates', 'planar rigid-body emulation',
            'contact and spring dynamics', 'metered workshop mechanisms',
            'persistent material aging', 'weapon durability', 'physical destruction and finite salvage',
            'committed motion cues', 'solver-driven hardware animation'],
            'profile_rules': {k: validate(v, HOST_RULES) for k, v in PROFILES.items()},
            'projects': project_catalog(),
            'art': 'Individual rendered field bodies, regional buildings with condition frames, original raster/vector archives and optional CRT presentation.'}


PROJECTS = {
    'balanced-survey': dict(label='Balanced survey', seed='rose-balanced-survey', profile='balanced', rules={},
                            description='Even public works, moderate habitation and ordinary hazards for a first field record.'),
    'frontier-crossing': dict(label='Frontier crossing', seed='rose-frontier-crossing', profile='frontier', rules={},
                              description='Thin public works, few residents and longer walks between maintained places.'),
    'settlement-works': dict(label='Settlement works', seed='rose-settlement-works', profile='settlement', rules={},
                             description='Dense maintained works and heavy resident demand with little construct pressure.'),
    'quiet-study': dict(label='Quiet study', seed='rose-quiet-study', profile='balanced',
                        rules={'generation': {'population': 4, 'hostility': 6, 'infrastructure_density': 35},
                               'combat': {'trigger_distance': 1}},
                        description='A small, calm field for observation, conversation and construction practice.'),
    'hazard-frontier': dict(label='Hazard frontier', seed='rose-hazard-frontier', profile='frontier',
                            rules={'generation': {'starting_condition': 38, 'hostility': 60},
                                   'combat': {'trigger_distance': 3}},
                            description='Damaged works and frequent constructs that engage from a distance.'),
}
PROJECT_KEYS = {'format', 'version', 'name', 'description', 'seed', 'profile', 'rules', 'character'}
PROJECT_TEXT = {'name': 80, 'description': 400, 'seed': 80}


def project(name):
    """Return one starter project as a complete, validated Rose-project v1 document."""
    meta = PROJECTS.get(name)
    if meta is None:
        raise ValueError('Choose one of the listed project templates.')
    return validate_project(dict(format='Rose-project', version=1, name=meta['label'],
                                 description=meta['description'], seed=meta['seed'], profile=meta['profile'],
                                 rules=for_world(meta['rules'], meta['profile'])))


def validate_project(raw):
    """Validate a Rose-project v1 template. It carries creation choices, never a world save."""
    import characters
    if type(raw) is not dict:
        raise ValueError('A project template must be a JSON object.')
    unknown = set(raw) - PROJECT_KEYS
    if unknown:
        raise ValueError('Unexpected project field: ' + ', '.join(sorted(unknown)) + '.')
    if raw.get('format') != 'Rose-project' or type(raw.get('version')) is not int or raw.get('version') != 1:
        raise ValueError('Use a Rose project template with format Rose-project and version 1.')
    document = dict(format='Rose-project', version=1)
    for key, limit in PROJECT_TEXT.items():
        value = raw.get(key)
        if not isinstance(value, str) or len(value) > limit or not all(ord(ch) >= 32 or ch in '\n\t' for ch in value):
            raise ValueError(f'Invalid or oversized project {key}.')
        document[key] = value.strip()
    if not document['name']:
        raise ValueError('The project needs a name.')
    profile = raw.get('profile', 'balanced')
    if profile not in PROFILES:
        raise ValueError('Choose balanced, frontier or settlement as the project profile.')
    document['profile'] = profile
    document['rules'] = validate(raw.get('rules'))
    if 'character' in raw:
        document['character'] = characters.validate_starting(raw['character'])
    return document


def project_catalog():
    return [dict(id=name, label=meta['label'], description=meta['description'], project=project(name))
            for name, meta in PROJECTS.items()]


def blueprint(w):
    """Export generation data and public works, excluding sessions and character records."""
    return copy.deepcopy(dict(format='Rose-infrastructure-blueprint',schema=1,game='Rose',
        version=w['version'],seed=w['seed'],rules=w['rules'],profile=w['generation_profile'],layout=w['layout'],
        content_generation=dict(version=generation.VERSION,schema=generation.SCHEMA),
        art_direction=dict(version=art_direction.RECORD['version'],source_register='/art-direction-register.json',
            principles=art_direction.RECORD['global_rules'],unit_recipe_count=len(art_direction.RECORD['unit_recipes'])),
        sites=[dict(pos=[c['x'],c['y']],title=c['title'],region=c['region'],presentation=c.get('presentation',{}),
                    infrastructure=c['infrastructure'],tiles=c['scene']['tiles'],palette=c['scene']['palette'],
                    lifecycle={k:v for k,v in c.get('lifecycle',{}).items() if k not in {'plantings','projects'}})
               for c in w['cells'].values()]))
