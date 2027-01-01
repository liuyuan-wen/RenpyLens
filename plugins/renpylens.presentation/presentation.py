"""Public presentation facts, restricted execution and optional native facade."""
import threading
import json
import uuid
import time
import os
from core import logging as journal
from core.service_clients.settings import SettingsClient
from fonts import embedded_config
from fonts.presentation import OPTIONAL_FONT_ERRORS, attach_store, font_generation, invalidate_default_fonts, ready_default_fonts, resolve_fonts, renderer_font_plan, styled_presentation_units, translation_font_styles, translation_fonts, warm_default_fonts
from fonts.store import FontStore
from renpylens_sdk.font_adaptation import FontPolicy
from renpylens_sdk.embedded import EmbeddedClient
from renpylens_sdk.contracts import ServiceError,call_progress
from renpylens_sdk.standard_ui import TRANSLATIONS

# Source checkouts can load the endpoint probes before the host tracing wave.
_page_trace = getattr(journal, 'page_trace', lambda page: None)
LEASE_RENEW_INTERVAL = 3
LEASE_TIMEOUT = 12
REFRESH_RETRY_ERRORS = ('CANCELLED', 'PLUGIN_STOPPED', 'SERVICE_UNAVAILABLE')
STARTUP_ACTIONS = ('mode', 'font_defaults', 'prepare')


def _default_font_sample(config):
    from core.interface_localization import presentation_labels
    return '\n'.join(text for table in presentation_labels(config, ()).values()
                     for text in table.values() if isinstance(text, str))


