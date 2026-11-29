"""Public JSON ports used by desktop workflows and other business plugins."""
from renpylens_sdk.ports import JsonPort


class OverlayProcess:
    def __init__(self, service): self.service = service
    def notify(self, method, params): return self.service.call('notify', {'method':method,'params':params})
    def command(self, method, params=None): return self.service.call('command', {'method':method,'params':params or {}})
    def flush(self): return self.service.call('flush', {})
    @property
    def visible(self): return self.service.call('snapshot', {})['visible']
    @property
    def passthrough(self): return self.service.call('snapshot', {})['passthrough']


class OverlayClient:
    def __init__(self, context): self.service = context.require('overlay')
    def snapshot(self):
        return self.service.call('snapshot', {}) if self.service.providers() else {
            'available':False, 'visible':False, 'passthrough':False}
    @property
    def process(self):
        return OverlayProcess(self.service) if self.service.call('snapshot', {})['available'] else None
    def ensure(self): return self.service.call('ensure', {})
    def toggle(self): return self.service.call('overlay.toggle', {})
    def interaction(self, passthrough): return self.service.call('overlay.interaction', {'passthrough':passthrough})
    def reset(self): return self.service.call('overlay.reset', {})
    def show(self): return self.service.call('show', {})
    def sync_game_context(self): return self.service.call('sync_game', {})
    def close(self): pass


class PreviewClient:
    def __init__(self, service): self.service = service
    def clear(self): return self.service.call('ocr.preview.clear', {})


class OcrClient:
    def __init__(self, context):
        self.service = context.require('ocr')
        self.preview = PreviewClient(self.service)
    def snapshot(self):
        return self.service.call('ocr.status', {}) if self.service.providers() else {'active':False}
    @property
    def session(self): return self.snapshot()['active']
    def start(self, automatic=False): return self.service.call('ocr.start', {'automatic':automatic})
    def control(self, action): return self.service.call('ocr.control', {'action':action})
    def stop(self): return self.control('stop')
    def update_entry(self, row): return self.service.call('update_entry', {'entry':row})


class TasksClient:
    def __init__(self, context): self.service = context.require('tasks')
    def snapshot(self): return self.service.call('tasks.get', {})
    @property
    def active(self): return self.snapshot()['state'] in ('running','cancelling')
    @property
    def state(self): return self.snapshot()
    def cancel(self, reason='user'): return self.service.call('tasks.cancel', {})
    def plugin_call(self, method, params, *, plugin_id, panel_id):
        return self.service.call('plugin_call', {'method':method,'params':params,'plugin_id':plugin_id,'panel_id':panel_id})


class WorkbenchClient:
    def __init__(self, context, cache):
        self.service, self.texts, self.tasks = (context.require(name) for name in ('workbench','texts','tasks'))
        self.cache = cache
        self.translation_failures = JsonPort(self.service, 'failures.')
    def scope(self): return self.service.call('scope', {})
    @property
    def selected_game(self): return self.scope()['game_id']
    @selected_game.setter
    def selected_game(self, value): self.select_scope(value)
    def select_scope(self, game_id): return self.texts.call('texts.scope', {'game_id':game_id})
    def invalidate_scope(self): return self.service.call('invalidate', {})
    def refresh(self): return self.service.call('refresh', {})
    def cancel_requests(self): return self.service.call('cancel_requests', {})
    def start_task(self, kind, options): return self.tasks.call('tasks.start', {'kind':kind,'options':options})
    def save_text(self, params): return self.texts.call('texts.save', params)
    def preview_changes(self, params, *, owner=None):
        return self.service.call('preview', {'params':params,'owner':list(owner) if owner else None})
    def commit_changes(self, params, *, owner=None):
        return self.service.call('commit', {'params':params,'owner':list(owner) if owner else None})
