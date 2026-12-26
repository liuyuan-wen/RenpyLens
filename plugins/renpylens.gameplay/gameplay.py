"""Session and live scheduling contributions, composed exclusively through JSON ports."""
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict
from provider_registry import provider_connection_fields_changed
import threading
from types import SimpleNamespace

from core.game_state import GameState
from .game_session import GameSession, session_command, _control_admission
from core.builtin_access import auto_plus_eligible, ensure_builtin_access, request_auto_plus_trial
from .translation_service import TranslationService
from renpylens_sdk.contracts import ServiceError
from core.service_clients.settings import SettingsClient
from renpylens_sdk.runtime_repository import clients
from core.service_clients.engine_client import EngineClient
from core.service_clients.gameplay_client import SessionClient, LiveClient, SessionState, target
from injector import GameLaunchSpec, renpy_semantics_current


def _install_session_guests(session, game, session_id, sources, directory, kind):
    """Admit asynchronous deployment against its original session under the command lock."""
    from guest_plugins import install_guests
    with session._commands:
        if (session.state.target != game or session.state.session_id != session_id):
            return False
        if not session.deployment_allowed(game.cache_id, session_id):
            raise ServiceError('BRIDGE_INSTALL_REQUIRED', 'bridge_update_required')
        install_guests(sources, directory, kind=kind)
        return True


class AgentGameControl:
    """Private, provider-scoped controls. Admission runs after acquiring the GUI lock."""
    def __init__(self, session, available):
        self.session, self.available = session, available
        self._commands = session._commands

    @session_command
    def session_state(self):
        if not self.available():
            raise ServiceError('PROVIDER_UNAVAILABLE', '')
        import hashlib
        state = self.session.state
        game_id = state.target.cache_id if state.target else ''
        ref = hashlib.sha256((game_id + '\0' + state.session_id).encode()).hexdigest() if state.session_id else ''
        return dict(game_id=game_id, session_ref=ref, running=bool(state.running),
                    connected=bool(self.session.translation.hook_session_ready or state.bridge and state.bridge.connected))

    def _admit(self, params, check, *, selected=True):
        check()
        if not self.available():
            raise ServiceError('PROVIDER_UNAVAILABLE', '')
        current = self.session_state()
        if params['expected_session'] != current['session_ref']:
            raise ServiceError('STALE_SESSION', '')
        if selected and params['game_id'] != current['game_id']:
            raise ServiceError('INVALID_ARGUMENT', 'Only the selected game may be controlled')

    @session_command
    def select_existing(self, params, check):
        self._admit(params, check, selected=False)
        try:
            path = self.session.library.launch_path(params['game_id'])
        except ValueError:
            raise ServiceError('GAME_NOT_FOUND', '') from None
        # Validate the library entry still resolves to the requested identity.
        launch = __import__('injector').resolve_game_launch(path)
        game = self.session.detect_game(launch.executable if launch else path)
        if not game or game.cache_id != params['game_id']:
            raise ServiceError('GAME_NOT_FOUND', '')
        check()
        self.session.select_game(path)
        return self.session_state()

    def _run_controlled(self, check, method, *args, **kwargs):
        token = _control_admission.set(getattr(check, 'continuing', check))
        try:
            return method(*args, **kwargs)
        finally:
            _control_admission.reset(token)

    @session_command
    def start_selected(self, params, check):
        self._admit(params, check)
        self._run_controlled(check, self.session.start_game, allow_bridge_install=False)
        return self.session_state()

    @session_command
    def attach_selected(self, params, check):
        self._admit(params, check)
        if 'pid' in params:
            self._run_controlled(check, self.session.attach_process, params['pid'], allow_bridge_install=False,
                                        expected_game_id=params['game_id'])
        else:
            self.session._bridge_preflight('attach', False)
            self.session._admit_bridge_operation(False)
            self.session.prepare_translation()
            self._run_controlled(check, self.session.attach_running, allow_bridge_install=False)
        return self.session_state()


