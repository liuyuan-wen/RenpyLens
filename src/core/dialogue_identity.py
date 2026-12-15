"""Content identity is independent of engine locations and execution identity."""
from copy import deepcopy
import hashlib
import json
import uuid
from renpylens_sdk.story import canonical_line, context_line
from config import batch_prompt_cache_key


def history_row(item):
    """Copy a line without retaining its own (possibly nested) prefix."""
    keys = ('id', 'what', 'source', 'who', 'speaker', 'character_id', 'display_text',
            'token_values', 'entry_type', 'screen_text', 'node_id', 'location', 'position', 'choice_path', 'typography',
            'render_visit','render_graph','render_context','pack_context',
            'story_scope','story_key','story_context','script_node','history_binding')
    keys += ('content_graph','translation_policy','render_confirmed','route_context','menu_location',
             'prompt_identity','choice_source','menu_id','choice_index')
    return deepcopy({key: item[key] for key in keys if key in item})


def context_matches(recorded, current):
    return reconciled_context(recorded, current) is not None


def reconciled_context(recorded, current):
    """Keep the recorded visits, filling only a missing character ID on the same visit."""
    if len(recorded) != len(current):
        return None
    result = recorded
    for index, (before, after) in enumerate(zip(recorded, current)):
        left, right = context_line(before), context_line(after)
        if left == right:
            continue
        if (not before.get('id') or before['id'] != after.get('id')
                or left[:3] != right[:3] or left[3] or not right[3]):
            return None
        if result is recorded:
            result = list(recorded)
        result[index] = {**before, 'character_id': right[3]}
    return result


def rpgmaker_dialogue_site(item):
    location = item.get('location')
    site = location.get('dialogue_site') if isinstance(location, dict) else None
    if (item.get('entry_type', 'dialogue') == 'dialogue' and not item.get('screen_text')
            and not item.get('choice_path') and isinstance(site, str) and site.startswith('rpgmaker-dialogue/v1/')):
        return site
    return ''


def rpgmaker_message_location(location):
    return isinstance(location, dict) and {'map','event','command','depth'} <= location.keys()


def dialogue_binding(item):
    binding = {'node_id':item['node_id']}
    location = item.get('location')
    if isinstance(location, dict) and 'message_slot' in location:
        binding['location'] = deepcopy(location)
    return binding


def rpgmaker_scope_matches(left, right):
    return all(left.get(key) == right.get(key) for key in
               ('content_graph','translation_policy','route_context','menu_location','prompt_identity','choice_source'))


def rpgmaker_render_binding(item, role):
    """Only publish slots whose owner, invocation and semantic route are known.

    route_context is supplied by the engine's confirmed route, including past
    decisions after an interpreter has cleared its current branch table. A
    source match, an empty branch table or a unique candidate is no proof.
    """
    location = item.get('menu_location') if role == 'choice' else item.get('location')
    if not rpgmaker_message_location(location) or not item.get('route_context'):
        return None
    if any(type(location[key]) is not int or location[key] < 0 for key in ('map','event','command','depth')):
        return None
    site = location.get('dialogue_site', '')
    if not isinstance(site, str) or not site.startswith('rpgmaker-dialogue/v1/'):
        return None
    try:
        chain = json.loads(site[len('rpgmaker-dialogue/v1/'):])
        if not isinstance(chain, list) or len(chain) != location['depth'] + 1:
            return None
        for frame in chain:
            if not isinstance(frame, list) or len(frame) != 3:
                return None
            owner, command, branches = frame
            if (not isinstance(owner,list) or owner[0:1] not in (['map'],['common'])
                    or len(owner) not in ((4,) if owner[0] == 'map' else (2, 3))
                    or any(type(value) is not int or value < 0 for value in owner[1:])
                    or type(command) is not int or command < 0 or not isinstance(branches,list)):
                return None
            if any(not isinstance(branch,list) or len(branch)!=2 or not isinstance(branch[0],str)
                   or type(branch[1]) not in (int,bool) for branch in branches):
                return None
        owner, command, _ = chain[-1]
        if command != location['command'] or (len(owner) != 2 and owner[1] != location['map']):
            return None
        if owner[0] == 'map' and owner[2] != location['event']:
            return None
    except (ValueError, TypeError, IndexError):
        return None
    # Project legacy interpreter snapshots without mutating historical rows.
    # _branch is execution residue. Common events own their entire script.
    if owner[0] == 'common':
        chain = [[['common', owner[-1]], command, []]]
        location = dict(location, map=0, event=0, depth=0)
    else:
        chain = [[frame[0], frame[1], []] for frame in chain]
    location = dict(location, dialogue_site='rpgmaker-dialogue/v1/' +
                    json.dumps(chain, separators=(',', ':')))
    route = item['route_context']
    if not isinstance(route, str) or not route.startswith('rpgmaker-route/v1/'):
        return None
    try:
        decisions = json.loads(route[len('rpgmaker-route/v1/'):])
        if not isinstance(decisions,list) or any(not isinstance(decision,list) or len(decision) < 2 for decision in decisions):
            return None
    except (ValueError,TypeError):
        return None
    if role == 'choice':
        path = item.get('choice_path') or []
        menu = item.get('menu_id') or (path[-1][0] if path and len(path[-1]) == 2 else '')
        index = item.get('choice_index', path[-1][1] if path and len(path[-1]) == 2 else None)
        prompt = item.get('prompt_identity')
        source = item.get('choice_source')
        if (not menu or type(index) is not int or index < 0 or not isinstance(prompt,dict)
                or not isinstance(source,str) or not source or source != item.get('source',item.get('what'))):
            return None
        if prompt != {'kind':'none'}:
            body = rpgmaker_render_binding(dict(prompt,route_context=route), 'dialogue')
            if not body:
                return None
            prompt = dict(prompt, location=body['location'])
        if owner[0] == 'common':
            menu = 'rpgmaker-menu/site/' + location['dialogue_site']
        return dict(menu_id=menu,choice_index=index,menu_location=deepcopy(location),
                    route_context=route,prompt_identity=deepcopy(prompt),choice_source=source,
                    token_values=deepcopy(item.get('token_values') or {}))
    slot = location.get('message_slot')
    if (not isinstance(slot,dict) or not {'kind','source','prefix','who','character_id'} <= slot.keys()
            or not all(isinstance(slot[key],str) for key in ('kind','source','prefix','who','character_id'))
            or slot['kind'] not in ('none','inline','namebox')
            or slot['source'] != item.get('source',item.get('what'))
            or slot['who'] != item.get('speaker',item.get('who',''))
            or slot['character_id'] != item.get('character_id','')):
        return None
    return dict(location=deepcopy(location),route_context=route,
                character_id=slot['character_id'],speaker=slot['who'],
                token_values=deepcopy(item.get('token_values') or {}))


