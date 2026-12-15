"""Keep ordered observations while publishing the latest pending game page."""
from core.packet_queue import DecodedPacket, DispatchItem
import json

_FORECASTS=('prefetch','branch_prefetch')
_REFINEMENTS=('font_update',)


def _current(message):
    segment=message.get('current_segment')
    menu=bool(message.get('menu_active')) and isinstance(message.get('choice_segments'),list)
    return ((isinstance(segment,dict) or menu and segment is None)
        and message.get('type')=='current' and type(message.get('protocol_version')) is int
        and message['protocol_version']>=3
        and bool(message.get('session_id')) and bool(message.get('graph_id'))
        and type(message.get('state_version')) is int and type(message.get('event_seq')) is int
        and (menu or not message.get('menu_active'))
        and not message.get('screen_text') and not (segment or {}).get('screen_text'))


def _scope(message):return message.get('session_id'),message.get('graph_id')


def _decode(item):
    if isinstance(item, DispatchItem):
        return item.packet
    try:
        message = json.loads(item[0].decode('utf-8'))
    except (ValueError, UnicodeError):
        message = None
    return DecodedPacket(message, len(item[0]))


def _replace(item, message, size, visit_sizes=()):
    if isinstance(item, DispatchItem):
        return item._replace(wire=None, packet=DecodedPacket(message, size, visit_sizes))
    return (json.dumps(message, ensure_ascii=False, separators=(',', ':')).encode('utf-8'), *item[1:])


