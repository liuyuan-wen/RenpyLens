# SPDX-License-Identifier: GPL-3.0-only
"""Shared host scheduling for linear and branching lookahead."""
from copy import deepcopy

from renpylens_sdk.story import choice_path, same_position, context_line


def sizes(params):
    scan = max(0, int(params.get('count', 10)))
    return {'batch': min(20, scan), 'lookahead': max(0, 2 * scan - 1)}


def preceding_dialogue(items, history, routes, count):
    snapshots = []
    for target in items:
        path = choice_path(target)
        before = history
        for route in routes:
            compatible = [row for row in route if path[:len(choice_path(row))] == choice_path(row)]
            position = next((index for index, row in enumerate(compatible) if same_position(row, target)), None)
            if position is not None:
                before = [*history, *compatible[:position]]
                break
        snapshots.append(deepcopy(before[-count:]) if count else [])
    return snapshots


def histories(params):
    items, current, linear = params['items'], params['current'], params['linear']
    routes = [current + linear]
    snapshot = params['branches']
    for branch in snapshot.get('branches', ()):
        if params['selected'] is not None and branch['choice_index'] != params['selected']:
            continue
        path = [[snapshot['menu_id'], branch['choice_index']]]
        choice = branch.get('choice')
        selection = [{'what': choice, 'who': '', 'character_id': '', 'entry_type': 'choice',
                      'choice_path': path, 'position': branch['choice_index']}] if choice else []
        routes.append(current + (snapshot.get('linear') or linear) + selection + list(branch.get('items', ())))
    routes.extend(current + [item] for item in items
                  if item.get('entry_type') == 'choice' and not item.get('choice_path'))
    return preceding_dialogue(items, params['history'], routes, params['count'])


def linear_plan(params):
    items = {}
    for row in params['items']:
        if str(row.get('source') or row.get('what') or row.get('display_text') or '').strip():
            items.setdefault(row['id'], row)
    distinct = list(items.values())
    target = sizes(params)['batch']
    cached = set(params['cached'])
    cached_ahead = 0
    for row in distinct:
        if row['id'] not in cached:
            break
        cached_ahead += 1
    window = [row for row in distinct[cached_ahead:] if row['id'] not in cached][:target] if cached_ahead < target else []
    batch = []
    inflight = set(params['inflight'])
    for row in window:
        if row['id'] in inflight:
            break
        batch.append(row)
    capacity = max(0, target - len(distinct))
    if params['menu_id'] and params['branch_menu_id'] != params['menu_id']:
        capacity = 0
    return {'cached_ahead': cached_ahead, 'items': batch, 'branch_capacity': capacity}


def branch_rows(params):
    snapshot = params['snapshot']
    if (params['capacity'] <= 0 or not snapshot or snapshot.get('menu_id') != params['menu_id']
            or snapshot.get('session_id') != params['session_id']):
        return {'choices': [], 'branches': []}
    selected = params['selected']
    branches = [deepcopy(branch) for branch in snapshot.get('branches', [])
                if selected is None or int(branch.get('choice_index', -1)) == selected]
    if not branches:
        return {'choices': [], 'branches': []}
    choices = []
    if selected is None:
        choices = [{'what': branch['choice'], 'who': '', 'character_id': '', 'entry_type': 'choice',
                    'node_id': snapshot['menu_id'],
                    'choice_path': [[snapshot['menu_id'], branch['choice_index']]],
                    'position': branch['choice_index']}
                   for branch in branches if str(branch.get('choice') or '').strip()]
    return {'choices': choices, 'branches': branches}


def branch_plan(params):
    capacity, choices, branches = params['capacity'], params['choices'], params['branches']
    if capacity <= 0:
        return []
    cached = set(params['cached'])
    inflight = set(params['inflight'])
    seen, planned = set(), []
    def reserve(row, blocked=False):
        key = row['id']
        if len(seen) < capacity and key not in seen:
            seen.add(key)
            if not blocked and key not in cached and key not in inflight:
                planned.append(row)
    for row in choices:
        reserve(row)
    choice_count = len(planned)
    # Allocate by depth before grouping for transport. Descendants of a
    # nested menu compete only after the immediate branch prefixes.
    for nested in (False, True):
        routes = [[row for row in branch['items'] if (len(choice_path(row)) > 1) == nested]
                  for branch in branches]
        blocked_paths = set()
        for depth in range(max(map(len, routes), default=0)):
            for route in routes:
                if depth >= len(route) or len(seen) >= capacity:
                    continue
                row = route[depth]
                path = tuple(map(tuple, row.get('choice_path', ())))
                reserve(row, path in blocked_paths)
                if row['id'] in inflight:
                    blocked_paths.add(path)
    return planned[:choice_count] + sorted(planned[choice_count:], key=choice_path)


