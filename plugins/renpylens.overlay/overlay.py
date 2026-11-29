"""Native overlay process and display routing, owned by the overlay plugin."""
from copy import deepcopy
import os
from .overlay_service import OverlayService
from shortcuts import NATIVE_SHORTCUT_ACTIONS
from core.service_clients.settings import SettingsClient
from renpylens_sdk.runtime_repository import RuntimeRepositoryClient as RepositoryClient
from core.service_clients.gameplay_client import SessionClient, LiveClient
from config import DEFAULT_CONFIG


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
            if overlay.process: overlay.process.notify('display',payload)
    context.subscribe('ocr.state',ocr_state)
    def native_call(method, params):
        # The native overlay is a host surface. Its requests use the same
        # authenticated desktop gateway as the main Tauri window.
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
    def create_process(**kwargs):
        process = host.overlay_factory(**kwargs)
        process.notify('capabilities', capability_state())
        process.notify('translation.game_submission', game_translation_state())
        process.notify('presentation', context.require('translation.presentation').call('snapshot',{}))
        context.emit('overlay.connection',{'connected':True})
        return process
    def game_context():
        state = session.state.snapshot()
        return {'executable':state.executable or '', 'pid':state.process.pid if state.process else 0,
                'game_id':state.target.cache_id if state.target else ''}
    overlay = OverlayService(config=settings.values,factory=create_process if host.overlay_factory else None,call=native_call,publish=publish,
        game_context=game_context,refresh=live.refresh_current_display_from_cache,disconnected=disconnected)
    context.defer(overlay.close)
    context.before_stop(lambda:overlay.process.flush() if overlay.process else None)
    def selected(_):
        game = session.state.target
        if game: cache.set_game(game.exe_path,game_id=game.cache_id,register=False,preload=False)
    context.subscribe('session.selected',selected)
    context.subscribe('session.overlay',lambda _:overlay.show())
    context.subscribe('session.overlay_context',lambda _:overlay.sync_game_context())
    context.subscribe('translation.presentation.changed',lambda state:
        overlay.process.notify('presentation',state) if overlay.process else None)
    def capability_state():
        return {service:any(settings.values.get('plugins',{}).get(owner,{}).get('enabled',True)
                            for owner in context.require(service).providers())
                for service in ('fonts.adaptation','presentation.embedded','ocr')}
    context.subscribe('services.providers_changed',lambda event:
        overlay.process.notify('capabilities',capability_state()) if overlay.process and
        event['service'] in ('fonts.adaptation','presentation.embedded','ocr') else None)
    def reset_content(_):
        normal.update(content={'text':''},scope=None)
        if overlay.process and not pane['owns_pane']: overlay.process.notify('reset_content',{})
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
        if versions is None and overlay.process and not partial:
            cache.flush()
        def editable(identity, source, translation, kind, **extra):
            if not identity or not overlay.process or partial:
                return None
            if versions is None:
                row = cache.lookup(cache.game_id,cache.target_lang,id=identity)
                version = row['version'] if row else None
            else:
                version = versions.get(identity)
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
        normal.update(content=payload,scope=(cache.game_id,settings.values['target_lang']))
        context.emit('overlay.content',{'content':payload,'scope':[cache.game_id,settings.values['target_lang']]})
        if pane['owns_pane']: return
        publish('translation',payload)
        if rate_limited and overlay.factory and (not overlay.process or overlay.process.closed):
            overlay.ensure(refresh=False)
        if overlay.process:
            overlay.process.notify('display',payload)
            if value.get('diagnostic'):
                from core import logging as journal
                journal.emit('translation','translation.subtitle_submitted',**value['diagnostic'])
    context.subscribe('translation.display',display)
    # fonts.invalidate already redraws the native document with its existing
    # runs. Reloading translations here would erase uncached stream previews.
    host.components.update(display_overlay=display,overlay_call=native_call)
    def changed(fields):
        if 'target_lang' in fields: cache.set_target_language(settings.values['target_lang'])
        if overlay.process: overlay.process.notify('config',settings.values)
        if overlay.process and 'plugins' in fields: overlay.process.notify('capabilities',capability_state())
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
        if overlay.process and overlay.process.closed:
            overlay.process.close()
            overlay.process = None
        if overlay.process:
            overlay.process.command('flush_config')
        settings.patch({key:deepcopy(DEFAULT_CONFIG[key]) for key in OVERLAY_SETTING_FIELDS})
        if overlay.process and overlay.process.passthrough:
            overlay.interaction(False)
    context.provide('overlay',{
        'overlay.toggle':lambda _:overlay.toggle(),'overlay.reset':reset,
        'overlay.shortcut':lambda p:shortcut(p.get('action','toggle_overlay')),
        'overlay.interaction':lambda p:overlay.interaction(p['passthrough']),
        'shortcuts.invoke':lambda p:shortcut(p['action']),'snapshot':snapshot,'ensure':lambda _:overlay.ensure(),
        'show':lambda _:overlay.show(),'sync_game':lambda _:overlay.sync_game_context(),
        'notify':lambda p:overlay.process.notify(p['method'],p['params']) if overlay.process else None,
        'command':lambda p:overlay.process.command(p['method'],p['params']) if overlay.process else None,
        'flush':lambda _:overlay.process.flush() if overlay.process else None})
    host.components['overlay'] = overlay
