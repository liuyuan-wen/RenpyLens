"""Public presentation facts, restricted execution and optional native facade."""
import threading
import uuid
import time
from core import logging as journal
from core.service_clients.settings import SettingsClient
from fonts.presentation import fallback_fonts, styled_presentation_units, translation_font_styles, translation_fonts
from fonts.store import FontStore
from renpylens_sdk.font_adaptation import FontPolicy
from renpylens_sdk.embedded import EmbeddedClient
from renpylens_sdk.contracts import ServiceError,call_progress
from renpylens_sdk.standard_ui import TRANSLATIONS


def activate(context, host):
    settings = SettingsClient(context)
    font_store = FontStore(policy=FontPolicy.from_context(context))
    session,live = context.require('session'),context.require('translation.live')
    safety = {'scope':None, 'recovering':False, 'pending':{}, 'early_ready':None}
    client = None
    lock = threading.RLock()
    refresh_ready=threading.Event()
    pending_refresh={}
    packed_runtime=''
    last_story=None

    def warm_fonts(task):
        # Resolve the selected family's metadata and common target glyphs while
        # the application starts, rather than on the first visible label.
        values = settings.values
        if not task.cancelled:
            fallback_fonts(''.join(TRANSLATIONS.get(values['target_lang'],{}).values()),values['font_family'])
    context.spawn(warm_fonts,name='presentation-font-warmup')

    def selected():
        state = session.call('snapshot',{})
        return {**state['target'],'session_id':state['session_id']} if state['target'] else None

    def preferred(game_id):
        return settings.values['translation_presentation_modes'].get(game_id,'overlay')

    def ordinary():
        game = selected()
        game_id = game['cache_id'] if game else ''
        return dict(game_id=game_id,mode='overlay',available=False,preferred_mode=preferred(game_id),
            switching=False,error='',overlay_fallback=False)

    def valid(scope):
        state = session.call('snapshot',{})
        return (state['session_id']==scope['host_session'] and state['target'] is not None
            and state['target']['cache_id']==scope['game_id'] and state['graph_id']==scope['graph'])

    def check(params):
        if not valid(params['scope']): raise ServiceError('STALE_SCOPE','The game connection changed')

    def send(params):
        check(params)
        scope,payload = params['scope'],params['payload']
        if payload.get('session_id') != scope['runtime']:
            raise ServiceError('STALE_SCOPE','The game runtime changed')
        if payload.get('action') == 'mode' and payload.get('mode') == 'embedded':
            # Emergency restoration is an exact-session, idempotent command.
            with lock: safety['scope'] = dict(scope)
        if payload.get('action') == 'apply' and any(unit.get('typography') for unit in payload['units']):
            values = settings.values
            try:
                game = selected()
                units = styled_presentation_units(payload['units'], values, font_store, scope['game_id'],
                    game.get('content_dir', '') if game and game['cache_id'] == scope['game_id'] else '')
            except ServiceError as error:
                if error.code not in ('FONT_ADAPTATION_UNAVAILABLE', 'FEATURE_UNAVAILABLE', 'MEMBERSHIP_REQUIRED',
                                      'SERVICE_UNAVAILABLE', 'PLUGIN_STOPPED'):
                    raise
            else:
                if units is not payload['units']:
                    check(params)
                    if any(settings.values[key] != values[key] for key in ('target_lang', 'font_adaptation', 'font_family')):
                        raise ServiceError('CANCELLED', 'Font presentation settings changed')
                    payload = {**payload, 'units':units}
        units = payload.get('units') or ([payload['unit']] if 'unit' in payload else [])
        state_versions = {unit['state_version'] for unit in units if type(unit.get('state_version')) is int}
        if type(payload.get('state_version')) is int:
            state_versions.add(payload['state_version'])
        journal.emit('translation','presentation.send',request_id=payload['request_id'],
            action=payload.get('action'),unit_count=len(units),
            dialogue_count=sum(unit.get('role')=='dialogue' for unit in units)
                or int(payload.get('action')=='visible_dialogue' and bool(units)),
            state_versions=sorted(state_versions),display_revision=payload.get('display_revision'),
            session_id=scope['runtime'],graph_id=scope['graph'])
        return session.call('control',dict(command='presentation',payload=payload))

    def restore():
        with lock: scope = safety['scope']
        if scope is not None and valid(scope):
            identity = uuid.uuid4().hex
            pending = {'scope':dict(scope),'event':threading.Event(),'result':None}
            with lock:safety['pending'][identity] = pending
            try:
                ok,error = session.call('control',dict(command='presentation',payload=dict(action='mode',mode='overlay',
                    session_id=scope['runtime'],request_id=identity)))
                if not ok:raise ServiceError('PRESENTATION_FAILED',str(error))
                if not pending['event'].wait(5):
                    raise ServiceError('PRESENTATION_TIMEOUT','The game did not confirm restoration')
                if pending['result'].get('error') or pending['result'].get('mode') != 'overlay':
                    raise ServiceError('PRESENTATION_FAILED','The game did not restore overlay mode')
                if valid(scope):
                    state = {**client.fallback(),'mode':'overlay','switching':False,'error':'','overlay_fallback':False}
                    client.observe(state)
                    with lock:safety['scope'] = None
                    return state
            finally:
                with lock:safety['pending'].pop(identity,None)

    def receive(params):
        nonlocal packed_runtime
        message = params['message']
        kind = message.get('type')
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
                    if kind=='presentation_ready' and message.get('graph_id')!=state['graph_id']:
                        safety['early_ready']=message
                        return
                    if kind=='hook_ready':
                        early=safety['early_ready']
                        if (early and early.get('session_id')==message.get('session_id')
                                and early.get('graph_id')==state['graph_id']):
                            safety['early_ready']=None
                            message=early
        if message.get('type') == 'presentation_snapshot':
            journal.emit('translation','presentation.snapshot',version=message.get('version'),
                unit_count=len(message.get('units',[])),session_id=message.get('session_id'),
                graph_id=message.get('graph_id'))
        if message.get('type') == 'presentation_ready' and message.get('render_pack')==1:
            packed_runtime=message.get('session_id','')
        if message.get('type') == 'presentation_result':
            journal.emit('translation','presentation.acknowledged',request_id=message.get('request_id'),
                session_id=message.get('session_id'),graph_id=message.get('graph_id'),
                succeeded=not bool(message.get('error')), applied_unit_ids=message.get('applied_unit_ids'),
                visible_accepted=message.get('visible_accepted'))
            with lock:pending = safety['pending'].get(message.get('request_id'))
            if (pending and message.get('session_id') == pending['scope']['runtime']
                    and message.get('graph_id') == pending['scope']['graph'] and valid(pending['scope'])):
                pending['result'] = dict(message)
                pending['event'].set()
                return
        client.notify('receive',dict(message=message))

    def save(params):
        check(params)
        if params['game_id'] != params['scope']['game_id']:
            raise ServiceError('STALE_SCOPE','The selected game changed')
        settings.patch(lambda values:{'translation_presentation_modes':{
            **values['translation_presentation_modes'],params['game_id']:params['mode']}},expected_revision=settings.revision)

    def changed(params):
        if params['scope']['host_session'] and not valid(params['scope']): return
        state = params['state']
        if client is not None:state = client.public_state(state)
        if state['mode'] == 'overlay':
            with lock:safety['scope'] = None
        context.emit('translation.presentation.changed',state)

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

    def fonts(params):
        started=time.perf_counter()
        check(params)
        game = selected()
        result=(translation_fonts(params['text'],settings.values,font_store) if game and game['engine'] in ('renpy','yofu')
                else fallback_fonts(params['text'],settings.values['font_family']))
        elapsed=round((time.perf_counter()-started)*1000)
        if elapsed>=10:
            journal.emit('translation','presentation.fonts_resolved',duration_ms=elapsed,
                text_length=len(params['text']),font_count=len(result))
        return result

    def font_styles(params):
        check(params)
        config = settings.values
        styles = translation_font_styles(config,font_store,params['scope']['game_id'])
        check(params)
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
        nonlocal packed_runtime,last_story
        with lock:
            safety['early_ready']=None
            packed_runtime=''
            last_story=None
            pending_refresh.clear()
            refresh_ready.clear()
        client.operation('invalidate',restore=restore)
    context.subscribe('session.invalidating',lambda _:invalidate(True))
    context.subscribe('session.exited',lambda _:invalidate(False))
    def display_changed(value):
        nonlocal last_story
        # A partial overlay can contain completed cached choices/body. The
        # frozen story units contain only accepted values, never preview text.
        if value.get('page') or not value.get('is_partial', False):
            params={'page':value['page']} if value.get('page') else {}
            if packed_runtime:
                page=params.get('page')
                if page:
                    projection=(page['game_id'],page['target_lang'],page['story'],page['speaker'])
                    with lock:
                        if last_story==projection:return
                        last_story=projection
                        queue_refresh(params)
            else:
                client.notify('refresh',params)
    context.subscribe('translation.display',display_changed)
    def texts_changed(payload):
        invalidation = payload.get('invalidate_ui')
        if invalidation:
            game = selected()
            if (not game or game['cache_id'] not in invalidation['game_ids'] or
                    invalidation['target_lang'] is not None and invalidation['target_lang'] != settings.values['target_lang']):
                return
        params={'invalidate_ui':True} if invalidation else {}
        if packed_runtime:
            queue_refresh(params)
        else:
            client.notify('refresh',params)
    context.subscribe('translation.texts',texts_changed)
    context.subscribe('fonts.changed',lambda _:client.notify('refresh_fonts'))

    def queue_refresh(params):
        with lock:
            pending_refresh.update(params)
            if not params:
                pending_refresh['_mirror_refresh']=True
            refresh_ready.set()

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
                if params:
                    client.notify('refresh',params)
                if mirror and not params.get('invalidate_ui'):
                    client.notify('refresh',{})
            except ServiceError as error:
                if error.code not in ('CANCELLED','PLUGIN_STOPPED','SERVICE_UNAVAILABLE'):
                    raise

    context.spawn(refresh_loop,name='presentation-page-refresh')
    def settings_changed(fields):
        if {'target_lang','font_family'}.intersection(fields):
            context.spawn(warm_fonts,name='presentation-font-warmup')
        if {'target_lang','keep_original_names'}.intersection(fields):
            if client.available: client.operation('reset')
        elif {'font_family','font_adaptation'}.intersection(fields): client.notify('refresh_fonts')
    settings.changed.connect(settings_changed)

    def providers_changed(event):
        if event['service'] != 'presentation.embedded': return
        if event['providers']:
            context.emit('translation.presentation.changed',client.snapshot())
            return
        try:
            client.observe(client.service.call('snapshot',{}))
        except ServiceError as error:
            if error.code not in ('SERVICE_UNAVAILABLE','PLUGIN_STOPPED','CANCELLED'):raise
            try:
                state = restore() or client.fallback()
            except ServiceError as restore_error:
                state = {**client.fallback(),'switching':False,'error':str(restore_error),'available':False}
                client.observe(state)
            context.emit('translation.presentation.changed',state)
            return
        with lock:
            if safety['recovering']:return
            safety['recovering'] = True
        def recover(task):
            try:
                state = client.operation('mode',mode='overlay',remember=False)
                if state is not None:context.emit('translation.presentation.changed',state)
            except ServiceError as error:
                if error.code in ('SERVICE_UNAVAILABLE','PLUGIN_STOPPED'):
                    try:restore()
                    except ServiceError as restore_error:error = restore_error
                state = client.snapshot()
                if state['mode'] != 'overlay':state = {**state,'error':str(error),'available':False}
                context.emit('translation.presentation.changed',state)
            finally:
                with lock:safety['recovering'] = False
        context.spawn(recover,name='presentation-permission-restore')
    context.subscribe('services.providers_changed',providers_changed)
    context.before_stop(lambda:client.operation('invalidate'))
    context.defer(restore)
    context.provide('translation.presentation',{
        'snapshot':lambda _:client.snapshot(),
        'set_mode':lambda p:client.operation('mode',mode=p['mode'])})