def plan(params):
    linear = linear_plan(params)
    if linear['branch_capacity']:
        linear['items'].extend(branch_plan({**params, 'capacity': linear['branch_capacity']}))
    distinct = {row['id']: row for row in linear['items']}
    return {'revision': params['revision'], 'cached_ahead': linear['cached_ahead'], 'items': list(distinct.values())}


def groups(params):
    entries, contexts, histories = params['entries'], params['contexts'], params['histories']
    planned = []
    for index, path in enumerate(params['paths']):
        compatible = bool(planned and path == params['paths'][planned[-1][-1]])
        if compatible and (contexts is not None or histories is not None):
            previous = planned[-1][-1]
            entry = entries[previous]
            if contexts is not None:
                preceding = {'source': entry['source'], 'who': entry['character'].get('speaker', ''),
                             'id': entry['id']}
                prior, wanted = contexts[previous], contexts[index]
                if entry['id'] and wanted and entry['id'] == wanted[-1].get('id'):
                    preceding = wanted[-1]
                expected = [*prior, preceding]
                compatible = bool(wanted) and [context_line(row) for row in expected[-len(wanted):]] == [context_line(row) for row in wanted]
                if compatible and entry['id'] and wanted[-1].get('id'):
                    compatible = entry['id'] == wanted[-1]['id']
            else:
                prior, wanted = histories[previous], histories[index]
                expected = [*prior, {'source': entry['source'], 'character': entry['character']}]
                key = lambda row: (row['source'], row['character'].get('speaker', ''), row['character'].get('character_id', ''))
                compatible = bool(wanted) and list(map(key, expected[-len(wanted):])) == list(map(key, wanted))
        if not compatible:
            planned.append([])
        planned[-1].append(index)
    return planned


def first_batch(params):
    capacity = min(sizes(params)['batch'], max(0, 3 - params['occupied'])) if 'occupied' in params else sizes(params)['batch']
    result = []
    for row in params['items']:
        if len(result) >= capacity:
            break
        if row['id'] not in params['excluded'] and row['id'] not in params['cached'] and str(row.get('what') or '').strip():
            result.append(row)
    return result


def menu_key(state, graph, session, menu):
    return [str(graph or state['latest_graph'] or state['graph_id']), str(session or ''), str(menu or '')]


def branch_event(params):
    state, msg = deepcopy(params['state']), params['message']
    session = str(msg.get('session_id') or '')
    graph = str(msg.get('graph_id') or '')
    menu = str(msg.get('node_id') or msg.get('menu_id') or '')
    try:
        version = int(msg.get('state_version', -1))
    except (TypeError, ValueError):
        return {'accepted': False, 'state': state, 'choice': ''}
    if not session or not menu or version < 0 or state['latest_session'] and session != state['latest_session']:
        return {'accepted': False, 'state': state, 'choice': ''}
    same_menu = session == state['session_id'] and menu == state['menu_id'] and (
        not graph or not state['graph_id'] or graph == state['graph_id'])
    if params['operation'] == 'prediction':
        if ((state['latest_graph'] and graph and graph != state['latest_graph'])
                or session == state['latest_session'] and version < state['latest_version']
                or session == state['session_id'] and version < state['version']):
            return {'accepted': False, 'state': state, 'choice': ''}
        if not same_menu:
            state.update(queue=[], selected=None, epoch=state['epoch'] + 1)
        state.update(session_id=session, graph_id=graph, menu_id=menu, version=version)
        key = menu_key(state, graph, session, menu)
        tombstone = next((row['selection'] for row in state['tombstones'] if row['key'] == key), None)
        if tombstone is not None and tombstone[0] >= version:
            state['selected'] = tombstone[1]
        branches = []
        for branch in msg.get('branches', []) or []:
            if not isinstance(branch, dict):
                continue
            try:
                choice = int(branch.get('choice_index'))
            except (TypeError, ValueError):
                continue
            items = []
            for position, raw in enumerate(branch.get('items', []) or []):
                raw = raw if isinstance(raw, dict) else {'what': raw}
                text = str(raw.get('source') or raw.get('what') or raw.get('display_text') or '').strip()
                if not text:
                    continue
                row = {**raw, 'what': text, 'who': raw.get('who', ''),
                       'character_id': str(raw.get('character_id') or ''),
                       'entry_type': str(raw.get('entry_type') or 'dialogue'),
                       'choice_path': list(raw.get('choice_path') or [[menu, choice]]), 'position': position,
                       'display_text': raw.get('display_text') or text,
                       'token_values': deepcopy(raw.get('token_values') or {})}
                for name in ('node_id', 'edge_id'):
                    if raw.get(name):
                        row[name] = str(raw[name])
                items.append(row)
            normalized = dict(choice_index=choice, choice=str(branch.get('choice') or '').strip(),
                              items=items, complete=bool(branch.get('complete', True)))
            for name in ('node_id', 'edge_id'):
                if branch.get(name):
                    normalized[name] = str(branch[name])
            branches.append(normalized)
        state['queue'] = []
        state['snapshot'] = dict(session_id=session, graph_id=graph, state_version=version, menu_id=menu,
                                 linear=list(msg.get('linear', []) or []), branches=branches)
        return {'accepted': True, 'state': state, 'choice': ''}
    try:
        selected = int(msg.get('choice_index'))
    except (TypeError, ValueError):
        return {'accepted': False, 'state': state, 'choice': ''}
    if not (same_menu and version == state['version']) and session == state['latest_session'] and version < state['latest_version']:
        return {'accepted': False, 'state': state, 'choice': ''}
    key = menu_key(state, graph, session, menu)
    tombstone = next((row for row in state['tombstones'] if row['key'] == key), None)
    if tombstone is not None:
        tombstone['selection'] = [version, selected]
    else:
        state['tombstones'].append({'key': key, 'selection': [version, selected]})
    state['tombstones'] = state['tombstones'][-16:]
    choice = str((msg.get('choice_segment') or {}).get('source') or msg.get('choice') or '').strip()
    if not choice and state['snapshot'].get('menu_id') == menu:
        choice = next((row.get('choice', '') for row in state['snapshot'].get('branches', [])
                       if row['choice_index'] == selected), '')
    if session == state['session_id'] and menu == state['menu_id']:
        state['selected'] = selected
        state['queue'] = [row for row in state['queue'] if int(row.get('choice_index', -1)) == selected]
    return {'accepted': True, 'state': state, 'choice': choice}


