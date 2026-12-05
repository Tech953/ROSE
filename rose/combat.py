"""Rover placement, scouting and movement for generated hostile maintenance constructs.

Combat actions resolve in `tactical.py`, which owns action points, initiative and the
scene-bound encounter. This module only manages constructs on the world map.
"""
import copy

ACTS={'attack','shoot','guard','flee','parley'}
ROVER_INTERVAL=6
ROVER_LIFETIME=24

def ensure(c,w,engine):
    if 'threat' in c:return c['threat']
    g=engine.rng(w['seed'],'threat',c['x'],c['y'])
    c['threat']=None
    if not c.get('landmark') and not c['shelter'] and g.randrange(100)<w['rules']['generation']['hostility']:
        c['threat']=dict(id='threat',name=g.choice(['misaligned salvage drone','rogue route warden','fractured reclamation construct']),
            health=g.randint(24,34),defense=12,attack=11,damage=7,state='watchful',intent='guarding an abandoned material cache',
            lore='A generated Rose maintenance construct whose local routine no longer recognizes ordinary route traffic.',resolved=False)
    return c['threat']

def roam(w, c, engine, chance):
    """A camp or crossing can draw a mover even where a disabled wreck still stands.

    A negotiated truce is not wreckage, so it stays in force: the draw refuses it just as
    movement does. Landmarks stay safe: no draw happens in a landmark sector, whether the
    caller is a rest at its shelter or a crossing into it. The starting field station is
    that same camp, so the coordinate check keeps it quiet on a legacy map that records no
    landmark."""
    if c.get('landmark') or [c['x'], c['y']] == w.get('spawn'):
        return None
    if c.get('threat') and (not c['threat'].get('resolved') or c['threat'].get('state') == 'truce'):
        return None
    g = engine.rng(w['seed'], 'roam', c['x'], c['y'], w['tick'])
    if g.randrange(100) >= max(0, min(100, chance)):
        return None
    c['threat'] = dict(id='threat', name=g.choice(['roving salvage drone', 'roving route warden', 'drawn reclamation construct']),
                       health=g.randint(24, 34), defense=12, attack=11, damage=7, state='watchful',
                       intent='following the expedition and its stored supplies',
                       lore='A generated Rose maintenance construct that followed the expedition instead of holding a cache.',
                       resolved=False, roving=True, roamed_tick=w['tick'])
    return c['threat']


def move_rovers(w, engine, p=None):
    """Move unresolved rovers between known sectors on a deterministic cycle.

    Landmarks are already refused as destinations. The starting field station is refused
    by coordinate too, so a legacy map with no landmark record still keeps its camp quiet."""
    if any((c.get('scene', {}).get('encounter') or {}).get('active') for c in w['cells'].values()):
        return
    now = w['tick']
    current = {engine.key(*p['pos'])} if p else {engine.key(*a['pos']) for a in w.get('players', [])}
    occupied = {k for k, c in w['cells'].items()
                if c.get('threat') and not c['threat'].get('resolved') and c['threat'].get('health', 0) > 0}
    for k, c in sorted(w['cells'].items()):
        t = c.get('threat')
        if not (t and t.get('roving') and not t.get('resolved') and t.get('health', 0) > 0):
            continue
        if t.get('state') == 'engaged' or k in current:
            continue
        if now - t.get('roamed_tick', now) >= ROVER_LIFETIME:
            c['threat'] = None
            occupied.discard(k)
            continue
        if now - t.get('roamed_tick', now) < ROVER_INTERVAL:
            continue
        choices = []
        for dx, dy in engine.DIRS.values():
            nk = engine.key(c['x'] + dx, c['y'] + dy)
            n = w['cells'].get(nk)
            if not n or n.get('landmark') or [n['x'], n['y']] == w.get('spawn') or nk in occupied or nk in current:
                continue
            if n.get('threat') is not None:
                continue
            if w.get('layout') == 'atlas':
                import geography
                if not geography.info(n['x'], n['y'])['passable']:
                    continue
            choices.append(n)
        if not choices:
            continue
        destination = engine.rng(w['seed'], 'rover', c['x'], c['y'], now).choice(sorted(choices, key=lambda n: engine.key(n['x'], n['y'])))
        occupied.discard(k)
        destination['threat'] = t
        c['threat'] = None
        t['roamed_tick'] = now
        t.pop('local_pos', None)
        t.pop('facing', None)
        t.pop('trail', None)
        occupied.add(engine.key(destination['x'], destination['y']))


def scout(w, p, engine):
    """Reveal unresolved rovers in known adjacent sectors to a trained observer."""
    skill = p.get('character', {}).get('skills', {}).get('fieldcraft', 0)
    if not p.get('remote') and skill < 2:
        return []
    found = []
    for c in w['cells'].values():
        if max(abs(c['x'] - p['pos'][0]), abs(c['y'] - p['pos'][1])) != 1:
            continue
        t = c.get('threat')
        if t and not t.get('resolved') and t.get('health', 0) > 0:
            found.append(dict(x=c['x'], y=c['y'], title=c['title'], name=t['name'],
                              health=t['health'], intent=t['intent']))
    return sorted(found, key=lambda item: engine.key(item['x'], item['y']))


def public(c):
    return copy.deepcopy(c.get('threat'))

