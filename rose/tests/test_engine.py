"""Rose engine invariants: topology, conservation, access, turns and persistence."""
import copy
import json
from pathlib import Path
import random
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import engine
import hexgrid as hx
import infrastructure as infra
import scene
import tactical
import world
import server
import companions
import geography


class RoseTest(unittest.TestCase):
    def setUp(self):
        self.dice = patch('world.secrets.randbelow', return_value=19)
        self.dice.start()
        self.addCleanup(self.dice.stop)
        self.w = world.new_world('rose-tests')
        self.p = world.add_player(self.w, 'Beck', 'NanoClad Scout')
        self.w.update(code='ROSETEST', started=True)
        world.snapshot(self.w, self.p)
        self.c = world.local(self.w, self.p)

    def act(self, action, target=None):
        if target is None:
            intent, error = world.parse(action)
            self.assertIsNone(error)
        else:
            intent = dict(action=action, target=target)
        return world.act(self.w, self.p, intent)

    def approach(self, node):
        routes = [hx.path(self.c['scene']['tiles'], self.p['local']['pos'], pos,
                          scene.occupied(self.w, self.c, self.p['id'])) for pos in hx.neighbors(node['pos'])]
        route = min((p for p in routes if p), key=len)
        for pos in route[1:]:
            self.act('hex_move', hx.key(pos))

    def battle(self, health=60, pos=(1, 0)):
        self.c['threat'] = dict(name='test reclamation construct', id='threat', health=health, defense=12,
                               attack=11, damage=7, state='watchful', intent='guarding salvage',
                               lore='Generated test fixture.', resolved=False, local_pos=list(pos))
        self.act('engage', '')
        return self.c['scene']['encounter']


class VariablesAndTopology(RoseTest):
    def test_partial_rules_are_saved_without_mutating_defaults(self):
        baseline = copy.deepcopy(engine.DEFAULTS)
        w = world.new_world('partial', rules={'generation': {'scene_radius': 9}})
        self.assertEqual(w['rules']['generation']['scene_radius'], 9)
        self.assertEqual(w['rules']['combat'], baseline['combat'])
        self.assertEqual(engine.DEFAULTS, baseline)

    def test_rules_reject_unknown_fields_bools_wrong_types_and_bounds(self):
        for invalid in [{'unknown': 1}, {'schema': True}, {'generation': {'scene_radius': True}},
                        {'generation': {'scene_radius': 500}}, {'combat': {'move_ap': 0}},
                        {'infrastructure': {'free_supplies': 1}}, {'combat': []}, []]:
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                engine.validate(invalid)

    def test_profiles_produce_materially_different_public_works(self):
        frontier = world.new_world('profile', profile='frontier')
        settlement = world.new_world('profile', profile='settlement')
        self.assertLess(frontier['rules']['generation']['population'], settlement['rules']['generation']['population'])
        self.assertLess(frontier['rules']['generation']['starting_condition'], settlement['rules']['generation']['starting_condition'])
        with self.assertRaises(ValueError):
            world.new_world('bad', profile='unknown')

    def test_seed_and_rules_reproduce_the_scene_and_network(self):
        a, b = world.new_world('repro'), world.new_world('repro')
        c1, c2 = world.local(a, {'pos': a['spawn']}), world.local(b, {'pos': b['spawn']})
        self.assertEqual(c1['scene'], c2['scene'])
        self.assertEqual(c1['infrastructure'], c2['infrastructure'])
        other = world.new_world('another')
        self.assertNotEqual(c1['scene']['tiles'], world.local(other, {'pos': other['spawn']})['scene']['tiles'])
        self.assertNotEqual([n['pos'] for n in c1['infrastructure']['nodes']], [n['pos'] for n in world.local(other,{'pos':other['spawn']})['infrastructure']['nodes']])

    def test_hexes_have_six_symmetric_neighbors(self):
        for pos in hx.disk(4):
            self.assertEqual(len(hx.neighbors(pos)), 6)
            for neighbor in hx.neighbors(pos):
                self.assertEqual(hx.distance(pos, neighbor), 1)
                self.assertIn(pos, hx.neighbors(neighbor))
        self.assertEqual(len(hx.disk(6)), 127)

    def test_cube_lines_and_bfs_are_contiguous(self):
        for a in hx.disk(3):
            for b in [[3, 0], [-3, 2], [0, -3]]:
                line = hx.line(a, b)
                self.assertEqual(line[0], a)
                self.assertEqual(line[-1], b)
                self.assertEqual(len(line) - 1, hx.distance(a, b))
                self.assertTrue(all(hx.distance(x, y) == 1 for x, y in zip(line, line[1:])))

    def test_bounded_generation_always_leaves_accessible_aprons(self):
        for radius in [5, 9]:
            for density in [0, 100]:
                for obstacles in [0, 28]:
                    for seed in range(12):
                        w = world.new_world(str(seed), rules={'generation': {'scene_radius': radius,
                                             'infrastructure_density': density, 'obstacle_density': obstacles}})
                        c = world.local(w, {'pos': w['spawn']})
                        for node in c['infrastructure']['nodes']:
                            self.assertTrue(any(hx.path(c['scene']['tiles'], [0, 0], p) for p in hx.neighbors(node['pos'])),
                                            (radius, density, obstacles, seed, node['id']))

    def test_density_changes_generated_nonlandmark_module_count(self):
        a = world.new_world('density', rules={'generation': {'infrastructure_density': 0}})
        b = world.new_world('density', rules={'generation': {'infrastructure_density': 100}})
        self.assertEqual(len(world.visit(a, -10, 2)['infrastructure']['nodes']), 2)
        self.assertEqual(len(world.visit(b, -10, 2)['infrastructure']['nodes']), 7)

    def test_landmarks_keep_source_geography_and_regional_materials(self):
        for lm in geography.LANDMARKS.values():
            c = world.visit(self.w, *lm['pos'])
            self.assertEqual(c['region'], lm['region'])
            self.assertTrue(c['scene']['palette']['material'])
            self.assertIn('source', c['landmark'])
        self.assertEqual(len(geography.LANDMARKS), 28)

    def test_six_players_spawn_in_distinct_walkable_hexes(self):
        for i in range(5):
            world.add_player(self.w, 'Player ' + str(i), 'Seam Mediator')
        state = world.snapshot(self.w, self.p)
        positions = [key for key in [hx.key(u['pos']) for u in state['scene']['units']] if key]
        self.assertEqual(len(positions), len(set(positions)))
        with self.assertRaises(ValueError):
            world.add_player(self.w, 'Seventh', 'Seam Mediator')

    def test_nonadjacent_and_occupied_moves_are_rejected_before_spending(self):
        before = self.p['energy']
        for target in ['6,0', hx.key(self.w['actors'][0]['local']['pos']), '100,100']:
            with self.assertRaises(ValueError):
                self.act('hex_move', target)
        self.assertEqual(self.p['energy'], before)

    def test_snapshot_has_hex_scene_and_no_session_tokens(self):
        state = world.snapshot(self.w, self.p)
        self.assertEqual(state['scene']['id'], hx.key(self.p['pos']))
        self.assertNotIn(self.p['token'], json.dumps(state))
        self.assertTrue(state['scene']['reachable'])


class InfrastructureTests(RoseTest):
    def node(self, kind):
        return next(n for n in self.c['infrastructure']['nodes'] if n['kind'] == kind)

    def test_remote_repair_cannot_consume_scrap(self):
        node = self.node('water')
        scrap = self.p['inventory']['scrap']
        with self.assertRaises(ValueError):
            self.act('structure_repair', node['id'])
        self.assertEqual(scrap, self.p['inventory']['scrap'])

    def test_successful_repair_updates_structure_and_connected_wiring(self):
        node = self.node('water')
        self.approach(node)
        node['condition'] = 40
        before = self.p['inventory']['scrap']
        self.act('structure_repair', node['id'])
        self.assertEqual(node['condition'], 65)
        self.assertEqual(self.p['inventory']['scrap'], before - 1)
        self.assertIn(self.p['id'], node['repaired_by'])
        self.assertTrue(any(e['condition'] == 90 for e in self.c['infrastructure']['links'] if node['id'] in [e['a'], e['b']]))
        self.assertEqual(self.p['last_check']['skill'], 'resource')

    def test_failed_repair_spends_material_without_restoring_condition(self):
        node = self.node('power')
        self.approach(node)
        before, scrap = node['condition'], self.p['inventory']['scrap']
        with patch('world.secrets.randbelow', return_value=0):
            self.act('structure_repair', node['id'])
        self.assertEqual(node['condition'], before)
        self.assertEqual(self.p['inventory']['scrap'], scrap - 1)

    def test_drawing_water_conserves_both_ledgers(self):
        node = self.node('water')
        self.approach(node)
        data = self.c['infrastructure']
        total = data['stores']['water'] + self.p['inventory']['water']
        infra.handle(self.w, self.p, dict(action='structure_draw', target=node['id']), '', world)
        self.assertEqual(total, data['stores']['water'] + self.p['inventory']['water'])

    def test_failed_draw_does_not_transfer_supplies(self):
        node = self.node('water')
        self.approach(node)
        stock, inventory = copy.deepcopy(self.c['infrastructure']['stores']), self.p['inventory'].copy()
        with patch('world.secrets.randbelow', return_value=0):
            infra.handle(self.w, self.p, dict(action='structure_draw', target=node['id']), '', world)
        self.assertEqual(stock, self.c['infrastructure']['stores'])
        self.assertEqual(inventory, self.p['inventory'])

    def test_empty_public_stock_and_full_pack_reject_draw(self):
        node = self.node('water')
        self.approach(node)
        self.c['infrastructure']['stores']['water'] = 0
        with self.assertRaises(ValueError):
            self.act('structure_draw', node['id'])
        self.c['infrastructure']['stores']['water'] = 1
        self.p['inventory']['water'] = 99
        with self.assertRaises(ValueError):
            self.act('structure_draw', node['id'])

    def test_utility_cycle_accounts_for_production_consumption_and_conversion(self):
        data = self.c['infrastructure']
        before = {k: self.c[k] + data['stores'][k] for k in ['water', 'food', 'scrap']}
        self.w['tick'] = 6
        infra.cycle(self.w, world)
        metrics = data['metrics']
        after = {k: self.c[k] + data['stores'][k] for k in before}
        self.assertEqual(before['water'] - after['water'], metrics['water_consumed'] + metrics['cultivation_water_used'])
        self.assertEqual(before['food'] - after['food'], metrics['food_consumed'])
        self.assertEqual(before['scrap'], after['scrap'])
        self.assertEqual(data['stores']['power'], metrics['power_generated'] - metrics['power_spent'])

    def test_power_is_required_even_with_available_local_water(self):
        node = self.node('power')
        node['enabled'] = False
        self.w['tick'] = 6
        infra.cycle(self.w, world)
        self.assertEqual(self.c['infrastructure']['metrics']['water_produced'], 0)
        self.assertEqual(self.node('water')['status'], 'power deficit')

    def test_isolating_power_removes_live_relay_support_immediately(self):
        self.c['infrastructure']['nodes'].append(dict(id='relay-test',kind='relay',pos=[4,-1],condition=80,enabled=True,status='working'))
        self.c['infrastructure']['links'].append(dict(a=self.node('power')['id'],b='relay-test',condition=80))
        infra.refresh_support(self.c)
        self.assertEqual(self.c['network_bonus'],1)
        self.node('power')['enabled']=False
        infra.refresh_support(self.c)
        self.assertEqual(self.c['network_bonus'],0)

    def test_damaged_links_disconnect_consumers(self):
        for edge in self.c['infrastructure']['links']:
            edge['condition'] = 0
        connected = infra.network(self.c['infrastructure'])
        self.assertEqual(connected, {self.node('power')['id']})

    def test_cycles_are_idempotent_at_a_single_tick_and_stores_bounded(self):
        self.w['tick'] = 6
        infra.cycle(self.w, world)
        first = copy.deepcopy(self.c['infrastructure'])
        infra.cycle(self.w, world)
        self.assertEqual(first, self.c['infrastructure'])
        for tick in range(12, 301, 6):
            self.w['tick'] = tick
            infra.cycle(self.w, world)
        data = self.c['infrastructure']
        self.assertTrue(all(0 <= n <= data['cap'] for n in data['stores'].values()))
        self.assertLessEqual(len(data['ledger']), 30)

    def test_population_demand_reports_real_shortfalls(self):
        data = self.c['infrastructure']
        data['population'] = 40
        for node in data['nodes']:
            node['enabled'] = False
        data['stores'].update(water=1, food=0)
        self.w['tick'] = 6
        infra.cycle(self.w, world)
        self.assertEqual(data['metrics']['water_consumed'], 1)
        self.assertEqual(data['metrics']['unmet_water'], 4)
        self.assertEqual(data['metrics']['unmet_food'], 4)

    def test_maintenance_contract_requires_new_personal_work_and_pays_once(self):
        node = self.node('water')
        self.approach(node)
        node['condition'] = 60
        self.act('structure_contract', node['id'])
        node['condition'] = 90
        with self.assertRaises(ValueError):
            self.act('structure_fulfill', node['id'])
        node['condition'] = 60
        self.act('structure_repair', node['id'])
        old = self.p['inventory']['scrap']
        self.act('fulfill', '')
        self.assertEqual(self.p['inventory']['scrap'], old + 3)
        self.assertIsNone(self.p['contract'])
        self.assertEqual(self.p['contract_history'][-1]['kind'], 'infrastructure')
        with self.assertRaises(ValueError):
            self.act('structure_fulfill', node['id'])

    def test_old_repair_at_the_same_tick_cannot_close_new_contract(self):
        node = self.node('water')
        self.approach(node)
        node['condition'] = 30
        intent = dict(action='structure_repair', target=node['id'])
        infra.handle(self.w, self.p, intent, '', world)
        infra.handle(self.w, self.p, dict(action='structure_contract', target=node['id']), '', world)
        node['condition'] = 90
        with self.assertRaises(ValueError):
            infra.handle(self.w, self.p, dict(action='structure_fulfill', target=node['id']), '', world)

    def test_npc_repair_uses_its_own_pack_at_an_actual_apron(self):
        a = self.w['actors'][0]
        node = self.node('power')
        for other in self.c['infrastructure']['nodes']:
            other['condition'] = 90
        node['condition'] = 20
        free = next(pos for pos in hx.neighbors(node['pos']) if self.c['scene']['tiles'][hx.key(pos)]['passable'] and pos not in scene.occupied(self.w, self.c, a['id']))
        a['local']['pos'] = free
        a['engagement'].update(phase='work', task='repair', planned='repair', last_work=-20)
        own, player = a['inventory']['scrap'], self.p['inventory'].copy()
        self.w['tick'] = 4
        companions.cycle(self.w, world)
        self.assertEqual(a['inventory']['scrap'], own - 1)
        self.assertEqual(self.p['inventory'], player)
        self.assertEqual(node['condition'], 35)

    def test_shop_requires_physical_access_and_conserves_currency(self):
        node = self.node('exchange')
        with self.assertRaises(ValueError):
            self.act('buy', 'water')
        self.approach(node)
        b = world.institutions.business(self.w, self.p, world)
        total = b['reserve'] + self.p['inventory']['scrap']
        self.act('buy', 'water')
        self.assertEqual(b['reserve'] + self.p['inventory']['scrap'], total)


