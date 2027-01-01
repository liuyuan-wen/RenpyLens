"""Font management through scoped public services and the native Qt worker."""
from collections import OrderedDict, deque
from itertools import chain
import os
import threading
import time
import uuid
from urllib.parse import unquote
from fonts.store import FONT_CHUNK_ENCODED_BYTES, FontResourceError, FontStore, FontTransfer, catalog, digest, language
from core import logging as journal
from fonts import embedded_config, game_layout_policy, overlay_choice
from fonts.presentation import OPTIONAL_FONT_ERRORS, observed_font, system_fonts, select_single_face
from fonts.store import prepared_faces, required_characters
from renpylens_sdk.contracts import ServiceError
from core.service_clients.settings import SettingsClient
from renpylens_sdk.font_adaptation import FontPolicy
from fonts.plans import FontPlanService


_TRANSFER_TIMEOUT = 30.0
_MAX_ATTEMPTS = 2
_MAX_TRANSFERS = 2
_MAX_QUEUED = 64
_MAX_OBSERVED = 1024
_OBSERVATIONS = ('current', 'branch_prefetch', 'font_update', 'font_observations', 'presentation_snapshot')


def _segments(message):
    kind = message['type']
    if kind == 'presentation_snapshot':
        return iter(message.get('units', ()))
    if kind == 'font_observations':
        return iter(({'typography': {'font_group': message.get('fonts', ())}},))
    return chain((message.get('current_segment') or {},), message.get('choice_segments') or (),
                 message.get('prefetch') or (), message.get('linear') or (),
                 (item for branch in message.get('branches', ()) for item in branch.get('items', ())))


def _style_key(segment, who):
    typography = segment.get('typography') or {}
    def style(font):
        if not isinstance(font, dict) or not isinstance(font.get('id'), str) or not font['id']:
            return ()
        return tuple(value if isinstance(value, (str, int, float, bool)) else None
                     for value in (font.get(field) for field in (
                         'id', 'name', 'family', 'style', 'weight', 'face', 'file', 'resource', 'symbol_map')))
    body, speaker = style(typography.get('font')), style(typography.get('speaker_font'))
    spans = tuple(dict.fromkeys(style(span.get('font')) for span in typography.get('spans', ())))
    group = tuple(filter(None, map(style, typography.get('font_group', ()))))
    if body or speaker or any(spans) or group:
        return (body, speaker, spans, group, bool(segment.get('display_text') or segment.get('source')),
                bool(segment.get('who') or who))
    return None