def route_revision(params):
    state = params['state']
    menus = {row['choice_path'][0][0] for row in params['items'] if row.get('choice_path')}
    if not menus:
        return None
    selections = []
    for menu in sorted(menus):
        key = menu_key(state, state['graph_id'], state['session_id'], menu)
        selected = next((row['selection'] for row in state['tombstones'] if row['key'] == key), None)
        selections.append({'key': key, 'selection': selected})
    return {'epoch': state['epoch'], 'selections': selections}


def invalid_leases(params):
    state = params['state']
    invalid = []
    for row in params['leases']:
        revision = row['revision']
        if revision is None:
            continue
        if revision['epoch'] != state['epoch'] or any(
                next((entry['selection'] for entry in state['tombstones'] if entry['key'] == selection['key']), None)
                != selection['selection'] for selection in revision['selections']):
            invalid.append(row['id'])
    return invalid


def job_relevant(params):
    job, state = params['job'], params['state']
    return (job.get('epoch') == state['epoch'] and job.get('session_id') == state['session_id']
            and (not state['graph_id'] or job.get('graph_id') in ('', state['graph_id']))
            and job.get('menu_id') == state['menu_id']
            and (state['selected'] is None or int(job.get('choice_index', -1)) == state['selected']))


def job_plan(params):
    job = params['job']
    result = {'action': 'skip', 'indices': [], 'owner': '', 'wait_seconds': 0.0}
    if not params['relevant']:
        return result
    if params['foreground_pending']:
        return {**result, 'action': 'wait', 'wait_seconds': .02}
    if any((row['id'] if isinstance(row, dict) else row) not in params['cached_linear']
           for row in job.get('linear', [])) and params['now'] < job.get('linear_deadline', 0):
        return {**result, 'action': 'wait', 'wait_seconds': .05}
    indices = [index for index, row in enumerate(params['items'])
               if row['id'] not in params['cached'] and row['id'] not in params['inflight']]
    if indices:
        return {**result, 'action': 'translate', 'indices': indices,
                'owner': 'branch-prefetch:%s:%s:%s:%s' %
                    (job['session_id'], job['menu_id'], job['choice_index'], job['state_version'])}
    return result


def execution_plan(params):
    indices, waiting = [], []
    for index, row in enumerate(params['items']):
        if row['id'] in params['cached']:
            continue
        meta = params['inflight'].get(row['id'])
        if params['foreground']:
            live = meta and meta.get('stream_running') and (
                params['elapsed'] < 10.0 or params['now'] - meta.get('activity', params['now']) < params['timeout'])
            if live:
                waiting.append(row['id'])
            else:
                indices.append(index)
        elif not meta or (meta.get('owner') == 'prefetch' and meta.get('gen') == params['generation']
                          and not meta.get('stream_running')):
            indices.append(index)
    return dict(revision=params['revision'], action='wait' if waiting else 'claim', indices=indices,
                ids=waiting, seconds=max(0.0, 10.0-params['elapsed']), extend_live=True,
                live_timeout=params['timeout'],
                result_revisions=[route_revision(dict(items=[row],state=params['state'])) for row in params['items']])


def completion(params):
    return bool(params['outcome'] in ('committed', 'cancelled', 'failed', 'empty') and not params['closing']
                and not params['foreground_pending'])