class TacticalTests(RoseTest):
    def test_attack_before_engage_is_refused_without_engaging_anything(self):
        threat = self.c['threat'] = dict(name='waiting construct', id='threat', health=30, defense=12,
                                         attack=11, damage=7, state='watchful', intent='guarding salvage',
                                         lore='Generated test fixture.', resolved=False, local_pos=[1, 0])
        with self.assertRaises(ValueError):
            self.act('attack', '')
        self.assertEqual(threat['state'], 'watchful', 'Combat opens through Engage, not a free strike')
        self.assertFalse((self.c['scene'].get('encounter') or {}).get('active', False))
        self.act('engage', '')
        self.assertTrue(self.c['scene']['encounter']['active'])

    def test_combat_and_exploration_share_the_same_scene_tiles(self):
        same_tiles = self.c['scene']['tiles'].copy()
        tiles = {k:{f:v for f,v in tile.items() if f != 'material_state'} for k,tile in copy.deepcopy(same_tiles).items()}
        self.battle(pos=(2, 0))
        self.act('parley', '')
        self.assertFalse(self.c['scene']['encounter']['active'])
        self.assertTrue(all(tile is self.c['scene']['tiles'][k] for k,tile in same_tiles.items()))
        self.assertEqual(tiles, {k:{f:v for f,v in tile.items() if f != 'material_state'} for k,tile in self.c['scene']['tiles'].items()})

    def test_attack_costs_ap_and_defers_enemy_action_until_its_turn(self):
        enc = self.battle()
        ap, health = enc['ap'][self.p['id']], self.p['health']
        self.act('attack', '')
        self.assertEqual(enc['ap'][self.p['id']], ap - self.w['rules']['combat']['melee_ap'])
        self.assertEqual(self.p['health'], health)
        self.assertEqual(self.p['last_check']['skill'], 'transversal')

    def test_missed_attack_still_costs_ap(self):
        enc = self.battle()
        ap, health = enc['ap'][self.p['id']], self.c['threat']['health']
        with patch('world.secrets.randbelow', return_value=0):
            self.act('attack', '')
        self.assertLess(enc['ap'][self.p['id']], ap)
        self.assertEqual(self.c['threat']['health'], health)

    def test_insufficient_ap_cannot_change_target_or_resources(self):
        enc = self.battle()
        enc['ap'][self.p['id']] = 1
        hp, inventory = self.c['threat']['health'], self.p['inventory'].copy()
        with self.assertRaises(ValueError):
            self.act('attack', '')
        self.assertEqual(self.c['threat']['health'], hp)
        self.assertEqual(self.p['inventory'], inventory)

    def test_range_and_solid_line_of_sight_are_required(self):
        enc = self.battle(pos=(3, 0))
        with self.assertRaises(ValueError):
            self.act('attack', '')
        self.p['credentials'] = ['black.dot']
        self.p['loadout'] = ['crystallin']
        self.c['scene']['tiles']['1,0'].update(passable=False, opaque=True)
        ap, scrap = enc['ap'][self.p['id']], self.p['inventory']['scrap']
        with self.assertRaises(ValueError):
            self.act('shoot', '')
        self.assertEqual(enc['ap'][self.p['id']], ap)
        self.assertEqual(self.p['inventory']['scrap'], scrap)

    def test_sight_rise_rule_tunes_what_height_blocks(self):
        self.battle(pos=(3, 0))
        self.p['credentials'] = ['black.dot']
        self.p['loadout'] = ['crystallin']
        tiles = self.c['scene']['tiles']
        start, goal = self.p['local']['pos'], self.c['threat']['local_pos']
        route = hx.line(start, goal)[1:-1]
        for pos in [start, goal] + route:
            tiles[hx.key(pos)].update(passable=True, opaque=False, elevation=0)
        tiles[hx.key(route[len(route) // 2])]['elevation'] = 2
        with self.assertRaises(ValueError):
            self.act('shoot', '')
        self.w['rules']['combat']['sight_rise'] = 3
        scrap = self.p['inventory']['scrap']
        self.act('shoot', '')
        self.assertEqual(self.p['inventory']['scrap'], scrap - 1)

    def test_hex_readout_reports_sight_under_the_world_rule(self):
        self.battle(pos=(3, 0))
        start, goal = self.p['local']['pos'], self.c['threat']['local_pos']
        route = hx.line(start, goal)[1:-1]
        for pos in [start, goal] + route:
            self.c['scene']['tiles'][hx.key(pos)].update(passable=True, opaque=False, elevation=0)
        self.c['scene']['tiles'][hx.key(route[-1])]['elevation'] = 2
        report = world.snapshot(self.w, self.p)['scene']['tiles']
        self.assertTrue(report[hx.key(start)]['sight'], 'Your own hex is always visible')
        self.assertFalse(report[hx.key(goal)]['sight'], 'The ridge hides the far hex')
        self.assertEqual(report[hx.key(goal)]['sight_blocker']['pos'], route[-1], 'The readout names the hiding hex')
        self.assertNotIn('sight_blocker', report[hx.key(start)])
        self.w['rules']['combat']['sight_rise'] = 3
        report = world.snapshot(self.w, self.p)['scene']['tiles']
        self.assertTrue(report[hx.key(goal)]['sight'], 'Raising the rule clears the same ridge')

    def test_registered_shot_spends_one_charge_and_records_cover(self):
        enc = self.battle(pos=(2, 0))
        self.p['credentials'] = ['black.dot']
        self.p['loadout'] = ['crystallin']
        self.c['scene']['tiles']['2,0']['cover'] = 2
        scrap = self.p['inventory']['scrap']
        self.act('shoot', '')
        self.assertEqual(self.p['inventory']['scrap'], scrap - 1)
        self.assertEqual(self.p['last_check']['skill'], 'ballistics')
        self.assertIn('target hex cover −2', self.p['last_check']['reasons'])

    def test_wrong_target_cannot_damage_npcs_or_other_players(self):
        self.battle()
        hp = self.c['threat']['health']
        with self.assertRaises(ValueError):
            self.act('attack', self.w['actors'][0]['id'])
        self.assertEqual(self.c['threat']['health'], hp)

    def test_active_combat_blocks_ordinary_work_and_sector_travel(self):
        self.battle()
        for text in ['north', 'forage', 'ask about history', 'buy water', 'repair structure water']:
            with self.subTest(text=text), self.assertRaises(ValueError):
                self.act(text)

    def test_ecology_freezes_during_combat_but_personal_turn_cost_remains(self):
        enc = self.battle()
        tick, thirst = self.w['tick'], self.p['thirst']
        world.tick(self.w)
        self.assertEqual(self.w['tick'], tick)
        self.act('end turn')
        self.assertEqual(self.w['tick'], tick)
        self.assertEqual(self.p['thirst'], thirst + 4)
        self.assertGreater(enc['round'], 1)

    def test_enemy_moves_only_through_free_adjacent_hexes(self):
        enc = self.battle(pos=(6, 0))
        self.act('end turn')
        trail = self.c['threat'].get('trail', [])
        self.assertTrue(trail)
        self.assertTrue(all(hx.distance(a, b) == 1 for a, b in zip(trail, trail[1:])))
        self.assertTrue(all(self.c['scene']['tiles'][hx.key(pos)]['passable'] for pos in trail))
        self.assertNotEqual(self.c['threat']['local_pos'], self.p['local']['pos'])

    def test_companion_guard_requires_actual_adjacency(self):
        a = self.w['actors'][0]
        self.act('recruit', a['id'])
        self.act('npc_task', a['id'] + '|guard')
        enc = self.battle()
        a['local']['pos'] = [-1, 0]
        a['local_guard'] = 2
        enc.update(order=[self.p['id'], 'threat', a['id']], index=0, current=self.p['id'])
        health, mine = a['health'], self.p['health']
        with patch('world.secrets.randbelow', return_value=0):
            self.act('end turn')
        self.assertEqual(a['health'], health - 3)
        self.assertEqual(self.p['health'], mine - 4)

    def test_combat_care_uses_medkit_and_ap(self):
        enc = self.battle()
        self.p['health'] = 50
        medkit, ap = self.p['inventory']['medkit'], enc['ap'][self.p['id']]
        self.act('combat care')
        self.assertEqual(self.p['health'], 75)
        self.assertEqual(self.p['inventory']['medkit'], medkit - 1)
        self.assertEqual(enc['ap'][self.p['id']], ap - 3)

    def test_disable_rewards_only_once(self):
        self.battle(health=5)
        before = self.p['inventory']['scrap']
        self.act('attack', '')
        self.assertEqual(self.p['inventory']['scrap'], before + 2)
        self.assertTrue(self.c['threat']['cache_paid'])
        with self.assertRaises(ValueError):
            self.act('engage', '')

    def _close_base(self, players=1):
        w = world.new_world('close-paths')
        p = world.add_player(w, 'Beck', 'NanoClad Scout')
        w.update(code='CLOSEPATH', started=True)
        world.snapshot(w, p)
        fighters = [p]
        if players > 1:
            guest = world.add_player(w, 'Second', 'NanoClad Scout')
            guest['pos'] = p['pos'][:]
            world.snapshot(w, guest)
            fighters.append(guest)
        return w, p, fighters, world.local(w, p)

    def _engage_close(self, w, p, c, pos):
        c['threat'] = dict(name='close-path construct', id='threat', health=60, defense=12, attack=11,
                           damage=7, state='watchful', intent='guarding salvage', lore='Generated fixture.',
                           resolved=False, local_pos=list(pos))
        with patch('world.tactical.run_ai'):
            world.act(w, p, dict(action='engage', target=''))
        return c['scene']['encounter']

    def _assert_close_path(self, w, c, fighters, before_tick, outcome, state, resolved):
        enc = c['scene']['encounter']
        self.assertFalse(enc['active'])
        self.assertFalse(tactical.active(c))
        self.assertEqual(enc['outcome'], outcome)
        self.assertIsNone(enc['current'])
        self.assertEqual(c['threat']['state'], state)
        self.assertEqual(c['threat']['resolved'], resolved)
        self.assertEqual(w['tick'], before_tick + 1, f'{outcome} close advances exactly one shared cycle')
        for fighter in fighters:
            self.assertEqual((fighter['local_guard'], fighter['local_overwatch']), (0, False),
                             f"{outcome} releases {fighter['name']}'s stance")

    def test_close_path_matrix_asserts_outcome_stances_threat_and_clock(self):
        with self.subTest(path='last human downed'):
            w, p, fighters, c = self._close_base()
            enc = self._engage_close(w, p, c, (1, 0))
            p.update(health=5, local_guard=2)
            enc.update(order=['threat', p['id']], index=0, current='threat', round=2)
            enc['ap'] = {'threat': 6, p['id']: 8}
            before = w['tick']
            with patch('world.secrets.randbelow', return_value=0):
                tactical.run_ai(w, c, world)
            self.assertEqual(p['health'], 40, 'The downed player is recovered to the field station')
            self.assertIn('impact strain', p['injuries'])
            self.assertEqual(enc['withdrawn'], [p['id']])
            self._assert_close_path(w, c, fighters, before, 'withdrawn', 'watchful', False)

        with self.subTest(path='all players withdrawing'):
            w, p, fighters, c = self._close_base(players=2)
            guest = fighters[1]
            radius = c['scene']['radius']
            free = {tuple(pos) for pos in scene.occupied(w, c, guest['id'])}
            outer = [pos for pos in sorted(hx.disk(radius), key=hx.key)
                     if hx.distance(pos) == radius - 1 and pos != [2, 0]
                     and c['scene']['tiles'][hx.key(pos)]['passable'] and tuple(pos) not in free]
            self.assertGreaterEqual(len(outer), 2, 'Two free outer-ring hexes are available')
            p['local']['pos'], guest['local']['pos'] = list(outer[0]), list(outer[1])
            enc = self._engage_close(w, p, c, (2, 0))
            enc.update(order=[p['id'], guest['id'], 'threat'], index=0, current=p['id'], round=2)
            enc['ap'] = {p['id']: 8, guest['id']: 8, 'threat': 6}
            p.update(local_guard=2, local_overwatch=True)
            guest['local_guard'] = 2
            before = w['tick']
            world.act(w, p, dict(action='flee', target=''))
            self.assertTrue(enc['active'], 'One withdrawing player leaves the other in the encounter')
            self.assertEqual(enc['current'], guest['id'])
            self.assertEqual(w['tick'], before, 'An earlier withdrawal does not close or advance the clock')
            guest.update(local_guard=2, local_overwatch=True)
            self.assertEqual((p['local_guard'], p['local_overwatch']), (2, True))
            self.assertEqual((guest['local_guard'], guest['local_overwatch']), (2, True))
            world.act(w, guest, dict(action='flee', target=''))
            self.assertEqual(enc['withdrawn'], [p['id'], guest['id']])
            self._assert_close_path(w, c, fighters, before, 'withdrawn', 'watchful', False)

        with self.subTest(path='failed withdrawal'):
            w, p, fighters, c = self._close_base()
            radius = c['scene']['radius']
            free = {tuple(pos) for pos in scene.occupied(w, c, p['id'])}
            outer = [pos for pos in sorted(hx.disk(radius), key=hx.key)
                     if hx.distance(pos) == radius - 1 and pos != [2, 0]
                     and c['scene']['tiles'][hx.key(pos)]['passable'] and tuple(pos) not in free]
            self.assertTrue(outer, 'An outer hex is available for the withdrawal attempt')
            p['local']['pos'] = list(outer[0])
            enc = self._engage_close(w, p, c, (2, 0))
            enc.update(order=[p['id'], 'threat'], index=0, current=p['id'], round=2)
            enc['ap'] = {p['id']: 8, 'threat': 6}
            p.update(local_guard=2, local_overwatch=True)
            before, before_pos, before_state = w['tick'], p['pos'][:], c['threat']['state']
            with patch('world.secrets.randbelow', return_value=0):
                result = world.act(w, p, dict(action='flee', target=''))
            self.assertIn('does not open', result['text'], 'The withdrawal is refused rather than completed')
            self.assertTrue(enc['active'], 'A refused withdrawal leaves the encounter live')
            self.assertTrue(tactical.active(c))
            self.assertEqual(enc['current'], p['id'], 'A refused withdrawal does not pass the turn')
            self.assertEqual(enc['withdrawn'], [], 'Nobody is recorded as withdrawn')
            self.assertIsNone(enc['outcome'])
            self.assertEqual(enc['ap'][p['id']], 7, 'The refused attempt spends its movement AP')
            self.assertEqual(w['tick'], before, 'A refused withdrawal does not advance the clock')
            self.assertEqual(p['pos'], before_pos, 'A refused withdrawal does not cross sectors')
            self.assertEqual((p['local_guard'], p['local_overwatch']), (2, True),
                             'A refused withdrawal keeps the stance')
            self.assertEqual(c['threat']['state'], before_state, 'A refused withdrawal keeps the threat state')
            self.assertFalse(c['threat']['resolved'])

        with self.subTest(path='ally left behind'):
            # The close resolves inside the withdrawal, before ordinary routing follows a companion,
            # so the living ally is still standing in the encounter scene when it is released.
            w, p, fighters, c = self._close_base()
            ally = w['actors'][0]
            world.act(w, p, dict(action='recruit', target=ally['id']))
            ally.update(health=100, energy=100, attitude=100)
            radius = c['scene']['radius']
            free = {tuple(pos) for pos in scene.occupied(w, c, p['id'])}
            outer = [pos for pos in sorted(hx.disk(radius), key=hx.key)
                     if hx.distance(pos) == radius - 1 and pos != [2, 0]
                     and c['scene']['tiles'][hx.key(pos)]['passable'] and tuple(pos) not in free]
            self.assertTrue(outer, 'An outer hex is available for the withdrawal')
            p['local']['pos'] = list(outer[0])
            enc = self._engage_close(w, p, c, (2, 0))
            self.assertIn(ally['id'], enc['participants'], 'The living companion joins the encounter')
            enc.update(order=[p['id'], ally['id'], 'threat'], index=0, current=p['id'], round=2)
            enc['ap'] = {p['id']: 8, ally['id']: 6, 'threat': 6}
            p.update(local_guard=2, local_overwatch=True)
            ally.update(local_guard=2, local_overwatch=True)
            before, before_here = w['tick'], [ally['x'], ally['y']]
            result = tactical.handle(w, p, dict(action='flee', target=''), '', world)
            self.assertIn('disengage', result['text'], 'The withdrawal succeeds')
            self.assertEqual(sum(abs(a - b) for a, b in zip(before_here, p['pos'])), 1,
                             'The player crosses into one neighbouring sector')
            self.assertNotEqual(p['pos'], before_here)
            self.assertEqual(enc['withdrawn'], [p['id']], 'Only the player is recorded as withdrawn')
            self.assertNotIn(ally['id'], enc['withdrawn'])
            self.assertEqual([ally['x'], ally['y']], before_here, 'The living companion stays in the scene')
            self.assertEqual([ally['x'], ally['y']], [c['x'], c['y']])
            self.assertEqual(ally['health'], 100, 'The withdrawal leaves the companion unharmed')
            self._assert_close_path(w, c, [p, ally], before, 'withdrawn', 'watchful', False)

        with self.subTest(path='parley truce'):
            w, p, fighters, c = self._close_base()
            enc = self._engage_close(w, p, c, (1, 0))
            enc.update(order=[p['id'], 'threat'], index=0, current=p['id'], round=2)
            enc['ap'] = {p['id']: 8, 'threat': 6}
            p.update(local_guard=2, local_overwatch=True)
            before = w['tick']
            world.act(w, p, dict(action='parley', target=''))
            self._assert_close_path(w, c, fighters, before, 'truce', 'truce', True)

        with self.subTest(path='disable'):
            w, p, fighters, c = self._close_base()
            enc = self._engage_close(w, p, c, (1, 0))
            c['threat']['health'] = 1
            enc.update(order=[p['id'], 'threat'], index=0, current=p['id'], round=2)
            enc['ap'] = {p['id']: 8, 'threat': 6}
            p.update(local_guard=2, local_overwatch=True)
            before = w['tick']
            world.act(w, p, dict(action='attack', target=''))
            self.assertEqual(c['threat']['health'], 0)
            self.assertTrue(c['threat']['cache_paid'], 'A disabled construct pays its cache once')
            self._assert_close_path(w, c, fighters, before, 'disabled', 'disabled', True)

        with self.subTest(path='paused host close'):
            w, p, fighters, c = self._close_base()
            enc = self._engage_close(w, p, c, (1, 0))
            p.update(local_guard=2, local_overwatch=True)
            w['paused'] = True
            with self.assertRaisesRegex(ValueError, 'paused'):
                world.act(w, p, dict(action='end_turn', target=''))
            before = w['tick']
            # Ordinary actions are refused while paused, so the close path itself is exercised.
            tactical.close(w, c, 'truce', world)
            self.assertTrue(w['paused'], 'Closing does not resume a paused clock')
            self._assert_close_path(w, c, fighters, before, 'truce', 'truce', True)

    def test_withdrawal_requires_an_outer_hex(self):
        self.battle()
        with self.assertRaises(ValueError):
            self.act('flee', '')

    def test_edge_withdrawal_is_real_overland_movement(self):
        self.act('goto', '-8,3')
        self.act('enter_location', '')
        self.p['local']['pos'] = [5, 0]
        self.battle(pos=(1, 0))
        before = self.p['pos'][:]
        self.act('flee', '')
        self.assertEqual(sum(abs(a-b) for a,b in zip(before,self.p['pos'])), 1)
        self.assertFalse(self.c['scene']['encounter']['active'])
        self.assertIsNone(world.snapshot(self.w,self.p)['atlas']['navigation']['target'])

    def test_edge_withdrawal_chooses_the_farthest_passable_exit(self):
        self.act('goto', '-8,3')
        self.act('enter_location', '')
        self.p['local']['pos'] = [5, 0]
        self.battle(pos=(2, 0))
        before = self.p['pos'][:]
        self.act('flee', '')
        self.assertEqual(self.p['pos'], [before[0] + 1, before[1]],
                         'Withdraw east, away from a construct to the west instead of the first listed sector')

    def test_retreat_falls_back_to_the_first_candidate_when_no_exit_is_farther(self):
        cell = dict(threat=dict(local_pos=[7, 0]))
        player = dict(local=dict(pos=[5, 0]))
        candidates = [('east', 6, 0), ('south', 5, 1)]
        self.assertEqual(tactical.retreat(cell, player, candidates, world), ('east', 6, 0),
                         'No exit is farther than standing still, so the listed order decides')

    def test_encounter_invariants_hold_through_a_two_player_action_fuzz(self):
        """One live encounter, engaged constructs only while live, and one cycle per close, under mixed actions."""
        self.act('goto', '-8,3')
        self.act('enter_location', '')
        guest = world.add_player(self.w, 'Second', 'NanoClad Scout')
        guest['pos'] = [self.c['x'], self.c['y']]
        world.snapshot(self.w, guest)
        radius, threat_hex, host_hex = self.c['scene']['radius'], [4, 0], [5, 0]
        # Both players stand on the outer ring beside the construct, so attack, guard and flee are all reachable.
        free = {tuple(pos) for pos in scene.occupied(self.w, self.c, guest['id'])}
        outer = [pos for pos in sorted(hx.disk(radius), key=hx.key)
                 if hx.distance(pos) == radius - 1 and hx.distance(pos, threat_hex) == 1
                 and pos != host_hex and self.c['scene']['tiles'][hx.key(pos)]['passable'] and tuple(pos) not in free]
        self.assertTrue(outer, 'The edge scene offers an outer hex beside the construct')
        guest_hex = outer[0]
        fighters = {self.p['id']: self.p, guest['id']: guest}
        hexes = {self.p['id']: host_hex, guest['id']: guest_hex}
        turns = [self.p, guest]

        def fresh_construct():
            return dict(name='invariant construct', id='threat', health=400, defense=12, attack=11, damage=7,
                        state='watchful', intent='guarding salvage', lore='Generated invariant fixture.',
                        resolved=False, local_pos=list(threat_hex))

        def reset_cycle():
            for identity, fighter in fighters.items():
                fighter.update(pos=[self.c['x'], self.c['y']], health=100, energy=100, remote=False,
                               route=[], destination=None)
                world.snapshot(self.w, fighter)
                fighter['local']['pos'] = list(hexes[identity])
            self.c['threat'] = fresh_construct()

        def verify():
            live = [cell for cell in self.w['cells'].values() if tactical.active(cell)]
            engaged = [cell for cell in self.w['cells'].values()
                       if cell.get('threat') and cell['threat'].get('state') == 'engaged']
            self.assertLessEqual(len(live), 1, 'Only one encounter may be live in the world')
            self.assertEqual({id(cell) for cell in live}, {id(cell) for cell in engaged},
                             'A construct is engaged exactly while its encounter is live')
            for cell in live:
                self.assertFalse(cell['threat'].get('resolved'), 'A resolved construct cannot hold a live encounter')

        closes = []
        real_close = tactical.close

        def observed_close(w, c, outcome, engine, beneficiary=None):
            before = w['tick']
            real_close(w, c, outcome, engine, beneficiary)
            closes.append((outcome, w['tick'] - before))

        tactical.close = observed_close
        self.addCleanup(setattr, tactical, 'close', real_close)
        rng = random.Random('rose-encounter-fuzz')
        seen = {op: 0 for op in ('engage', 'attack', 'guard', 'flee', 'end_turn')}
        cycle = 0
        for _ in range(32):
            if not tactical.any_active(self.w):
                reset_cycle()
                before_tick, before_closes = self.w['tick'], len(closes)
                world.act(self.w, turns[cycle % 2], dict(action='engage', target=''))
                cycle += 1
                label = 'engage'
                seen['engage'] += 1
                self.assertTrue(tactical.any_active(self.w), 'Engaging opens the encounter under test')
            else:
                cell = next(cell for cell in self.w['cells'].values() if tactical.active(cell))
                enc = cell['scene']['encounter']
                self.assertIn(enc['current'], fighters, 'Play stops on a living player turn')
                fighter = fighters[enc['current']]
                allowed = tactical.availability(self.w, cell, fighter, world)
                choices = [op for op in ('attack', 'guard', 'flee', 'end_turn') if allowed[op]['allowed']]
                self.assertTrue(choices, 'The current participant always has End Turn available')
                # Bias toward withdrawal so the fuzz reaches close as well as attacks and guard.
                op = rng.choice(choices + ['flee', 'flee'])
                if op not in choices:
                    op = 'end_turn' if 'end_turn' in choices else choices[0]
                before_tick, before_closes = self.w['tick'], len(closes)
                world.act(self.w, fighter, dict(action=op, target=''))
                label = op
                seen[op] += 1
            verify()
            self.assertEqual(self.w['tick'] - before_tick, len(closes) - before_closes,
                             f'{label} advanced the clock by more than its closes')
            for outcome, delta in closes:
                self.assertEqual(delta, 1, f'{outcome} close advanced {delta} cycles instead of one')
        self.assertTrue(all(seen.values()), f'The fuzz exercises every listed action: {seen}')
        self.assertTrue(closes, 'The fuzz exercises at least one close')
        self.assertIn('withdrawn', [outcome for outcome, _ in closes],
                      'Two sequential withdrawals close the encounter')

    def test_overwatch_reserves_a_charge_and_fires_on_the_construct_turn(self):
        self.equip_crystallin()
        enc = self.battle(pos=(2, 0))
        threat = self.c['threat']
        threat['local_pos'] = [2, 0]
        scrap, ap = self.p['inventory']['scrap'], enc['ap'][self.p['id']]
        self.act('overwatch', '')
        self.assertTrue(self.p['local_overwatch'])
        self.assertEqual(self.p['inventory']['scrap'], scrap - 1)
        self.assertEqual(enc['ap'][self.p['id']], ap - self.w['rules']['combat']['ranged_ap'])
        health = threat['health']
        tactical.enemy_turn(self.w, self.c, world)
        self.assertLess(threat['health'], health)
        self.assertFalse(self.p['local_overwatch'])
        self.assertIn('overwatch', [entry['action'] for entry in enc['receipts']])

    def test_withdrawal_clears_a_reserved_overwatch(self):
        self.equip_crystallin()
        self.act('goto', '-8,3')
        self.act('enter_location', '')
        self.p['local']['pos'] = [5, 0]
        self.battle(pos=(1, 0))
        self.act('overwatch', '')
        self.assertTrue(self.p['local_overwatch'])
        self.act('flee', '')
        self.assertFalse(self.p['local_overwatch'],
                         'Withdrawing releases the watched line instead of carrying it to the next fight')

    def test_a_companion_ending_the_encounter_clears_the_watchers_overwatch(self):
        self.equip_crystallin()
        ally = self.w['actors'][0]
        self.act('recruit', ally['id'])
        ally.update(health=100, energy=100, attitude=100)
        enc = self.battle(health=60, pos=(2, 0))
        self.c['threat']['local_pos'] = [2, 0]
        self.c['threat']['health'] = 1
        ally['local']['pos'] = [1, 0]
        enc.update(order=[self.p['id'], ally['id'], 'threat'], index=0, current=self.p['id'])
        self.act('overwatch')
        self.assertTrue(self.p['local_overwatch'])
        self.act('end turn')
        self.assertTrue(self.c['threat']['resolved'], 'The companion disables the construct')
        self.assertFalse(self.p['local_overwatch'],
                         'An ally closing the encounter releases the reservation')

    def test_engaging_clears_a_stale_overwatch_and_guard(self):
        self.equip_crystallin()
        self.p['local_overwatch'] = True
        self.p['local_guard'] = 2
        self.battle(pos=(2, 0))
        self.assertFalse(self.p['local_overwatch'], 'A new encounter does not inherit the last watched line')
        self.assertEqual(self.p['local_guard'], 0)
        self.assertTrue(tactical.availability(self.w, self.c, self.p, world)['overwatch']['allowed'])

    def _guest_in_neighbour_sector(self):
        x, y = self.p['pos']
        for dx, dy in ((1, 0), (0, 1), (-1, 0), (0, -1)):
            if self.w.get('layout') != 'atlas' or geography.info(x + dx, y + dy)['passable']:
                cell = world.visit(self.w, x + dx, y + dy)
                break
        else:
            self.fail('No passable neighbouring sector is available')
        cell.update(threat=None, landmark=None)
        guest = world.add_player(self.w, 'Second', 'NanoClad Scout')
        guest['pos'] = [cell['x'], cell['y']]
        world.snapshot(self.w, guest)
        guest['local']['pos'] = [0, 0]
        return guest, cell

    def test_a_second_encounter_is_refused_while_one_is_live(self):
        live = self.battle(pos=(1, 0))
        guest, cell = self._guest_in_neighbour_sector()
        threat = cell['threat'] = dict(name='test reclamation construct', id='threat', health=60,
                                       defense=12, attack=11, damage=7, state='watchful',
                                       intent='guarding salvage', lore='Generated test fixture.',
                                       resolved=False, local_pos=[1, 0])
        tick = self.w['tick']
        with self.assertRaises(ValueError):
            world.act(self.w, guest, dict(action='engage', target=''))
        self.assertTrue(live['active'], 'The live encounter keeps the field')
        self.assertFalse((cell['scene'].get('encounter') or {}).get('active', False))
        self.assertEqual(threat['state'], 'watchful', 'The second construct is never engaged')
        self.assertEqual(self.w['tick'], tick, 'The live encounter still holds the clock')
        self.assertEqual(tactical.availability(self.w, cell, guest, world)['engage']['reason'],
                         'Another encounter is already in progress.')

    def test_a_closed_encounter_releases_the_world_for_the_next_one(self):
        live = self.battle(pos=(1, 0))
        guest, cell = self._guest_in_neighbour_sector()
        cell['threat'] = dict(name='test reclamation construct', id='threat', health=60,
                              defense=12, attack=11, damage=7, state='watchful',
                              intent='guarding salvage', lore='Generated test fixture.',
                              resolved=False, local_pos=[1, 0])
        before = self.w['tick']
        self.act('parley', '')
        self.assertFalse(live['active'])
        self.assertEqual(self.w['tick'], before + 1, 'Closing the only live encounter advances the cycle')
        world.act(self.w, guest, dict(action='engage', target=''))
        self.assertTrue(tactical.active(cell), 'The second encounter opens once the first closes')
        self.assertEqual(cell['threat']['state'], 'engaged')
        tactical.close(self.w, cell, 'truce', world, guest)
        self.assertFalse(tactical.active(cell))
        self.assertEqual(self.w['tick'], before + 2, 'The second close advances its own cycle')

    def test_a_shot_breaks_adjacent_stone_cover_into_rubble(self):
        self.equip_crystallin()
        self.battle(pos=(2, 0))
        tiles, threat = self.c['scene']['tiles'], self.c['threat']
        threat['local_pos'] = [2, 0]
        for pos in hx.neighbors([2, 0]):
            tiles[hx.key(pos)].update(passable=True, opaque=False, prefab='ground', elevation=0, cover=0)
        rock = tiles['2,1']
        rock.update(passable=False, opaque=True, prefab='rock', elevation=0)
        world.materials.ensure(rock, 'stone', self.w['tick'], 2)
        rock['condition'] = 10
        tiles['2,0']['cover'] = 1
        self.act('shoot', '')
        self.assertEqual(rock['condition'], 0)
        self.assertTrue(rock['material_state']['destroyed'])
        self.assertEqual((rock['passable'], rock['opaque'], rock['prefab']), (True, False, 'rubble'))
        self.assertEqual(tiles['2,0']['cover'], 0)

    def test_wounded_construct_gives_up_its_approach_for_cover(self):
        self.battle(health=10)
        threat = self.c['threat']
        threat['local_pos'] = [3, 0]
        tiles = self.c['scene']['tiles']
        for pos in hx.neighbors([3, 0]):
            tiles[hx.key(pos)].update(passable=True, opaque=False, prefab='ground', elevation=0, cover=0)
        tiles['3,1'].update(passable=True, cover=2, opaque=False, elevation=0)
        step = tactical.cover_step(self.w, self.c, [3, 0], self.p['local']['pos'],
                                   scene.occupied(self.w, self.c, 'threat'))
        self.assertEqual(step, [3, 1])
        tactical.enemy_turn(self.w, self.c, world)
        self.assertEqual(threat['local_pos'], [3, 1])

    def equip_crystallin(self):
        self.p['credentials'] = ['black.dot']
        self.p['loadout'] = ['crystallin']

    def test_high_ground_follows_its_rule_and_one_direction_only(self):
        tiles = self.c['scene']['tiles']
        here, there = self.p['local']['pos'], [2, 0]
        tiles[hx.key(here)]['elevation'] = 2
        tiles['2,0']['elevation'] = 0
        self.assertEqual(tactical.high_ground(self.w, self.c['scene'], here, there), 2)
        self.assertEqual(tactical.high_ground(self.w, self.c['scene'], there, here), 0, 'Attacking downhill is not a bonus')
        self.w['rules']['combat']['high_ground'] = 0
        self.assertEqual(tactical.high_ground(self.w, self.c['scene'], here, there), 0)
        self.w['rules']['combat']['high_ground'] = 2
        self.assertEqual(tactical.high_ground(self.w, self.c['scene'], here, there), 4)

    def test_shot_from_height_records_its_ground_in_the_roll(self):
        self.battle(pos=(2, 0))
        self.equip_crystallin()
        tiles = self.c['scene']['tiles']
        tiles[hx.key(self.p['local']['pos'])]['elevation'] = 2
        tiles['2,0'].update(elevation=0, cover=0)
        self.act('shoot', '')
        self.assertIn('high ground +2', self.p['last_check']['reasons'])

    def test_high_ground_is_silent_at_zero(self):
        self.w['rules']['combat']['high_ground'] = 0
        self.battle(pos=(2, 0))
        self.equip_crystallin()
        tiles = self.c['scene']['tiles']
        tiles[hx.key(self.p['local']['pos'])]['elevation'] = 2
        tiles['2,0'].update(elevation=0, cover=0)
        self.act('shoot', '')
        self.assertFalse([reason for reason in self.p['last_check']['reasons'] if 'high ground' in reason])

    def test_cover_bonus_scales_the_guarded_stance(self):
        self.battle(pos=(1, 0))
        tiles = self.c['scene']['tiles']
        tiles[hx.key(self.p['local']['pos'])].update(cover=2, elevation=0)
        tiles['1,0']['elevation'] = 0
        self.w['rules']['combat']['cover_bonus'] = 2
        tactical.enemy_turn(self.w, self.c, world)
        record = self.p['last_check']
        self.assertIn('hex cover +4, guarded stance +0', record['reasons'])
        self.assertEqual(record['context'], 3, 'The context bonus stays clamped to its documented ceiling')

    def test_proximity_interrupts_exploration_with_the_same_scene(self):
        self.p['local']['pos'] = [2, 0]
        self.c['threat'] = dict(name='test construct', id='threat', health=30, defense=12, attack=11,
                               damage=7, state='watchful', intent='guarding', lore='Generated fixture.',
                               resolved=False, local_pos=[4, 0])
        self.act('hex_move', '3,0')
        self.assertTrue(tactical.active(self.c))
        self.assertEqual(self.p['local']['pos'], [3, 0])


class RovingTravel(RoseTest):
    def test_the_same_seed_sector_and_tick_draw_the_same_rover(self):
        worlds = []
        for _ in range(2):
            w = world.new_world('roam-seed')
            p = world.add_player(w, 'Walker', 'NanoClad Scout')
            w.update(code='ROAM', started=True, tick=4)
            c = world.visit(w, w['spawn'][0] + 1, w['spawn'][1])
            c['landmark'] = None
            c['threat'] = None
            worlds.append((w, c))
        (w1, c1), (w2, c2) = worlds
        self.assertEqual(world.combat.roam(w1, c1, world, 100), world.combat.roam(w2, c2, world, 100))
        self.assertEqual(c1['threat'], c2['threat'])

    def _known_sector(self, offset):
        x, y = self.p['pos']
        destination = [x + offset, y]
        if self.w.get('layout') == 'atlas':
            self.assertTrue(geography.info(*destination)['passable'])
        return world.visit(self.w, *destination)

    def _ordinary_camp(self):
        """Stand on a sheltered sector that is neither a landmark nor the field station."""
        camp = self._known_sector(1)
        camp['landmark'] = None
        camp['shelter'] = max(1, camp.get('shelter', 0))
        self.p['pos'] = [camp['x'], camp['y']]
        self.c = world.local(self.w, self.p)
        return camp

    @staticmethod
    def _rover(name='seeded rover'):
        return dict(id='threat', name=name, health=28, defense=12, attack=11, damage=7,
                    state='watchful', intent='following the expedition', lore='A roving test fixture.',
                    resolved=False, roving=True, roamed_tick=0)

    def test_a_rover_waits_for_the_cycle_then_moves_between_known_sectors(self):
        source = self._known_sector(1)
        self._known_sector(2)
        before = source['threat'] = self._rover()
        self.w['tick'] = 4
        world.tick(self.w)
        self.assertIs(source['threat'], before, 'The rover waits for the movement cycle')
        world.tick(self.w)
        self.assertIsNone(source['threat'])
        holders = [c['threat'] for c in self.w['cells'].values()
                   if c.get('threat') and c['threat'].get('roving')]
        self.assertEqual([t['name'] for t in holders], ['seeded rover'])
        self.assertEqual(holders[0]['roamed_tick'], 6)

    def test_a_reloaded_engaged_rover_resumes_and_expires_when_its_encounter_closes(self):
        source = self._known_sector(1)
        withdrawal = self._known_sector(2)
        free = world.visit(self.w, source['x'], source['y'] + 1)
        if self.w.get('layout') == 'atlas':
            self.assertTrue(geography.info(free['x'], free['y'])['passable'])
        for cell in (source, withdrawal, free):
            cell.update(threat=None, landmark=None)
        self.p['pos'] = [source['x'], source['y']]
        self.c = world.local(self.w, self.p)
        rover = source['threat'] = self._rover('engaged rover')
        self.w['tick'] = world.combat.ROVER_INTERVAL
        self.act('engage', '')
        self.assertEqual(rover['state'], 'engaged', 'Engaging turns the rover to face the expedition')
        self.assertTrue(tactical.active(source))

        # The server saves the world mid-encounter; the flag and the live scene both reload.
        saved = json.loads(json.dumps(self.w))
        restored = next(c for c in saved['cells'].values() if (c['x'], c['y']) == (source['x'], source['y']))
        saved_free = next(c for c in saved['cells'].values() if (c['x'], c['y']) == (free['x'], free['y']))
        mate = next(p for p in saved['players'] if p['id'] == self.p['id'])
        reloaded = restored['threat']
        self.assertEqual(reloaded['state'], 'engaged', 'The engaged flag survives the save')
        self.assertTrue(tactical.active(restored), 'The encounter is still live after the reload')

        held = saved['tick']
        world.tick(saved)
        self.assertEqual(saved['tick'], held, 'A live encounter holds the world clock')
        self.assertIs(restored['threat'], reloaded, 'The engaged rover neither moves nor ages out mid-encounter')

        # Withdrawal ends the encounter: the rover is due a move, so the next pulse walks it on.
        mate['pos'] = [withdrawal['x'], withdrawal['y']]
        tactical.close(saved, restored, 'withdrawn', world)
        self.assertFalse(tactical.active(restored))
        self.assertIsNone(restored['threat'], 'The rover leaves its sector once the encounter closes')
        self.assertIs(saved_free['threat'], reloaded, 'The released rover takes the one free neighbour')
        self.assertEqual(reloaded['state'], 'watchful')
        self.assertEqual(reloaded['roamed_tick'], saved['tick'], 'The move restarts its quiet interval')

        # The lifetime it was spared during the encounter still runs once the clock resumes.
        saved['tick'] = reloaded['roamed_tick'] + world.combat.ROVER_LIFETIME
        world.tick(saved)
        self.assertIsNone(saved_free['threat'], 'The released rover expires on its ordinary lifetime')

    def test_an_engaged_rover_waits_out_its_lifetime_then_expires_when_the_flag_clears(self):
        source = self._known_sector(1)
        free = world.visit(self.w, source['x'], source['y'] + 1)
        if self.w.get('layout') == 'atlas':
            self.assertTrue(geography.info(free['x'], free['y'])['passable'])
        for cell in (source, free):
            cell.update(threat=None, landmark=None)
        rover = source['threat'] = dict(self._rover('stale engaged rover'), state='engaged')
        self.w['tick'] = world.combat.ROVER_LIFETIME
        self.assertFalse(tactical.any_active(self.w), 'No live encounter is holding the clock here')
        world.tick(self.w)
        self.assertEqual(self.w['tick'], world.combat.ROVER_LIFETIME + 1, 'The pulse runs')
        self.assertIs(source['threat'], rover, 'The engaged skip sits before the lifetime check')
        self.assertIsNone(free['threat'], 'The engaged rover does not walk to its free neighbour')
        rover['state'] = 'watchful'
        world.tick(self.w)
        self.assertIsNone(source['threat'], 'A cleared flag lets the overdue rover expire on the next pulse')

    def test_a_rover_in_the_current_sector_does_not_move_before_the_action(self):
        before = self.c['threat'] = self._rover('current rover')
        self.w['tick'] = 29
        world.tick(self.w)
        self.assertIs(self.c['threat'], before, 'The local rover stays for the player to act on')

    def test_a_saved_rover_cycle_moves_identically_after_reload(self):
        source = self._known_sector(1)
        self._known_sector(2)
        source['threat'] = self._rover('saved rover')
        self.w['tick'] = 5
        world.add_player(self.w, 'Saver', 'NanoClad Scout')
        saved = json.loads(json.dumps(self.w))
        restored = next(p for p in saved['players'] if p['id'] == self.p['id'])
        world.tick(self.w)
        world.tick(saved)
        direct = next(c for c in self.w['cells'].values()
                      if c.get('threat') and c['threat'].get('roving'))
        replayed = next(c for c in saved['cells'].values()
                        if c.get('threat') and c['threat'].get('roving'))
        self.assertEqual((direct['x'], direct['y']), (replayed['x'], replayed['y']))
        self.assertEqual(direct['threat']['name'], replayed['threat']['name'])
        self.assertEqual(direct['threat']['roamed_tick'], replayed['threat']['roamed_tick'])
        self.assertEqual(self.w['journal'][-1]['text'], saved['journal'][-1]['text'],
                         'Reloading preserves the same movement history')
        for player in saved['players']:
            units = world.snapshot(saved, player)['scene']['units']
            self.assertFalse(any(u['id'] == 'threat' for u in units))

    def _rest_tick(self, succeeds=True):
        self.c['shelter'] = max(1, self.c.get('shelter', 0))
        self.w['rules']['generation']['hostility'] = 100
        for tick in range(120):
            roll = world.rng(self.w['seed'], 'roam', self.c['x'], self.c['y'], tick).randrange(100)
            if (roll < 70) == succeeds:
                self.w['tick'] = tick
                return
        self.fail('No seeded rest tick matches the requested outcome')

    def test_a_resting_camp_draws_a_real_rover(self):
        self._ordinary_camp()
        self.c['threat'] = None
        self._rest_tick(succeeds=True)
        result = self.act('rest')
        self.assertTrue(self.c['threat']['roving'])
        self.assertFalse(self.c['threat']['resolved'])
        self.assertIn(self.c['threat']['name'], result['text'])
        self.assertIn('follows the camp', result['text'])

    def test_a_rest_at_a_landmark_shelter_draws_no_rover(self):
        self.c['threat'] = None
        self.c['landmark'] = {'name': 'Test sanctuary'}
        self.c['shelter'] = 3
        self._rest_tick(succeeds=True)
        self.assertIsNone(world.combat.roam(self.w, self.c, world, 100),
                          'A landmark refuses the draw even at full chance')
        result = self.act('rest')
        self.assertIsNone(self.c['threat'], 'Resting at a landmark shelter leaves the sector quiet')
        self.assertNotIn('follows the camp', result['text'])

    def test_the_starting_field_station_draws_no_rover(self):
        self.assertEqual([self.c['x'], self.c['y']], self.w['spawn'],
                         'The fixture rests at the starting field station')
        self.assertTrue(self.c.get('landmark'), 'The atlas field station is a recorded landmark')
        self.c['landmark'] = None
        self.c['threat'] = None
        self.c['shelter'] = 3
        self._rest_tick(succeeds=True)
        self.assertIsNone(world.combat.roam(self.w, self.c, world, 100),
                          'The field station refuses the draw even at full chance')
        result = self.act('rest')
        self.assertIsNone(self.c['threat'], 'Resting at the field station leaves the camp quiet')
        self.assertNotIn('follows the camp', result['text'])

    def test_an_ordinary_shelter_still_draws_a_rover(self):
        camp = self._ordinary_camp()
        camp['threat'] = None
        camp['shelter'] = 3
        self._rest_tick(succeeds=True)
        result = self.act('rest')
        self.assertTrue(camp['threat']['roving'], 'An ordinary shelter still draws a rover')
        self.assertIn('follows the camp', result['text'])

    def test_rest_leaves_an_unresolved_construct_untouched(self):
        before = self.c['threat'] = self._rover('resting guard')
        self._rest_tick(succeeds=True)
        result = self.act('rest')
        self.assertIs(self.c['threat'], before)
        self.assertEqual(self.c['threat']['name'], 'resting guard')
        self.assertNotIn('follows the camp', result['text'])

    def test_rest_replaces_a_resolved_construct(self):
        self._ordinary_camp()
        self.c['threat'] = dict(self._rover('resolved guard'), resolved=True, health=0, state='disabled')
        self._rest_tick(succeeds=True)
        result = self.act('rest')
        self.assertEqual(self.c['threat']['name'] in {'roving salvage drone', 'roving route warden', 'drawn reclamation construct'}, True)
        self.assertTrue(self.c['threat']['roving'])
        self.assertIn('follows the camp', result['text'])

    def test_a_rest_keeps_a_negotiated_truce(self):
        camp = self._ordinary_camp()
        before = camp['threat'] = dict(self._rover('truce guard'), resolved=True, health=20, state='truce')
        camp['shelter'] = 3
        self._rest_tick(succeeds=True)
        result = self.act('rest')
        self.assertIs(camp['threat'], before, 'A rest draw cannot replace a negotiated truce')
        self.assertEqual(camp['threat']['state'], 'truce')
        self.assertNotIn('follows the camp', result['text'])

    def test_a_failed_rest_roll_leaves_a_resolved_construct(self):
        before = self.c['threat'] = dict(self._rover('resolved guard'), resolved=True, health=0, state='disabled')
        self._rest_tick(succeeds=False)
        result = self.act('rest')
        self.assertIs(self.c['threat'], before)
        self.assertNotIn('follows the camp', result['text'])

    def test_a_trained_observer_sees_tracks_before_crossing(self):
        source = self._known_sector(1)
        tracked = source['threat'] = self._rover('tracked rover')
        self.p['character']['skills']['fieldcraft'] = 1
        snap = world.snapshot(self.w, self.p)
        self.assertEqual(snap['scouted'], [])
        self.assertIsNone(next(cell for cell in snap['map'] if (cell['x'], cell['y']) == (source['x'], source['y']))['threat'])
        self.p['character']['skills']['fieldcraft'] = 2
        snap = world.snapshot(self.w, self.p)
        self.assertEqual([s['name'] for s in snap['scouted']], ['tracked rover'])
        self.assertTrue(any('Tracks cross the route' in o['text'] for o in snap['opportunities']))
        self.assertEqual(next(cell for cell in snap['map'] if (cell['x'], cell['y']) == (source['x'], source['y']))['threat']['name'], 'tracked rover')
        self.assertIs(source['threat'], tracked, 'Scouting does not consume the rover')

    def test_a_landmark_crossing_does_not_draw_a_rover(self):
        destination = self._known_sector(1)
        destination['landmark'] = {'name': 'Test sanctuary'}
        destination['threat'] = None
        self.w['rules']['generation']['hostility'] = 100
        self.w['tick'] = 0
        result = world.act(self.w, self.p, dict(action='move', target='east'))
        self.assertIsNone(destination['threat'])
        self.assertNotIn('drawn to the crossing', result['text'])

    def test_an_unresolved_rover_expires_on_an_unvisited_route(self):
        source = self._known_sector(1)
        before = source['threat'] = self._rover('expiring rover')
        self.w['tick'] = world.combat.ROVER_LIFETIME - 1
        world.tick(self.w)
        self.assertIsNone(source['threat'])
        self.assertTrue(before['roving'])

    def test_disabling_a_rover_yields_a_frame_not_a_cache(self):
        self.c['threat'] = dict(self._rover('reward rover'), health=5, local_pos=[1, 0])
        self.act('engage', '')
        before = self.p['inventory']['scrap']
        self.act('attack', '')
        self.assertEqual(self.p['inventory']['scrap'], before + 1)
        self.assertTrue(self.c['threat']['cache_paid'])
        self.assertIn('carried no cache', self.p['last_result'])

    def test_unrelated_random_calls_do_not_change_the_rover_stream(self):
        worlds = []
        for _ in range(2):
            w = world.new_world('isolated-rover')
            p = world.add_player(w, 'Walker', 'NanoClad Scout')
            w.update(code='ROAM', started=True, tick=4)
            c = world.visit(w, w['spawn'][0] + 1, w['spawn'][1])
            c['landmark'] = None
            c['threat'] = None
            worlds.append((w, c))
        (w1, c1), (w2, c2) = worlds
        first = world.combat.roam(w1, c1, world, 100)
        world.rng(w2['seed'], 'unrelated', 9).random()
        world.rng(w2['seed'], 'terrain', 4, 4).randrange(100)
        second = world.combat.roam(w2, c2, world, 100)
        self.assertEqual(first['name'], second['name'])
        self.assertEqual(first['health'], second['health'])

    def test_roam_chance_bounds_are_inclusive(self):
        camp = self._ordinary_camp()
        camp['threat'] = None
        self.w['tick'] = 4
        self.assertIsNone(world.combat.roam(self.w, camp, world, 0))
        camp['threat'] = None
        self.assertIsNotNone(world.combat.roam(self.w, camp, world, 100))

    def test_two_clients_see_the_same_scouted_destination(self):
        source = self._known_sector(1)
        source['threat'] = self._rover('shared rover')
        other = world.add_player(self.w, 'Second', 'NanoClad Scout')
        for player in (self.p, other):
            player['character']['skills']['fieldcraft'] = 2
        one, two = world.snapshot(self.w, self.p), world.snapshot(self.w, other)
        self.assertEqual(one['scouted'], two['scouted'])
        self.assertEqual([s['name'] for s in one['scouted']], ['shared rover'])

    def test_movement_never_replaces_a_resolved_or_truce_construct(self):
        for state in ('disabled', 'truce'):
            with self.subTest(state=state):
                w = world.new_world('rover-blocked', layout='legacy')
                p = world.add_player(w, 'Walker', 'NanoClad Scout')
                w.update(code='ROVERBLOCK', started=True, tick=5)
                source = world.visit(w, 3, 0)
                destination = world.visit(w, 4, 0)
                rover = source['threat'] = self._rover('moving rover')
                blocked = destination['threat'] = dict(
                    id='threat', name='blocked depot construct', health=20 if state == 'truce' else 0,
                    defense=12, attack=11, damage=7, state=state,
                    intent='standing down', lore='A resolved test construct.', resolved=True)
                world.tick(w)
                self.assertIs(source['threat'], rover, 'The rover stays when its only neighbour is blocked')
                self.assertIs(destination['threat'], blocked, 'Movement cannot replace a '+state+' construct')
                self.assertEqual(destination['threat']['name'], 'blocked depot construct')

    def test_a_rover_takes_the_free_neighbour_when_another_is_blocked(self):
        w = world.new_world('rover-route', layout='legacy')
        p = world.add_player(w, 'Walker', 'NanoClad Scout')
        w.update(code='ROVERROUTE', started=True, tick=5)
        source = world.visit(w, 3, 0)
        blocked = world.visit(w, 4, 0)
        free = world.visit(w, 3, 1)
        free['threat'] = None
        rover = source['threat'] = self._rover('routing rover')
        guard = blocked['threat'] = dict(
            id='threat', name='blocked depot construct', health=0, defense=12, attack=11,
            damage=7, state='disabled', intent='standing down',
            lore='A resolved test construct.', resolved=True)
        world.tick(w)
        self.assertIsNone(source['threat'], 'The rover leaves rather than freezing beside a blocked route')
        self.assertIs(free['threat'], rover, 'The rover takes the free neighbour')
        self.assertEqual(free['threat']['roamed_tick'], 6)
        self.assertIs(blocked['threat'], guard, 'The blocked neighbour is untouched')

    def test_a_world_pulse_moves_a_rover_without_a_player_action(self):
        w = world.new_world('idle-rover', layout='legacy')
        p = world.add_player(w, 'Walker', 'NanoClad Scout')
        w.update(code='IDLEROOVER', started=True, tick=5)
        source = world.visit(w, 3, 0)
        free = world.visit(w, 4, 0)
        free['threat'] = None
        rover = source['threat'] = self._rover('idle rover')
        world.tick(w)
        self.assertEqual(w['tick'], 6)
        self.assertIsNone(source['threat'], 'The pulse moves the rover without an action')
        self.assertIs(free['threat'], rover)
        self.assertEqual(free['threat']['roamed_tick'], 6)

    def test_a_rover_does_not_move_onto_a_second_player(self):
        w = world.new_world('rover-player', layout='legacy')
        first = world.add_player(w, 'First', 'NanoClad Scout')
        second = world.add_player(w, 'Second', 'NanoClad Scout')
        w.update(code='ROVERPLAYER', started=True, tick=5)
        source = world.visit(w, 3, 0)
        occupied = world.visit(w, 4, 0)
        occupied['threat'] = None
        second['pos'] = [4, 0]
        rover = source['threat'] = self._rover('polite rover')
        world.tick(w)
        self.assertEqual(w['tick'], 6)
        self.assertIs(source['threat'], rover, 'The rover stays rather than entering a second player')
        self.assertIsNone(occupied['threat'])
        self.assertEqual(second['pos'], [4, 0])
        self.assertEqual(first['pos'], [0, 0])

    def test_a_rover_never_moves_into_the_starting_field_station(self):
        w = world.new_world('legacy-station', layout='legacy')
        p = world.add_player(w, 'Walker', 'NanoClad Scout')
        w.update(code='STATIONROVER', started=True, tick=5)
        station = world.visit(w, *w['spawn'])
        station['landmark'] = None
        station['threat'] = None
        self.assertEqual([station['x'], station['y']], w['spawn'],
                         'The fixture is the starting field station on a legacy map')
        source = world.visit(w, 1, 0)
        rover = source['threat'] = self._rover('station-shy rover')
        outpost = world.visit(w, 2, 1)
        outpost['threat'] = None
        p['pos'] = [2, 1]
        world.tick(w)
        self.assertIs(source['threat'], rover, 'The field station is not a movement destination either')
        self.assertIsNone(station['threat'], 'The starting camp stays empty')
        free = world.visit(w, 1, 1)
        free['threat'] = None
        world.tick(w)
        self.assertIs(free['threat'], rover, 'The rover still moves once an ordinary neighbour is known')
        self.assertIsNone(station['threat'])

    def test_a_crossing_keeps_a_negotiated_truce(self):
        destination = self._known_sector(1)
        destination['landmark'] = None
        before = destination['threat'] = dict(self._rover('truce warden'), resolved=True, health=20, state='truce')
        self.w['rules']['generation']['hostility'] = 100
        for tick in range(120):
            if world.rng(self.w['seed'], 'roam', destination['x'], destination['y'], tick).randrange(100) < 50:
                self.w['tick'] = tick
                break
        else:
            self.fail('No seeded tick draws a rover')
        result = world.act(self.w, self.p, dict(action='move', target='east'))
        self.assertIs(destination['threat'], before, 'A crossing draw cannot replace a negotiated truce')
        self.assertEqual(destination['threat']['state'], 'truce')
        self.assertNotIn('drawn to the crossing', result['text'])

    def test_a_real_crossing_places_the_rover_in_the_destination_sector(self):
        x, y = self.p['pos']
        for direction, (dx, dy) in world.DIRS.items():
            destination = [x + dx, y + dy]
            if self.w.get('layout') != 'atlas' or geography.info(*destination)['passable']:
                break
        else:
            self.fail('No passable adjacent sector for the crossing')
        sector = world.visit(self.w, *destination)
        sector['shelter'] = max(1, sector.get('shelter', 0))
        sector['threat'] = None
        self.w['rules']['generation']['hostility'] = 100
        for tick in range(120):
            if world.rng(self.w['seed'], 'roam', sector['x'], sector['y'], tick).randrange(100) < 50:
                self.w['tick'] = tick
                break
        else:
            self.fail('No seeded tick draws a rover')
        result = world.act(self.w, self.p, dict(action='move', target=direction))
        self.assertIsNotNone(sector['threat'], 'The crossing placed a rover in the destination cell')
        self.assertFalse(sector['threat']['resolved'])
        self.assertIn(sector['threat']['name'], result['text'])
        scene = world.snapshot(self.w, self.p)['scene']
        self.assertEqual(scene['id'], world.key(*destination))
        self.assertTrue(any(u['id'] == 'threat' for u in scene['units']),
                        'The destination scene carries the roving construct')
        self.assertTrue(any(sector['threat']['name'] in entry['text'] and 'drawn to the crossing' in entry['text']
                            for entry in self.w['journal']), 'The arrival is retained in the world journal')

    def test_a_crossing_leaves_an_existing_construct_untouched(self):
        x, y = self.p['pos']
        for direction, (dx, dy) in world.DIRS.items():
            destination = [x + dx, y + dy]
            if self.w.get('layout') != 'atlas' or geography.info(*destination)['passable']:
                break
        else:
            self.fail('No passable adjacent sector for the crossing')
        sector = world.visit(self.w, *destination)
        existing = dict(id='threat', name='existing unresolved construct', health=28, defense=12,
                        attack=11, damage=7, state='watchful', intent='holding its cache',
                        lore='An already present generated construct.', resolved=False)
        sector['threat'] = existing
        before = dict(existing)
        self.w['rules']['generation']['hostility'] = 100
        for tick in range(120):
            if world.rng(self.w['seed'], 'roam', sector['x'], sector['y'], tick).randrange(100) < 50:
                self.w['tick'] = tick
                break
        else:
            self.fail('No seeded tick would have drawn a rover')
        result = world.act(self.w, self.p, dict(action='move', target=direction))
        self.assertIs(sector['threat'], existing, 'The crossing kept the same construct')
        self.assertEqual(sector['threat'], before, 'The crossing did not alter the construct')
        self.assertNotIn('is drawn to the crossing', result['text'])
        scene = world.snapshot(self.w, self.p)['scene']
        self.assertEqual(scene['id'], world.key(*destination))
        self.assertEqual([u['name'] for u in scene['units'] if u['id'] == 'threat'], ['existing unresolved construct'])

    def test_a_crossing_replaces_a_resolved_destination_construct(self):
        x, y = self.p['pos']
        for direction, (dx, dy) in world.DIRS.items():
            destination = [x + dx, y + dy]
            if self.w.get('layout') != 'atlas' or geography.info(*destination)['passable']:
                break
        else:
            self.fail('No passable adjacent sector for the crossing')
        sector = world.visit(self.w, *destination)
        resolved = dict(id='threat', name='resolved destination construct', health=0, defense=12,
                        attack=11, damage=7, state='disabled', intent='standing down',
                        lore='A disabled generated construct.', resolved=True)
        sector['threat'] = resolved
        self.w['rules']['generation']['hostility'] = 100
        for tick in range(120):
            if world.rng(self.w['seed'], 'roam', sector['x'], sector['y'], tick).randrange(100) < 50:
                self.w['tick'] = tick
                break
        else:
            self.fail('No seeded tick draws a rover')
        scrap = self.p['inventory']['scrap']
        result = world.act(self.w, self.p, dict(action='move', target=direction))
        self.assertEqual(self.p['inventory']['scrap'], scrap, 'A replacement crossing pays no cache reward')
        replacement = sector['threat']
        self.assertIsNot(replacement, resolved, 'The crossing replaced the resolved construct')
        self.assertFalse(replacement['resolved'])
        self.assertIn(replacement['name'], {'roving salvage drone', 'roving route warden', 'drawn reclamation construct'})
        self.assertIn('is drawn to the crossing', result['text'])
        self.assertTrue(resolved['resolved'], 'The replaced construct itself is left as it stood')
        scene = world.snapshot(self.w, self.p)['scene']
        self.assertEqual(scene['id'], world.key(*destination))
        self.assertEqual([u['name'] for u in scene['units'] if u['id'] == 'threat'], [replacement['name']])

    def test_a_failed_rover_roll_leaves_a_resolved_construct(self):
        x, y = self.p['pos']
        for direction, (dx, dy) in world.DIRS.items():
            destination = [x + dx, y + dy]
            if self.w.get('layout') != 'atlas' or geography.info(*destination)['passable']:
                break
        else:
            self.fail('No passable adjacent sector for the crossing')
        sector = world.visit(self.w, *destination)
        resolved = dict(id='threat', name='resolved destination construct', health=0, defense=12,
                        attack=11, damage=7, state='disabled', intent='standing down',
                        lore='A disabled generated construct.', resolved=True)
        sector['threat'] = resolved
        before = dict(resolved)
        self.w['rules']['generation']['hostility'] = 100
        for tick in range(120):
            if world.rng(self.w['seed'], 'roam', sector['x'], sector['y'], tick).randrange(100) >= 50:
                self.w['tick'] = tick
                break
        else:
            self.fail('No seeded tick fails the rover roll')
        result = world.act(self.w, self.p, dict(action='move', target=direction))
        self.assertIs(sector['threat'], resolved, 'The failed roll left the resolved construct in place')
        self.assertEqual(sector['threat'], before, 'The failed roll did not alter the construct')
        self.assertNotIn('is drawn to the crossing', result['text'])
        scene = world.snapshot(self.w, self.p)['scene']
        self.assertEqual(scene['id'], world.key(*destination))
        self.assertEqual([(u['name'], u['resolved']) for u in scene['units'] if u['id'] == 'threat'],
                         [('resolved destination construct', True)])

    def test_crossing_into_a_sector_can_draw_a_rover(self):
        roamer = dict(name='roving test construct')
        x, y = self.p['pos']
        destination = [x + 1, y]
        with patch('world.combat.roam', return_value=roamer) as roam:
            out, mechanics = world.crossing_result(self.w, self.p, destination)
        self.assertIn('roving test construct', out)
        roam.assert_called_once()
        _, sector, _, chance = roam.call_args.args
        self.assertEqual((sector['x'], sector['y']), tuple(destination))
        self.assertEqual(chance, min(50, self.w['rules']['generation']['hostility'] // 2))
        self.assertIn('body', mechanics)

class SightCache(RoseTest):
    def test_repeated_reads_reuse_sight_until_terrain_changes(self):
        scene._SIGHT_CACHE.clear()
        first = world.snapshot(self.w, self.p)['scene']
        self.assertEqual(len(scene._SIGHT_CACHE), 1)
        self.assertNotIn('_sight', first)
        world.snapshot(self.w, self.p)
        self.assertEqual(len(scene._SIGHT_CACHE), 1, 'The same observer and terrain reuse one entry')
        self.c['scene']['tiles']['2,0']['elevation'] += 1
        world.snapshot(self.w, self.p)
        self.assertEqual(len(scene._SIGHT_CACHE), 2, 'Changed terrain is a new sight entry')

    def test_a_resting_camp_can_draw_a_roving_construct(self):
        camp = world.visit(self.w, self.p['pos'][0] + 1, self.p['pos'][1])
        camp.update(landmark=None, shelter=2, threat=None)
        self.p['pos'] = [camp['x'], camp['y']]
        self.c = world.local(self.w, self.p)
        roamer = dict(name='roving salvage drone')
        with patch('world.combat.roam', return_value=roamer):
            result = self.act('rest')
        self.assertIn('roving salvage drone', result['text'])
        self.assertTrue(world.combat.roam(self.w, camp, world, 100))
        self.assertIsNone(world.combat.roam(self.w, camp, world, 100), 'One unresolved construct at a time')

class TrainingSink(RoseTest):
    def test_experience_buys_a_capped_skill_rating(self):
        intent, error = world.parse('train metallurgy')
        self.assertIsNone(error)
        self.assertEqual(intent, dict(action='train', target='metallurgy'))
        self.p['xp'] = 4
        before = self.p['character']['skills'].get('metallurgy', 0)
        result = world.act(self.w, self.p, intent)
        self.assertIn('proficiency is now', result['text'])
        self.assertEqual(self.p['xp'], 1)
        self.assertEqual(self.p['character']['skills']['metallurgy'], before + 1)
        with self.assertRaisesRegex(ValueError, '3 experience'):
            world.act(self.w, self.p, intent)
        self.p['xp'] = 9
        self.p['character']['skills']['metallurgy'] = 3
        with self.assertRaisesRegex(ValueError, 'maximum'):
            world.act(self.w, self.p, intent)

class ExplorationMemory(RoseTest):
    def test_near_hexes_are_known_and_distant_ones_are_revealed_by_walking(self):
        scene = world.snapshot(self.w, self.p)['scene']
        self.assertTrue(scene['tiles']['3,0']['explored'])
        self.assertFalse(scene['tiles']['6,0']['explored'], 'The outer ring is not yet surveyed')
        self.assertIn('3,0', self.c['scene']['explored'])
        self.p['local']['pos'] = [4, 0]
        scene = world.snapshot(self.w, self.p)['scene']
        self.assertTrue(scene['tiles']['6,0']['explored'], 'Walking reveals the next ring')
        self.assertIn('6,0', self.c['scene']['explored'])

class ActionPreview(RoseTest):
    def test_preview_matches_the_resolver_it_forecasts(self):
        self.battle()
        preview = world.snapshot(self.w, self.p)['scene']['action_preview']['attack']
        self.assertTrue(preview['allowed'])
        self.assertEqual(preview['distance'], 1)
        self.act('attack', '')
        record = self.p['last_check']
        self.assertEqual(preview['bonus'], record['bonus'])
        self.assertEqual(preview['dc'], record['dc'])
        self.assertEqual(preview['chance'], (21 - min(20, max(2, record['dc'] - record['bonus']))) * 5)
        self.assertEqual(preview['damage'], 6 + self.p['character']['attributes']['body'])

    def test_preview_reports_cover_and_blockers_before_commit(self):
        self.p['credentials'] = ['black.dot']
        self.p['loadout'] = ['crystallin']
        self.battle(pos=(3, 0))
        tile = self.c['scene']['tiles']['3,0']
        tile['cover'] = 0
        open_shot = world.snapshot(self.w, self.p)['scene']['action_preview']['shoot']
        tile['cover'] = 2
        covered = world.snapshot(self.w, self.p)['scene']['action_preview']['shoot']
        self.assertEqual(covered['cover'], 2 * self.w['rules']['combat']['cover_bonus'])
        self.assertLess(covered['chance'], open_shot['chance'])
        self.c['scene']['tiles']['1,0'].update(passable=False, opaque=True, elevation=0)
        blocked = world.snapshot(self.w, self.p)['scene']['action_preview']['shoot']
        self.assertFalse(blocked['allowed'])
        self.assertEqual(blocked['blocker']['pos'], [1, 0])
        self.assertIn('line of sight', blocked['reason'])

    def test_facing_turns_position_into_a_flank_or_rear_bonus(self):
        self.battle(pos=(1, 0))
        threat = self.c['threat']
        expected = {3: (0, ''), 5: (1, 'flank +1'), 0: (2, 'rear facing +2')}
        for facing, (bonus, reason) in expected.items():
            threat['facing'] = facing
            preview = world.snapshot(self.w, self.p)['scene']['action_preview']['attack']
            self.assertEqual((preview['facing'], preview['facing_reason']), (bonus, reason))
        self.w['rules']['combat']['facing_bonus'] = 0
        threat['facing'] = 0
        self.assertEqual(world.snapshot(self.w, self.p)['scene']['action_preview']['attack']['facing'], 0)

    def test_construct_faces_the_player_who_starts_the_encounter(self):
        second = world.add_player(self.w, 'Second', 'NanoClad Scout')
        world.snapshot(self.w, self.p)
        world.snapshot(self.w, second)
        self.p['local']['pos'] = [2, 0]
        second['local']['pos'] = [0, 0]
        for pos in ([0, 0], [1, 0], [2, 0]):
            self.c['scene']['tiles'][hx.key(pos)].update(passable=True, opaque=False, elevation=0, cover=0)
        self.c['threat'] = dict(name='test reclamation construct', id='threat', health=60, defense=12,
                                attack=11, damage=7, state='watchful', intent='guarding salvage',
                                lore='Generated test fixture.', resolved=False, local_pos=[1, 0])
        with patch('world.tactical.run_ai'):
            world.act(self.w, second, dict(action='engage', target=''))
        threat = self.c['threat']
        self.assertEqual(threat['facing'], tactical.animations.facing([1, 0], [0, 0]),
                         'The construct faces the initiator, not the first player in the room')
        enc = self.c['scene']['encounter']
        enc.update(order=[second['id'], 'threat', self.p['id']], index=0, current=second['id'])
        enc['ap'][second['id']] = 8
        preview = world.snapshot(self.w, second)['scene']['action_preview']['attack']
        self.assertEqual((preview['facing'], preview['facing_reason']), (0, ''),
                         'The second player opening from the west is not a rear attack')
        world.act(self.w, second, dict(action='attack', target=''))
        self.assertNotIn('rear facing', ' '.join(second['last_check']['reasons']))

    def test_engagement_turns_both_sides_before_the_first_attack(self):
        self.battle(pos=(1, 0))
        threat = self.c['threat']
        self.assertEqual(threat['facing'], tactical.animations.facing(threat['local_pos'], self.p['local']['pos']))
        self.assertEqual(self.p['local']['facing'], tactical.animations.facing(self.p['local']['pos'], threat['local_pos']))
        preview = world.snapshot(self.w, self.p)['scene']['action_preview']['attack']
        self.assertEqual((preview['facing'], preview['facing_reason']), (0, ''), 'The opening attack is not a rear attack')
        self.act('attack', '')
        self.assertNotIn('rear facing', ' '.join(self.p['last_check']['reasons']))

    def test_receipt_records_the_roll_that_settled_an_action(self):
        enc = self.battle()
        self.act('attack', '')
        receipt = enc['receipts'][-1]
        self.assertEqual((receipt['actor'], receipt['action']), ('Beck', 'attack'))
        self.assertIn('D20', receipt['roll'])
        self.assertIn('Transversal', receipt['roll'])

class LineOfSight(RoseTest):
    def flatten(self, start, goal):
        tiles = self.c['scene']['tiles']
        for pos in hx.line(start, goal):
            tiles[hx.key(pos)].update(passable=True, opaque=False, elevation=0)
        return tiles

    def test_ground_far_above_the_line_blocks_sight(self):
        tiles = self.flatten([0, 0], [4, 0])
        self.assertTrue(hx.visible(tiles, [0, 0], [4, 0]))
        tiles['2,0']['elevation'] = hx.SIGHT_RISE
        self.assertFalse(hx.visible(tiles, [0, 0], [4, 0]), 'A rise far above the line hides the far side')
        tiles['2,0']['elevation'] = hx.SIGHT_RISE - 1
        self.assertTrue(hx.visible(tiles, [0, 0], [4, 0]), 'A small rise is seen over')

    def test_reading_names_the_nearest_hex_on_the_line(self):
        tiles = self.flatten([0, 0], [4, 0])
        tiles['1,0']['elevation'] = 2
        tiles['3,0']['elevation'] = 2
        blocker = hx.sight_blocker(tiles, [0, 0], [4, 0])
        self.assertEqual(blocker['pos'], [1, 0], 'The first hex on the line is the one named')
        self.assertFalse(blocker['opaque'])
        tiles['1,0'].update(elevation=0, passable=False, opaque=True, prefab='rock')
        blocker = hx.sight_blocker(tiles, [0, 0], [4, 0])
        self.assertEqual((blocker['pos'], blocker['prefab'], blocker['opaque']), ([1, 0], 'rock', True))
        self.assertIsNone(hx.sight_blocker(tiles, [0, 0], [1, 0]))

    def test_rock_far_below_the_line_is_seen_over(self):
        tiles = self.flatten([0, 0], [4, 0])
        tiles['0,0']['elevation'] = hx.SIGHT_RISE
        tiles['4,0']['elevation'] = hx.SIGHT_RISE
        tiles['2,0'].update(passable=False, opaque=True, elevation=0)
        self.assertTrue(hx.visible(tiles, [0, 0], [4, 0]), 'Rock standing far below the line does not block it')
        tiles['2,0']['elevation'] = 1
        self.assertFalse(hx.visible(tiles, [0, 0], [4, 0]), 'Rock level with the line still blocks it')


class TerrainVariables(RoseTest):
    def test_tactical_terrain_variables_are_bounded_and_defaulted(self):
        for group, name, value in [('combat', 'cover_bonus', 3), ('combat', 'high_ground', -1),
                                   ('combat', 'cover_bonus', '1'), ('combat', 'high_ground', True),
                                   ('combat', 'sight_rise', 0), ('combat', 'sight_rise', 4),
                                   ('combat', 'sight_rise', '2'), ('combat', 'sight_rise', True),
                                   ('combat', 'facing_bonus', 3), ('combat', 'facing_bonus', -1),
                                   ('combat', 'facing_bonus', '1'), ('combat', 'facing_bonus', True)]:
            with self.subTest(name=name, value=value), self.assertRaises(ValueError):
                engine.validate({group: {name: value}})
        rules = engine.validate({'combat': {'cover_bonus': 2, 'high_ground': 0}})
        self.assertEqual((rules['combat']['cover_bonus'], rules['combat']['high_ground']), (2, 0))
        self.assertEqual(engine.validate()['combat']['sight_rise'], 2)
        self.assertEqual(engine.validate({'combat': {'sight_rise': 3}})['combat']['sight_rise'], 3)
        self.assertEqual(engine.validate()['combat']['facing_bonus'], 1)
        self.assertEqual(engine.validate({'combat': {'facing_bonus': 0}})['combat']['facing_bonus'], 0)
        for starter in engine.PROJECTS:
            combat = engine.project(starter)['rules']['combat']
            self.assertEqual((combat['cover_bonus'], combat['high_ground']), (1, 1))
            self.assertEqual((combat['sight_rise'], combat['facing_bonus']), (2, 1))


class PersistenceTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.db = str(Path(self.tmp.name) / 'rose.db')
        server.init_db(self.db)
        server.ACTIVE.clear()
        self.dice = patch('world.secrets.randbelow', return_value=19)
        self.dice.start()
        self.addCleanup(self.dice.stop)
        self.h = server.request(dict(op='create', name='Host', build='NanoClad Scout', seed='save', profile='frontier'))

    def tearDown(self):
        server.DB.close()
        server.ACTIVE.clear()
        self.tmp.cleanup()

    def call(self, op, who=None, **kwargs):
        who = who or self.h
        revision = server.fetch(who['code'])['revision']
        return server.request(dict(**who, op=op, revision=revision, **kwargs))

    def test_rules_scene_and_network_survive_server_restart(self):
        self.call('start')
        self.call('act', intent=dict(action='hex_move', target='1,0'))
        before = self.call('state')
        server.DB.close()
        server.init_db(self.db)
        self.assertEqual(before, self.call('state'))

    def test_invalid_engine_rules_do_not_create_a_world(self):
        count = server.DB.execute('SELECT COUNT(*) FROM worlds').fetchone()[0]
        with self.assertRaises(ValueError):
            server.request(dict(op='create', name='Bad', build='NanoClad Scout', rules={'generation': {'scene_radius': 800}}))
        self.assertEqual(server.DB.execute('SELECT COUNT(*) FROM worlds').fetchone()[0], count)

    def test_failed_action_does_not_commit_partial_state(self):
        self.call('start')
        before = self.call('state')
        with self.assertRaises(ValueError):
            self.call('act', intent=dict(action='structure_repair', target='water'))
        self.assertEqual(before, self.call('state'))

    def test_blueprint_has_rules_and_tiles_without_tokens_or_character_bios(self):
        data = self.call('engine_export')
        text = json.dumps(data)
        self.assertEqual(data['format'], 'Rose-infrastructure-blueprint')
        self.assertEqual(data['profile'], 'frontier')
        self.assertTrue(data['sites'][0]['tiles'])
        self.assertNotIn(self.h['token'], text)
        self.assertNotIn('character', data)

    def test_saved_active_combat_freezes_server_pulses_and_resumes(self):
        self.call('start')
        w = server.fetch(self.h['code'])
        p = w['players'][0]
        world.snapshot(w, p)
        c = world.local(w, p)
        c['threat'] = dict(name='saved construct', id='threat', health=30, defense=12, attack=11,
                           damage=7, state='watchful', intent='guarding', lore='Generated fixture.',
                           resolved=False, local_pos=[1, 0])
        server.save(w)
        self.call('act', text='engage')
        before = self.call('state')
        server.pulse(server.ACTIVE[self.h['code']]['next'] + 1)
        self.assertEqual(before['tick'], self.call('state')['tick'])
        server.DB.close()
        server.init_db(self.db)
        self.assertEqual(before['scene']['combat'], self.call('state')['scene']['combat'])
        self.call('act', text='end turn')

    def _encounter_state(self, w):
        """The saved encounter fields a reload must preserve and a continuation must resolve identically."""
        c = world.local(w, w['players'][0])
        enc, threat = c['scene']['encounter'], c['threat']
        return dict(order=list(enc['order']), index=enc['index'], current=enc['current'],
                    round=enc['round'], participants=list(enc['participants']), humans=list(enc['humans']),
                    ap=dict(enc['ap']), initiative=dict(enc['initiative']), withdrawn=list(enc['withdrawn']),
                    trail=copy.deepcopy(threat.get('trail')), pose_serial=threat.get('pose_serial'),
                    facing=threat.get('facing'),
                    stances={a['id']: (a.get('local_guard'), a.get('local_overwatch'))
                             for a in [*w['players'], *w['actors']] if a['id'] in enc['participants']})

    def _mid_turn_world(self):
        """Two players in one spawn scene, with a live encounter whose saved turn can be placed anywhere."""
        self.call('start')
        self.call('join', name='Guest', build='NanoClad Scout')
        w = server.fetch(self.h['code'])
        host, guest = w['players'][0], w['players'][1]
        world.snapshot(w, host)
        guest['pos'] = host['pos'][:]
        world.snapshot(w, guest)
        c = world.local(w, host)
        tiles = c['scene']['tiles']
        taken = {tuple(pos) for pos in scene.occupied(w, c, guest['id'])} | {tuple(host['local']['pos'])}
        spot = next((pos for pos in sorted(hx.disk(c['scene']['radius']), key=hx.key)
                     if hx.distance(pos, host['local']['pos']) and tiles[hx.key(pos)]['passable']
                     and tuple(pos) not in taken), None)
        self.assertIsNotNone(spot, 'The spawn scene leaves a free hex beside the host')
        guest['local']['pos'] = list(spot)
        c['threat'] = dict(name='mid-turn construct', id='threat', health=40, defense=12, attack=11,
                           damage=7, state='watchful', intent='guarding salvage', lore='Generated fixture.',
                           resolved=False, local_pos=[2, 0], trail=[[3, 0], [2, 0]], pose_serial=5, facing=2)
        world.act(w, host, dict(action='engage', target=''))
        self.assertTrue(tactical.any_active(w), 'The fixture opens one live encounter')
        return w, host, guest, c

    def _reload_encounter(self, w):
        """Save, read the world back from the database, and keep an unserialised copy as the control."""
        server.save(w)
        before = self._encounter_state(w)
        control = copy.deepcopy(w)
        server.DB.close()
        server.init_db(self.db)
        loaded = server.fetch(self.h['code'])
        self.assertEqual(self._encounter_state(loaded), before,
                         'Reload preserves the mid-turn encounter fields')
        return loaded, control, before

    def test_saved_construct_turn_reloads_and_continues_identically(self):
        w, host, guest, c = self._mid_turn_world()
        enc = c['scene']['encounter']
        enc.update(order=['threat', guest['id'], host['id']], index=0, current='threat', round=2)
        enc['ap'] = {'threat': 6, guest['id']: 5, host['id']: 9}
        enc['initiative'] = {'threat': 7, guest['id']: 10, host['id']: 12}
        host['local_guard'], guest['local_guard'] = 2, 1
        c['threat'].update(trail=[[3, 0], [2, 0]], pose_serial=5, facing=2)
        loaded, control, before = self._reload_encounter(w)
        tactical.run_ai(loaded, world.local(loaded, loaded['players'][0]), world)
        tactical.run_ai(control, world.local(control, control['players'][0]), world)
        after = self._encounter_state(loaded)
        self.assertEqual(after, self._encounter_state(control),
                         'A construct turn resumed after reload resolves exactly as the uninterrupted turn')
        self.assertNotEqual(after, before, 'The resumed construct turn is not a no-op')

    def test_saved_guest_turn_reloads_and_continues_identically(self):
        w, host, guest, c = self._mid_turn_world()
        enc = c['scene']['encounter']
        enc.update(order=[guest['id'], 'threat', host['id']], index=0, current=guest['id'], round=3)
        enc['ap'] = {guest['id']: 5, 'threat': 6, host['id']: 8}
        enc['initiative'] = {guest['id']: 12, 'threat': 8, host['id']: 9}
        host['local_guard'], guest['local_guard'] = 2, 1
        c['threat'].update(trail=[[3, 0], [2, 0]], pose_serial=6, facing=1)
        loaded, control, before = self._reload_encounter(w)
        loaded_guest = next(p for p in loaded['players'] if p['id'] == guest['id'])
        control_guest = next(p for p in control['players'] if p['id'] == guest['id'])
        world.act(loaded, loaded_guest, dict(action='end_turn', target=''))
        world.act(control, control_guest, dict(action='end_turn', target=''))
        after = self._encounter_state(loaded)
        self.assertEqual(after, self._encounter_state(control),
                         'A guest turn resumed after reload resolves exactly as the uninterrupted turn')
        self.assertNotEqual(after, before, 'The resumed guest turn is not a no-op')

    def test_reload_settles_two_live_encounters_into_the_earliest_sector(self):
        self.call('start')
        w = server.fetch(self.h['code'])
        host = w['players'][0]
        world.snapshot(w, host)
        here = world.local(w, host)
        here['threat'] = dict(name='saved first construct', id='threat', health=60, defense=12, attack=11,
                              damage=7, state='watchful', intent='guarding', lore='Generated fixture.',
                              resolved=False, local_pos=[1, 0])
        world.act(w, host, dict(action='engage', target=''))
        self.assertTrue(tactical.active(here))
        guest = world.add_player(w, 'Guest', 'NanoClad Scout')
        guest['pos'] = [here['x'] + 1, here['y']]
        world.snapshot(w, guest)
        guest['local']['pos'] = [0, 0]
        second = world.local(w, guest)
        second['threat'] = dict(name='saved second construct', id='threat', health=30, defense=12, attack=11,
                                damage=7, state='engaged', intent='guarding', lore='Generated fixture.',
                                resolved=False, local_pos=[1, 0])
        second['scene']['encounter'] = dict(active=True, round=2, order=[guest['id'], 'threat'], index=0,
                                            current=guest['id'], participants=[guest['id']], humans=[guest['id']],
                                            withdrawn=[], ap={guest['id']: 4, 'threat': 6}, log=[], outcome=None)
        guest['local_guard'] = 2
        guest['local_overwatch'] = True
        server.save(w)
        loaded = server.fetch(self.h['code'])
        kept = loaded['cells'][world.key(here['x'], here['y'])]
        dropped = loaded['cells'][world.key(second['x'], second['y'])]
        guest = next(p for p in loaded['players'] if p['id'] == guest['id'])
        self.assertTrue(tactical.active(kept), 'The earliest sector keeps the live encounter')
        self.assertFalse(tactical.active(dropped), 'The later encounter is set aside')
        self.assertEqual(dropped['scene']['encounter']['outcome'], 'suspended')
        self.assertEqual(dropped['threat']['state'], 'watchful', 'Its construct returns to its ordinary watch')
        self.assertEqual((guest['local_guard'], guest['local_overwatch']), (0, False),
                         "A set-aside encounter releases its participants' stances")
        self.assertEqual(sum(tactical.active(c) for c in loaded['cells'].values()), 1)
        with self.assertRaises(ValueError):
            world.act(loaded, guest, dict(action='engage', target=''))
        tick = loaded['tick']
        tactical.close(loaded, kept, 'truce', world)
        self.assertFalse(tactical.any_active(loaded))
        self.assertEqual(loaded['tick'], tick + 1, 'Closing the kept encounter still advances one cycle')
        world.act(loaded, guest, dict(action='engage', target=''))
        self.assertTrue(tactical.active(dropped), 'The set-aside sector is free to engage once the kept fight closes')
        self.assertEqual(loaded['tick'], tick + 1, 'Engaging does not advance the world clock')

    def test_host_can_advance_a_waiting_guest_turn_without_guest_need_cost(self):
        guest = self.call('join', name='Guest', build='NanoClad Scout')
        self.call('start')
        w = server.fetch(self.h['code'])
        p = w['players'][0]
        world.snapshot(w, p)
        c = world.local(w, p)
        c['threat'] = dict(name='multiplayer construct', id='threat', health=80, defense=12, attack=11,
                           damage=7, state='watchful', intent='guarding', lore='Generated fixture.',
                           resolved=False, local_pos=[2, 0])
        world.act(w, p, dict(action='engage', target=''))
        enc = c['scene']['encounter']
        enc['order'] = [guest['id'], p['id'], 'threat']
        enc.update(current=guest['id'], index=0)
        thirst = w['players'][1]['thirst']
        server.save(w)
        self.call('act', text='end turn')
        self.assertEqual(self.call('state', guest)['me']['thirst'], thirst)
        self.assertEqual(self.call('state')['scene']['combat']['current'], self.h['id'])

    def test_stem_save_is_rejected_without_changing_it(self):
        saved = server.fetch(self.h['code'])
        saved['game'] = 'Stem'
        server.save(saved)
        with self.assertRaises(ValueError):
            self.call('state')
        self.assertIn('Stem', server.DB.execute('SELECT state FROM worlds').fetchone()[0])


if __name__ == '__main__':
    unittest.main()
