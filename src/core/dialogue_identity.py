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
            'story_scope','story_key','script_node')
    return deepcopy({key: item[key] for key in keys if key in item})


def context_matches(recorded, current):
    """Allow a known native visit to acquire its previously missing character ID."""
    if len(recorded) != len(current):
        return False
    for before, after in zip(recorded, current):
        left, right = context_line(before), context_line(after)
        if left == right:
            continue
        if (not before.get('id') or before['id'] != after.get('id')
                or left[:3] != right[:3] or left[3] or not right[3]):
            return False
    return True


def rpgmaker_dialogue_site(item):
    location = item.get('location')
    site = location.get('dialogue_site') if isinstance(location, dict) else None
    if (item.get('entry_type', 'dialogue') == 'dialogue' and not item.get('screen_text')
            and not item.get('choice_path') and isinstance(site, str) and site.startswith('rpgmaker-dialogue/v1/')):
        return site
    return ''


def reuse_fingerprint(item, history, config, *, complete=False):
    node = item.get('node_id', '')
    site = rpgmaker_dialogue_site(item)
    if site:
        prefix = []
        boundary = site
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
               config.get('target_lang'), bool(config.get('keep_original_names', True)),
               batch_prompt_cache_key(config.get('batch_prompt', ''))]
    return hashlib.sha256(json.dumps(payload, ensure_ascii=False, sort_keys=True).encode('utf-8')).hexdigest()


def prediction_id(parent, item, history):
    location = item.get('location') or item.get('node_id') or item.get('position')
    payload = [parent, location, item.get('choice_path', []), canonical_line(item),
               [context_line(row) for row in history]]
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
            'speaker':item.get('who') or item.get('speaker', ''),
            'screen_text':bool(item.get('screen_text')),
            'context':[history_row(row) for row in history],
            'context_summary':' / '.join((row.get('who','')+': ' if row.get('who') else '')+context_line(row)[0] for row in history[-2:])[-180:],
            'fingerprint':'' if item.get('story_key') else reuse_fingerprint(item, history, config, complete=complete)}