def activate(context, host):
    settings = SettingsClient(context, builtin_channel=context.require('builtin.channel'))
    data = clients(context, settings.values['target_lang'])
    cache, engines = data['cache'], EngineClient(context)
    jobs = ThreadPoolExecutor(max_workers=4,thread_name_prefix='gameplay')
    context.defer(cache.close)
    context.defer(lambda:jobs.shutdown(wait=True,cancel_futures=True))
    task_state = {'active':False}
    context.subscribe('workflow.task',lambda value:task_state.update(value))
    session = live = None
    session_port = SessionClient(context)
    live_port = LiveClient(context)
    def publish(name, payload):
        if name == 'game_connection':
            context.emit('session.overlay_context', {})
        if host.publish:
            host.publish(name, payload)
    def emit(name, payload=None): return context.emit(name,payload or {})
    def status(key, **params): emit('session.status',{'key':key,'params':params})
    selected_session = context.runtime.selected['session'] == context.id
    selected_live = context.runtime.selected['translation.live'] == context.id
    packs = None
    runtime_story = None
    if selected_session and selected_live:
        from core.runtime_story import RuntimeStory
        runtime_story = RuntimeStory(host.registry.config_dir / 'story-runtime')
        def available():
            if context.runtime.selected.get('presentation.embedded') != 'renpylens-embedded.mode':
                return False
            try:
                context.runtime.authorize_feature('presentation.embedded','refresh',{})
            except ServiceError:
                return False
            return True
        runtime_story.authorize = available
        from plugin_runtime.native_guests import selected_guest_sources
        runtime_story.deployment_roots = lambda:selected_guest_sources(host.registry, context.runtime)
        context.defer(runtime_story.close)

    def prepare_renpy_render(graph, *, launch=False):
        if packs is None or context.runtime.selected.get('presentation.embedded')!='renpylens-embedded.mode':
            return None
        context.runtime.authorize_feature('presentation.embedded','refresh',{})
        return packs.for_launch(graph) if launch else packs.prepare(graph)

    def prepare_content_graph(game):
        return live.prepare_content_graph(game) if live is not None else None

    def prepare_rpgmaker_render(game, graph):
        if (packs is None or live is None or game is None
                or settings.values.get('translation_presentation_modes', {}).get(game.cache_id) != 'embedded'
                or context.runtime.selected.get('presentation.embedded') != 'renpylens-embedded.mode'):
            return None
        try:
            context.runtime.authorize_feature('presentation.embedded', 'refresh', {})
        except ServiceError:
            return None
        if not live.prepare_content_graph(game):
            return None
        return packs.prepare(graph)

    if selected_session:
        state = GameState()
        # The co-located translation service reads scalar session witnesses on
        # its streaming path. Split providers keep the normal JSON port.
        session_port.state.bind_local(state)
        plus_job = None

        def schedule_auto_plus():
            nonlocal plus_job
            if (auto_plus_eligible(settings.values) and not context.scope.cancelled.is_set()
                    and (plus_job is None or plus_job.done())):
                plus_job = jobs.submit(request_auto_plus_trial, settings, cancel=context.scope.cancelled)

        def selected(game_id): emit('session.selected',{'game_id':game_id})
        session = GameSession(state=state,config=settings.values,cache=cache,translation=live_port,
            state_lock=threading.RLock(),publish=publish,details=data['details'],library=data['library'],
            playtime=data['playtime'],reading_progress=data['reading_progress'],jobs=jobs,
            invalidate_scope=lambda:emit('session.invalidating'),on_selected=selected,
            on_exit=lambda:emit('session.exited'),set_status=status,task_active=lambda:task_state['active'],
            show_overlay=lambda:emit('session.overlay'),sync_overlay=lambda:emit('session.overlay_context'),
            handle_message=lambda value:emit('session.message',{'message':value}),
            prepare_translation=lambda:ensure_builtin_access(settings,status),prepare_renpy_render=prepare_renpy_render,
            prepare_renpy_launch=lambda graph:prepare_renpy_render(graph,launch=True),
            prepare_content_graph=prepare_content_graph,prepare_rpgmaker_render=prepare_rpgmaker_render,
            engines=engines,cancelled=context.scope.cancelled,runtime_story=runtime_story,on_game_opened=schedule_auto_plus)
        context.defer(lambda:session.close(preserve_hook=host.preserve_hook))
        prefetch_deployment = None
        def guest_deployment_required():
            game = state.target
            if not (live and game and live.prefetch_wire_modes and live.prefetch_policy.mode == 'advanced'
                    and game.engine in ('renpy', 'rpgmaker_mv', 'rpgmaker_mz')):
                return False
            runtime = context.runtime
            scope = runtime.scopes.get(runtime.selected.get('translation.prefetch'))
            return (game.content_dir, state.session_id, scope.generation if scope else None) != prefetch_deployment
        session.guest_deployment_required = guest_deployment_required
        control = AgentGameControl(session, lambda: not context.scope.cancelled.is_set()
                                   and context.runtime.selected.get('session') == context.id)
        host.components['agent_game_control'] = control
        def release_control():
            if host.components.get('agent_game_control') is control:
                host.components.pop('agent_game_control')
        context.defer(release_control)
        def snapshot(_):
            snapshots = {}
            def process(value):
                if value is None: return None
                key = id(value)
                if key not in snapshots:
                    snapshots[key] = value.snapshot() if hasattr(value,'snapshot') else {
                        'pid':value.pid,'exit_code':value.poll(),
                        'connected':bool(value.connected) if value is state.bridge else False}
                return snapshots[key]
            return {name:(asdict(value) if name in ('target','launch') and value else value)
                    for name,value in vars(state).items() if name not in ('process','bridge','server')} | {
                    'process':process(state.process),'bridge':process(state.bridge)}
        def patch(params):
            for name,value in params['fields'].items():
                if name == 'target': value = target(value)
                elif name == 'launch' and value: value = GameLaunchSpec(**value)
                setattr(state,name,value)
            return snapshot({})
        def prefetch(params):
            nonlocal prefetch_deployment
            game = state.target
            if game and game.engine == 'flash_avm1' and session.server:
                session.server.protocol.invalidate_flash_forecast()
            if params['operation'] == 'configure':
                factory = engines.adapter(game.engine).prefetch_provider if game else None
                session.server.protocol.flash_prefetch_provider = factory(game,lambda:settings.values.get('prefetch_count',10)) if factory else None
            elif state.bridge and game and engines.adapter(game.engine).bridge_prefetch:
                state.bridge.prefetch_count = settings.values.get('prefetch_count',10)
            elif (live and live.prefetch_wire_modes and game and live.prefetch_policy.mode == 'advanced'
                  and game.engine in ('renpy', 'rpgmaker_mv', 'rpgmaker_mz')):
                runtime = context.runtime
                provider = runtime.selected.get('translation.prefetch')
                scope = runtime.scopes.get(provider)
                deployment = (game.content_dir, state.session_id, scope.generation if scope else None)
                if deployment != prefetch_deployment:
                    from engine_adapters import renpy_hook_directory
                    from plugin_runtime.native_guests import selected_guest_sources
                    from core import logging as journal
                    kind = 'renpy-guest' if game.engine == 'renpy' else 'nwjs-guest'
                    directory = renpy_hook_directory(game) if game.engine == 'renpy' else game.content_dir
                    if game.engine == 'renpy' and not renpy_semantics_current(session.hook_options().renpy_source, directory):
                        journal.emit('game', 'hook.prefetch_deployment_skipped',
                                     reason='semantic-kernel-update-requires-restart')
                        return
                    try:
                        if not _install_session_guests(session, game, deployment[1],
                                selected_guest_sources(host.registry, runtime), directory, kind):
                            return
                    except (OSError, ValueError) as error:
                        journal.emit('game','hook.prefetch_deployment_failed',reason=str(error))
                    else:
                        prefetch_deployment = deployment
        context.provide('session',{'snapshot':snapshot,'patch':patch,'prefetch':prefetch,
            'games.select':lambda p:session.select_game(p['path']), 'games.start':lambda p:session.start_game(),
            'games.disconnect':lambda p:session.disconnect_game(**p),
            'games.attach':lambda p:session.attach_process(p['pid']), 'games.pick_window':lambda p:session.pick_window(),
            'games.cancel_window_pick':lambda p:session.cancel_window_pick(), 'games.install_bridge':lambda p:session.install_bridge(),
            'games.uninstall_bridge':lambda p:session.uninstall_bridge(**p),
            'restart_server':lambda p:session.restart_server(p['port']),
            'start_bridge':lambda p:session.start_bridge(**p),'close_bridge':lambda p:session.close_bridge(),
            'track_playtime':lambda p:session.track_playtime(), 'is_running':lambda p:session.is_running(p['executable']),
            'check_uninstall_target':lambda p:session.check_uninstall_target(target(p['target'])),
            'check_uninstall_targets':lambda p:session.check_uninstall_targets([target(v) for v in p['targets']]),
            'uninstall_target':lambda p:session.uninstall_target(target(p['target'])),
            'expected_session':lambda p:session.server.protocol.set_expected_session(p['session_id']),
            'control':lambda p:session.send_control(p['command'],p['payload'])})

    if selected_live:
        live = TranslationService(config=settings.values,cache=cache,session=session_port.state,
            session_controls=session_port, state_lock=threading.RLock(),publish=publish,
            display=lambda text,**flags:emit('translation.display',{'text':text,**flags}),
            refresh_texts=lambda **payload:emit('translation.texts',payload),set_status=status,task_active=lambda:task_state['active'],
            jobs=jobs,reading_progress=data['reading_progress'],plugin_registry=host.registry,
            engines=engines,batch_service=context.require('translation.batch'),
            prefetch_service=context.require('translation.prefetch'),current_text_event=lambda text:emit('session.text',text),
            basic_prefetch=True)
        live.runtime_story=runtime_story
        if runtime_story:
            runtime_story.branch_epoch = lambda:live.branch_cache_epoch
        live.visible_interfaces.runtime_story=runtime_story
        host.components['translation']=live
        from core.builtin_access import watch_daily_quota
        watch_daily_quota(context,live.set_daily_quota)
        from core.startup_render_pack import StartupRenderPacks
        packs=StartupRenderPacks(live,settings.values,lambda: host.registry.config_dir/'render-packs')
        if session is not None:
            live.visible_watermark=lambda:session.server.protocol.visible_page
            live.has_seen_live_page=lambda sid,key:session.server.has_seen_live_page(sid,key)
            session.on_story_verified = live.replay_story_page
            session.server.on_visible_pack_page=live.on_fast_current_received
        def prefetch_provider_changed(payload):
            if payload['service'] == 'translation.prefetch':
                live.sync_prefetch_settings(provider_changed=True)
        context.subscribe('services.providers_changed', prefetch_provider_changed)
        context.subscribe('overlay.connection',lambda value:setattr(live,'subtitle_connected',value['connected']))
        # Archive workers use the live plugin's service credentials. Fence
        # accepted writes while those credentials and the store are still live.
        context.before_stop(live.drain_history)
        context.defer(live.close)
        def live_snapshot(_):
            return {name:getattr(live,name) for name in LiveClient.fields if name != 'foreground_pending'} | {
                'foreground_pending':live.foreground_translation_pending.is_set(),
                'diagnostics':live.diagnostics_snapshot()}
        def live_patch(params):
            for name,value in params['fields'].items():
                if name == 'foreground_pending': raise ServiceError('INVALID_VALUE','Use the foreground method')
                setattr(live,name,value)
                if name == 'hook_session_ready': (live.hook_ready_event.set if value else live.hook_ready_event.clear)()
                elif name == 'hook_runtime_ready': (live.hook_runtime_ready_event.set if value else live.hook_runtime_ready_event.clear)()
            return live_snapshot({})
        def reset(params):
            if params['runtime']: live.reset_runtime_text()
            else: live.reset_hook_session_state()
        def render_cache(params):
            import json
            from renpylens_semantics.render_pack import STABLE
            snapshot=live.render_cache_snapshot(known_revision=params.get('known_revision'),copy_result=False)
            allowed=('ready','revision','game_id','target_lang','graph_id','units','delta','removed',
                     'persistent_scope','render_scope_epoch')
            result={key:snapshot[key] for key in allowed if key in snapshot}
            game = session.state.target if session is not None else session_port.state.target
            if result['ready'] and 'labels' in snapshot and game and game.engine == 'renpy':
                result['units'] = [*result['units'], dict(visit=STABLE,role='pack_meta',binding={},
                    source=result['target_lang'],text_format=2,
                    translation=json.dumps(snapshot['labels'],ensure_ascii=False,sort_keys=True))]
            return result
        def names_edited(params):
            game_id = params['game_id']
            if params.get('automatic'):
                live.interface_names_changed(game_id)
                return
            live.names_edited(game_id)
            emit('translation.texts', {'invalidate_ui': {'game_ids': [game_id],
                                                          'target_lang': settings.values['target_lang']}})

        context.provide('translation.live',{'snapshot':live_snapshot,'visible_translations':lambda _:live.visible_translations(),'patch':live_patch,'reset':reset,
            'page_snapshot':lambda _:live.page_snapshot(),
            'render_cache':render_cache,
            'names_edited':names_edited,
            'fast_current':lambda p:live.on_fast_current_received(p['event']),
            'prepared_translations':lambda _:live.prepared_translations(),
            'speaker_translations':lambda p:live.speaker_translations(p['items']),
            'interfaces':lambda p:live.translate_interfaces(p['game_id'],p['sources']),
            'interfaces_typed':lambda p:live.translate_interfaces_typed(
                p['game_id'],p['entries'],cached_only=p.get('cached_only',False),visible=p.get('visible',False)),
            'bound_translations':lambda _:live.bound_translations(),
            'rebuild':lambda p:live.rebuild_translator(), 'reset_prefetch':lambda p:live.reset_branch_prefetch(**p),
            'sync_prefetch':lambda p:live.sync_prefetch_settings(),'configure_prefetch':lambda p:live.configure_flash_prefetch(),
            'control':lambda p:list(live.send_hook_control_command(p['command'],p['payload'])),
            'message':lambda p:live.on_hook_message_received(p['message']),
            'text':lambda p:live.on_text_received(*p['args']), 'text_event':lambda p:live.on_text_event_received(p['event']),
            'prefetch':lambda p:live.on_prefetch_received(p['items']), 'retranslate':lambda p:live.on_retranslate_requested(),
            'refresh':lambda p:live.refresh_current_display_from_cache(), 'shortcuts':lambda p:None,
            'ready':lambda p:live.mark_hook_runtime_ready(),
            'foreground':lambda p:live.acquire_foreground_job() if p['acquire'] else live.release_foreground_job()})

    def select_scope(payload):
        if cache.game_id != payload['game_id']:
            cache.bind_session(payload['game_id'], preload=True)
    context.subscribe('session.selected',select_scope)
    context.subscribe('session.invalidating',lambda _:cache.invalidate())
    if live: context.subscribe('session.message',lambda p:live.on_hook_message_received(p['message']))
    def revoke_rpgmaker_mirror(manual):
        if not (session and live and session.state.target and session.state.target.engine in ('rpgmaker_mv', 'rpgmaker_mz')):
            return
        with live._render_projection_lock:
            epoch = live._render_mirror_epoch = getattr(live, '_render_mirror_epoch', 0) + 1
        session.rpgmaker_render_scope = epoch, settings.values['target_lang']
        session.send_control('presentation', dict(action='history_clear',manual=manual,
            render_scope_epoch=epoch,target_lang=settings.values['target_lang'],
            session_id=session.state.session_id,graph_id=session.state.graph_id))
    if live:
        def sync_index_edit(payload):
            if 'game_ids' in payload:
                games, language = payload['game_ids'], payload['target_lang']
                current = (cache.game_id in games and language in (None,settings.values['target_lang'])
                           and (payload['machine'] or payload['manual']))
                if current:
                    with live._publication_lock:
                        live.reset_branch_prefetch(discard_results=True, reset_event_order=False)
                        visible = live.visible_dialogue
                        for request in set(visible.requests.values()):
                            visible.cancel_request(request, 'scope_reset')
                        live.clear_current_text()
                        for item in (live.current_dialogue_item, *live.current_choice_items):
                            if item:
                                item.pop('resolved_translation', None)
                                item.pop('manual_speaker', None)
                if runtime_story:
                    runtime_story.remove_translations(games,language,machine=payload['machine'],
                                                      manual=payload['manual'],names=payload.get('names',False))
                names_current = payload.get('names') and cache.game_id in games
                if names_current:
                    # The repository emits one scoped UI invalidation after this callback.
                    live.interface_names_changed(cache.game_id, notify=False)
                if session and (current or names_current):
                    if current:
                        revoke_rpgmaker_mirror(payload['manual'])
                    jobs.submit(session.update_story_scope)
                return
            if not runtime_story:
                return
            game, language = payload['game_id'], payload['target_lang']
            row = payload['row']
            binding = row.get('history_binding')
            if (session and binding and cache.game_id==game and settings.values['target_lang']==language
                    and session.state.session_id==binding['session_id'] and session.state.graph_id==binding['graph_id']):
                from core.render_pack_compiler import display_text
                session.send_control('presentation', dict(binding,action='history_edit',version=row['version'],
                    translation='' if payload['removed'] else display_text(row['translation'],row)))
            if not payload['removed']:
                runtime_story.edit(game,language,row,settings.values)
                jobs.submit(live.visible_dialogue.refresh_edits)
                if session and row.get('story_key') and runtime_story.scope(settings.values)[:3] == tuple(row['story_scope'][:3]):
                    jobs.submit(session.update_story_scope)
            else:
                runtime_story.remove_edit(game,language,row,settings.values)
                with live._publication_lock:
                    visible = live.visible_dialogue
                    ids = {row['id']}
                    if row.get('story_key') and runtime_story.active:
                        from renpylens_semantics.story_identity import translation_id
                        active = runtime_story.scope(settings.values)
                        if tuple(row['story_scope'][:3]) == active[:3]:
                            ids.add(translation_id(active,row['story_key']))
                            current = visible.scope()
                            ids.update(identity for (scope,identity),result in visible.results.items()
                                       if scope == current and result.get('id') == row['id'])
                    for identity in ids:
                        key = visible.scope(),identity
                        visible.results.pop(key,None)
                        pending=visible.requests.get(key)
                        if pending:
                            visible.cancel_request(pending)
                    if visible.current:
                        for item in visible.current[2]:
                            if item['id'] in ids or item.get('resolved_entry') in ids:
                                item.update(resolved_entry='',resolved_translation='')
                            if (row.get('story_slot')=='speaker' and item.get('story_key')==row.get('story_parent')
                                    and item['story_scope'][:3]==row['story_scope'][:3]):
                                item.pop('manual_speaker',None)
                                visible.results.pop((visible.scope(),item['id']),None)
                        visible.paint()
                if session:
                    jobs.submit(session.update_story_scope)
        context.subscribe('translation.index_changed',sync_index_edit)
        def clear_display(_):
            live.clear_current_text()
            live.reset_dialogue_history()
            live.last_displayed_data = {}
            live.formatted_overlay_runs = ('', [])
        def game_exited(event):
            # The next process can reuse the completed online projection.
            # clear_display retires its references, so checkpoint first.
            try:
                live.drain_history()
                if packs and live.render_content_metadata() and live.latest_hook_graph:
                    if live.render_cache_snapshot(prepare_only=True):
                        packs.persist_current()
            finally:
                clear_display(event)
        context.subscribe('session.exited',game_exited)
        context.subscribe('session.invalidating',clear_display)
    from core.runtime_story import translation_policy
    request_scope = settings.values['target_lang'], translation_policy(settings.values)
    def changed(fields):
        nonlocal request_scope
        current = settings.values['target_lang'], translation_policy(settings.values)
        story_scope_changed = current != request_scope
        request_scope = current
        if 'target_lang' in fields:
            cache.invalidate()
            cache.set_target_language(settings.values['target_lang'])
        if session and story_scope_changed:
            revoke_rpgmaker_mirror('target_lang' in fields)
        if session:
            if 'socket_port' in fields: session.restart_server(settings.values['socket_port'])
        if live:
            if (story_scope_changed or provider_connection_fields_changed(fields) or any(key in {
                'translation_engine','custom_openai_channels','plugins','source_lang','target_lang',
                'batch_prompt','temperature','keep_original_names','api_timeout_seconds','history_count',
                'provide_history_translations','auto_collect_names'} for key in fields)):
                live.rebuild_translator()
            if 'keep_original_names' in fields:
                live.refresh_current_display_from_cache()
            elif 'font_adaptation' in fields:
                live.repaint_current_display()
            if 'prefetch_count' in fields or 'builtin_api_key' in fields:
                live.sync_prefetch_settings()
        if session and story_scope_changed:
            jobs.submit(session.update_story_scope)
    if session is not None and live is not None:
        def observed_snapshot(*args, **kwargs):
            control.session_state()
            return live.observed_snapshot(*args, **kwargs)
        reader = SimpleNamespace(observed_history=observed_snapshot, observed_snapshot=observed_snapshot,
                                 session_state=control.session_state)
        host.components['agent_session_reader'] = reader
        def release_reader():
            if host.components.get('agent_session_reader') is reader:
                host.components.pop('agent_session_reader')
        context.defer(release_reader)
    settings.changed.connect(changed)
    host.gameplay = {'session':session,'translation':live}
    if session: session.start(start_bridge=host.start_bridge)
