"""Font management through scoped public services and the native Qt worker."""
import base64
import os
import threading
import uuid
from fonts.store import FontStore, catalog, digest, language
from fonts.presentation import observed_font
from core.service_clients.settings import SettingsClient
from renpylens_sdk.font_adaptation import FontPolicy
from fonts.plans import FontPlanService


def activate(context, host):
    settings = SettingsClient(context)
    overlay = context.require('overlay')
    session = context.require('session')
    policy = FontPolicy.from_context(context)
    store = FontStore(policy=policy)
    plans = FontPlanService(policy,store,lambda:settings.values,lambda:session.call('snapshot',{}))
    jobs, pending, chunks, requested = {}, set(), {}, set()
    connection = None
    connection_stopped = threading.Event()
    lock = threading.RLock()

    def dispatch(command, payload, scope):
        # Ren'Py owns its wire session ID. Keep it bound to the host session
        # that accepted the handshake, including queued control commands.
        def send(task):
            state = session.call('snapshot',{})
            with lock:
                if task.cancelled or connection != scope or state['session_id'] != scope[0]:
                    return
            session.call('control',{'command':command,'payload':dict(payload,session_id=scope[1])})
        context.spawn(send)

    def changed(game_id=''):
        context.emit('fonts.changed',{'game_id':game_id})
        if host.publish:
            host.publish('fonts',{'game_id':game_id})
        if overlay.providers():
            overlay.call('notify',{'method':'fonts.invalidate','params':{}})

    def native(method, params):
        if method in ('fonts.check','fonts.preview'):
            if not policy.available:
                from renpylens_sdk.contracts import ServiceError
                raise ServiceError('FONT_ADAPTATION_UNAVAILABLE','Font adaptation is unavailable')
        overlay.call('ensure',{})
        return overlay.call('command',{'method':method,'params':params})

    def read(params):
        return store.presets(params['target_lang'])

    def download(params):
        row = language(params['target_lang'])
        category = params.get('category','')
        identities = policy.call('resources',dict(catalog=catalog(),operation='download',
            target_lang=params['target_lang'],category=category))
        with lock:
            existing = next((key for key,value in jobs.items() if value['language']==row['id']
                             and value['category']==category and value['state']=='downloading'),None)
            if existing:
                return {'id':existing}
            identity, cancel = uuid.uuid4().hex, threading.Event()
            jobs[identity] = {'id':identity,'language':row['id'],'category':category,'state':'downloading',
                              'asset':'','done':0,'total':0,'error':'','cancellation':cancel}
        def progress(asset, done, total):
            with lock:
                jobs[identity].update(asset=asset,done=done,total=total)
            if done==total and store.ready(asset):
                store.prepare([asset],cancel)
                changed()
        def run(task):
            try:
                class Cancellation:
                    def is_set(self):
                        return cancel.is_set() or task.cancelled
                store.ensure(identities,Cancellation(),progress)
                store.prepare(identities,Cancellation())
                state, error = 'complete',''
            except InterruptedError:
                state, error = 'cancelled',''
            except Exception as failure:
                state, error = 'failed',str(failure)
            with lock:
                jobs[identity].update(state=state,error=error)
            changed()
        context.spawn(run)
        return {'id':identity}

    def status(_):
        with lock:
            return [{key:value for key,value in row.items() if key!='cancellation'} for row in jobs.values()]

    def cancel(params):
        with lock:
            if params['id'] in jobs:
                jobs[params['id']]['cancellation'].set()

    def correct(params):
        row = store.correct(params['game_id'],params['id'],params['category'])
        changed(params['game_id'])
        return row

    def receive_packet(payload):
        nonlocal connection
        message = payload['message']
        state = session.call('snapshot',{})
        game = state.get('target')
        if not game:
            return
        kind = message.get('type')
        scope = (state['session_id'],message.get('session_id',''))
        if kind == 'hook_ready':
            if game['engine'] == 'renpy':
                actual = message.get('game_dir')
                if not actual or os.path.normcase(os.path.realpath(actual)) != os.path.normcase(os.path.realpath(game['content_dir'])):
                    return
            elif scope[1] != state['session_id']:
                return
            with lock:
                if connection != scope:
                    reset({})
                    connection = scope
        if scope != connection:
            return
        if kind in ('hook_ready','runtime_ready'):
            configure()
        if not policy.available or not settings.values.get('font_adaptation',{}).get('enabled'):
            return
        with lock:
            observation = connection_stopped
        game_id = game['cache_id']
        if kind == 'font_resource':
            identity = message.get('id','')
            if (scope,identity) not in pending:
                return
            key = (scope,identity)
            data = chunks.setdefault(key,{})
            data[message['offset']] = base64.b64decode(message.get('data',''),validate=True)
            if sum(map(len,data.values())) != message['total']:
                return
            joined = b''.join(data[offset] for offset in sorted(data))
            chunks.pop(key,None); pending.discard(key)
            face = message.get('face',0)
            if game['engine'] == 'godot' and identity != f'godot:font:{digest(joined)}:{face}':
                return
            if joined and store.ingest(game_id,identity,joined,face,valid=lambda:not observation.is_set()):
                changed(game_id)
            return
        if kind == 'presentation_snapshot':
            segments = message.get('units', [])
        elif kind == 'font_observations':
            segments = [{'typography':{'font_group':message.get('fonts',[])}}]
        elif kind in ('current','branch_prefetch','font_update'):
            segments = ([message.get('current_segment') or {}]+list(message.get('choice_segments') or [])
                        +list(message.get('prefetch') or [])+list(message.get('linear') or []))
            segments.extend(item for branch in message.get('branches',()) for item in branch.get('items',()))
        else:
            return
        missing = []
        resource_ids = set()
        for segment in segments:
            typography = segment.get('typography') or {}
            if game['engine'] != 'renpy':
                if game['engine'] == 'godot':
                    for key in ('font', 'speaker_font'):
                        reference = typography.get(key) or {}
                        if reference.get('resource') and str(reference.get('id', '')).startswith('godot:font:'):
                            resource_ids.add(reference['id'])
                observed = {key:observed_font(typography.get(key), game.get('content_dir', ''))
                            for key in ('font', 'speaker_font')}
                if not any(observed.values()):
                    continue
                typography = {**typography, **observed}
            if typography:
                missing.extend(store.observe(game_id,typography,segment.get('display_text') or segment.get('source',''),
                    segment.get('who') or message.get('who',''),valid=lambda:not observation.is_set()))
        wanted = [identity for identity in dict.fromkeys(missing) if (scope,identity) not in requested and (
            game['engine'] == 'renpy' or (identity in resource_ids and
                not (store.source(game_id, {'id':identity}) or {}).get('available')))]
        if wanted:
            pending.update((scope,identity) for identity in wanted)
            requested.update((scope,identity) for identity in wanted)
            # Control dispatch and archive reads never block a text event.
            dispatch('font_resources',{'ids':wanted},scope)
        if kind in ('font_observations', 'presentation_snapshot'):
            return
        typographies = []
        for segment in segments:
            typography = segment.get('typography') or {}
            if typography and typography not in typographies:
                typographies.append(typography)
                if len(typographies) == 4:
                    break
        if typographies:
            overlay.call('notify',{'method':'fonts.prepare','params':dict(game_id=game_id,typographies=typographies)})
    def packet(payload):
        try:
            receive_packet(payload)
        except Exception as error:
            # Invalidated observations are ordinary session cancellation;
            # genuine font/contract failures must remain observable.
            from renpylens_sdk.contracts import ServiceError
            if not isinstance(error,ServiceError) or error.code != 'CANCELLED':
                raise
    context.subscribe('session.message',packet)
    def reset(_):
        nonlocal connection,connection_stopped
        with lock:
            connection_stopped.set()
            connection_stopped = threading.Event()
            connection = None
            pending.clear(); chunks.clear(); requested.clear()
    context.subscribe('session.invalidating',reset)
    context.subscribe('session.exited',reset)
    def configure():
        nonlocal connection_stopped
        state = session.call('snapshot',{})
        enabled = policy.available and settings.values.get('font_adaptation',{}).get('enabled',False)
        with lock:
            if not enabled:
                connection_stopped.set()
                connection_stopped = threading.Event()
                pending.clear(); chunks.clear(); requested.clear()
            scope = connection
        if state.get('target') and scope and scope[0] == state['session_id']:
            dispatch('font_configure',{'enabled':enabled},scope)
    settings.changed.connect(lambda fields:configure() if 'font_adaptation' in fields else None)
    def providers_changed(event):
        nonlocal connection_stopped
        if event['service'] != 'fonts.adaptation': return
        with lock:
            close()
            connection_stopped = threading.Event()
            pending.clear(); chunks.clear(); requested.clear()
        configure()
        changed()
    context.subscribe('services.providers_changed',providers_changed)
    configure()
    context.provide('fonts',{
        'fonts.catalog':read,'fonts.download':download,'fonts.cancel':cancel,'fonts.status':status,
        'fonts.system':lambda _:native('fonts.system',{}),'fonts.check':lambda p:native('fonts.check',p),
        'fonts.preview':lambda p:native('fonts.preview',p),
        'fonts.game_fonts':lambda p:store.game_fonts(p['game_id']),'fonts.classify':correct,
        'plan.candidates':plans.candidates,'plan.segments':plans.finish,
        'plan.check_candidates':lambda p:plans.candidates(p,check=True),
        'plan.check':lambda p:plans.finish(p,check=True)})

    def close():
        with lock:
            connection_stopped.set()
            for row in jobs.values():
                row['cancellation'].set()
    context.defer(close)