def coalesce_pending(items, *, keep_font_updates=False):
    """Batch real observations in order; publish only the latest page.

    Reverse traversal cannot be proved by the latest (shorter) native prefix.
    Carry the exact earlier snapshots instead of either losing them or replaying
    their UI, character discovery and optional predictions one page at a time.
    """
    if len(items) < 2:
        return list(items), 0
    result=[]
    group=[]
    packets=[]
    budget=512*1024
    maximum=64
    def flush():
        if not group:return
        messages=[packet.message for packet in packets]
        font_updates=sorted(((i,row) for i,row in enumerate(messages) if row.get('type')=='font_update'),
                            key=lambda pair:pair[1]['event_seq'])
        indices=[i for i,message in enumerate(messages) if _current(message)]
        if len(indices)<2:
            result.extend(group);group.clear();packets.clear();return
        last=indices[-1]
        latest=messages[last]
        first=last
        for index in reversed(indices[:-1]):
            prior=messages[index]
            successor=messages[first]
            if (prior.get('menu_active')
                    or _scope(prior)!=_scope(successor) or prior['state_version']>=successor['state_version']
                    or prior['event_seq']>=successor['event_seq']):break
            first=index
        barriers=[i for i in range(last) if messages[i].get('type') in _FORECASTS and
            (_scope(messages[i])!=_scope(latest) or messages[i]['state_version']>latest['state_version'])]
        if barriers:first=max(first,next((i for i in indices if i>barriers[-1]),last))
        if first==last:
            result.extend(group);group.clear();packets.clear();return
        # Current and lookahead use independent sockets. A forecast of the
        # latest page may arrive first; observe the older actual visits before
        # it advances the event tracker, then restore that page's lookahead.
        deferred_forecasts={i for i in range(last) if messages[i].get('type') in _FORECASTS
            and _scope(messages[i])==_scope(latest) and messages[i]['state_version']==latest['state_version']}
        observations=[];merged_fonts=set()
        for index in indices:
            if index<first:continue
            message=dict(messages[index])
            packet=packets[index]
            prior=message.pop('_queued_currents', ())
            sizes=packet.visit_sizes
            if prior and not sizes:
                # Byte-oriented callers may feed serialized batches back in.
                prior_sizes=tuple(len(json.dumps(row, ensure_ascii=False).encode('utf-8')) for row in prior)
                sizes=(*prior_sizes, max(1, packet.size-sum(prior_sizes)))
            observations.extend((row, size, group[index]) for row, size in zip(prior, sizes))
            cost=sizes[-1] if sizes else packet.size
            message.pop('_display_suppressed',None)
            # Runtime font completion is a refinement of this exact page,
            # not a navigation boundary. Retain it in the observed snapshot.
            for offset,update in font_updates:
                segment=message.get('current_segment') or {}
                if (_scope(update)!=_scope(message)
                        or update['state_version']!=message['state_version']
                        or update.get('node_id','')!=message.get('node_id','')
                        or update.get('who','')!=(message.get('who') or segment.get('who') or '')
                        or update.get('what','')!=(message.get('what') or segment.get('display_text') or segment.get('source') or '')
                        or update['event_seq']<=message['event_seq']):continue
                pairs=[(None,message.get('current_segment'),update.get('current_segment'))]
                pairs.extend((i, segment, refined) for i,(segment,refined) in enumerate(
                    zip(message.get('choice_segments') or [],update.get('choice_segments') or [])))
                matched=False
                for choice,segment,refined in pairs:
                    if (isinstance(segment,dict) and isinstance(refined,dict)
                            and segment.get('source')==refined.get('source')
                            and segment.get('display_text',segment.get('source'))==refined.get('display_text',refined.get('source'))
                            and 'typography' in refined):
                        replacement={**segment, 'typography':refined['typography']}
                        if choice is None:
                            message['current_segment']=replacement
                        else:
                            if message['choice_segments'] is messages[index]['choice_segments']:
                                message['choice_segments']=list(message['choice_segments'])
                            message['choice_segments'][choice]=replacement
                        matched=True
                if matched:
                    merged_fonts.add(offset)
                    cost+=packets[offset].size
            observations.append((message,cost,group[index]))
        chunks=[];chunk=[];size=0
        for observation in observations:
            cost=observation[1]
            if chunk and (len(chunk)>=maximum or size+cost>budget):
                chunks.append(chunk);chunk=[];size=0
            chunk.append(observation);size+=cost
        if chunk:chunks.append(chunk)
        replacements=[]
        for index,chunk in enumerate(chunks):
            message=dict(chunk[-1][0])
            sizes=tuple(row[1] for row in chunk)
            if len(chunk)>1:message['_queued_currents']=[row[0] for row in chunk[:-1]]
            if index<len(chunks)-1 or latest.get('_display_suppressed'):
                message['_display_suppressed']=True
            replacements.append(_replace(chunk[-1][2], message, sum(sizes), sizes))
        for index,item in enumerate(group):
            message=messages[index]
            if index in merged_fonts and not keep_font_updates:continue
            if index==first:
                result.extend(replacements)
                result.extend(group[i] for i in sorted(deferred_forecasts))
            if index in deferred_forecasts:continue
            if first<=index<=last and message.get('type')=='current':continue
            # Forecasts contain no visited facts. Even a leading forecast from
            # the previously processed page is obsolete once a newer page is queued.
            if (index<=last and message.get('type') in _FORECASTS and _scope(message)==_scope(latest)
                    and message['state_version']<latest['state_version']):continue
            result.append(item)
        group.clear()
        packets.clear()
    for item in items:
        packet=_decode(item)
        message=packet.message
        if isinstance(message,dict) and (_current(message) or message.get('type') in (*_FORECASTS,*_REFINEMENTS)
                and type(message.get('state_version')) is int and type(message.get('event_seq')) is int
                and all(_scope(message))):
            group.append(item)
            packets.append(packet)
        else:
            flush();result.append(item)
    flush()
    return result,len(items)-len(result)


def batch_reading_packets(items):
    """Combine consecutive chunks without crossing a snapshot or lifecycle barrier."""
    result = []
    for item in items:
        packet = _decode(item)
        message = packet.message
        if not isinstance(message, dict) or not isinstance(message.get('revision'), str) or not message['revision']:
            result.append((None, None, item, packet.size))
            continue
        kind = message.get('type')
        if kind == 'reading_catalog' and isinstance(message.get('items'), list):
            field, values = 'items', message['items']
        elif (kind == 'reading_seen' and isinstance(message.get('block_id'), str) and message['block_id']
                and (message.get('block_ids') is None or isinstance(message['block_ids'], list)
                     and all(isinstance(value, str) for value in message['block_ids']))):
            field, values = 'block_ids', message.get('block_ids') or [message['block_id']]
        else:
            result.append((None, None, item, packet.size))
            continue
        key = (kind, *_scope(message), message['revision'], message.get('snapshot_order', 0), item[3])
        if result and result[-1][0] == key:
            result[-1][3] += packet.size
            result[-1][1][field].extend(values)
        else:
            result.append([key, {**message, field: list(values)}, item, packet.size])
    selected = [_replace(item, message, size) if message else item for _, message, item, size in result]
    return selected, len(items) - len(selected)
