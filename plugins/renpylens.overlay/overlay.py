"""Native overlay process and display routing, owned by the overlay plugin."""
from copy import deepcopy
import os
from .overlay_service import OverlayService
from shortcuts import NATIVE_SHORTCUT_ACTIONS
from core.service_clients.settings import SettingsClient
from renpylens_sdk.runtime_repository import RuntimeRepositoryClient as RepositoryClient
from core.service_clients.gameplay_client import SessionClient, LiveClient
from config import DEFAULT_CONFIG
from i18n import tr
from overlay_format import reveal_caption


OVERLAY_SETTING_FIELDS = (
    'font_size', 'font_family', 'font_bold', 'font_color', 'overlay_outline',
    'overlay_shadow', 'overlay_shadow_color', 'overlay_border', 'overlay_theme',
    'overlay_background_opacity', 'overlay_opacity', 'overlay_show_original',
    'overlay_auto_height', 'overlay_toolbar_pinned', 'overlay_passthrough', 'overlay_hidden_tools',
    'overlay_locked', 'show_character_name', 'auto_copy_original',
    'auto_copy_translation', 'auto_copy_all',
)


def activate(context, host):
    settings = SettingsClient(context)
    cache = RepositoryClient(context.require('store.texts'),settings.values['target_lang'])
    context.defer(cache.close)
    session, live = SessionClient(context), LiveClient(context)
    publish = host.publish or (lambda *_:None)
    pane = {'owns_pane':False,'active':False}
    normal = {'content':{'text':''},'scope':None}
    def game_translation_service():
        if context.runtime.selected.get('translation.batch') == 'renpylens.translation.batch':
            return host.components.get('translation')

    def game_translation_state():
        owner = game_translation_service()
        return {'available':owner is not None, 'paused':owner.game_submission.paused if owner else False}

    def ocr_state(value):
        released = pane['owns_pane'] and not value['owns_pane']
        pane.update(value)
        if released:
            payload = normal['content'] if normal['scope'] == (cache.game_id,settings.values['target_lang']) else {'text':''}
            publish('translation',payload)
            overlay.notify('display',payload)
    context.subscribe('ocr.state',ocr_state)
    def native_call(method, params):
        # The native overlay is a host surface. Its requests use the same
        # authenticated desktop gateway as the main Tauri window.
        if method == 'translation.services.open':
            result=host.host_call('main.show',{})
            if host.publish:host.publish('open_translation_services',{})
            return result
        if method.startswith('fonts.plan.'):
            return context.require('fonts').call(method.removeprefix('fonts.'),params)
        if method == 'translation.game_submission.set':
            owner = game_translation_service()
            if owner is not None and type(params.get('paused')) is bool:
                owner.set_game_translation_paused(params['paused'])
            return game_translation_state()
        routes = {'ocr.region':'region','ocr.capture_error':'capture_error',
                  'ocr.frame':'frame','ocr.invalidate':'invalidate_frame'}
        if method in routes:
            result = host.kernel.native_service('ocr',routes[method],params)
            return {'accepted':True} if method == 'ocr.invalidate' else result
        if method == 'workbench.show':
            game = session.state.target
            if game:
                return host.host_call('workbench.locate', {'game_id': game.cache_id, 'tab': 'characters'})
        if method in ('workbench.show','home.show','ocr.settings','main.show'): return host.host_call(method,{})
        if method == 'ocr.start':
            if pane['active']: return host.kernel.dispatch('ocr.control',{'action':'reselect'})
            return host.kernel.dispatch('ocr.start',{'automatic':True})
        return host.kernel.dispatch(method,params)
    def disconnected(picking):
        if picking: session.cancel_window_pick()
        context.emit('overlay.connection',{'connected':False})
        context.emit('overlay.disconnected',{})
    def presentation_payload(state):
        fallback=host.components.get('presentation_fallback',{})
        if state.get('overlay_fallback') and state.get('game_id')==fallback.get('game_id'):
            return dict(state,fallback=fallback)
        return state
    def initial_state():
        return {'capabilities':capability_state(), 'translation.game_submission':game_translation_state(),
                'daily_quota':daily_quota,
                'presentation':presentation_payload(context.require('translation.presentation').call('snapshot',{}))}
    def game_context():
        state = session.state.snapshot()
        return {'executable':state.executable or '', 'pid':state.process.pid if state.process else 0,
                'game_id':state.target.cache_id if state.target else '', 'session_id':state.session_id,
                'connected':bool(state.target and live.hook_session_ready)}
    daily_quota={}
    overlay = OverlayService(config=settings.values,factory=host.overlay_factory,call=native_call,publish=publish,
        initial_state=initial_state, connected=lambda:context.emit('overlay.connection',{'connected':True}),
        game_context=game_context,refresh=live.refresh_current_display_from_cache,disconnected=disconnected)
    context.defer(overlay.close)
    def quota_changed(state):
        daily_quota.clear();daily_quota.update(state)
        overlay.notify('daily_quota',state)
    from core.builtin_access import watch_daily_quota
    watch_daily_quota(context,quota_changed)
    def flush():
        process = overlay.process
        if process is not None:
            process.flush()
    context.before_stop(flush)
    context.subscribe('session.selected',lambda p:cache.bind_session(p['game_id']))
    context.subscribe('session.overlay',lambda _:overlay.show())
    context.subscribe('session.overlay_context',lambda _:overlay.sync_game_context())
    context.subscribe('translation.presentation.changed',lambda state:
        overlay.notify('presentation',presentation_payload(state)))
    def capability_state():
        return {service:any(settings.values.get('plugins',{}).get(owner,{}).get('enabled',True)
                            for owner in context.require(service).providers())
                for service in ('fonts.adaptation','presentation.embedded','ocr')}
    context.subscribe('services.providers_changed',lambda event:
        overlay.notify('capabilities',capability_state()) if
        event['service'] in ('fonts.adaptation','presentation.embedded','ocr') else None)
    def reset_content(_):
        normal.update(content={'text':''},scope=None)
        if pane['owns_pane']:
            overlay.cancel_pending_show()
        else:
            overlay.notify('reset_content',{})
    context.subscribe('session.invalidating',reset_content)
    context.subscribe('session.exited',reset_content)
    def display(value):
        text, is_status, partial = value['text'],value.get('is_status',False),value.get('is_partial',False)
        page=value.get('page')
        snapshot = (dict(last_displayed_data=page['data'],formatted_overlay_runs=page['runs'],
                         screen_text_active=page['screen_text']) if page else live.inspect())
        data = snapshot['last_displayed_data']
        rate_limited = bool(page and data.get('rate_limited'))
        # The live row can be ready before its observation reaches disk.
        # Replacement providers may still expose the older snapshot shape.
        versions = data.get('entry_versions')
        connected = overlay.process is not None or overlay.state == 'starting'
        flushed = False
        def resolve_version(identity):
            nonlocal flushed
            from renpylens_sdk.contracts import call_cancelled
            token = call_cancelled.set(None)
            try:
                if not flushed:
                    cache.flush()
                    flushed = True
                row = cache.lookup(cache.game_id,cache.target_lang,id=identity)
            finally:
                call_cancelled.reset(token)
            return row['version'] if row else None
        def editable(identity, source, translation, kind, **extra):
            if not identity or partial or (versions is None and not connected):
                return None
            if versions is None:
                version = resolve_version(identity)
            else:
                version = versions.get(identity)
                if version is None and connected and not partial and not is_status:
                    version = resolve_version(identity)
            return {'id':identity,'source':source,'translation':translation,'entry_type':kind,'game_id':cache.game_id,
                'target_lang':cache.target_lang,'expected_version':version,**extra} if version is not None else None
        translations = data.get('choice_translations', [])
        choices = [editable(identity, source, translations[i] if i < len(translations) else '', 'choice', choice_index=i)
                   for i, (identity, source) in enumerate(zip(data.get('choice_ids', []), data.get('choices', [])))]
        payload = {'text':text,'screen_text':snapshot['screen_text_active'],'context':deepcopy(data),
            'is_status':is_status,'is_partial':partial,
            'dialogue':editable(data.get('id',''),data.get('what',''),data.get('translation',''),'dialogue',speaker=data.get('who','')),
            'choices':[row for row in choices if row]}
        if rate_limited:
            payload['rate_limited'] = True
        if page:
            story=page['story']
            payload['visible_page']=[story['session_id'],story['graph_id'],story['state_version'],page['sequence']]
        if value.get('diagnostic'):
            payload['diagnostic']=value['diagnostic']
        formatted,runs = snapshot['formatted_overlay_runs']
        if formatted == text and not is_status: payload['runs'] = runs
        if data.get('retranslating'):
            payload.update(text=str(tr('status.retranslating_current')), is_status=True, is_partial=True)
            payload.pop('runs', None)
        payload = reveal_caption(payload)
        normal.update(content=payload,scope=(cache.game_id,settings.values['target_lang']))
        context.emit('overlay.content',{'content':payload,'scope':[cache.game_id,settings.values['target_lang']]})
        if pane['owns_pane']: return
        publish('translation',payload)
        if rate_limited and overlay.factory and overlay.state != 'starting' and (not overlay.process or overlay.process.closed):
            overlay.ensure(refresh=False)
        overlay.notify('display',payload)
        if overlay.process and value.get('diagnostic'):
            from core import logging as journal
            journal.emit('translation','translation.subtitle_submitted',**value['diagnostic'])
    context.subscribe('translation.display',display)
    # fonts.invalidate already redraws the native document with its existing
    # runs. Reloading translations here would erase uncached stream previews.
    host.components.update(display_overlay=display,overlay_call=native_call)
    def changed(fields):
        if 'target_lang' in fields: cache.set_target_language(settings.values['target_lang'])
        overlay.notify('config',{**settings.values, '_changed_fields': sorted(fields)})
        if 'plugins' in fields: overlay.notify('capabilities',capability_state())
    settings.changed.connect(changed)
    def shortcut(action):
        if action not in NATIVE_SHORTCUT_ACTIONS: raise ValueError('Unknown native shortcut action')
        ocr_actions = {'ocr_capture_current':'capture_current','ocr_toggle_pause':'toggle_pause','ocr_stop':'stop'}
        if action in ocr_actions: return host.kernel.dispatch('ocr.control',{'action':ocr_actions[action]})
        if action == 'ocr_capture': return native_call('ocr.start',{'automatic':True})
        if action == 'show_main' and pane['active']: return host.host_call('main.show',{})
        if action == 'overlay_retranslate' and pane.get('active'):
            return host.kernel.dispatch('translation.retranslate',{})
        if action == 'toggle_overlay_passthrough' and overlay.process and overlay.process.passthrough:
            return overlay.interaction(False)
        from process_runtime import foreground_process_id,process_ancestry,process_executable_path
        foreground = foreground_process_id()
        ancestors = process_ancestry(foreground)
        allowed = os.getppid() in ancestors or os.getpid() in ancestors
        process, executable = session.state.process,session.state.executable
        if process: allowed = allowed or process.pid in ancestors
        if executable: allowed = allowed or process_executable_path(foreground) == os.path.normcase(os.path.abspath(executable))
        if not allowed: return {'handled':False}
        if action == 'toggle_overlay': return overlay.toggle()
        if action == 'toggle_overlay_passthrough':
            return overlay.interaction(True) if overlay.process and overlay.process.visible else {'handled':False}
        if action == 'show_main': return host.host_call('main.show',{})
        return overlay.process.command('shortcut',{'action':action}) if overlay.process and overlay.process.visible else {'handled':False}
    def snapshot(_):
        return overlay.snapshot()
    def reset(params):
        if not params.get('settings'):
            return overlay.reset()
        overlay.discard_disconnected()
        process = overlay.process
        if process and not process.closed:
            process.command('flush_config')
        settings.patch({key:deepcopy(DEFAULT_CONFIG[key]) for key in OVERLAY_SETTING_FIELDS})
        if process and not process.closed and process.passthrough:
            overlay.interaction(False)
    context.provide('overlay',{
        'overlay.toggle':lambda _:overlay.toggle(),'overlay.reset':reset,
        'overlay.shortcut':lambda p:shortcut(p.get('action','toggle_overlay')),
        'overlay.interaction':lambda p:overlay.interaction(p['passthrough']),
        'shortcuts.invoke':lambda p:shortcut(p['action']),'snapshot':snapshot,'ensure':lambda _:overlay.ensure(),
        'show':lambda _:overlay.show(wait=True),'sync_game':lambda _:overlay.sync_game_context(),
        'notify':lambda p:overlay.notify(p['method'],p['params']),
        'command':lambda p:overlay.process.command(p['method'],p['params']) if overlay.process else None,
        'flush':lambda _:flush()})
    host.components['overlay'] = overlay
