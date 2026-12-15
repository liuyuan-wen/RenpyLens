"""Desktop state and session handoff compose selected public business services."""
from copy import deepcopy
from dataclasses import asdict
import os
import platform
import time
from config import DEFAULT_CONFIG, TRANSLATION_LANGUAGES
from core import logging as journal
from i18n import manager, tr
from shortcuts import shortcut_catalog


class ApplicationServices:
    def __init__(self, settings, *, data, session, translation, tasks, workbench, overlay, ocr, providers, kernel, publish=None, host_call=None):
        from plugin_runtime.diagnostics import diagnostics
        diagnostics.sink = journal
        self.settings, self.config = settings,settings.values
        self.cache = data['cache']
        self.library, self.media, self.details = (data[name] for name in ('library','media','details'))
        self.session, self.translation, self.tasks = session,translation,tasks
        self.workbench, self.overlay, self.ocr, self.providers = workbench,overlay,ocr,providers
        self.kernel = kernel
        self.publish, self.host_call = publish or (lambda *_:None),host_call or (lambda *_:None)
        self._logs = journal.MemoryLogs()
        self._status_message = ('main.ready',{})
        journal.configure(lambda:self.config,self._record_log)

    def dispose(self):
        self.cache.close()

    def close(self, *, preserve_hook=False):
        return self.kernel.close(preserve_hook=preserve_hook)

    def dispatch(self, method, params):
        return self.kernel.dispatch(method,params)

    def retranslate_current(self): return self.dispatch('translation.retranslate',{})
    def toggle_overlay(self): return self.overlay.toggle()
    def show_overlay(self): return self.overlay.show()
    def set_overlay_interaction(self, passthrough): return self.overlay.interaction(passthrough)
    def invoke_shortcut(self, action): return self.dispatch('shortcuts.invoke',{'action':action})
    def reset_overlay(self): return self.overlay.reset()

    def _set_status(self, key, **params):
        self._status_message = (key, params)
        self.publish("status", {"key":key,"params":params,"message":str(tr(key,**params))})

    def status_text(self):
        key, params = self._status_message
        return str(tr(key, **params))


    def _record_log(self, item):
        self.publish("log", self._logs.append(item))


    def log(self, message, *, level="DEBUG", module="system", event="legacy.message", body=True):
        journal.emit(module, event, str(message), level=level, body=body)

    def diagnostics_snapshot(self):
        journal.flush_repeats()
        live = self.translation.inspect()
        task = self.tasks.snapshot()
        snapshot = {'available':True, 'sampled_at':time.time(), 'version':self.config['version'],
            'platform':platform.system(), 'architecture':platform.machine(), 'python':platform.python_version(),
            'translation':live.get('diagnostics', {'generation':live.get('text_generation'),
                'entry_id':live.get('current_entry_id'), 'foreground_pending':live.get('foreground_pending')}),
            'overlay':self.overlay.snapshot(),
            'task':{key:task.get(key) for key in ('id','state','stage','progress','total')},
            'config':{key:self.config.get(key) for key in ('translation_engine','source_lang','target_lang',
                'history_count','auto_collect_names','prefetch_count','api_timeout_seconds','keep_original_names',
                'log_to_file','log_retention_days')},
            'plugin_versions':[{'id':item.id,'version':item.version} for item in self.kernel.host.registry.discover()],
            'bindings':dict(self.kernel.runtime.selected), 'logging':journal.capture_status()}
        journal.emit('system','diagnostics.snapshot',**snapshot)
        return snapshot


    def initial_state(self):
        session = self.session.state.snapshot()
        overlay = self.overlay.snapshot()
        return {"protocol_version":1,"version":self.config["version"],"settings":deepcopy(self.config),
                "games":self.cache.list_saved_games(with_targets=True),"game":asdict(session.target) if session.target else None,
                "scope":self.workbench.scope(),"task":self.tasks.snapshot(),"status":self.status_text(),
                "capabilities":{"platform":{"Darwin":"macos"}.get(platform.system(),platform.system().lower()),"wayland":bool(os.environ.get("WAYLAND_DISPLAY")),
                                "overlay":bool(self.overlay.service.providers()) and not bool(os.environ.get("WAYLAND_DISPLAY"))},
                "game_running":session.running,
                "game_connected":bool(session.target and self.translation.hook_session_ready),
                "overlay_visible":overlay['visible'],
                "overlay_passthrough":overlay['passthrough'],
                "game_options":{"enabled":False,"features":{}},
                "translation_languages":list(TRANSLATION_LANGUAGES),
                "shortcut_defaults":deepcopy(DEFAULT_CONFIG["shortcuts"]),
                "shortcut_actions":[action for action in shortcut_catalog()
                    if action['group'] not in ('ocr','overlay') or self.kernel.runtime.providers(None,action['group'])],
                "providers":self.providers.list(),"locale":manager().locale,"messages":manager().catalog(manager().locale)}


    @journal.operation('network', 'update.checked')
    def check_updates(self):
        from updater import fetch_latest_release, is_newer_version
        release, error = fetch_latest_release(self.config["github_repo"])
        if error:
            raise RuntimeError(error)
        return {**asdict(release),"available":is_newer_version(release.tag_name,self.config["version"])}