def activate(context, host):
    settings = SettingsClient(context)
    overlay = context.require('overlay')
    session = context.require('session')
    policy = FontPolicy.from_context(context)
    store = FontStore(policy=policy)
    def overlay_config():
        values = settings.values
        adaptation = values.get('font_adaptation',{})
        choice = overlay_choice(values)
        return {**values,'font_family':choice or values.get('font_family',''),
                'font_adaptation':{'enabled':choice is None,'overrides':{
                    locale:rows for locale,rows in adaptation.get('overrides',{}).items() if not locale.startswith('@')}}}
    class PreparedFontPlans(FontPlanService):
        def ready(self):
            return prepared_faces(self.store)

    plans = PreparedFontPlans(policy,store,overlay_config,lambda:session.call('snapshot',{}))
    jobs, pending = {}, {}
    waiting, requested, observed = OrderedDict(), OrderedDict(), OrderedDict()
    work = deque()
    clearing = set()
    worker = None
    worker_stopped = False
    observing = False
    engine_states = {}
    connection = None
    connected_game = None
    transfer_protocol = None
    connection_stopped = threading.Event()
    lock = threading.RLock()
    wake = threading.Condition(lock)

    def send_control(command, payload, scope, *, observation=None):
        # Ren'Py owns its wire session ID. Keep it bound to the host session
        # that accepted the handshake, including queued control commands.
        state = session.call('snapshot',{})
        with lock:
            if (connection != scope or state['session_id'] != scope[0]
                    or observation is not None and observation.is_set()):
                return False
        result = session.call('control',{'command':command,'payload':dict(payload,session_id=scope[1])})
        return result is None or result[0]

    def changed(game_id='', *, observation=False, presentation=True):
        # A draw receipt updates the workbench. Invalidating renderer faces for
        # the same receipt would send another apply and produce another receipt.
        if not observation and presentation:
            context.emit('fonts.changed',{'game_id':game_id})
        if host.publish:
            host.publish('fonts',{'game_id':game_id})
        if not observation and overlay.providers():
            overlay.call('notify',{'method':'fonts.invalidate','params':{}})

    def directory(_):
        from fonts.presentation import directory_aliases, installed_paths, registered_font_paths, refresh_directory
        from i18n import resolve_locale
        config = settings.service.call('settings.get')['values']
        library = config.get('plugins',{}).get('renpylens.fonts',{})
        if store.sync_imports(library.get('local_files', [])):
            refresh_directory()
            changed()
        installed_paths.cache_clear()
        registered_font_paths.cache_clear()
        return directory_aliases(store, resolve_locale(config.get('ui_language','auto')))

    def native(method, params):
        family = params.get('family', '')
        if method == 'fonts.check' and family.startswith('import:') and '#' not in family:
            # Validate file-level identities before a face is registered.
            try:
                with store.prepare_import(unquote(family.removeprefix('import:'))) as faces:
                    chars = required_characters(params['target_lang'])
                    selected = select_single_face(chars, [dict(row, face=0) for row in faces.values()])
                    missing = selected['coverage']['missing_chars']
            except FontResourceError as error:
                raise ServiceError('INVALID_VALUE', str(error)) from error
            return dict(available=True,required=len(chars),missing=len(missing),
                        examples=''.join(missing[:24]),combined_missing=len(missing),ready=not missing)
        def command(values):
            overlay.call('ensure',{})
            return overlay.call('command',{'method':method,'params':values})
        if method == 'fonts.preview' and not params.get('family') and not params.get('original'):
            target = params['target_lang']
            config = embedded_config({**settings.values,'target_lang':target},params.get('game_id',''))
            choices = config['font_adaptation']['overrides'][language(target)['id']]
            params = {**params,**choices.get(params.get('category','sans'),{})}
        try:
            if not policy.available:
                raise ServiceError('FONT_ADAPTATION_UNAVAILABLE','Font adaptation is unavailable')
            return command(params)
        except ServiceError as error:
            if not params.get('family') or error.code not in OPTIONAL_FONT_ERRORS:
                raise
        if method == 'fonts.preview':
            return command(dict(params,local_only=True))
        chars = required_characters(params['target_lang'])
        faces = system_fonts(params['family'],params.get('style',''))
        selected = select_single_face(chars,faces[:1])
        missing = (selected['coverage']['missing_chars'] if selected else sorted(set(chars)))
        return dict(available=bool(selected),required=len(chars),missing=len(missing),
                    examples=''.join(missing[:24]),combined_missing=len(missing),ready=not missing)

    def read(params):
        return store.presets(params['target_lang'])

    def download(params):
        row = language(params['target_lang'])
        category = params.get('category','')
        identities = policy.call('resources',dict(catalog=catalog(),operation='download',
            target_lang=params['target_lang'],category=category))
        with lock:
            existing = next((key for key,value in jobs.items() if value['language']==row['id']
                             and value['category']==category and value['state'] in ('downloading','verifying','preparing')),None)
            if existing:
                return {'id':existing}
            identity, cancel = uuid.uuid4().hex, threading.Event()
            jobs[identity] = {'id':identity,'language':row['id'],'category':category,'state':'downloading',
                              'asset':'','done':0,'total':0,'error':'','cancellation':cancel}
        def progress(stage, asset, done, total):
            with lock:
                if not cancel.is_set():
                    jobs[identity].update(state=stage,asset=asset,done=done,total=total)
        def run(task):
            try:
                class Cancellation:
                    def is_set(self):
                        return cancel.is_set() or task.cancelled
                weights = {}
                for kind, preset in row['presets'].items():
                    if category and kind != category:
                        continue
                    for asset in preset['assets']:
                        weights.setdefault(asset, set()).add(preset['weight'])
                state, error = store.download_task(identities,Cancellation(),progress,weights=weights,on_ready=changed)
            except InterruptedError:
                state, error = 'cancelled',''
            except Exception as failure:
                state, error = 'failed',str(failure)
            with lock:
                jobs[identity].update(state='cancelled' if cancel.is_set() else state,error=error)
            changed()
        context.spawn(run)
        return {'id':identity}

    def status(_):
        with lock:
            return [{key:value for key,value in row.items() if key!='cancellation'} for row in jobs.values()]

    def cancel(params):
        with lock:
            row = jobs.get(params['id'])
            if row and row['state'] in ('downloading','verifying','preparing'):
                row['cancellation'].set()
                row['state'] = 'cancelled'

    def correct(params):
        row = store.correct(params['game_id'],params['id'],params['category'])
        changed(params['game_id'])
        return row

    def finish_transfer(identity, transfer, game_id, observation, reason='', *, presentation=False):
        with lock:
            if observation.is_set() or pending.get(identity) is not transfer:
                return
            pending.pop(identity)
            if not reason:
                requested[identity] = None
                if len(requested) > _MAX_OBSERVED:
                    requested.popitem(last=False)
            elif reason in ('font-transfer-timeout', 'font-request-failed') and transfer.attempt < _MAX_ATTEMPTS:
                waiting[identity] = transfer.attempt + 1
                waiting.move_to_end(identity, last=False)
        transfer.clear()
        if reason:
            store.observation_state(game_id, identity, 'failed', reason, valid=lambda:not observation.is_set())
            journal.emit('game', 'fonts.resource_failed', level='WARNING', game_id=game_id,
                         resource_id=identity, reason=reason, attempt=transfer.attempt)
        if not observation.is_set():
            changed(game_id, observation=bool(reason), presentation=presentation)

    def start_transfers():
        while True:
            with lock:
                if not waiting or len(pending) >= _MAX_TRANSFERS or not connection:
                    return
                scope, game_id, observation = connection, connected_game['cache_id'], connection_stopped
                identity, attempt = waiting.popitem(last=False)
                transfer = FontTransfer(uuid.uuid4().hex if transfer_protocol else '',
                                        time.monotonic() + _TRANSFER_TIMEOUT, attempt)
                pending[identity] = transfer
            payload = {'ids': [identity]}
            if transfer.transfer_id:
                payload['transfer_id'] = transfer.transfer_id
            if send_control('font_resources', payload, scope, observation=observation):
                if not observation.is_set():
                    changed(game_id, observation=True)
            else:
                finish_transfer(identity, transfer, game_id, observation, 'font-request-failed')

    def receive_resource(message, game, observation):
        identity = message.get('id', '')
        with lock:
            transfer = pending.get(identity)
            if (transfer is None or observation.is_set()
                    or message.get('transfer_id', '') != transfer.transfer_id):
                return
        game_id = game['cache_id']
        reason = ''
        presentation = False

        def mark_presentation_changed():
            nonlocal presentation
            presentation = True

        try:
            if time.monotonic() >= transfer.deadline:
                raise FontResourceError('font-transfer-timeout')
            if message.get('error'):
                raise FontResourceError(message['error'] if message['error'] in (
                    'font-resource-unavailable', 'font-resource-too-large', 'invalid-font-chunk')
                    else 'font-resource-unavailable')
            joined = transfer.add(message)
            if joined is None:
                return
            journal.emit('game','fonts.resource_received',game_id=game_id,byte_count=len(joined))
            if game['engine'] == 'godot' and identity != f'godot:font:{digest(joined)}:{transfer.face}':
                raise FontResourceError('font-digest-mismatch')
            if not store.ingest(game_id,identity,joined,transfer.face,valid=lambda:not observation.is_set(),
                                presentation_changed=mark_presentation_changed):
                raise FontResourceError('font-record-unavailable')
        except FontResourceError as error:
            reason = error.code
        except Exception as error:
            if not observation.is_set():
                journal.exception('game', 'fonts.ingest_failed', error, game_id=game_id)
                reason = 'font-ingest-failed'
        finish_transfer(identity, transfer, game_id, observation, reason, presentation=presentation)

    def observe_packet(message, segments, observation):
        nonlocal connection, connected_game, transfer_protocol
        kind, wire = message['type'], message.get('session_id', '')
        if kind in ('hook_ready', 'runtime_ready'):
            state = session.call('snapshot', {})
            game = state.get('target')
            if not game or not wire:
                return
            if kind == 'hook_ready':
                if game['engine'] == 'renpy':
                    actual = message.get('game_dir')
                    if not actual or os.path.normcase(os.path.realpath(actual)) != os.path.normcase(os.path.realpath(game['content_dir'])):
                        return
                elif wire != state['session_id']:
                    return
            with lock:
                if observation.is_set():
                    return
                if kind == 'hook_ready':
                    scope = state['session_id'], wire
                    if connection and (connection != scope or connected_game['cache_id'] != game['cache_id']):
                        reset_observations()
                    connection, connected_game = scope, game
                    transfer_protocol = message.get('font_transfer_protocol') == 1
                elif (state['session_id'], wire) != connection:
                    return
            configure(immediate=True)
            return
        with lock:
            scope, game = connection, connected_game
        if not scope or scope[1] != wire or observation.is_set():
            return
        if kind == 'font_resource':
            receive_resource(message, game, observation)
            return
        if not enabled():
            return
        game_id = game['cache_id']
        valid = lambda: not observation.is_set()
        saw_change = False
        if kind == 'presentation_snapshot':
            units = message.get('units', ())
            rendered = {}
            priorities = {'rendered':1, 'pending':2, 'unrenderable':3}
            for unit in units:
                font_id = ((unit.get('typography') or {}).get('font') or {}).get('id')
                receipt = unit.get('render_state')
                if font_id and priorities.get(receipt,0) > priorities.get(rendered.get(font_id,('',))[0],0):
                    rendered[font_id] = (receipt, unit.get('render_reason',''))
            with lock:
                if valid() and rendered != engine_states.get(game_id,{}):
                    engine_states[game_id] = rendered
                    saw_change = True

        def mark_changed():
            nonlocal saw_change
            saw_change = True

        missing = {}
        prepared = []
        for segment in segments:
            typography = segment['typography']
            if kind not in ('font_observations', 'presentation_snapshot') and len(prepared) < 4 and typography not in prepared:
                prepared.append(typography)
            resource_ids = set()
            if game['engine'] != 'renpy':
                for key in ('font', 'speaker_font'):
                    reference = typography.get(key) or {}
                    if (game['engine'] == 'godot' and reference.get('resource')
                            and reference.get('id', '').startswith('godot:font:')):
                        resource_ids.add(reference['id'])
                observed_fonts = {key:observed_font(typography.get(key), game.get('content_dir', ''))
                                  for key in ('font', 'speaker_font')}
                if not any(observed_fonts.values()) and not typography.get('font_group') and not typography.get('spans'):
                    continue
                typography = {**typography, **observed_fonts}
            for identity in store.observe(game_id, typography, segment.get('display_text') or segment.get('source', ''),
                                          segment.get('who') or message.get('who',''), valid=valid, changed=mark_changed):
                if game['engine'] == 'renpy' or (identity in resource_ids and
                        not (store.source(game_id, {'id':identity}) or {}).get('available')):
                    missing[identity] = None
        with lock:
            if not valid():
                return
            for identity in missing:
                if len(waiting) < _MAX_OBSERVED and identity not in requested and identity not in pending:
                    waiting.setdefault(identity, 1)
        if saw_change:
            changed(game_id, observation=True)
        if prepared and valid():
            overlay.call('notify', {'method':'fonts.prepare','params':dict(game_id=game_id,typographies=prepared)})

    def observe_background():
        from renpylens_sdk.contracts import call_cancelled
        token = call_cancelled.set(context.scope.cancelled)
        try:
            while True:
                with wake:
                    deadline = min((transfer.deadline for transfer in pending.values()), default=None)
                    if worker_stopped:
                        return
                    now = time.monotonic()
                    can_request = waiting and connection and len(pending) < _MAX_TRANSFERS
                    if not work and not can_request and (deadline is None or deadline > now):
                        wake.wait(None if deadline is None else deadline - now)
                        continue
                    item = work.popleft() if work else None
                    expired = [(identity, transfer) for identity, transfer in pending.items() if transfer.deadline <= now]
                    observation, game = connection_stopped, connected_game
                try:
                    with context.scope.call():
                        for identity, transfer in expired:
                            finish_transfer(identity, transfer, game['cache_id'], observation, 'font-transfer-timeout')
                        if item:
                            lease, message, segments, keys = item
                            if not lease.is_set():
                                try:
                                    observe_packet(message, segments, lease)
                                except Exception:
                                    with lock:
                                        if not lease.is_set():
                                            for key in keys:
                                                observed.pop(key, None)
                                    raise
                        start_transfers()
                except ServiceError as error:
                    if context.scope.cancelled.is_set():
                        return
                    if error.code not in (*OPTIONAL_FONT_ERRORS, 'CANCELLED'):
                        journal.exception('game', 'fonts.observation_failed', error)
                except Exception as error:
                    journal.exception('game', 'fonts.observation_failed', error)
        finally:
            call_cancelled.reset(token)

    def packet(payload):
        nonlocal worker
        message = payload['message']
        kind = message.get('type')
        if kind not in (*_OBSERVATIONS, 'font_resource', 'hook_ready', 'runtime_ready'):
            return
        with wake:
            if worker_stopped:
                return
            if kind in _OBSERVATIONS and not observing:
                return
            if len(work) >= _MAX_QUEUED:
                if kind not in ('hook_ready', 'runtime_ready'):
                    return
                drop = next((index for index, (_, queued, _, _) in enumerate(work)
                             if queued['type'] not in ('hook_ready', 'runtime_ready')), 0)
                _, _, _, discarded = work[drop]
                del work[drop]
                for key in discarded:
                    observed.pop(key, None)
            segments, keys = [], []
            if kind in _OBSERVATIONS:
                game_id = connected_game['cache_id'] if connected_game else ''
                if game_id in clearing:
                    return
                wire = message.get('session_id', '')
                who = message.get('who', '')
                for segment in _segments(message):
                    style = _style_key(segment, who)
                    key = (wire, game_id, style)
                    if style is not None and key not in observed:
                        segments.append(segment)
                        keys.append(key)
                        observed[key] = None
                        if len(observed) > _MAX_OBSERVED:
                            observed.popitem(last=False)
                if kind != 'presentation_snapshot':
                    if not segments:
                        return
                    message = {'type':kind, 'session_id':wire, 'who':who}
            elif kind == 'font_resource':
                transfer = pending.get(message.get('id', ''))
                if (not connection or message.get('session_id') != connection[1] or not transfer
                        or message.get('transfer_id', '') != transfer.transfer_id):
                    return
                data = message.get('data')
                if isinstance(data, str) and len(data) > FONT_CHUNK_ENCODED_BYTES:
                    message = {**message, 'data': '', 'error': 'invalid-font-chunk'}
            work.append((connection_stopped, message, segments, keys))
            if worker is None:
                worker = threading.Thread(target=observe_background, name='font-observations', daemon=True)
                worker.start()
            wake.notify()

    def reset_observations():
        nonlocal connection_stopped
        connection_stopped.set()
        connection_stopped = threading.Event()
        work.clear()
        observed.clear()
        pending.clear()
        waiting.clear()
        requested.clear()
        engine_states.clear()
        wake.notify()

    def reset(_):
        nonlocal connection, connected_game, transfer_protocol
        with wake:
            reset_observations()
            connection = connected_game = transfer_protocol = None

    context.subscribe('session.message',packet)
    context.subscribe('session.invalidating',reset)
    context.subscribe('session.exited',reset)

    def enabled():
        return policy.available and (settings.values.get('font_adaptation',{}).get('enabled')
                                     or overlay_choice(settings.values) is None)

    def configure(*, immediate=False):
        nonlocal observing
        state = session.call('snapshot',{})
        available = policy.available
        embedded_enabled = available and settings.values.get('font_adaptation',{}).get('enabled',False)
        overlay_enabled = available and overlay_choice(settings.values) is None
        active = embedded_enabled or overlay_enabled
        with wake:
            observing = active
            if not active:
                reset_observations()
            scope = connection
        if state.get('target') and scope and scope[0] == state['session_id']:
            if immediate:
                send_control('font_configure', {'enabled':active}, scope)
            else:
                def send_configuration(task):
                    if task.cancelled:
                        return
                    try:
                        send_control('font_configure', {'enabled':active}, scope)
                    except ServiceError as error:
                        if error.code not in ('SERVICE_UNAVAILABLE','PLUGIN_STOPPED','CANCELLED'):
                            raise
                        journal.emit('game','fonts.configure_skipped',level='DEBUG',error_code=error.code)
                context.spawn(send_configuration)

    previous_plugins = settings.values.get('plugins',{})
    def settings_changed(fields):
        nonlocal previous_plugins
        if 'font_adaptation' in fields:
            configure()
        if 'plugins' in fields:
            before,previous_plugins = previous_plugins,fields['plugins']
            old = before.get('renpylens.fonts',{})
            new = previous_plugins.get('renpylens.fonts',{})
            if old.get('local_files') != new.get('local_files') or old.get('directory_revision') != new.get('directory_revision'):
                from fonts.presentation import refresh_directory
                refresh_directory()
                changed()
            for identity, since in new.get('observation_since',{}).items():
                if old.get('observation_since',{}).get(identity) != since:
                    live = session.call('snapshot',{}).get('target') or {}
                    with wake:
                        clearing.add(identity)
                        if live.get('cache_id') == identity:
                            reset_observations()
                    try:
                        store.clear_observations(identity)
                    finally:
                        with wake:
                            clearing.discard(identity)
                    changed(identity, observation=True)
            game = session.call('snapshot',{}).get('target') or {}
            game_id = game.get('cache_id','')
            if game_id and game_layout_policy({'plugins':before},game_id)!=game_layout_policy(settings.values,game_id):
                changed(game_id)
    settings.changed.connect(settings_changed)
    def providers_changed(event):
        if event['service'] != 'fonts.adaptation': return
        with wake:
            reset_observations()
            for row in jobs.values():
                row['cancellation'].set()
        configure()
        changed()
    context.subscribe('services.providers_changed',providers_changed)
    def observations(params):
        game = params['game_id']
        active = session.call('snapshot',{}).get('target') or {}
        with lock:
            live = connection is not None and active.get('cache_id') == game
            renders = engine_states.get(game,{}) if live else {}
            loading = set(pending) if live else set()
        rows = store.observation_rows(game, enabled=bool(settings.values.get('font_adaptation',{}).get('enabled')),
                                      reading=live, loading_ids=loading)
        for row in rows:
            for alias in row['aliases']:
                if alias in renders:
                    row['engine_state'], row['engine_reason'] = renders[alias]
                    break
        return rows

    configure()
    context.provide('fonts',{
        'fonts.catalog':read,'fonts.download':download,'fonts.cancel':cancel,'fonts.status':status,
        'fonts.system':directory,'fonts.check':lambda p:native('fonts.check',p),
        'fonts.preview':lambda p:native('fonts.preview',p),
        'fonts.game_fonts':observations,'fonts.classify':correct,
        'plan.candidates':plans.candidates,'plan.segments':plans.finish,
        'plan.check_candidates':lambda p:plans.candidates(p,check=True),
        'plan.check':lambda p:plans.finish(p,check=True)})

    def close():
        nonlocal worker_stopped
        with wake:
            worker_stopped = True
            reset_observations()
            for row in jobs.values():
                row['cancellation'].set()
        if worker:
            worker.join(timeout=2)
    context.defer(close)