def activate(context, host):
    settings = SettingsClient(context)
    font_store = FontStore(policy=FontPolicy.from_context(context))
    unit_plans = {}
    session,live = context.require('session'),context.require('translation.live')
    safety = {'scope':None, 'recovering':False, 'pending':{}, 'early_ready':None,'hook_identity':None,
              'hook_language':None}
    ready_scope = None
    ready_message = None
    ready_engine = None
    ready_game = None
    font_inputs = None
    latest_snapshot = None
    coverage_pending = {}
    delivery_pending = {}
    startup_graph = ''
    mirror_pending = set()
    retired_deliveries = {}
    observed_page = None
    observed_trace = None
    observed_since = 0.0
    lease = None
    lease_probe = None
    render_base = render_high = 0
    mode_order = 0
    choice_lock = threading.Lock()
    user_choice = None
    client = None
    lock = threading.RLock()
    refresh_ready=threading.Event()
    pending_refresh={}
    page_ready=threading.Event()
    pending_page={}
    packed_runtime=''
    last_story=None
    last_page=None
    progress_sent=None

    warmup_lock = threading.Lock()
    cancel_warmup = None

    def warm_fonts(task):
        if task.cancelled:
            return
        try:
            values = dict(settings.values)
            sample = '\n'.join(TRANSLATIONS.get(values['target_lang'], {}).values())
            rows = warm_default_fonts(values, sample)
            if not task.cancelled:
                renderer_font_plan(sample, rows, font_store)
        except ServiceError as error:
            # Cache priming is optional. Report unexpected service failures without
            # taking down the presentation service or its gateway dependents.
            expected = task.cancelled or error.code in (
                *OPTIONAL_FONT_ERRORS, 'CANCELLED', 'STALE_SCOPE', 'RESOURCE_EXPIRED')
            journal.emit('translation','presentation.warmup_skipped',
                         level='DEBUG' if expected else 'WARNING',error_code=error.code)

    def schedule_warmup(*, invalidate=False):
        nonlocal cancel_warmup
        with warmup_lock:
            if cancel_warmup:
                cancel_warmup()
            if invalidate:
                # Cancel before waiting for the candidate cache's in-flight RPC.
                font_store.invalidate_presentation_fonts()
                invalidate_default_fonts()
            cancel_warmup = context.spawn(warm_fonts,name='presentation-font-warmup')

    def selected():
        try:
            state = session.call('snapshot',{})
        except ServiceError as error:
            if error.code in ('SERVICE_UNAVAILABLE','PLUGIN_STOPPED','CANCELLED'):
                return None
            raise
        return {**state['target'],'session_id':state['session_id']} if state['target'] else None

    def launch_inputs():
        game = selected()
        return (game['cache_id'],settings.values.copy()) if game and game['engine']=='renpy' else None
    context.defer(attach_store(font_store,launch_inputs))
    schedule_warmup()

    def preferred(game_id):
        return settings.values['translation_presentation_modes'].get(game_id,'overlay')

    def publish_mode(state, *, expired_lease=None):
        with lock:
            if expired_lease is not None and expired_lease is not lease:
                return
            expired = lease and lease['expired'] and lease['scope']['game_id'] == state['game_id']
        if expired and state['mode'] != 'overlay':
            state = {**state, 'switching':False, 'error':'lease-unconfirmed', 'overlay_fallback':True}
        context.emit('translation.presentation.changed', state)

    def ordinary():
        game = selected()
        game_id = game['cache_id'] if game else ''
        return dict(game_id=game_id,mode='overlay',available=False,preferred_mode=preferred(game_id),
            switching=False,error='',overlay_fallback=False)

    def valid(scope, *, first_graph=''):
        try:
            state = session.call('snapshot',{})
        except ServiceError as error:
            if error.code in ('SERVICE_UNAVAILABLE','PLUGIN_STOPPED','CANCELLED'):
                return False
            raise
        return (state['session_id']==scope['host_session'] and state['target'] is not None
            and state['target']['cache_id']==scope['game_id']
            and (state['graph_id']==scope['graph'] or not scope['graph'] and state['graph_id']==first_graph))

    def check(params):
        if not valid(params['scope']): raise ServiceError('STALE_SCOPE','The game connection changed')

    def cancel_delivery(key, action):
        runtime, graph, identity = key
        journal.emit('translation','presentation.delivery_cancelled',request_id=identity,
                     session_id=runtime,graph_id=graph,action=action,reason='retired_attachment')

    def send(params):
        nonlocal lease,render_high,mode_order
        check(params)
        scope,payload = params['scope'],params['payload']
        with lock:
            attachment = ready_scope
        if payload.get('session_id') != scope['runtime']:
            raise ServiceError('STALE_SCOPE','The game runtime changed')
        if payload.get('action') == 'mode':
            with lock:
                mode_order += 1
                payload = {**payload, 'mode_order': mode_order}
                if payload.get('mode') == 'embedded':
                    safety['scope'] = dict(scope)
                    if scope == ready_scope and ready_message.get('mode_lease'):
                        now = time.monotonic()
                        lease = dict(id=uuid.uuid4().hex,scope=dict(scope),ack=now,
                                     next=now+LEASE_RENEW_INTERVAL,expired=False, confirmed=False)
                        payload = {**payload,'lease_id':lease['id'],'graph_id':scope['graph']}
                elif lease and lease['scope'] == scope:
                    lease = None
        if 'render_order' in payload:
            with lock:
                payload = {**payload,'render_order':render_base+payload['render_order']}
                render_high = max(render_high,payload['render_order'])
        action = payload.get('action')
        with lock:
            independent = scope == ready_scope and ready_message.get('independent_fonts')
        epoch = payload.get('font_generation')
        if epoch is not None:
            current_epoch = font_generation(scope['game_id'], embedded_config(settings.values, scope['game_id']), minimum=epoch)
            with lock:
                if scope == ready_scope and epoch < max(current_epoch, ready_message.get('font_generation',0)) and action != 'cache_sync':
                    journal.emit('translation','presentation.font_generation_retired',level='DEBUG',
                                 action=action,request_id=payload.get('request_id'),sent_generation=epoch,
                                 current_generation=max(current_epoch,ready_message.get('font_generation',0)))
                    raise ServiceError('CANCELLED','Font presentation settings changed')
                if scope==ready_scope:
                    ready_message['font_generation'] = max(ready_message.get('font_generation',0), current_epoch)
        if action in ('apply','prepare','visible_dialogue','visible_choices','font_defaults'):
            payload = dict(payload,graph_id=scope['graph'],
                           layout_policy=embedded_config(settings.values,scope['game_id'])['layout_policy'])
        style_units = action in ('apply','prepare') and payload.get('units') and not independent
        with lock:
            game = ready_game if style_units and scope == ready_scope else None
        if style_units and game is None:
            game = selected()
        if style_units:
            values = embedded_config(settings.values,scope['game_id'])
            scoped_game = game if game and game['cache_id'] == scope['game_id'] else {}
            root = scoped_game.get('content_dir','')
            engine = scoped_game.get('engine','')
            with lock:
                live_units = (latest_snapshot or {}).get('units',[]) if scope==ready_scope else []
            by_node = {(u.get('binding',{}).get('node_id'),u['source']):u['typography'] for u in live_units
                       if u.get('role')=='dialogue' and u.get('typography')}
            units = []
            for unit in payload['units']:
                typography = unit.get('typography') or by_node.get((unit.get('node_id'),unit['source']))
                key = (scope['runtime'],scope['game_id'],engine,values['target_lang'],payload.get('font_generation'),
                       unit.get('translation',''),json.dumps(typography,sort_keys=True))
                with lock:
                    plan = unit_plans.get(key)
                if plan is None:
                    row = dict(unit,typography=typography)
                    try:
                        styled = styled_presentation_units([row],values,font_store,scope['game_id'],root,engine=engine)[0]
                    except ServiceError as error:
                        if error.code not in OPTIONAL_FONT_ERRORS:
                            raise
                        manual = {**values,'font_adaptation':{**values['font_adaptation'],'enabled':False}}
                        styled = styled_presentation_units([row],manual,font_store,scope['game_id'],root,engine=engine)[0]
                    plan = {k:styled[k] for k in ('fallback_fonts','single_face','coverage','font_adapted') if k in styled}
                    if game and game['engine'] in ('rpgmaker_mv','rpgmaker_mz'):
                        browser = renderer_font_plan(key[-2],plan.get('fallback_fonts',[]),font_store,values['layout_policy'])
                        plan.update(fallback_fonts=browser['fonts'],coverage=browser['coverage'],text_layout=browser['text_layout'])
                    with lock:
                        if len(unit_plans)>=256:
                            unit_plans.pop(next(iter(unit_plans)))
                        unit_plans[key] = plan
                units.append({**unit,**plan})
            check(params)
            current = embedded_config(settings.values,scope['game_id'])
            if any(current[field] != values[field] for field in
                   ('target_lang','font_adaptation','font_family','embedded_font_style','layout_policy')):
                raise ServiceError('CANCELLED','Font presentation settings changed')
            with lock:
                if epoch is not None and scope==ready_scope and epoch<ready_message.get('font_generation',0):
                    raise ServiceError('CANCELLED','Font presentation settings changed')
            payload = {**payload,'units':units}
        if independent and action in ('apply', 'prepare', 'visible_dialogue', 'visible_choices'):
            defaults = ready_default_fonts(embedded_config(settings.values, scope['game_id']), scope['game_id'])
            if defaults:
                def with_default(unit):
                    unit = dict(unit)
                    if unit.get('translation') and not unit.get('font_pending') and not unit.get('fallback_fonts'):
                        unit['fallback_fonts'] = defaults
                    if unit.get('speaker'):
                        unit['speaker'] = with_default(unit['speaker'])
                    return unit
                if 'units' in payload:
                    payload = dict(payload, units=[with_default(row) for row in payload['units']])
                else:
                    payload = dict(payload, unit=with_default(payload['unit']))
                    if payload.get('speaker'):
                        payload['speaker'] = with_default(payload['speaker'])
        units = payload.get('units') or ([payload['unit']] if 'unit' in payload else [])
        if action=='apply' and game and game['engine'] not in ('renpy','rpgmaker_mv','rpgmaker_mz'):
            gaps={}
            for unit in units:
                coverage=unit.get('coverage') or (unit.get('single_face') or {}).get('coverage',{})
                if coverage.get('needs_fallback'):
                    gaps[unit['id']]=coverage.get('missing_chars',[])
            if gaps:
                with lock:
                    if len(coverage_pending)>=256:
                        coverage_pending.pop(next(iter(coverage_pending)))
                    coverage_pending[payload['request_id']]=(dict(scope),gaps)
        state_versions = {unit['state_version'] for unit in units if type(unit.get('state_version')) is int}
        if type(payload.get('state_version')) is int:
            state_versions.add(payload['state_version'])
        # Only these commands can carry current-page body or mode receipts.
        trace_id = page_key = None
        delivery = None
        if action in ('mode', 'apply', 'visible_dialogue', 'visible_choices', 'prepare', 'font_defaults'):
            version = next(iter(state_versions)) if len(state_versions) == 1 else None
            native_page = (scope['runtime'], scope['graph'], version)
            body_ids = (frozenset(unit['id'] for unit in units if unit.get('id') and
                                  unit.get('role') in ('dialogue', 'choice') and unit.get('translation'))
                        if action == 'apply' else frozenset())
            with lock:
                if observed_page and observed_page[0] == native_page:
                    page_key, trace_id = observed_page[1], observed_trace
                trace_id = trace_id or _page_trace(native_page) or uuid.uuid4().hex
                # Font planning may have outlived the attachment, including
                # a disconnect/reconnect to the same game and runtime.
                if attachment is not ready_scope or scope != ready_scope:
                    raise ServiceError('CANCELLED','The renderer attachment was retired')
                if len(delivery_pending) >= 256:
                    raise ServiceError('CANCELLED','Too many pending presentation receipts')
                delivery = dict(scope=attachment, page=native_page, action=action, sent=False,
                    page_key=page_key, trace_id=trace_id, started=time.monotonic(),
                    body=bool(body_ids) or (action in ('visible_dialogue', 'visible_choices') and
                                            any(unit.get('translation') for unit in units)),
                    body_ids=body_ids, paint_receipt=bool(payload.get('paint_receipt') and
                        ready_message and ready_message.get('visible_page_revision') == 1))
                delivery_pending[payload['request_id']] = delivery
        transfer = ((scope['runtime'],scope['graph'],payload['request_id']) if action=='cache_sync' else None)
        if transfer:
            with lock:
                if scope != ready_scope:
                    raise ServiceError('CANCELLED','The renderer attachment was retired')
                mirror_pending.add(transfer)
        journal.emit('translation','presentation.send',request_id=payload['request_id'],
            action=payload.get('action'),unit_count=len(units), trace_id=trace_id, page_key=page_key,
            entry_ids=[unit['entry_id'] for unit in units if unit.get('entry_id')],
            dialogue_count=sum(unit.get('role')=='dialogue' for unit in units)
                or int(payload.get('action')=='visible_dialogue' and bool(units)),
            state_versions=sorted(state_versions),display_revision=payload.get('display_revision'),
            session_id=scope['runtime'],graph_id=scope['graph'])
        result = None
        try:
            result = session.call('control',dict(command='presentation',payload=payload))
            return result
        finally:
            # Do not hold the state lock across socket I/O. A reply or
            # disconnect may arrive before the transport call returns.
            with lock:
                sent = bool(result and result[0])
                if transfer and not sent:
                    mirror_pending.discard(transfer)
                if delivery is not None:
                    identity = payload['request_id']
                    if not sent and delivery_pending.get(identity) is delivery:
                        delivery_pending.pop(identity)
                        coverage_pending.pop(identity, None)
                    delivery['sent'] = sent
                    if sent and delivery.get('retired'):
                        cancel_delivery(delivery['retired'], action)

    def restore():
        nonlocal lease,ready_message,mode_order
        with lock: scope = safety['scope']
        if scope is not None and valid(scope):
            identity = uuid.uuid4().hex
            pending = {'scope':dict(scope),'event':threading.Event(),'result':None, 'started':time.monotonic()}
            with lock:
                safety['pending'][identity] = pending
                mode_order += 1
                order = mode_order
                if lease and lease['scope'] == scope:
                    lease = None
            try:
                ok,error = session.call('control',dict(command='presentation',payload=dict(action='mode',mode='overlay',
                    session_id=scope['runtime'],graph_id=scope['graph'],request_id=identity,mode_order=order)))
                if not ok:raise ServiceError('PRESENTATION_FAILED',str(error))
                if not pending['event'].wait(5):
                    raise ServiceError('PRESENTATION_TIMEOUT','The game did not confirm restoration')
                if pending['result'].get('error') or pending['result'].get('mode') != 'overlay':
                    raise ServiceError('PRESENTATION_FAILED','The game did not restore overlay mode')
                with lock:
                    current = order == mode_order
                if current and valid(scope):
                    state = {**client.fallback(),'mode':'overlay','switching':False,'error':'','overlay_fallback':False}
                    client.observe(state)
                    with lock:
                        if scope == ready_scope:
                            ready_message = {**ready_message,'actual_mode':'overlay'}
                            lease = None
                        if scope == safety['scope']:
                            safety['scope'] = None
                    return state
            finally:
                with lock:safety['pending'].pop(identity,None)

    def retire_deliveries(first_graph_scope=None):
        nonlocal startup_graph
        startup_graph = ''
        for runtime, graph, identity in mirror_pending:
            journal.emit('translation','presentation.mirror_cancelled',request_id=identity,
                         session_id=runtime,graph_id=graph,reason='retired_attachment')
        mirror_pending.clear()
        for identity, delivery in list(delivery_pending.items()):
            scope = delivery['scope']
            # Mode is attachment-wide. The first graph can become ready
            # between the startup send and its reply on the same connection.
            if first_graph_scope and delivery['action'] == 'mode' and scope is ready_scope:
                delivery['scope'] = first_graph_scope
                continue
            del delivery_pending[identity]
            key = scope['runtime'],scope['graph'],identity
            retired_deliveries[key] = delivery['page_key']
            delivery['retired'] = key
            if delivery['sent']:
                cancel_delivery(key, delivery['action'])
        while len(retired_deliveries) > 256:
            retired_deliveries.pop(next(iter(retired_deliveries)))

    def attachment_changed(message):
        generation = (ready_message or {}).get('game_extensions_session')
        return generation and message.get('game_extensions_session', generation) != generation

    def matches_hook(scope, hook):
        return hook[:3] == (scope['host_session'], scope['game_id'], scope['runtime'])

    def take_delivery(message):
        nonlocal startup_graph
        request_id = message.get('request_id')
        graph = message.get('graph_id', '')
        with lock:
            delivery = delivery_pending.get(request_id)
            if not delivery or delivery['scope'] is not ready_scope:
                return None
            origin, action = delivery['scope'], delivery['action']
            # Ren'Py results normally omit action. Only the pending command
            # can authorize a startup transition, never an unsolicited result.
            if (message.get('session_id') != origin['runtime'] or message.get('action', action) != action
                    or attachment_changed(message)):
                return None
            if graph == origin['graph']:
                return delivery_pending.pop(request_id)
            if (origin['graph'] or ready_engine != 'renpy' or action not in STARTUP_ACTIONS
                    or not isinstance(graph, str) or not graph):
                return None

        # A result can precede hook_ready. Check the host outside the lock,
        # then bind only receipts: more sends may still use the empty scope.
        if not valid(origin, first_graph=graph):
            return None
        with lock:
            if delivery_pending.get(request_id) is not delivery:
                return None
            hook = safety['hook_identity']
            if hook and not matches_hook(origin, hook):
                return None
            if (startup_graph and graph != startup_graph) or (hook and hook[3] and graph != hook[3]):
                return None
            startup_graph = graph
            return delivery_pending.pop(request_id)

    def receive(params):
        nonlocal packed_runtime,ready_scope,ready_message,ready_engine,ready_game,latest_snapshot,lease,lease_probe
        nonlocal startup_graph
        message = params['message']
        kind = message.get('type')
        replay_scope = None
        if kind == 'bridge_error':
            with lock:
                scope = ready_scope
            if (scope and valid(scope) and (message.get('session_id'),message.get('graph_id',''))
                    == (scope['runtime'],scope['graph'])):
                invalidate(False)
            return
        if kind == 'font_observations':
            return
        if (packed_runtime and message.get('session_id') == packed_runtime
                and kind in ('current','prefetch','branch_prefetch','font_update','reading_snapshot','reading_seen')):
            # Packed presentation consumes resolved pages and presentation
            # packets. Forwarding raw history to the worker holds the current
            # dialog callback behind an unrelated presentation RPC.
            return
        if kind in ('presentation_ready','hook_ready'):
            state=session.call('snapshot',{})
            game=state['target']
            if game and game['engine']=='renpy':
                with lock:
                    identity=(state['session_id'],game['cache_id'],message.get('session_id'),message.get('graph_id'))
                    if kind=='presentation_ready' and (message.get('graph_id')!=state['graph_id']
                            or safety['hook_identity'] and safety['hook_identity'][:3]!=identity[:3]):
                        safety['early_ready']=message
                        return
                    if kind=='hook_ready':
                        if (identity[3] and not startup_graph and ready_scope and not ready_scope['graph']
                                and matches_hook(ready_scope, identity) and not attachment_changed(message)):
                            startup_graph = identity[3]
                        safety['hook_identity']=identity
                        story_scope = message.get('story_scope') or ()
                        safety['hook_language'] = story_scope[1] if len(story_scope) == 4 else None
                        early=safety['early_ready']
                        if (early and early.get('session_id')==message.get('session_id')
                                and early.get('graph_id')==state['graph_id']):
                            safety['early_ready']=None
                            message=early
        if message.get('type') == 'presentation_ready':
            state=session.call('snapshot',{})
            game=state['target']
            if not game or message.get('graph_id','') != state['graph_id']:
                return
            if game['engine']=='renpy':
                if os.path.normcase(os.path.realpath(message.get('game_dir') or '')) != os.path.normcase(os.path.realpath(game['content_dir'])):
                    return
            elif message.get('session_id') != state['session_id']:
                return
            scope=dict(host_session=state['session_id'],game_id=game['cache_id'],graph=state['graph_id'],runtime=message['session_id'])
            message = dict(message,font_generation=font_generation(scope['game_id'],embedded_config(settings.values,scope['game_id'])))
            if (not message.get('font_sample') and (message.get('render_pack') == 1
                    or message.get('independent_fonts') or message.get('styled_fonts'))):
                message['font_sample'] = _default_font_sample(settings.values)
            with lock:
                replaced = ready_scope != scope or attachment_changed(message)
                rebind_lease = not replaced and lease and lease['expired']
                if replaced:
                    replay_scope = scope
                    latest_snapshot = None
                    first_graph = (ready_engine == 'renpy' and ready_scope and not ready_scope['graph']
                                   and scope['graph'] and startup_graph in ('', scope['graph'])
                                   and dict(ready_scope, graph=scope['graph']) == scope
                                   and not attachment_changed(message))
                    retire_deliveries(scope if first_graph else None)
                    lease = None
                    ready_scope = scope
                ready_message,ready_engine = dict(message),game['engine']
                ready_game = game
                if last_page:
                    notify_progress(last_page)
            if game['engine'] in ('rpgmaker_mv', 'rpgmaker_mz') and message.get('control_port'):
                session.call('control',dict(command='renderer_ready_ack',payload=dict(
                    session_id=scope['runtime'],graph_id=scope['graph'],control_port=message['control_port'])))
            if rebind_lease:
                # A fresh Guest witness must establish a new lease even
                # if the engine still reports the previously known mode.
                message['lease_unconfirmed'] = True
                replay_scope = scope
        if message.get('type') in ('presentation_snapshot','presentation_status','presentation_result'):
            with lock:
                if ready_scope and (message.get('session_id'), message.get('graph_id','')) == (ready_scope['runtime'],ready_scope['graph']):
                    if message['type']=='presentation_snapshot' and (
                            not latest_snapshot or message['version'] > latest_snapshot['version']):
                        latest_snapshot = message
                    if message['type']=='presentation_status':
                        ready_message = {**ready_message,**{k:message[k] for k in ('can_write','actual_mode','embedded_plugin') if k in message}}
                        if lease and message.get('reason') == 'lease-expired':
                            lease_probe = dict(ready_scope)
                    if (lease and message['type'] == 'presentation_result'
                            and message.get('request_id') == lease.get('renewal')):
                        if (message.get('mode') == 'embedded' and not message.get('error')
                                and message.get('lease_renewed') is True and message.get('lease_id') == lease['id']):
                            if not lease['expired']:
                                lease['ack'] = time.monotonic()
                            lease.pop('renewal', None)
                            return
                        if message.get('mode') != 'overlay' or message.get('error'):
                            return
                        lease = None
                        message = {**ready_message,'actual_mode':message.get('mode','overlay')}
                        ready_message = message
        if message.get('type') == 'presentation_snapshot':
            failures = [unit.get('render_reason') for unit in message.get('units',[])
                        if unit.get('render_state') == 'unrenderable']
            journal.emit('translation','presentation.snapshot',version=message.get('version'),
                unit_count=len(message.get('units',[])),session_id=message.get('session_id'),
                graph_id=message.get('graph_id'),unrenderable_count=len(failures),
                overflow_count=failures.count('overflow'),missing_glyphs_count=failures.count('missing_glyphs'))
        if message.get('type') == 'presentation_ready':
            packed_runtime=message['session_id'] if message.get('render_pack')==1 else ''
        if message.get('type') == 'presentation_result':
            with lock:
                pending_coverage=coverage_pending.pop(message.get('request_id'),None)
                if (pending_coverage and ready_scope==pending_coverage[0] and
                        (message.get('session_id'),message.get('graph_id',''))==(ready_scope['runtime'],ready_scope['graph'])
                        and 'font_gaps' not in message):
                    message=dict(message,font_gaps=pending_coverage[1])
            delivery = take_delivery(message)
            with lock:
                request_id = message.get('request_id')
                restore_pending = safety['pending'].get(request_id)
                current = observed_page
                retired = (message.get('session_id'),message.get('graph_id',''),request_id)
                mirror_pending.discard(retired)
                is_retired = retired in retired_deliveries
                retired_deliveries.pop(retired,None)
            receipt = 'unverified'
            wait_ms = trace_id = page_key = None
            if delivery:
                wait_ms = round((time.monotonic() - delivery['started']) * 1000, 3)
                trace_id, page_key = delivery['trace_id'], delivery['page_key']
                if delivery['action'] == 'mode' or (not delivery['scope']['graph'] and delivery['action'] in STARTUP_ACTIONS):
                    receipt = delivery['action'] + '_ack'
                elif current and page_key and current != (delivery['page'], page_key):
                    receipt = 'stale_page'
                elif delivery['body'] and not message.get('error'):
                    if message.get('visible_outcome') == 'stale_page':
                        receipt = 'stale_page'
                    elif delivery['action'] == 'visible_dialogue' and message.get('visible_outcome') == 'occluded':
                        receipt = 'body_occluded'
                    elif delivery['action'] in ('visible_dialogue', 'visible_choices') and message.get('visible_accepted') is True:
                        receipt = ('body_painted' if page_key and delivery['paint_receipt'] and
                                   message.get('visible_outcome') == 'rendered' else 'body_delivered')
                    elif delivery['body_ids'] and isinstance(message.get('applied_unit_ids'), list) and any(
                            isinstance(unit_id, str) and unit_id in delivery['body_ids'] for unit_id in message['applied_unit_ids']):
                        receipt = 'body_delivered'
            elif restore_pending and message.get('session_id') == restore_pending['scope']['runtime'] and (
                    message.get('graph_id', '') == restore_pending['scope']['graph']):
                receipt = 'mode_ack'
                trace_id = request_id
                wait_ms = round((time.monotonic() - restore_pending['started']) * 1000, 3)
            elif is_retired:
                receipt = 'stale_page'
            journal.emit('translation','presentation.acknowledged',request_id=message.get('request_id'),
                receipt=receipt, paint_status='verified' if receipt == 'body_painted' else 'unverified',
                page_key=page_key, trace_id=trace_id, wait_ms=wait_ms,
                session_id=message.get('session_id'),graph_id=message.get('graph_id'),
                succeeded=not bool(message.get('error')), applied_unit_ids=message.get('applied_unit_ids'),
                visible_accepted=message.get('visible_accepted'),visible_outcome=message.get('visible_outcome'))
            with lock:pending = safety['pending'].get(message.get('request_id'))
            if (pending and message.get('session_id') == pending['scope']['runtime']
                    and message.get('graph_id') == pending['scope']['graph'] and valid(pending['scope'])):
                pending['result'] = dict(message)
                pending['event'].set()
                return
        try:
            client.notify('receive',dict(message=message))
        except (ServiceError, TimeoutError) as error:
            journal.emit('translation', 'presentation.receive_failed', level='WARNING',
                         kind=message.get('type'), error_code=error.code if isinstance(error, ServiceError) else 'TIMEOUT')
            return
        if replay_scope:
            replay_page(replay_scope)

    def save(params):
        check(params)
        if params['game_id'] != params['scope']['game_id']:
            raise ServiceError('STALE_SCOPE','The selected game changed')
        # Worker recovery and lease traffic may change the actual mode but
        # only an explicit user operation can change a saved preference.
        with lock:
            if user_choice != (params['scope'], params['mode'], client.revision):
                return
        settings.patch(lambda values:{'translation_presentation_modes':{
            **values['translation_presentation_modes'],params['game_id']:params['mode']}},expected_revision=settings.revision)

    def changed(params):
        nonlocal lease,ready_message
        if params['scope']['host_session'] and not valid(params['scope']): return
        state = params['state']
        if hasattr(host,'components'):
            host.components['presentation_fallback'] = dict(game_id=state['game_id'],texts=params.get('fallback_texts',[]),
                page=[params['scope']['runtime'],params['scope']['graph'],params.get('state_version',-1)])
        if client is not None:state = client.public_state(state)
        if state['mode']=='embedded' and not state['error'] and not state['switching']:
            with lock:
                if params['scope']==ready_scope:
                    ready_message={**ready_message,'actual_mode':'embedded'}
                    if lease and lease['scope'] == ready_scope:
                        lease['confirmed'] = True
        if state['mode'] == 'overlay' and not state['overlay_fallback'] and not state['switching']:
            with lock:
                if params['scope'] == safety['scope']:
                    safety['scope'] = None
                    lease = None
                if ready_message and params['scope'] == ready_scope:
                    ready_message = {**ready_message,'actual_mode':'overlay'}
        version = params.get('state_version')
        native_page = (params['scope']['runtime'], params['scope']['graph'], version)
        with lock:
            page_key = observed_page[1] if observed_page and observed_page[0] == native_page else None
            wait_ms = round((time.monotonic() - observed_since) * 1000, 3) if page_key else None
            trace_id = observed_trace if page_key else _page_trace(native_page)
        reason = (state['error'] if state['error'] in (
            'overflow','missing_glyphs','render_failed','page-source-unavailable',
            'control-alignment','link-alignment','ruby-alignment',
            'lease-unconfirmed','guest-unavailable') else 'operation_failed' if state['error'] else '')
        extra = {'error_detail': str(state['error'])[:160]} if reason == 'operation_failed' else {}
        journal.emit('translation','presentation.mode_state',mode=state['mode'],
                     delivery_kind='slot_fallback' if params.get('fallback_texts') else 'mode',
                     page_key=page_key, trace_id=trace_id, wait_ms=wait_ms,
                     available=state['available'],switching=state['switching'],
                     runtime_session=params['scope']['runtime'],has_error=bool(state['error']),
                     overlay_fallback=state['overlay_fallback'],
                     reason=reason, **extra)
        publish_mode(state)

    def interfaces(params):
        check(params)
        if params['game_id'] != params['scope']['game_id']:
            raise ServiceError('STALE_SCOPE','The selected game changed')
        return live.call('interfaces',dict(game_id=params['game_id'],sources=params['sources']))

    def interfaces_typed(params):
        check(params)
        if params['game_id'] != params['scope']['game_id']:
            raise ServiceError('STALE_SCOPE','The selected game changed')
        return live.call('interfaces_typed',dict(game_id=params['game_id'],entries=params['entries'],
                         cached_only=params.get('cached_only',False),visible=params.get('visible',False)),
                         on_progress=call_progress.get())

    def renderer_font_inputs(scope):
        nonlocal font_inputs
        with lock:
            if ready_scope != scope:
                raise ServiceError('STALE_SCOPE','The game renderer changed')
            key = settings.revision, scope['game_id'], ready_engine
            if not font_inputs or font_inputs[0] != key:
                font_inputs = key, embedded_config(settings.values, scope['game_id'])
            return ready_engine, font_inputs[1]

    def fonts(params):
        started=time.perf_counter()
        engine, config = renderer_font_inputs(params['scope'])
        text = params.get('text','')
        if not text and params.get('default_plan'):
            text = _default_font_sample(config)
        prepared = time.perf_counter()
        result=(translation_fonts(text,config,font_store) if engine in ('renpy','yofu')
                else resolve_fonts(text,config['font_family'],config.get('embedded_font_style',''))['fonts'])
        resolved = time.perf_counter()
        if engine in ('rpgmaker_mv','rpgmaker_mz'):
            # Defaults and mirror fonts use this RPC too. A collection path
            # must be extracted just like a styled apply's selected face.
            result=renderer_font_plan(text,result,font_store,config['layout_policy'])['fonts']
        elapsed=round((time.perf_counter()-started)*1000)
        journal.emit('translation','presentation.fonts_resolved',level='INFO' if elapsed>=10 else 'DEBUG',duration_ms=elapsed,
                setup_ms=round((prepared-started)*1000),resolve_ms=round((resolved-prepared)*1000),
                text_length=len(text),font_count=len(result))
        return result

    def font_styles(params):
        _, config = renderer_font_inputs(params['scope'])
        styles = translation_font_styles(config,font_store,params['scope']['game_id'])
        renderer_font_inputs(params['scope'])
        return dict(fonts=styles,target_lang=config['target_lang'])

    def scoped(method, params, payload=None):
        check(params)
        return live.call(method,payload or {})

    def render_cache(params):
        known=params.get('known_revision')
        return scoped('render_cache',params,{'known_revision':known} if known is not None else {})

    context.provide('presentation.host',{
        'selected':lambda _:selected(),'preference':lambda p:preferred(p['game_id']),
        'send':send,'save':save,'changed':changed,'interfaces':interfaces,'interfaces_typed':interfaces_typed,'fonts':fonts,
        'font_styles':font_styles,
        'current':lambda p:scoped('visible_translations',p),
        'page':lambda p:scoped('page_snapshot',p),
        'render_cache':render_cache,
        'current_bound':lambda p:scoped('bound_translations',p),
        'prepared':lambda p:scoped('prepared_translations',p),
        'speakers':lambda p:scoped('speaker_translations',p,dict(items=[
            dict(who=row['source'],character_id=row.get('character_id','')) for row in p['units']]))})
    client = EmbeddedClient.from_context(context,ordinary)
    context.subscribe('session.message',receive)
    def invalidate(restore):
        nonlocal packed_runtime,last_story,last_page,ready_message,ready_scope,latest_snapshot,lease,lease_probe,progress_sent
        nonlocal observed_page, ready_engine, ready_game, font_inputs
        with lock:
            if lease and lease.get('renewal'):
                scope = lease['scope']
                journal.emit('translation','presentation.lease_cancelled',request_id=lease['renewal'],
                             session_id=scope['runtime'],graph_id=scope['graph'],reason='retired_attachment')
            observed_page = None
            retire_deliveries()
            safety['early_ready']=None
            coverage_pending.clear()
            progress_sent=None
            if hasattr(host,'components'):
                host.components.pop('presentation_fallback',None)
            safety['hook_identity']=None
            safety['hook_language']=None
            packed_runtime=''
            last_story=None
            last_page=None
            ready_message=ready_scope=latest_snapshot=lease=lease_probe=None
            ready_game=ready_engine=font_inputs=None
            pending_refresh.clear()
            refresh_ready.clear()
            pending_page.clear()
            page_ready.clear()
        try:
            client.operation('invalidate',restore=restore)
        except ServiceError as error:
            state={**client.fallback(),'switching':False,'overlay_fallback':True,'error':str(error)}
            client.observe(state)
            publish_mode(state)
    context.subscribe('session.invalidating',lambda _:invalidate(True))
    context.subscribe('session.exited',lambda _:invalidate(False))

    def log_page(page, reason, level='DEBUG'):
        if not journal.enabled('translation', level):
            return
        story = page['story']
        units = story['units']
        journal.emit('translation', 'presentation.page_delivery', level=level, reason=reason,
                     runtime_session=story['session_id'], state_version=story['state_version'],
                     display_revision=page['sequence'], entry_ids=[unit.get('entry_id') for unit in units],
                     translated_count=sum(bool(unit['translation']) for unit in units),
                     render_cached_count=sum(bool(unit.get('render_cached')) for unit in units),
                     alignment_count=sum(bool(spans) for spans in page['data'].get('text_alignment', {}).values()))

    def refresh_failed(error, page=None):
        code = error.code if isinstance(error, ServiceError) else 'TIMEOUT'
        level = 'DEBUG' if code in REFRESH_RETRY_ERRORS else 'WARNING'
        if page:
            log_page(page, code, level)
        else:
            journal.emit('translation', 'presentation.refresh_failed', level=level, error_code=code)

    def refresh_inline(params):
        try:
            client.notify('refresh', params)
        except (ServiceError, TimeoutError) as error:
            refresh_failed(error, params.get('page'))

    def notify_progress(page):
        nonlocal progress_sent
        story = page['story']
        progress = page['data'].get('page_progress') or ('waiting' if page['is_partial'] else 'ready')
        if page['data'].get('translation_paused'):
            progress = 'paused'
        key = (story['session_id'],story['graph_id'],story['state_version'],progress)
        with lock:
            if (not ready_message or not ready_message.get('page_feedback') or
                    key[:2]!=(ready_scope['runtime'],ready_scope['graph'])):
                return
            if progress_sent and progress_sent[0][:2]==key[:2] and page['sequence']<=progress_sent[1]:
                return
            changed = not progress_sent or key!=progress_sent[0]
            progress_sent = key,page['sequence']
            if changed:
                queue_refresh({'page_progress':dict(action='page_progress',request_id=uuid.uuid4().hex,
                    session_id=key[0],graph_id=key[1],state_version=key[2],state=progress,
                    display_revision=page['sequence'])})

    def retire_page():
        nonlocal last_story, last_page, observed_page
        with lock:
            last_page = last_story = observed_page = None
            pending_page.clear()
            page_ready.clear()
            pending_refresh.pop('page_progress', None)

    def display_changed(value):
        nonlocal last_story,last_page,observed_page,observed_trace,observed_since
        page = value.get('page')
        if not page:
            if not value.get('is_partial', False):
                if value.get('text') == '':
                    retire_page()
                if not packed_runtime:
                    refresh_inline({})
            return
        story = page['story']
        key = (story['session_id'], story['graph_id'], story['state_version'])
        with lock:
            if last_page and last_page['story']['session_id'] == story['session_id']:
                prior = last_page['story']
                if (last_page['sequence'] > page['sequence'] or prior['graph_id'] == story['graph_id']
                        and prior['state_version'] > story['state_version']):
                    return
            diagnostic = value.get('diagnostic') or {}
            if diagnostic.get('page_key') or not observed_page or observed_page[0] != key:
                observation = (key, diagnostic.get('page_key'))
                if observed_page != observation:
                    observed_page = observation
                    observed_trace = diagnostic.get('trace_id')
                    observed_since = time.monotonic()
            notify_progress(page)
            if packed_runtime:
                projection=(page['game_id'],page['target_lang'],story,page['speaker'],
                            page['data'].get('text_alignment'))
                if last_story == projection:
                    log_page(page, 'duplicate')
                    return
                last_story, last_page = projection, page
                queue_refresh({'page':page})
                log_page(page, 'queued')
                return
            last_page = page
        refresh_inline({'page':page})
    context.subscribe('translation.display',display_changed)
    def texts_changed(payload):
        invalidation = payload.get('invalidate_ui')
        if invalidation:
            game = selected()
            if (not game or game['cache_id'] not in invalidation['game_ids'] or
                    invalidation['target_lang'] is not None and invalidation['target_lang'] != settings.values['target_lang']):
                return
        params={'invalidate_ui':True} if invalidation else {}
        # Whole-game cleanup must not wait for a synchronous embedded refresh
        # (including during startup, before render_pack has been negotiated).
        cleanup = invalidation and journal.context_fields().get('cleanup_id')
        if cleanup:
            retire_page()
        if packed_runtime or cleanup:
            queue_refresh(params)
        else:
            refresh_inline(params)
    context.subscribe('translation.texts',texts_changed)
    def refresh_embedded_fonts(*, reset=False):
        try:
            if reset:
                if client.available:
                    client.operation('reset')
            else:
                client.notify('refresh_fonts')
        except ServiceError as error:
            if error.code not in (*REFRESH_RETRY_ERRORS, 'PRESENTATION_UNAVAILABLE'):
                raise
            journal.emit('translation','presentation.font_refresh_skipped',level='DEBUG',error_code=error.code)

    def resources_changed(event):
        if not event.get('game_id'):
            schedule_warmup(invalidate=True)
        game = selected()
        if game and (not event.get('game_id') or event['game_id']==game['cache_id']):
            values = embedded_config(settings.values,game['cache_id'])
            font_generation(game['cache_id'],values,renew=True)
            refresh_embedded_fonts()
    context.subscribe('fonts.changed',resources_changed)

    def queue_refresh(params):
        with lock:
            if 'page' in params:
                pending_page.clear()
                pending_page.update(params)
                page_ready.set()
                return
            pending_refresh.update(params)
            if not params:
                pending_refresh['_mirror_refresh']=True
            refresh_ready.set()

    def replay_matches(page, scope):
        if not (page and scope and scope == ready_scope and page['game_id'] == scope['game_id']):
            return False
        story = page['story']
        guest_page = max(ready_message.get('state_version', -1), (latest_snapshot or {}).get('state_version', -1))
        identity = (scope['host_session'], scope['game_id'], scope['runtime'], scope['graph'])
        language = safety['hook_language'] if safety['hook_identity'] == identity else None
        return ((story['session_id'], story['graph_id']) == (scope['runtime'], scope['graph'])
                and story['state_version'] >= guest_page and (not language or page['target_lang'] == language))

    def replay_page(scope):
        with lock:
            if replay_matches(last_page, scope):
                queue_refresh({'page':last_page, '_replay_scope':scope})

    def lease_loop(task):
        nonlocal lease_probe
        tick = threading.Event()
        while not task.cancelled:
            now = time.monotonic()
            with lock:
                active = lease
                attachment = ready_scope
                lost = active and not active['expired'] and now - active['ack'] >= LEASE_TIMEOUT
                renew = (active and active['confirmed'] and now >= active['next']
                         and (not active.get('renewal') or lost))
                probe = lease_probe
                lease_probe = None
                if lost:
                    active['expired'] = True
                if renew:
                    active['next'] = now + LEASE_RENEW_INTERVAL
            failure = None
            action = 'lease' if renew and not active['expired'] else 'capabilities'
            try:
                if lost and valid(active['scope']):
                    publish_mode(client.lease_fallback(), expired_lease=active)
                scope = active['scope'] if renew else probe
                if scope and valid(scope):
                    with lock:
                        current = (not task.cancelled and attachment is ready_scope and scope == ready_scope
                                   and active is lease and (not renew or active['confirmed']))
                        request_id = uuid.uuid4().hex
                        if current and action == 'lease':
                            active['renewal'] = request_id
                    if current:
                        ok, _ = session.call('control', dict(command='presentation', payload=dict(action=action,
                            request_id=request_id,
                            graph_id=scope['graph'], session_id=scope['runtime'],
                            **({'lease_id':active['id']} if action == 'lease' else {}))))
                        if not ok and not task.cancelled and valid(scope):
                            failure = 'CONTROL_SEND_FAILED'
            except (ServiceError, TimeoutError) as error:
                failure = error.code if isinstance(error, ServiceError) else 'TIMEOUT'
            if failure:
                # Exit can retire the lease during socket I/O while the
                # session snapshot still contains the previous coordinates.
                with lock:
                    if not task.cancelled and attachment is ready_scope and active is lease:
                        journal.emit('translation','presentation.lease_failed',level='WARNING',
                                     action=action, error_code=failure)
            tick.wait(.1)

    def refresh_loop(task):
        while not task.cancelled:
            if not refresh_ready.wait(.1):
                continue
            with lock:
                params=dict(pending_refresh)
                pending_refresh.clear()
                refresh_ready.clear()
            try:
                mirror=params.pop('_mirror_refresh',False)
                progress=params.pop('page_progress',None)
                with lock:
                    scope = ready_scope
                if progress and scope and valid(scope) and (
                        progress['session_id'],progress['graph_id'])==(scope['runtime'],scope['graph']):
                    session.call('control',dict(command='presentation',payload=progress))
                if params:
                    client.notify('refresh',params)
                if mirror and not params.get('invalidate_ui'):
                    client.notify('refresh',{})
            except (ServiceError, TimeoutError) as error:
                refresh_failed(error)

    def page_loop(task):
        while not task.cancelled:
            if not page_ready.wait(.1):
                continue
            with lock:
                params = dict(pending_page)
                pending_page.clear()
                page_ready.clear()
            page = params.get('page')
            if not page:
                continue
            replay = params.pop('_replay_scope',None)
            # Progress receipts and full mirrors have a separate worker.
            # Neither owns delivery of a validated visible page.
            for attempt in range(2):
                with lock:
                    if last_page is not page or replay and not replay_matches(page, replay):
                        log_page(page, 'superseded')
                        break
                if not client.available:
                    log_page(page, 'provider_unavailable')
                    break
                try:
                    client.notify('refresh',params)
                except (ServiceError, TimeoutError) as error:
                    if not isinstance(error, ServiceError) or error.code not in REFRESH_RETRY_ERRORS:
                        refresh_failed(error, page)
                        break
                    log_page(page, error.code, 'WARNING' if attempt else 'DEBUG')
                    if attempt == 0:
                        page_ready.wait(.05)
                else:
                    log_page(page, 'forwarded')
                    break

    context.spawn(page_loop,name='presentation-visible-page')
    context.spawn(refresh_loop,name='presentation-page-refresh')
    context.spawn(lease_loop,name='presentation-mode-lease')
    def font_settings():
        return {key:settings.values[key] for key in ('target_lang','font_adaptation','font_family')}
    last_fonts = font_settings()
    def settings_changed(fields):
        nonlocal last_fonts
        if not {'target_lang','keep_original_names','font_family','font_adaptation'}.intersection(fields):
            return
        new_fonts = font_settings()
        game_id = (selected() or {}).get('cache_id','')
        previous = embedded_config(last_fonts,game_id)
        current = embedded_config(settings.values,game_id)
        changed_fonts = any(previous[key]!=current[key] for key in ('font_adaptation','font_family','embedded_font_style'))
        last_fonts = new_fonts
        if game_id and (changed_fonts or 'target_lang' in fields):
            # The host establishes the settings generation before asking the
            # worker to redraw. A later send must not advance it again.
            font_generation(game_id, current)
        if changed_fonts or 'target_lang' in fields:
            schedule_warmup()
        if {'target_lang','keep_original_names'}.intersection(fields):
            refresh_embedded_fonts(reset=True)
        elif changed_fonts and {'font_family','font_adaptation'}.intersection(fields):
            refresh_embedded_fonts()
    settings.changed.connect(settings_changed)

    def providers_changed(event):
        nonlocal render_base,lease
        if event['service'] != 'presentation.embedded': return
        if event['providers']:
            with lock:
                scope,ready,snapshot = ready_scope,ready_message,latest_snapshot
                render_base = render_high
            if ready and valid(scope):
                client.notify('receive',dict(message=ready))
                if snapshot and valid(scope):
                    client.notify('receive',dict(message=snapshot))
                if ready.get('mode_lease') and ready.get('can_write') is False:
                    try:
                        session.call('control',dict(command='presentation',payload=dict(action='capabilities',
                            session_id=scope['runtime'],graph_id=scope['graph'],request_id=uuid.uuid4().hex)))
                    except ServiceError as error:
                        if error.code not in ('SERVICE_UNAVAILABLE','PLUGIN_STOPPED','CANCELLED'):
                            raise
            publish_mode(client.snapshot())
            replay_page(scope)
            return
        try:
            client.observe(client.service.call('snapshot',{}))
        except ServiceError as error:
            if error.code not in ('SERVICE_UNAVAILABLE','PLUGIN_STOPPED','CANCELLED'):raise
            if error.code == 'CANCELLED':return
            with lock:
                lease = None
            try:
                state = restore() or client.fallback()
            except ServiceError as restore_error:
                state = {**client.fallback(),'switching':False,'error':'restore-failed','available':False,'overlay_fallback':True}
                client.observe(state)
            publish_mode(state)
            return
        with lock:
            lease = None
            if safety['recovering']:return
            safety['recovering'] = True
        def recover(task):
            try:
                state = client.operation('mode',mode='overlay',remember=False)
                if state is not None:publish_mode(state)
            except ServiceError as error:
                if error.code == 'CANCELLED':return
                if error.code in ('SERVICE_UNAVAILABLE','PLUGIN_STOPPED'):
                    try:restore()
                    except ServiceError as restore_error:error = restore_error
                try:
                    state = client.snapshot()
                except ServiceError as stopped:
                    if stopped.code not in ('SERVICE_UNAVAILABLE','PLUGIN_STOPPED','CANCELLED'):raise
                    if stopped.code == 'CANCELLED':return
                    state = client.fallback()
                if state['mode'] != 'overlay':state = {**state,'error':'restore-failed','available':False}
                publish_mode(state)
            finally:
                with lock:safety['recovering'] = False
        context.spawn(recover,name='presentation-permission-restore')
    context.subscribe('services.providers_changed',providers_changed)
    context.before_stop(lambda:client.operation('invalidate'))
    def close():
        try:
            restore()
        except ServiceError as error:
            client.observe({**client.fallback(),'error':str(error),'available':False,'overlay_fallback':True})
            journal.emit('translation','presentation.restore_failed',level='WARNING',error_code=error.code)
    context.defer(close)

    def snapshot(_):
        with lock:
            expired = lease and lease['expired']
        return client.lease_fallback() if expired else client.snapshot()

    def set_mode(params):
        nonlocal user_choice
        with choice_lock:
            with lock:
                user_choice = (ready_scope, params['mode'], client.revision)
            try:
                return client.operation('mode', mode=params['mode'], remember=True)
            finally:
                with lock:
                    user_choice = None

    context.provide('translation.presentation',{'snapshot':snapshot, 'set_mode':set_mode})