def rpgmaker_reuse_slot(item):
    """Exact compatibility join for pre-canonical RPG Maker fingerprints."""
    role = item.get('entry_type')
    if (role not in ('dialogue', 'choice') or not item.get('content_graph')
            or not item.get('translation_policy') or item.get('screen_text')):
        return None
    binding = rpgmaker_render_binding(item, role)
    if not binding:
        return None
    return (item['content_graph'], item['translation_policy'], role, item['source'],
            item.get('display_text') or item['source'], item.get('speaker', ''), item.get('character_id', ''),
            json.dumps(binding, sort_keys=True))


def reuse_fingerprint(item, history, config, *, complete=False):
    node = item.get('node_id', '')
    site = rpgmaker_dialogue_site(item)
    if site:
        prefix = []
        location = item['location']
        boundary = location if 'message_slot' in location else site
    elif item.get('entry_type') == 'choice' and rpgmaker_message_location(item.get('menu_location')):
        prefix = []
        boundary = [item['menu_location'], item.get('choice_index'), item.get('prompt_identity')]
    elif rpgmaker_message_location(item.get('location')) and item.get('entry_type')=='dialogue':
        prefix = []
        boundary = item['id']
    elif item.get('entry_type') == 'dialogue' and node and node.startswith('rpgmaker-branch/site/'):
        # The bridge binds this immediate branch reply to the actual choice
        # and prompt. Re-entering the menu still records a separate visit.
        prefix = []
        boundary = [node, item.get('location')]
    else:
        window = max(8, int(config.get('history_count', 8)))
        prefix = [context_line(row) for row in history[-window:]]
        boundary = 'window' if len(prefix) == window else 'start' if complete else item['id']
    payload = [canonical_line(item), prefix, boundary, config.get('source_lang'),
               config.get('target_lang'), bool(config.get('keep_original_names', False)),
               batch_prompt_cache_key(config.get('batch_prompt', ''))]
    if item.get('content_graph') or item.get('route_context'):
        payload.append([item.get(key) for key in ('content_graph','translation_policy','route_context',
                                                'menu_location','prompt_identity','choice_source')])
    return hashlib.sha256(json.dumps(payload, ensure_ascii=False, sort_keys=True).encode('utf-8')).hexdigest()


def prediction_id(parent, item, history):
    location = item.get('location') or item.get('node_id') or item.get('position')
    payload = [parent, location, item.get('choice_path', []), canonical_line(item),
               [context_line(row) for row in history]]
    if item.get('content_graph') or item.get('route_context'):
        payload.append([item.get(key) for key in ('content_graph','translation_policy','route_context',
                                                'menu_location','prompt_identity','choice_source')])
    return uuid.uuid5(uuid.NAMESPACE_URL, json.dumps(payload, ensure_ascii=False, sort_keys=True)).hex


def script_entry(item, engine, location):
    """A full scan has script occurrences rather than runtime executions."""
    identity = uuid.uuid5(uuid.NAMESPACE_URL, json.dumps([engine, location], sort_keys=True)).hex
    return {**item, 'id':identity, 'location':location}


def visible_entry_id(game_id, target_lang, graph_id, node_id, speaker, character_id,
                     source, display, values, route, choice_index=None):
    payload = [game_id, target_lang, graph_id, node_id, speaker, character_id,
               source, display, values, route]
    if choice_index is not None:
        payload.append(choice_index)
    return uuid.uuid5(uuid.NAMESPACE_URL, json.dumps(payload, ensure_ascii=True, sort_keys=True)).hex


def cache_item(item, history, config, *, complete=False):
    return {**history_row(item), 'source':item.get('what') or item.get('source', ''),
            **({'_observation_version':item['_observation_version']} if '_observation_version' in item else {}),
            'speaker':item.get('who') or item.get('speaker', ''),
            'screen_text':bool(item.get('screen_text')),
            'context':[history_row(row) for row in history],
            'context_summary':' / '.join((row.get('who','')+': ' if row.get('who') else '')+context_line(row)[0] for row in history[-2:])[-180:],
            'fingerprint':'' if item.get('story_key') else reuse_fingerprint(item, history, config, complete=complete)}
